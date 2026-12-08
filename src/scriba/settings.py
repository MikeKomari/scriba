"""Runtime settings, read from environment variables.

Every variable is documented in `.env.example`. Secrets use `SecretStr` so they
are never printed by accident (repr shows `**********`).
"""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    # Storage
    database_url: str = "postgresql://scriba:scriba@localhost:5432/scriba"
    storage_dir: Path = Path("./storage")

    # Model (behind a provider interface; ADR 0001, provider and input per ADR 0011)
    model_provider: str = "nous"
    model_api_key: SecretStr | None = None
    model_base_url: str = "https://inference-api.nousresearch.com/v1"
    model_name: str = "deepseek/deepseek-v4.1-flash"  # confirm id against the live model list
    # USD per million tokens, for cost tracking; None = unknown (cost reported as TBD)
    model_price_input_per_m: Decimal | None = None
    model_price_output_per_m: Decimal | None = None
    model_timeout_s: float = Field(default=120.0, gt=0)
    second_pass_model: str | None = None  # None = same model, different prompt

    # Agent loop (ADR 0003)
    max_revision_rounds: int = Field(default=2, ge=0, le=2)

    # Confidence (ADR 0002)
    confidence_target_accuracy: float = Field(default=0.99, gt=0, le=1)

    # Worker (ADR 0005)
    worker_max_attempts: int = Field(default=3, ge=1)
    worker_poll_seconds: float = Field(default=1.0, gt=0)

    # Access: single local user (multi-user is out of scope)
    admin_password: SecretStr | None = None
    api_token: SecretStr | None = None

    # Uploads (PRD defaults)
    max_upload_mb: int = Field(default=20, ge=1)
    max_pages: int = Field(default=50, ge=1)

    # Demo mode
    demo_mode: bool = False
    demo_daily_upload_cap: int = Field(default=20, ge=0)
    demo_daily_cost_cap_usd: Decimal = Field(default=Decimal("1.00"), ge=0)

    # ERP webhook (optional)
    webhook_url: str | None = None
    webhook_secret: SecretStr | None = None

    # Catena Audit (optional, never blocks processing)
    catena_endpoint: str | None = None
    catena_api_key: SecretStr | None = None

    @property
    def model_available(self) -> bool:
        """False when no key is set: the worker falls back to the baseline (ADR 0012)."""
        return bool(self.model_api_key and self.model_api_key.get_secret_value().strip())

    @property
    def webhook_configured(self) -> bool:
        return bool(self.webhook_url and self.webhook_secret)

    @property
    def catena_enabled(self) -> bool:
        return bool(self.catena_endpoint and self.catena_api_key)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
