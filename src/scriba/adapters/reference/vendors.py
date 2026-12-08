"""Load the vendor master list from CSV: name,npwp,bank_name,account_number."""

from __future__ import annotations

import csv
from pathlib import Path

from scriba.domain.evidence import VendorEntry, VendorMaster
from scriba.domain.normalize import normalize_npwp

COLUMNS = ("name", "npwp", "bank_name", "account_number")


def load_vendor_master(path: Path) -> VendorMaster:
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path.name}: missing column(s) {', '.join(missing)}")
        entries = [
            VendorEntry(
                name=row["name"].strip(),
                npwp=normalize_npwp(row["npwp"]) if row["npwp"] else None,
                bank_name=row["bank_name"].strip() or None,
                account_number="".join(c for c in row["account_number"] if c.isdigit()) or None,
            )
            for row in reader
            if row["name"].strip()
        ]
    return VendorMaster(entries)
