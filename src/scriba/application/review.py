"""Human review: approve, correct and approve, or reject (PRD R-11, R-12, R-13)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from pydantic import ValidationError

from scriba.application.documents import REVIEWABLE, Conn, current_extraction, detail, get_row, mask
from scriba.application.errors import Conflict, Invalid
from scriba.application.processing import audit_event, outbox_for_approval, save_extraction
from scriba.domain.equality import LINE_ITEMS, field_equal
from scriba.domain.schema import SCALAR_FIELDS, Invoice, get_path
from scriba.domain.tax import TaxRules
from scriba.domain.validate import failures, validate
from scriba.settings import Settings

FIELDS = (*SCALAR_FIELDS, LINE_ITEMS)


def _value(inv: Invoice, f: str) -> Any:
    if f == LINE_ITEMS:
        return inv.model_dump(mode="json")["line_items"]
    return json.loads(json.dumps(get_path(inv, f), default=str))


def _parse(data: dict[str, Any], current: Invoice | None) -> Invoice:
    data = json.loads(json.dumps(data))
    pay = data.get("payment")
    # The UI shows a masked account number unless revealed; sending it back unchanged
    # means "keep the current value", never "the account number is ******7890".
    if isinstance(pay, dict) and current is not None:
        acct = pay.get("account_number")
        if acct is not None and acct == mask(current.payment.account_number):
            pay["account_number"] = current.payment.account_number
    try:
        return Invoice.model_validate(data)
    except ValidationError as exc:
        errors = [
            {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()
        ]
        raise Invalid("the corrected invoice does not match the schema", errors) from exc


def review(
    conn: Conn, s: Settings, tax: TaxRules, doc_id: str, action: str, expected_version: int,
    invoice: dict[str, Any] | None, override_reason: str | None, seconds_spent: int,
) -> dict[str, Any]:  # fmt: skip
    reason = (override_reason or "").strip() or None
    with conn.transaction():
        row = get_row(conn, doc_id, lock=True)
        did = row["id"]
        if row["version"] != expected_version:
            raise Conflict("the document changed since you loaded it; reload and review again")
        if row["status"] not in REVIEWABLE:
            raise Conflict(f"the document is {row['status']}, not waiting for review")
        review_id = uuid.uuid4()
        if action == "reject":
            if reason is None:
                raise Invalid(
                    "say why the document is rejected",
                    [{"field": "override_reason", "message": "required to reject"}],
                )
            conn.execute(
                "INSERT INTO reviews (id, document_id, action, override_reason, seconds_spent) "
                "VALUES (%s, %s, 'reject', %s, %s)",
                (review_id, did, reason, seconds_spent),
            )
            conn.execute(
                "UPDATE documents SET status = 'rejected', version = version + 1 WHERE id = %s",
                (did,),
            )
            audit_event(conn, s, did, "document.rejected")
            return _done(conn, doc_id)

        ex = current_extraction(conn, did)
        current = Invoice.model_validate(ex["data"]) if ex else None
        if invoice is None and current is None:
            raise Invalid(
                "there are no extracted values to approve; enter the invoice",
                [{"field": "invoice", "message": "required"}],
            )
        final = _parse(invoice, current) if invoice is not None else current
        assert final is not None  # noqa: S101 (one of them is set)
        checks = validate(final, tax)
        failing = failures(checks)
        if failing and reason is None:
            raise Invalid(
                "some checks still fail; correct the values or give an override reason",
                [
                    {"field": ",".join(c.fields), "message": f"{c.rule}: {c.message}"}
                    for c in failing
                ],
            )
        base = current or Invoice()
        changed = [f for f in FIELDS if not field_equal(base, final, f)]
        action_done = "correct_and_approve" if changed else "approve"
        conn.execute(
            "INSERT INTO reviews (id, document_id, action, override_reason, seconds_spent) "
            "VALUES (%s, %s, %s, %s, %s)",
            (review_id, did, action_done, reason, seconds_spent),
        )
        if changed:
            conf = (ex or {}).get("field_confidence") or {}
            for f in changed:
                conn.execute(
                    "INSERT INTO corrections (id, review_id, document_id, field_path, "
                    "suggested_value, corrected_value, confidence_was) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (
                        uuid.uuid4(),
                        review_id,
                        did,
                        f,
                        json.dumps(_value(base, f)),
                        json.dumps(_value(final, f)),
                        (conf.get(f) or {}).get("level"),
                    ),
                )
            save_extraction(conn, did, "human", final, checks)
        conn.execute(
            "UPDATE documents SET status = 'approved', approved_at = now(), "
            "version = version + 1 WHERE id = %s",
            (did,),
        )
        outbox_for_approval(conn, s, did, "invoice.approved")
    return _done(conn, doc_id)


def _done(conn: Conn, doc_id: str) -> dict[str, Any]:
    return detail(conn, doc_id)
