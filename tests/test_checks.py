import datetime as dt
from decimal import Decimal as D

from invoicereader.checks import FAIL, PASS, SKIP, check_cash, check_date, check_gst, check_items, check_lines, check_total
from invoicereader.model import Field, Reading


def reading(kind="receipt", items=(), **fields):
    return Reading(kind, {k: Field(D(v) if isinstance(v, (int, str)) and not k.endswith("gstin") else v) for k, v in fields.items()},
                   [dict(name="x", qty=None, rate=None, amount=D(a), score=1, ocr=1, box=None, row=0) for a in items])


def test_items():
    assert check_items(reading(items=["10", "5.50"], subtotal="15.50")).status == PASS
    assert check_items(reading(items=["10", "5.50"], subtotal="16.50")).status == FAIL
    assert check_items(reading(subtotal="16.50")).status == SKIP
    assert check_items(reading(items=["100"], total="110", tax="10")).status == PASS


def test_total_with_tax_on_top_or_inside():
    assert check_total(reading(subtotal="100", tax="10", total="110")).status == PASS
    assert check_total(reading(subtotal="110", tax="10", total="110")).status == PASS
    assert check_total(reading(subtotal="100", tax="10", total="120")).status == FAIL


def test_invoice_tax_must_be_added():
    assert check_total(reading("invoice", subtotal="110", cgst="5", sgst="5", total="110")).status == FAIL
    assert check_total(reading("invoice", subtotal="100", cgst="5", sgst="5", total="110")).status == PASS


def test_cash():
    assert check_cash(reading(cash="50", change="7.50", total="42.50")).status == PASS
    assert check_cash(reading(cash="50", change="7.50", total="24.50")).status == FAIL
    assert check_cash(reading(total="42.50")).status == SKIP


def test_lines():
    r = reading("invoice", items=["20"])
    r.items[0].update(qty=D(2), rate=D(10))
    assert check_lines(r).status == PASS
    r.items[0]["amount"] = D(21)
    assert check_lines(r).status == FAIL


def test_gst_kind():
    a, b = "27AAPFU0939F1ZV", "27AAPFU0939F1ZV"
    assert [c.status for c in check_gst(reading("invoice", supplier_gstin=a, buyer_gstin=b, cgst="5", sgst="5"))] == [PASS, PASS]
    assert [c.status for c in check_gst(reading("invoice", supplier_gstin=a, buyer_gstin=b, igst="10"))] == [PASS, FAIL]


def test_future_date():
    r = Reading("receipt", {"date": Field(dt.date(2030, 1, 1))})
    assert check_date(r, dt.date(2026, 12, 31)).status == FAIL
