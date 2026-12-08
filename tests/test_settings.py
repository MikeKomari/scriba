from decimal import Decimal

import pytest

from scriba.settings import Settings


def test_defaults_are_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CATENA_ENDPOINT", "CATENA_API_KEY", "DEMO_MODE"):
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=None)
    assert s.max_revision_rounds == 2
    assert s.confidence_target_accuracy == 0.99
    assert s.demo_mode is False
    assert s.catena_enabled is False


def test_catena_needs_both_values() -> None:
    s = Settings(_env_file=None, catena_endpoint="https://audit.example", catena_api_key=None)
    assert s.catena_enabled is False
    s = Settings(_env_file=None, catena_endpoint="https://audit.example", catena_api_key="k")
    assert s.catena_enabled is True


def test_secrets_are_not_printed() -> None:
    s = Settings(_env_file=None, model_api_key="super-secret")
    assert "super-secret" not in repr(s)


def test_revision_rounds_capped_at_two() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, max_revision_rounds=3)


def test_demo_cost_cap_is_decimal() -> None:
    s = Settings(_env_file=None, demo_daily_cost_cap_usd="0.50")
    assert s.demo_daily_cost_cap_usd == Decimal("0.50")


def test_empty_values_from_env_example_mean_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    # .env.example leaves optional settings empty; `make up` copies it as is.
    for name in (
        "MODEL_PRICE_INPUT_PER_M",
        "MODEL_PRICE_OUTPUT_PER_M",
        "MODEL_API_KEY",
        "WEBHOOK_URL",
    ):
        monkeypatch.setenv(name, "")
    s = Settings(_env_file=None)
    assert s.model_price_input_per_m is None and s.model_api_key is None
    assert not s.model_available and not s.webhook_configured
