from datetime import date
from decimal import Decimal

from scriba.baseline.ocr_rules import extract

SAMPLE = """PT Sinar Abadi Teknik
Jl. Melati No. 12, Bandung
NPWP: 01.234.567.8-901.234
FAKTUR
No. Faktur: INV/2026/01/0042
Tanggal: 12/01/2026
Jatuh Tempo: 26/01/2026
Kepada:
PT Contoh Pembeli Sejati
Keterangan Qty Harga Satuan Jumlah
Kertas HVS A4 80gsm (rim) 10 Rp 50.000,00 Rp 500.000,00
Biaya pengiriman 1 Rp 25.000,00 Rp 25.000,00
Subtotal Rp 525.000,00
DPP Nilai Lain Rp 481.250,00
PPN 12% Rp 57.750,00
Total Rp 582.750,00
Pembayaran
Bank: BCA
No. Rekening: 1234567890
"""


def test_extracts_labelled_fields() -> None:
    inv = extract(SAMPLE)
    assert inv.vendor.name == "PT Sinar Abadi Teknik"
    assert inv.vendor.npwp == "012345678901234"
    assert inv.invoice_number == "INV/2026/01/0042"
    assert inv.invoice_date == date(2026, 1, 12)
    assert inv.due_date == date(2026, 1, 26)
    assert inv.buyer_name == "PT Contoh Pembeli Sejati"
    assert inv.subtotal == Decimal(525000)
    assert inv.tax.base == Decimal(481250)
    assert inv.tax.rate == Decimal(12)
    assert inv.tax.amount == Decimal(57750)
    assert inv.total == Decimal(582750)
    assert inv.payment.account_number == "1234567890"
    assert [i.amount for i in inv.line_items] == [Decimal(500000), Decimal(25000)]


def test_subtotal_line_is_not_mistaken_for_total() -> None:
    inv = extract("Subtotal 100.000\nTotal 111.000\n")
    assert inv.subtotal == Decimal(100000)
    assert inv.total == Decimal(111000)


def test_missing_fields_are_null_with_reason() -> None:
    inv = extract("Some shop\nTotal 10.000\n")
    assert inv.due_date is None
    assert inv.null_reasons["due_date"] == "not_present"
