"""A hand-written reader with no training, used as the baseline to beat."""
from __future__ import annotations

import re

from .candidates import _CO, _LEX, amount_candidates, date_candidates, gstins, row_text
from .ocr import Page


def read_with_rules(page: Page) -> dict:
    out: dict = {}
    cs = amount_candidates(page)
    row = {i: row_text(r) for i, r in enumerate(page.rows)}

    def last_on(rx, avoid=None):
        hits = [c for c in cs if rx.search(row[c.row]) and not (avoid and avoid.search(row[c.row]))]
        return hits[-1].value if hits else None
    out["total"] = last_on(re.compile(r"grand\s?total|total\s?(amount|due|payable)|net\s?(total|amount)", re.I)) or last_on(_LEX["total"], re.compile(r"sub|qty|item|tax|gst", re.I))
    out["subtotal"] = last_on(re.compile(r"sub\s?-?total|taxable", re.I))
    out["tax"] = last_on(_LEX["tax"], re.compile(r"total|no|reg|id", re.I))
    for k in ("service", "change", "cgst", "sgst", "igst"):
        out[k] = last_on(_LEX[k])
    out["cash"] = last_on(re.compile(r"\bcash\b|tunai", re.I))
    out["discount"] = last_on(re.compile(r"disc|diskon", re.I))
    out["rounding"] = last_on(re.compile(r"round", re.I))
    ds = date_candidates(page)
    out["date"] = ds[0].value if ds else None
    texts = [row[i] for i in sorted(row)]
    co = next((i for i, t in enumerate(texts[:8]) if _CO.search(t)), 0)
    if texts:
        out["company"] = texts[co]
        out["address"] = " ".join(t for t in texts[co + 1: co + 5] if not re.search(r"tel|fax|gst|reg|invoice", t, re.I))
    gs = gstins(page)
    for k, g in zip(("supplier_gstin", "buyer_gstin"), gs):
        out[k] = g.value
    m = re.search(r"(?:inv|bill|doc)\w*\.?\s*(?:no|number|#)?\.?\s*[:#]?\s*([A-Z0-9/\-]*\d[A-Z0-9/\-]*)", "\n".join(texts), re.I)
    out["invoice_no"] = m.group(1) if m else None
    # item prices: the last amount on each row above the first total
    first = next((i for i in sorted(row) if re.search(r"sub\s?-?total|\btotal\b|taxable", row[i], re.I) and any(c.row == i for c in cs)), len(row))
    items = {}
    for c in cs:
        if c.row < first and re.search(r"[.,]\d{2,3}\b", c.raw):
            items[c.row] = c.value
    out["items"] = list(items.values())
    return {k: v for k, v in out.items() if v is not None}
