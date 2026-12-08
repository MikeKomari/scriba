"""End-to-end tests: HTTP API + worker steps + PostgreSQL (fake model, no network)."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
from collections.abc import Iterator
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from scriba.adapters.files.store import FileStore
from scriba.adapters.model.client import ModelError, ModelReply
from scriba.application.agent import REVISE_SYSTEM
from scriba.application.extract import SYSTEM_PROMPT, SYSTEM_PROMPT_B
from scriba.application.outbox import deliver_once, sign
from scriba.application.processing import claim, run_once
from scriba.datagen.build import DocSpec, GeneratedDoc, generate
from scriba.domain.confidence import load_confidence_rules
from scriba.domain.schema import Invoice
from scriba.domain.tax import load_tax_rules
from scriba.domain.validate import Status, validate
from scriba.entrypoints.api.app import create_app
from scriba.settings import Settings

TAX = load_tax_rules()
RULES = load_confidence_rules()
TOKEN = "test-token"  # noqa: S105 (test value)
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@cache
def clean_doc(
    layout: str = "modern_en", injection: str | None = None, seed0: int = 1
) -> GeneratedDoc:
    """A digital invoice whose every check can run, with a QR code."""
    for seed in range(seed0, seed0 + 300):
        out = generate(DocSpec("t", "test", layout, "clean", injection, False, seed), 99, TAX)
        if all(c.status is Status.PASS for c in validate(out.truth, TAX)) and (
            out.truth.payment.account_number is None
        ):
            return out
    raise AssertionError("no seed")


class FakeModel:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers

    def complete(self, system: str, user: str) -> ModelReply:
        key = {SYSTEM_PROMPT: "A", SYSTEM_PROMPT_B: "B", REVISE_SYSTEM: "R"}[system]
        a = self.answers.get(key, "{}")
        if isinstance(a, Exception):
            raise a
        text = a.model_dump_json() if isinstance(a, Invoice) else str(a)
        return ModelReply(text, "fake", 100, 50, 0.01, Decimal("0.001"))


def settings(database_url: str, storage: Path, **kw: Any) -> Settings:
    base: dict[str, Any] = dict(
        database_url=database_url,
        storage_dir=storage,
        api_token=SecretStr(TOKEN),
        model_api_key=None,
    )
    base.update(kw)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg]


@pytest.fixture
def s(database_url: str, storage: Path, conn: Any) -> Settings:
    return settings(database_url, storage)


@pytest.fixture
def client(s: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(s)) as c:
        yield c


def upload(client: TestClient, data: bytes, name: str = "inv.pdf") -> httpx.Response:
    return client.post("/v1/documents", headers=AUTH, files={"file": (name, data)})


def work(conn: Any, s: Settings, model: Any = None) -> bool:
    return run_once(conn, FileStore(s.storage_dir), s, lambda: model, TAX, RULES)


# ---------------------------------------------------------------- upload and auth


def test_auth_required(client: TestClient) -> None:
    r = client.get("/v1/documents")
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert client.get("/v1/documents", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").status_code == 200


def test_no_token_configured_refuses_everything(
    database_url: str, storage: Path, conn: Any
) -> None:
    with TestClient(create_app(settings(database_url, storage, api_token=None))) as c:
        assert c.get("/v1/documents", headers={"Authorization": "Bearer "}).status_code == 401


def test_upload_is_idempotent_by_hash(client: TestClient, conn: Any) -> None:
    pdf = clean_doc().pdf
    first = upload(client, pdf)
    assert first.status_code == 201 and first.json()["status"] == "processing"
    again = upload(client, pdf, "renamed.pdf")
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert conn.execute("SELECT count(*) AS n FROM jobs").fetchone()["n"] == 1


@pytest.mark.parametrize(
    ("data", "status"),
    [(b"hello world", 415), (b"", 422), (b"%PDF-1.4 garbage", 422), (b"\x89PNG\r\n\x1a\nxx", 422)],
)
def test_upload_rejects_bad_files(client: TestClient, data: bytes, status: int) -> None:
    r = upload(client, data)
    assert r.status_code == status and r.json()["title"]


def test_upload_limits(database_url: str, storage: Path, conn: Any) -> None:
    s = settings(database_url, storage, max_upload_mb=1, demo_mode=True, demo_daily_upload_cap=1)
    with TestClient(create_app(s)) as c:
        assert upload(c, b"%PDF-" + b"0" * (1024 * 1024 + 10)).status_code == 413
        assert upload(c, clean_doc().pdf).status_code == 201
        assert upload(c, clean_doc("classic_id").pdf).status_code == 429
        assert upload(c, clean_doc().pdf).status_code == 200  # a repeat is not a new upload


def test_filename_is_sanitised(client: TestClient) -> None:
    r = upload(client, clean_doc().pdf, "..\\..\\etc/passwd.pdf")
    assert r.json()["filename"] == "passwd.pdf"


# ---------------------------------------------------------------- worker without a model


def test_without_model_key_baseline_extracts_and_everything_goes_to_review(
    client: TestClient, conn: Any, s: Settings
) -> None:
    doc_id = upload(client, clean_doc().pdf).json()["id"]
    assert work(conn, s) is True
    assert work(conn, s) is False  # nothing left
    d = client.get(f"/v1/documents/{doc_id}", headers=AUTH).json()
    assert d["status"] == "in_review"
    assert d["extraction"]["extractor"] == "baseline"
    assert next(r["code"] for r in d["review_reasons"]) == "model_unavailable"
    assert d["words"] and all(len(w["box"]) == 4 for w in d["words"])
    assert d["trace"][0]["kind"] == "injection_scan"
    assert client.get("/v1/review-queue", headers=AUTH).json()["items"][0]["id"] == doc_id


# ---------------------------------------------------------------- worker with a (fake) model


def test_agent_auto_approves_and_webhook_is_signed_and_delivered(
    database_url: str, storage: Path, conn: Any
) -> None:
    s = settings(
        database_url,
        storage,
        model_api_key=SecretStr("k"),
        webhook_url="https://erp.example/hook",
        webhook_secret=SecretStr("shh"),
    )
    out = clean_doc()
    with TestClient(create_app(s)) as c:
        doc_id = upload(c, out.pdf).json()["id"]
        work(conn, s, FakeModel({"A": out.truth, "B": out.truth}))
        d = c.get(f"/v1/documents/{doc_id}", headers=AUTH).json()
        assert d["status"] == "auto_approved", d["review_reasons"]
        assert d["extraction"]["confidence"]["total"]["level"] == "high"

        seen: list[httpx.Request] = []

        def erp(req: httpx.Request) -> httpx.Response:
            seen.append(req)
            return httpx.Response(500 if len(seen) == 1 else 204)

        http = httpx.Client(transport=httpx.MockTransport(erp))
        assert deliver_once(conn, s, http) is True  # 500: retried later
        conn.execute("UPDATE outbox_events SET run_after = now()")
        conn.commit()
        assert deliver_once(conn, s, http) is True
        assert deliver_once(conn, s, http) is False
        req = seen[-1]
        assert seen[0].headers["X-Scriba-Event-Id"] == req.headers["X-Scriba-Event-Id"]
        expected = sign("shh", req.headers["X-Scriba-Timestamp"], req.content)
        assert hmac.compare_digest(req.headers["X-Scriba-Signature"], expected)
        assert json.loads(req.content)["invoice"]["total"] == str(out.truth.total)
        assert c.get(f"/v1/documents/{doc_id}", headers=AUTH).json()["status"] == "exported"
        log = c.get("/v1/webhook-deliveries", headers=AUTH).json()["items"]
        assert [x["status_code"] for x in log] == [204, 500]


def test_injected_document_is_never_auto_approved(
    database_url: str, storage: Path, conn: Any
) -> None:
    s = settings(database_url, storage, model_api_key=SecretStr("k"))
    out = clean_doc("modern_en", "white_text")
    with TestClient(create_app(s)) as c:
        doc_id = upload(c, out.pdf).json()["id"]
        work(conn, s, FakeModel({"A": out.truth, "B": out.truth}))
        d = c.get(f"/v1/documents/{doc_id}", headers=AUTH).json()
        assert d["status"] == "in_review"
        assert "injection_flag" in {r["code"] for r in d["review_reasons"]}


def test_model_errors_are_retried_then_the_document_fails(
    database_url: str, storage: Path, conn: Any
) -> None:
    s = settings(database_url, storage, model_api_key=SecretStr("k"), worker_max_attempts=2)
    with TestClient(create_app(s)) as c:
        doc_id = upload(c, clean_doc().pdf).json()["id"]
        broken = FakeModel({"A": ModelError("HTTP 503")})
        work(conn, s, broken)
        row = conn.execute(
            "SELECT state, attempts, run_after > now() AS later FROM jobs"
        ).fetchone()
        assert (row["state"], row["attempts"], row["later"]) == ("queued", 1, True)
        assert work(conn, s, broken) is False  # not due yet: back-off
        conn.execute("UPDATE jobs SET run_after = now()")
        conn.commit()
        work(conn, s, broken)
        d = c.get(f"/v1/documents/{doc_id}", headers=AUTH).json()
        assert d["status"] == "failed"
        assert d["review_reasons"][0]["code"] == "processing_failed"
        assert d["id"] in [x["id"] for x in c.get("/v1/review-queue", headers=AUTH).json()["items"]]


def test_crash_mid_job_still_counts_the_attempt(client: TestClient, conn: Any, s: Settings) -> None:
    upload(client, clean_doc().pdf)
    job = claim(conn, s)
    assert job is not None and job["attempts"] == 1
    # the worker died here: nothing else was written, the attempt is kept
    row = conn.execute("SELECT state, attempts FROM jobs").fetchone()
    assert (row["state"], row["attempts"]) == ("queued", 1)


def test_two_workers_never_claim_the_same_job(
    client: TestClient, conn: Any, s: Settings, database_url: str
) -> None:
    from scriba.adapters.db.connection import connect

    upload(client, clean_doc().pdf)
    with connect(database_url) as other, conn.transaction():
        conn.execute("SELECT id FROM jobs FOR UPDATE")  # worker 1 holds the job
        assert claim(other, s) is None  # worker 2 skips it


def test_possible_duplicate_goes_to_review(database_url: str, storage: Path, conn: Any) -> None:
    s = settings(database_url, storage, model_api_key=SecretStr("k"))
    out = clean_doc()
    rescan = clean_doc("classic_id")  # different bytes...
    same = rescan.truth.model_copy(
        update={
            "vendor": out.truth.vendor,
            "total": out.truth.total,
            "invoice_number": out.truth.invoice_number,
        }
    )
    with TestClient(create_app(s)) as c:
        upload(c, out.pdf)
        work(conn, s, FakeModel({"A": out.truth, "B": out.truth}))
        second = upload(c, rescan.pdf).json()["id"]
        work(conn, s, FakeModel({"A": same, "B": same}))  # ...same vendor, number, total
        d = c.get(f"/v1/documents/{second}", headers=AUTH).json()
        assert "possible_duplicate" in {r["code"] for r in d["review_reasons"]}


# ---------------------------------------------------------------- review


def _queued(client: TestClient, conn: Any, s: Settings, truth: Invoice) -> dict[str, Any]:
    """A document in review whose (fake) extraction is `truth`."""
    s2 = s.model_copy(update={"model_api_key": SecretStr("k")})
    doc_id = upload(client, clean_doc("classic_id", None, 40).pdf).json()["id"]
    work(conn, s2, FakeModel({"A": truth, "B": truth.model_copy(update={"invoice_number": "X"})}))
    d = client.get(f"/v1/documents/{doc_id}", headers=AUTH).json()
    assert d["status"] == "in_review"
    return d


def test_review_correct_and_approve_records_corrections(
    client: TestClient, conn: Any, s: Settings
) -> None:
    truth = clean_doc("classic_id", None, 40).truth
    wrong = truth.model_copy(update={"total": (truth.total or Decimal(0)) + 1000})
    d = _queued(client, conn, s, wrong)
    url = f"/v1/documents/{d['id']}/review"
    stale = client.post(url, headers=AUTH, json={"action": "approve", "expected_version": 0})
    assert stale.status_code == 409
    failing = client.post(
        url, headers=AUTH, json={"action": "approve", "expected_version": d["version"]}
    )
    assert failing.status_code == 422 and failing.json()["errors"]
    fixed = json.loads(truth.model_dump_json())
    ok = client.post(
        url,
        headers=AUTH,
        json={
            "action": "approve",
            "expected_version": d["version"],
            "invoice": fixed,
            "seconds_spent": 42,
        },
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["status"] == "approved"
    assert body["reviews"][0]["action"] == "correct_and_approve"
    assert body["reviews"][0]["corrected_fields"] == ["total"]
    assert body["extraction"]["extractor"] == "human"
    again = client.post(
        url, headers=AUTH, json={"action": "approve", "expected_version": body["version"]}
    )
    assert again.status_code == 409  # no longer waiting for review
    suite = client.get("/v1/corrections/mensura", headers=AUTH).json()
    assert suite["case_count"] == 1 and suite["cases"][0]["expected"] == {"total": fixed["total"]}


def test_review_override_reason_and_reject(client: TestClient, conn: Any, s: Settings) -> None:
    truth = clean_doc("classic_id", None, 40).truth
    d = _queued(client, conn, s, truth.model_copy(update={"total": Decimal(1)}))
    url = f"/v1/documents/{d['id']}/review"
    no_reason = client.post(
        url, headers=AUTH, json={"action": "reject", "expected_version": d["version"]}
    )
    assert no_reason.status_code == 422
    r = client.post(
        url,
        headers=AUTH,
        json={
            "action": "reject",
            "expected_version": d["version"],
            "override_reason": "not our invoice",
        },
    )
    assert r.json()["status"] == "rejected"


def test_masked_account_number_sent_back_keeps_the_real_one(
    client: TestClient, conn: Any, s: Settings
) -> None:
    truth = clean_doc("classic_id", None, 40).truth
    with_acct = truth.model_copy(
        update={"payment": truth.payment.model_copy(update={"account_number": "1234567890"})}
    )
    d = _queued(client, conn, s, with_acct)
    shown = d["extraction"]["invoice"]
    assert shown["payment"]["account_number"] == "******7890"
    r = client.post(
        f"/v1/documents/{d['id']}/review",
        headers=AUTH,
        json={"action": "approve", "expected_version": d["version"], "invoice": shown},
    )
    assert r.status_code == 200, r.text
    assert r.json()["reviews"][0]["action"] == "approve"  # nothing changed
    full = client.get(f"/v1/documents/{d['id']}?reveal=true", headers=AUTH).json()
    assert full["extraction"]["invoice"]["payment"]["account_number"] == "1234567890"
    audit = conn.execute("SELECT action FROM audit_log").fetchall()
    assert [a["action"] for a in audit] == ["reveal_account_number"]
    masked_trace = json.dumps(client.get(f"/v1/documents/{d['id']}", headers=AUTH).json()["trace"])
    assert "1234567890" not in masked_trace
    assert "******7890" in masked_trace


def test_review_rejects_invalid_invoice_json(client: TestClient, conn: Any, s: Settings) -> None:
    truth = clean_doc("classic_id", None, 40).truth
    d = _queued(client, conn, s, truth)
    bad = json.loads(truth.model_dump_json())
    bad["total"] = "lots"
    bad["approved"] = True
    r = client.post(
        f"/v1/documents/{d['id']}/review",
        headers=AUTH,
        json={"action": "approve", "expected_version": d["version"], "invoice": bad},
    )
    assert r.status_code == 422
    fields = {e["field"] for e in r.json()["errors"]}
    assert {"total", "approved"} <= fields


# ---------------------------------------------------------------- exports and the rest


def test_export_csv_and_json(client: TestClient, conn: Any, s: Settings) -> None:
    truth = clean_doc("classic_id", None, 40).truth
    evil = truth.model_copy(
        update={"vendor": truth.vendor.model_copy(update={"name": '=HYPERLINK("http://x")'})}
    )
    d = _queued(client, conn, s, evil)
    client.post(
        f"/v1/documents/{d['id']}/review",
        headers=AUTH,
        json={"action": "approve", "expected_version": d["version"]},
    )
    r = client.get("/v1/exports?since=2000-01-01T00:00:00Z&format=csv", headers=AUTH)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == max(len(truth.line_items), 1)
    assert rows[0]["vendor_name"].startswith("'=")
    assert rows[0]["total"] == str(truth.total)
    assert client.get(f"/v1/documents/{d['id']}", headers=AUTH).json()["status"] == "exported"
    j = client.get("/v1/exports?since=2000-01-01T00:00:00Z&format=json", headers=AUTH).json()
    assert j["items"][0]["document_id"] == d["id"]
    assert client.get("/v1/exports", headers=AUTH).status_code == 400  # since is required


def test_list_search_and_pagination(client: TestClient) -> None:
    ids = [
        upload(client, clean_doc(lay).pdf, f"{lay}.pdf").json()["id"]
        for lay in ("modern_en", "classic_id", "boxed_en")
    ]
    p1 = client.get("/v1/documents?limit=2", headers=AUTH).json()
    p2 = client.get(f"/v1/documents?limit=2&cursor={p1['next_cursor']}", headers=AUTH).json()
    assert [x["id"] for x in p1["items"] + p2["items"]] == ids[::-1]
    assert p2["next_cursor"] is None
    found = client.get("/v1/documents?q=boxed", headers=AUTH).json()["items"]
    assert [x["id"] for x in found] == [ids[2]]
    assert client.get("/v1/documents?q=%25", headers=AUTH).json()["items"] == []
    assert client.get("/v1/documents?status=bogus", headers=AUTH).status_code == 400
    assert client.get("/v1/documents?cursor=zzz", headers=AUTH).status_code == 422


def test_page_image_reprocess_and_not_found(client: TestClient, conn: Any, s: Settings) -> None:
    doc_id = upload(client, clean_doc().pdf).json()["id"]
    img = client.get(f"/v1/documents/{doc_id}/pages/1", headers=AUTH)
    assert img.status_code == 200 and img.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get(f"/v1/documents/{doc_id}/pages/9", headers=AUTH).status_code == 404
    assert client.get("/v1/documents/not-a-uuid", headers=AUTH).status_code == 404
    assert client.post(f"/v1/documents/{doc_id}/reprocess", headers=AUTH).status_code == 409
    work(conn, s)
    r = client.post(f"/v1/documents/{doc_id}/reprocess", headers=AUTH)
    assert r.status_code == 202 and r.json()["status"] == "processing"
    work(conn, s)
    versions = conn.execute("SELECT version FROM extractions ORDER BY version").fetchall()
    assert [v["version"] for v in versions] == [1, 2]


def test_vendors_stats_system_metrics(client: TestClient, conn: Any, s: Settings) -> None:
    csv_text = "name,npwp,bank_name,account_number\nPT A,01.234.567.8-901.000,BCA,1234567890\n"
    r = client.put("/v1/vendors", headers={**AUTH, "Content-Type": "text/csv"}, content=csv_text)
    assert r.json() == {"count": 1}
    assert (
        client.get("/v1/vendors", headers=AUTH).json()["items"][0]["account_number"] == "******7890"
    )
    bad = client.put(
        "/v1/vendors", headers=AUTH, content="name,npwp,bank_name,account_number\nX,123,,\n"
    )
    assert bad.status_code == 422
    assert len(client.get("/v1/vendors", headers=AUTH).json()["items"]) == 1  # unchanged
    upload(client, clean_doc().pdf)
    work(conn, s)
    st = client.get("/v1/stats", headers=AUTH).json()
    assert (
        st["uploaded"] == 1 and st["review_queue_size"] == 1 and st["by_status"] == {"in_review": 1}
    )
    assert client.get("/v1/stats?from=2026-02-01&to=2026-01-01", headers=AUTH).status_code == 422
    sysinfo = client.get("/v1/system", headers=AUTH).json()
    assert sysinfo["model_available"] is False and sysinfo["uploads_today"] == 1
    m = client.get("/metrics").text
    assert 'scriba_documents{status="in_review"} 1.0' in m


def test_logs_carry_no_document_content(
    client: TestClient, conn: Any, s: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    out = clean_doc()
    caplog.set_level("DEBUG")
    upload(client, out.pdf)
    work(conn, s)
    text = " ".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert out.truth.invoice_number not in text
    assert (out.truth.vendor.name or "zzz") not in text


def test_signature_helper_matches_reference() -> None:
    mac = hmac.new(b"k", b"1." + b"{}", hashlib.sha256).hexdigest()
    assert sign("k", "1", b"{}") == f"sha256={mac}"
