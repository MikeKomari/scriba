import random
from datetime import date
from decimal import Decimal

import pytest

from scriba.datagen.truth import TruthOptions, make_invoice, make_vendor_pool
from scriba.domain.schema import Invoice, LineItem, Tax, Vendor
from scriba.domain.tax import load_tax_rules
from scriba.domain.validate import Status, failures, validate

RULES = load_tax_rules()
D = Decimal


def valid() -> Invoice:
    # 2026: PPN 12% on 11/12 of net. net = 1.200.000 - 0 -> base 1.100.000 -> tax 132.000
    return Invoice(
        vendor=Vendor(name="PT Uji", npwp="012345678901234"),
        invoice_number="INV-1",
        invoice_date=date(2026, 1, 10),
        due_date=date(2026, 2, 10),
        currency="IDR",
        line_items=[
            LineItem(description="A", quantity=D(2), unit_price=D(500000), amount=D(1000000)),
            LineItem(description="B", quantity=D(1), unit_price=D(200000), amount=D(200000)),
        ],
        subtotal=D(1200000),
        tax=Tax(rate=D(12), base=D(1100000), amount=D(132000)),
        total=D(1332000),
    )


def by_rule(inv: Invoice) -> dict[str, Status]:
    return {c.rule: c.status for c in validate(inv, RULES, today=date(2026, 12, 7))}


def test_valid_invoice_passes_everything() -> None:
    assert set(by_rule(valid()).values()) == {Status.PASS}


def test_line_items_not_summing_fails() -> None:
    inv = valid().model_copy(update={"subtotal": D(1250000)})
    assert by_rule(inv)["line_items_sum"] is Status.FAIL


def test_line_math_fails() -> None:
    items = list(valid().line_items)
    items[0] = items[0].model_copy(update={"amount": D(999000)})
    assert (
        by_rule(valid().model_copy(update={"line_items": items}))["line_item_math"] is Status.FAIL
    )


def test_total_math_fails() -> None:
    assert by_rule(valid().model_copy(update={"total": D(0)}))["total_math"] is Status.FAIL


def test_discount_and_other_charges_count_in_total() -> None:
    inv = valid().model_copy(
        update={"discount": D(0), "other_charges": D(10000), "total": D(1342000)}
    )
    assert by_rule(inv)["total_math"] is Status.PASS


def test_tax_wrong_amount_fails() -> None:
    inv = valid().model_copy(update={"tax": Tax(rate=D(12), base=D(1100000), amount=D(144000))})
    assert by_rule(inv)["tax_rate"] is Status.FAIL


def test_tax_12_on_full_net_and_11_printed_pass_in_2026() -> None:
    full = valid().model_copy(
        update={"tax": Tax(rate=D(12), amount=D(144000)), "total": D(1344000)}
    )
    eleven = valid().model_copy(update={"tax": Tax(rate=D(11), amount=D(132000))})
    assert by_rule(full)["tax_rate"] is Status.PASS
    assert by_rule(eleven)["tax_rate"] is Status.PASS


def test_12_percent_not_allowed_in_2024() -> None:
    inv = valid().model_copy(update={"invoice_date": date(2024, 6, 1), "due_date": None})
    assert by_rule(inv)["tax_rate"] is Status.FAIL


def test_due_before_invoice_fails() -> None:
    assert (
        by_rule(valid().model_copy(update={"due_date": date(2026, 1, 1)}))["dates"] is Status.FAIL
    )


def test_future_invoice_date_fails() -> None:
    inv = valid().model_copy(update={"invoice_date": date(2027, 6, 1), "due_date": None})
    assert by_rule(inv)["dates"] is Status.FAIL


def test_bad_npwp_fails() -> None:
    inv = valid().model_copy(update={"vendor": Vendor(name="PT Uji", npwp="12345")})
    assert by_rule(inv)["npwp_format"] is Status.FAIL


def test_unknown_currency_fails() -> None:
    assert by_rule(valid().model_copy(update={"currency": "XYZ"}))["currency_known"] is Status.FAIL


def test_missing_values_are_skipped_not_passed() -> None:
    statuses = by_rule(Invoice())
    assert statuses["total_math"] is Status.SKIPPED
    assert statuses["tax_rate"] is Status.SKIPPED
    assert Status.PASS not in {statuses[k] for k in ("total_math", "tax_rate", "line_items_sum")}


def test_usd_uses_cent_tolerance() -> None:
    inv = valid().model_copy(update={"currency": "USD", "total": D("1332000.02")})
    assert by_rule(inv)["total_math"] is Status.FAIL


@pytest.mark.parametrize("seed", range(40))
def test_generated_ground_truth_always_validates(seed: int) -> None:
    pool = make_vendor_pool(random.Random(0))
    inv = make_invoice(random.Random(seed), pool, RULES, TruthOptions(many_items=seed % 5 == 0))
    assert failures(validate(inv, RULES, today=date(2030, 1, 1))) == []


def test_checks_name_the_fields_they_involve() -> None:
    checks = {c.rule: c for c in validate(valid(), RULES)}
    assert "total" in checks["total_math"].fields
    assert "vendor.npwp" in checks["npwp_format"].fields
