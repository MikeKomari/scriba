from decimal import Decimal

from scriba.datasets.cord import map_receipt


def test_maps_cord_labels_to_schema() -> None:
    gt = {
        "menu": [
            {"nm": "NASI GORENG", "cnt": "2x", "unitprice": "25.000", "price": "50.000"},
            {"nm": "ES TEH", "cnt": "1", "price": "8,000"},
        ],
        "sub_total": {
            "subtotal_price": "58.000",
            "discount_price": "-5.000",
            "tax_price": "5.800",
            "service_price": "2.900",
        },
        "total": {"total_price": "61.700", "cashprice": "100.000"},
    }
    inv, labelled = map_receipt(gt)
    assert inv.line_items[0].quantity == Decimal(2)
    assert inv.line_items[0].unit_price == Decimal(25000)
    assert inv.line_items[1].amount == Decimal(8000)
    assert inv.subtotal == Decimal(58000)
    assert inv.discount == Decimal(5000)
    assert inv.tax.amount == Decimal(5800)
    assert inv.other_charges == Decimal(2900)
    assert inv.total == Decimal(61700)
    assert labelled == {"subtotal", "discount", "tax.amount", "other_charges", "total"}


def test_single_menu_item_and_missing_fields() -> None:
    inv, labelled = map_receipt(
        {"menu": {"nm": "KOPI", "price": "18.000"}, "total": {"total_price": "18.000"}}
    )
    assert len(inv.line_items) == 1
    assert labelled == {"total"}
    assert inv.null_reasons["subtotal"] == "not_present"
    assert inv.subtotal is None
