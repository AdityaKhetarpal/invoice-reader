"""Ask a small vision model (Qwen3-VL through llama.cpp) to read the same pages, as a second opinion.

The model looks at the picture itself. It gets no OCR text and no hints. Needs llama-server running.
python scripts/vision_model.py --part test --shard 0 --shards 20 --out results/vision
"""
import argparse
import base64
import io
import json
import time
import urllib.request
from pathlib import Path

from PIL import Image

STR = {"type": "string"}
ITEM = {"type": "object", "properties": {k: STR for k in ("name", "qty", "rate", "amount")}, "required": ["name", "qty", "rate", "amount"]}


def schema(names):
    props = {n: STR for n in names} | {"items": {"type": "array", "items": ITEM, "maxItems": 40}}
    return {"type": "object", "properties": props, "required": list(props)}


RECEIPT = ["company", "address", "date", "subtotal", "discount", "service", "tax", "total", "cash", "change"]
INVOICE = ["supplier", "supplier_gstin", "invoice_no", "date", "buyer", "buyer_gstin", "taxable", "cgst", "sgst", "igst", "round_off", "total"]
ASK = ("Read this {kind} and return JSON. Copy every value exactly as printed. Use an empty string for anything not printed on the page; do not calculate or guess. "
       "Write the date as YYYY-MM-DD (the day comes before the month on the page). {extra}")
EXTRA = {"receipt": "company is the shop's name, address is its address on one line, total is the final amount to pay, cash is what the customer paid.",
         "invoice": "supplier is the seller, buyer is the customer, taxable is the amount before tax. items are the table rows."}


def ask(path: Path, kind: str, url: str) -> dict:
    im = Image.open(path).convert("RGB")
    im.thumbnail((1280, 1280), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    names = INVOICE if kind == "invoice" else RECEIPT
    body = {"temperature": 0, "max_tokens": 1600, "cache_prompt": False,
            "response_format": {"type": "json_schema", "json_schema": {"name": "page", "schema": schema(names)}},
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}},
                {"type": "text", "text": ASK.format(kind=kind, extra=EXTRA[kind])}]}]}
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    text = json.loads(urllib.request.urlopen(req, timeout=1500).read())["choices"][0]["message"]["content"]
    try:
        return {"answer": json.loads(text)}
    except json.JSONDecodeError:
        return {"answer": None, "text": text[:3000]}


def find(doc: str, a) -> Path:
    src, rest = doc.split("-", 1)
    if src == "sroie":
        return a.sroie / "img" / f"{rest}.jpg"
    if src == "cord":
        return a.cord / "img" / f"{doc}.jpg"
    return Path("data") / {"gst2026": "gst_test", "gst12": "gst_cal"}[src] / "img" / f"{doc}.jpg"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", nargs="+", default=["test", "cal"])
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--sroie", type=Path, default=Path("data/sroie"))
    ap.add_argument("--cord", type=Path, default=Path("data/cord"))
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--out", type=Path, default=Path("results/vision"))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    splits = json.loads(Path("data/splits.json").read_text())
    ids = [d for p in a.part for d in splits[p]][a.shard::a.shards][: a.limit]
    for d in ids:
        dst = a.out / f"{d}.json"
        if dst.exists():
            continue
        t = time.time()
        r = ask(find(d, a), "invoice" if d.startswith("gst") else "receipt", a.url)
        r["seconds"] = round(time.time() - t, 1)
        dst.write_text(json.dumps(r, ensure_ascii=False))
        print(d, r["seconds"], "s", flush=True)
