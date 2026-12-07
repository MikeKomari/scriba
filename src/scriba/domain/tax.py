"""PPN (Indonesian VAT) rules, loaded from `config/tax.yaml`."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, field_validator

DEFAULT_TAX_CONFIG = Path(__file__).resolve().parents[3] / "config" / "tax.yaml"


class AllowedRate(BaseModel):
    model_config = ConfigDict(frozen=True)
    rate: Decimal
    base_ratio: Fraction

    @field_validator("base_ratio", mode="before")
    @classmethod
    def _fraction(cls, v: object) -> Fraction:
        return Fraction(str(v))

    def base_for(self, net: Decimal) -> Decimal:
        """Tax base (DPP) for a net amount (subtotal - discount)."""
        return net * self.base_ratio.numerator / self.base_ratio.denominator

    def amount_for(self, net: Decimal) -> Decimal:
        return self.base_for(net) * self.rate / 100


class Period(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True)
    name: str
    start: date
    end: date | None
    allowed: tuple[AllowedRate, ...]


class TaxRules(BaseModel):
    model_config = ConfigDict(frozen=True)
    rounding_tolerance: Decimal
    periods: tuple[Period, ...]

    def allowed_on(self, day: date) -> tuple[AllowedRate, ...]:
        for p in self.periods:
            if p.start <= day and (p.end is None or day <= p.end):
                return p.allowed
        return ()


def load_tax_rules(path: Path = DEFAULT_TAX_CONFIG) -> TaxRules:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["ppn"]
    periods = tuple(
        Period(name=p["name"], start=p["from"], end=p["to"], allowed=tuple(p["allowed"]))
        for p in raw["periods"]
    )
    return TaxRules(rounding_tolerance=Decimal(raw["rounding_tolerance"]), periods=periods)
