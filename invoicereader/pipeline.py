"""One call from a picture to a decision."""
from __future__ import annotations

import pickle
import re
from functools import lru_cache
from pathlib import Path

from .candidates import amount_candidates
from .model import Reading
from .ocr import Page, read_page

MODEL = Path(__file__).resolve().parents[1] / "models" / "reader.pkl"


@lru_cache(maxsize=1)
def load_model(path: Path = MODEL) -> dict:
    """Only open model files you trust: Python pickles can run code."""
    return pickle.loads(Path(path).read_bytes())


def page_type(page: Page, reading: Reading) -> str:
    """Which cut-off to use: gst invoices, prices in thousands without cents (cord), or prices with cents (sroie)."""
    if reading.kind == "invoice":
        return "gst"
    raw = [c.raw for c in amount_candidates(page)]
    thousands = sum(bool(re.search(r"\d[.,]\d{3}$", r)) for r in raw)
    cents = sum(bool(re.search(r"\d[.,]\d{2}$", r)) for r in raw)
    return "cord" if thousands > cents else "sroie"


def process(image) -> dict:
    m = load_model()
    page = read_page(image)
    r = m["reader"].read(page)
    kind = page_type(page, r)
    d = m["routers"][kind].decide(r)
    return {
        "type": {"gst": "GST invoice", "cord": "receipt, whole amounts", "sroie": "receipt, amounts with cents"}[kind],
        "decision": "straight through" if d.auto else "needs a person",
        "reasons": d.reasons,
        "chance_all_right": round(d.sure, 3),
        # a name or address the reader hardly believes in is left out instead of shown as a fact
        "fields": {k: str(f.value) for k, f in r.fields.items() if f.score >= 0.3 or k not in ("company", "address", "buyer")},
        "items": [{"name": i["name"], "qty": str(i["qty"] or ""), "rate": str(i["rate"] or ""), "amount": str(i["amount"])} for i in r.items],
        "checks": [{"check": c.name, "result": c.status, "detail": c.detail} for c in d.checks],
    }
