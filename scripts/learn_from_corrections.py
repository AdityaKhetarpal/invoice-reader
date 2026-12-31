"""What happens when a person corrects a few pages from a supplier the reader has never seen?

Takes the supplier with the most test pages, adds its first few corrected pages to the training
set, and marks the rest. The main results never use these pages for training.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from invoicereader import data  # noqa: E402
from invoicereader.model import Reader  # noqa: E402
from invoicereader.score import all_right, mark, values  # noqa: E402
from invoicereader.weak import label_from_total  # noqa: E402

DOCS: list = []


def trial(n: int, train: list[dict], shop: list[dict], last: int) -> dict:
    r = Reader().fit(train + shop[:n])
    rows = [mark(values(r.read(d["page"], d["amounts"])), d["truth"], "sroie") for d in shop[last:]]
    return dict(corrected=n, pages=len(rows), total_right=sum(m["total"] == "right" for m in rows), page_right=sum(all_right(m) for m in rows))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sroie", type=Path, required=True)
    ap.add_argument("--sroie-ocr", type=Path, required=True)
    ap.add_argument("--cord", type=Path, required=True)
    ap.add_argument("--gst-train", type=Path, required=True)
    ap.add_argument("--steps", type=int, nargs="+", default=[0, 1, 3, 5])
    a = ap.parse_args()
    split = json.loads((ROOT / "data/splits.json").read_text())
    keep = set(split["train"])
    with ProcessPoolExecutor(3) as ex:
        s, c, g = ex.submit(data.sroie, a.sroie, a.sroie_ocr), ex.submit(data.cord, a.cord), ex.submit(data.gst, a.gst_train)
        s = s.result()
        train = [d for d in s + c.result() + g.result() if d["id"] in keep]
    test = [d for d in s if d["id"] in set(split["test"])]
    name, _ = Counter(d["group"] for d in test).most_common(1)[0]
    shop = sorted((d for d in test if d["group"] == name), key=lambda d: d["id"])
    for d in train + shop:
        if d["source"] == "sroie":
            d["roles"] = label_from_total(d["page"], d["amounts"], d["truth"]["total"])
    last = max(a.steps)
    with ProcessPoolExecutor(4) as ex:
        out = [f.result() for f in [ex.submit(trial, n, train, shop, last) for n in a.steps]]
    res = dict(supplier=shop[0]["truth"]["company"], test_pages=len(shop), steps=out)
    (ROOT / "results/corrections.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
