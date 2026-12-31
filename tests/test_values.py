import datetime as dt
from decimal import Decimal as D

import pytest

from invoicereader.gstin import check_char, is_valid, repair
from invoicereader.values import find_amounts, find_dates, to_amount, to_date


@pytest.mark.parametrize("text,want", [
    ("1,18,520.00", "118520.00"), ("Rp 25.000", "25000"), ("RM9.00", "9.00"), ("45,500", "45500"),
    ("1.234.500", "1234500"), ("-0.75", "-0.75"), ("7", "7"), ("33,57", "33.57"), ("RM", None), ("", None)])
def test_to_amount(text, want):
    assert to_amount(text) == (None if want is None else D(want))


def test_find_amounts_skips_percent_and_time():
    assert [str(v) for _, _, v, _ in find_amounts("GST 6% at 19:32 33.57")] == ["33.57"]


@pytest.mark.parametrize("text,want", [
    ("25/12/2018 8:13:39 PM", (2018, 12, 25)), ("2018-03-23", (2018, 3, 23)), ("10 MAR 2018", (2018, 3, 10)),
    ("23-Dec-26", (2026, 12, 23)), ("06 October 2026", (2026, 10, 6)), ("20180304", (2018, 3, 4)), ("10.11.2026", (2026, 11, 10))])
def test_dates(text, want):
    assert to_date(text) == dt.date(*want)


def test_not_a_date():
    assert find_dates("Tel 03-1234 5678, 99/99/2018") == []


def test_gstin():
    good = "27AAPFU0939F1ZV"        # the worked example used in public GSTIN guides
    assert check_char(good[:14]) == "V" and is_valid(good)
    assert not is_valid("27AAPFU0939F1ZW")
    assert repair("27AAPFUO939F1ZV") == good


@pytest.mark.parametrize("text,want", [("2.50SR", "2.50"), ("259.00 SR", "259.00"), ("18 000", "18000"), ("33:000", "33000"), ("1.90 T", "1.90")])
def test_tax_codes_and_gaps(text, want):
    assert [v for _, _, v, _ in find_amounts(text)] == [D(want)]


def test_words_are_not_amounts():
    assert find_amounts("16GB 9W 24MMx7Y") == []
