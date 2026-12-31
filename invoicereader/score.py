"""Mark a reading against the right answers."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal

from .data import alike
from .model import Reading, same

NAMES = ("company", "address", "buyer")
FIELDS = {
    "sroie": ("company", "address", "date", "total"),
    "cord": ("total", "subtotal", "tax", "service", "discount", "cash", "change", "items"),
    "gst": ("company", "supplier_gstin", "buyer", "buyer_gstin", "invoice_no", "date", "items", "subtotal", "cgst", "sgst", "igst", "rounding", "total"),
}


def values(r: Reading) -> dict:
    out = {k: f.value for k, f in r.fields.items() if f.value != 0 or k in ("total", "subtotal", "change")}
    out["items"] = [Decimal(i["amount"]) for i in r.items]
    return out


def mark(got: dict, truth: dict, source: str) -> dict[str, str]:
    """right, wrong, missed (on the page but not read) or invented (read but not on the page).

    Amounts, dates and numbers must match exactly. Names and addresses need 90% of characters
    to match, because the answers themselves contain typing mistakes.
    """
    out = {}
    for k in FIELDS[source]:
        t, g = truth.get(k), got.get(k)
        if k == "items":
            t, g = t or [], [abs(x) for x in (g or [])]
            if t or g:
                out[k] = "right" if Counter(abs(x) for x in t) == Counter(g) else "missed" if not g else "invented" if not t else "wrong"
        elif t is None and g is None:
            continue
        elif t is None:
            if source == "gst" or k != "cash":
                out[k] = "invented"
        elif g is None:
            out[k] = "missed"
        elif k in NAMES:
            out[k] = "right" if alike(g, t) >= 0.9 else "wrong"
        else:
            out[k] = "right" if same(t, g) else "wrong"
    return out


def all_right(marks: dict[str, str]) -> bool:
    return all(v == "right" for v in marks.values())
