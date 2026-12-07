"""Seeded ground-truth invoices. Same seed, same invoices, always."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from scriba.domain.schema import Invoice, LineItem, NullReason, Payment, Tax, Vendor
from scriba.domain.tax import AllowedRate, TaxRules

_WORDS_A = ["Sinar", "Maju", "Cahaya", "Mitra", "Karya", "Bintang", "Duta", "Surya", "Tunas"]
_WORDS_B = ["Abadi", "Jaya", "Sentosa", "Makmur", "Nusantara", "Sejahtera", "Prima", "Utama"]
_KINDS = ["Teknik", "Logistik", "Niaga", "Elektrindo", "Pangan", "Grafika", "Medika", ""]
_STREETS = ["Jl. Melati", "Jl. Kenanga", "Jl. Gatot Subroto", "Jl. Diponegoro", "Jl. Ahmad Yani"]
_CITIES = ["Jakarta Selatan", "Bandung", "Surabaya", "Semarang", "Medan", "Tangerang", "Bekasi"]
_BANKS = ["BCA", "Bank Mandiri", "BNI", "BRI", "CIMB Niaga", "Bank Permata"]
_BUYERS = ["PT Contoh Pembeli Sejati", "CV Rekan Usaha", "PT Pelanggan Setia Makmur"]

_CATALOG: list[tuple[str, int, int]] = [
    # description, min unit price, max unit price (IDR)
    ("Kertas HVS A4 80gsm (rim)", 45_000, 65_000),
    ("Tinta printer hitam", 85_000, 250_000),
    ("Jasa konsultasi IT (jam)", 350_000, 900_000),
    ("Kabel UTP Cat6 (meter)", 4_000, 9_000),
    ("Office chair ergonomic", 900_000, 2_500_000),
    ("Monitor LED 24 inch", 1_400_000, 2_900_000),
    ("Biaya pengiriman", 25_000, 150_000),
    ("Sewa ruang rapat (hari)", 750_000, 3_000_000),
    ("Air mineral galon", 18_000, 25_000),
    ("Cleaning service monthly", 2_000_000, 6_000_000),
    ("Lisensi perangkat lunak (tahun)", 1_500_000, 12_000_000),
    ("Servis AC split", 150_000, 450_000),
    ("Seragam karyawan", 120_000, 300_000),
    ("Catering makan siang (porsi)", 25_000, 65_000),
    ("Spare part mesin fotokopi", 250_000, 1_800_000),
    ("Bensin operasional (liter)", 10_000, 14_000),
]

_STAMP_DUTY = Decimal(10_000)  # bea meterai, Rp10.000 (UU 10/2020)
_STAMP_DUTY_THRESHOLD = Decimal(5_000_000)


@dataclass(frozen=True)
class VendorRecord:
    name: str
    npwp: str
    address: str
    bank_name: str
    account_number: str


@dataclass(frozen=True)
class TruthOptions:
    many_items: bool = False


def money(value: Decimal, cents: bool = False) -> Decimal:
    q = Decimal("0.01") if cents else Decimal(1)
    return value.quantize(q, rounding=ROUND_HALF_UP)


def make_vendor_pool(rng: random.Random, size: int = 40) -> list[VendorRecord]:
    names: set[str] = set()
    pool: list[VendorRecord] = []
    while len(pool) < size:
        kind = rng.choice(_KINDS)
        name = " ".join(
            x
            for x in [
                rng.choice(["PT", "PT", "CV"]),
                rng.choice(_WORDS_A),
                rng.choice(_WORDS_B),
                kind,
            ]
            if x
        )
        if name in names:
            continue
        names.add(name)
        npwp = "".join(str(rng.randrange(10)) for _ in range(15))
        if rng.random() < 0.4:
            npwp = "0" + npwp  # 16-digit form (PMK 112/2022)
        pool.append(
            VendorRecord(
                name=name,
                npwp=npwp,
                address=f"{rng.choice(_STREETS)} No. {rng.randint(1, 250)}, {rng.choice(_CITIES)}",
                bank_name=rng.choice(_BANKS),
                account_number="".join(str(rng.randrange(10)) for _ in range(rng.choice([10, 13]))),
            )
        )
    return pool


def _pick_tax_rule(rng: random.Random, rules: tuple[AllowedRate, ...]) -> AllowedRate:
    weights = [6 if r.base_ratio != 1 else (3 if r.rate == 11 else 1) for r in rules]
    return rng.choices(rules, weights=weights, k=1)[0]


def _invoice_number(rng: random.Random, d: date) -> str:
    roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"][d.month - 1]
    n = rng.randint(1, 9999)
    return rng.choice(
        [
            f"INV/{d.year}/{d.month:02d}/{n:04d}",
            f"INV-{rng.randint(100000, 999999)}",
            f"{d.year}-{n:05d}",
            f"FK.{n:04d}/{roman}/{d.year}",
        ]
    )


def make_invoice(
    rng: random.Random, vendors: list[VendorRecord], tax_rules: TaxRules, opts: TruthOptions
) -> Invoice:
    reasons: dict[str, NullReason] = {}
    v = rng.choice(vendors)
    usd = rng.random() < 0.05
    currency = "USD" if usd else "IDR"
    scale = Decimal(1) / Decimal(15_000) if usd else Decimal(1)

    inv_date = date(2025, 1, 1) + timedelta(days=rng.randint(0, 700))
    due: date | None = inv_date + timedelta(days=rng.choice([7, 14, 30, 45]))
    if rng.random() < 0.2:
        due = None
        reasons["due_date"] = NullReason.NOT_PRESENT

    n_items = rng.randint(25, 60) if opts.many_items else rng.randint(1, 8)
    items: list[LineItem] = []
    for _ in range(n_items):
        desc, lo, hi = rng.choice(_CATALOG)
        unit = money(Decimal(rng.randint(lo, hi) // 100 * 100) * scale, cents=usd)
        qty = Decimal(rng.choice([1, 1, 1, 2, 3, 5, 10, 12, 20]))
        items.append(
            LineItem(description=desc, quantity=qty, unit_price=unit, amount=money(unit * qty, usd))
        )
    subtotal = sum((i.amount for i in items if i.amount is not None), Decimal(0))

    discount: Decimal | None = None
    if rng.random() < 0.35:
        pct = Decimal(rng.choice([2, 5, 10]))
        discount = money(subtotal * pct / 100, usd)
    else:
        reasons["discount"] = NullReason.NOT_PRESENT
    net = subtotal - (discount or 0)

    rule = _pick_tax_rule(rng, tax_rules.allowed_on(inv_date))
    base: Decimal | None
    if rule.base_ratio != 1:
        base = money(rule.base_for(net), usd)
    else:
        base = None
        reasons["tax.base"] = NullReason.NOT_PRESENT
    tax_amount = money((base if base is not None else net) * rule.rate / 100, usd)

    other: Decimal | None = None
    if not usd and net > _STAMP_DUTY_THRESHOLD and rng.random() < 0.3:
        other = _STAMP_DUTY
    else:
        reasons["other_charges"] = NullReason.NOT_PRESENT
    total = net + tax_amount + (other or 0)

    npwp: str | None = v.npwp
    if rng.random() < 0.2:
        npwp = None
        reasons["vendor.npwp"] = NullReason.NOT_PRESENT
    address: str | None = v.address
    if rng.random() < 0.1:
        address = None
        reasons["vendor.address"] = NullReason.NOT_PRESENT
    buyer: str | None = rng.choice(_BUYERS)
    if rng.random() < 0.1:
        buyer = None
        reasons["buyer_name"] = NullReason.NOT_PRESENT
    payment = Payment(bank_name=v.bank_name, account_number=v.account_number)
    if rng.random() < 0.2:
        payment = Payment()
        reasons["payment.bank_name"] = NullReason.NOT_PRESENT
        reasons["payment.account_number"] = NullReason.NOT_PRESENT

    return Invoice(
        vendor=Vendor(name=v.name, npwp=npwp, address=address),
        buyer_name=buyer,
        invoice_number=_invoice_number(rng, inv_date),
        invoice_date=inv_date,
        due_date=due,
        currency=currency,
        line_items=items,
        subtotal=subtotal,
        discount=discount,
        tax=Tax(rate=rule.rate, base=base, amount=tax_amount),
        other_charges=other,
        total=total,
        payment=payment,
        null_reasons=dict(sorted(reasons.items())),
    )
