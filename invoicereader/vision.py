"""Turn a vision model's JSON answer into the same shape as our reader's values."""
from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

from .values import to_amount, to_date

RENAME = {"supplier": "company", "taxable": "subtotal", "round_off": "rounding"}
WORDS = ("company", "address", "buyer", "supplier_gstin", "buyer_gstin", "invoice_no")


def load_answer(path: Path, source: str) -> dict | None:
    if not path.exists():
        return None
    a = json.loads(path.read_text()).get("answer")
    if a is None:
        return {}
    out: dict = {}
    for k, v in a.items():
        k = RENAME.get(k, k)
        if k == "items":
            out["items"] = [Decimal(x) for x in (to_amount(i.get("amount", "")) for i in v) if x is not None]
        elif not str(v).strip():
            continue
        elif k == "date":
            try:
                out[k] = dt.date.fromisoformat(v.strip()[:10])
            except ValueError:
                out[k] = to_date(v)
        elif k in WORDS:
            out[k] = v.strip().replace(" ", "") if k.endswith("gstin") else v.strip()
        else:
            x = to_amount(v)
            if x is not None and not (x == 0 and k in ("discount", "service", "tax", "rounding", "cgst", "sgst", "igst", "cash", "change")):
                out[k] = x
    return {k: v for k, v in out.items() if v is not None}
