"""Text model client for OpenAI-compatible chat APIs (Nous Portal by default, ADR 0011)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

import httpx

from scriba.settings import Settings

RETRYABLE_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})


class ModelError(Exception):
    """The model API failed, or answered with something unusable."""


@dataclass(frozen=True)
class ModelReply:
    text: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_s: float
    cost_usd: Decimal | None  # None when prices are not configured


class TextModel(Protocol):
    name: str

    def complete(self, system: str, user: str) -> ModelReply: ...


class ChatCompletionsModel:
    """POST {base_url}/chat/completions with temperature 0 and JSON output."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        name: str,
        timeout_s: float = 120.0,
        price_in_per_m: Decimal | None = None,
        price_out_per_m: Decimal | None = None,
        retries: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = name
        self._price_in = price_in_per_m
        self._price_out = price_out_per_m
        self._retries = retries
        self._json_mode = True
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
            transport=transport,
        )

    @classmethod
    def from_settings(cls, s: Settings, name: str | None = None) -> ChatCompletionsModel:
        # In a managed sandbox the egress proxy injects the real key; a placeholder is fine.
        key = s.model_api_key.get_secret_value() if s.model_api_key else "injected-by-proxy"
        return cls(
            s.model_base_url, key, name or s.model_name, s.model_timeout_s,
            s.model_price_input_per_m, s.model_price_output_per_m,
        )  # fmt: skip

    def list_models(self) -> list[str]:
        """Model ids the API offers (GET /models). Raises ModelError when unreachable."""
        try:
            r = self._http.get("/models")
        except httpx.HTTPError as exc:
            raise ModelError(f"model API unreachable: {type(exc).__name__}") from exc
        if r.status_code >= 400:
            raise ModelError(f"model API returned HTTP {r.status_code} for /models")
        return sorted(str(m.get("id")) for m in r.json().get("data", []) if isinstance(m, dict))

    def _body(self, system: str, user: str) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.name,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    def complete(self, system: str, user: str) -> ModelReply:
        last: str = ""
        for attempt in range(self._retries + 1):
            start = time.perf_counter()
            try:
                r = self._http.post("/chat/completions", json=self._body(system, user))
            except httpx.HTTPError as exc:
                last = f"{type(exc).__name__}"
                time.sleep(2**attempt)
                continue
            latency = time.perf_counter() - start
            if r.status_code == 400 and self._json_mode and "response_format" in r.text:
                self._json_mode = False  # provider does not support JSON mode; ask in the prompt
                continue
            if r.status_code in RETRYABLE_STATUS:
                last = f"HTTP {r.status_code}"
                time.sleep(2**attempt)
                continue
            if r.status_code >= 400:
                # Never echo the request (it holds document text); the status is enough.
                raise ModelError(f"model API returned HTTP {r.status_code}")
            return self._reply(r.json(), latency)
        raise ModelError(f"model API failed after {self._retries + 1} attempts: {last}")

    def _reply(self, data: dict[str, Any], latency: float) -> ModelReply:
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError("model API answered without a message") from exc
        usage = data.get("usage") or {}
        t_in = int(usage.get("prompt_tokens") or 0)
        t_out = int(usage.get("completion_tokens") or 0)
        cost = None
        if self._price_in is not None and self._price_out is not None:
            cost = (t_in * self._price_in + t_out * self._price_out) / Decimal(1_000_000)
        return ModelReply(text, data.get("model") or self.name, t_in, t_out, latency, cost)
