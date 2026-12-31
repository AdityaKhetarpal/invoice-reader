"""Train the reader, set the cut-offs on validation pages, then mark the test pages once.

python scripts/train_and_test.py --sroie DIR --sroie-ocr DIR --cord DIR --gst-train DIR
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from invoicereader import data  # noqa: E402
from invoicereader.checks import FAIL, run_checks  # noqa: E402
from invoicereader.model import Reader  # noqa: E402
from invoicereader.route import Router  # noqa: E402
from invoicereader.rules import read_with_rules  # noqa: E402
from invoicereader.score import FIELDS, all_right, mark, values  # noqa: E402
from invoicereader.vision import load_answer  # noqa: E402


def table(rows: list[tuple[str, dict]]) -> dict:
    """Share right per field and overall, for one document set."""
    n: dict = defaultdict(Counter)
    for _, m in rows:
        for k, v in m.items():
            n[k][v] += 1
            n["all fields"][v] += 1
    out = {k: dict(right=c["right"], of=sum(c.values()), **{x: c[x] for x in ("wrong", "missed", "invented") if c[x]}) for k, c in n.items()}
    out["whole page"] = dict(right=sum(all_right(m) for _, m in rows), of=len(rows))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sroie", type=Path, required=True)
    ap.add_argument("--sroie-ocr", type=Path, required=True)
    ap.add_argument("--cord", type=Path, required=True)
    ap.add_argument("--gst-train", type=Path, required=True)
    ap.add_argument("--vision", type=Path, default=ROOT / "results/vision_4B")
    ap.add_argument("--out", type=Path, default=ROOT / "results")
    ap.add_argument("--dev", action="store_true", help="mark the validation pages, not the test pages")
    a = ap.parse_args()
    jobs = [(data.sroie, (a.sroie, a.sroie_ocr)), (data.cord, (a.cord,)), (data.gst, (a.gst_train,)), (data.gst, (ROOT / "data/gst_cal",)), (data.gst, (ROOT / "data/gst_test",))]
    with ProcessPoolExecutor(4) as ex:
        docs = {d["id"]: d for f in [ex.submit(fn, *args) for fn, args in jobs] for d in f.result()}
    part = {k: [docs[i] for i in v if i in docs] for k, v in json.loads((ROOT / "data/splits.json").read_text()).items()}
    print({k: Counter(d["source"] for d in v) for k, v in part.items()}, flush=True)

    reader = Reader().fit(part["train"])
    routers, report, pages = {}, {}, []
    for src in FIELDS:
        cal = [d for d in part["cal"] if d["source"] == src]
        rd = [reader.read(d["page"], d["amounts"]) for d in cal]
        marks = [mark(values(r), d["truth"], src) for r, d in zip(rd, cal)]
        routers[src] = Router(tuple(k for k in FIELDS[src] if k != "items")).fit(rd, [all_right(m) and not d.get("planted") for m, d in zip(marks, cal)], [d["group"] for d in cal])
        exam = cal if a.dev else [d for d in part["test"] if d["source"] == src]
        rows, rules, vis, dec = [], [], [], []
        for d in exam:
            r = reader.read(d["page"], d["amounts"])
            m, dc = mark(values(r), d["truth"], src), routers[src].decide(r)
            rows.append((d["id"], m))
            rules.append((d["id"], mark(read_with_rules(d["page"]), d["truth"], src)))
            v = load_answer(a.vision / f"{d['id']}.json", src)
            if v is not None:
                vis.append((d["id"], mark(v, d["truth"], src)))
            dec.append((d, m, dc))
            pages.append(dict(id=d["id"], source=src, marks=m, auto=dc.auto, sure=round(dc.sure, 3), reasons=dc.reasons, planted=d.get("planted"), layout=d.get("layout"), scan=d.get("scan"),
                              checks=[(c.name, c.status, c.detail) for c in dc.checks], read={k: str(x) for k, x in values(r).items() if k != "items"}, boxes={k: [round(z, 4) for z in f.box] for k, f in r.fields.items() if f.box}, scores={k: round(min(f.score, f.ocr), 3) for k, f in r.fields.items()},
                              items=[dict(name=i["name"], qty=str(i["qty"] or ""), rate=str(i["rate"] or ""), amount=str(i["amount"]), box=[round(z, 4) for z in i["box"]]) for i in r.items],
                              line_discounts=[str(x) for x in r.line_discounts],
                              truth={k: ([str(x["amount"] if isinstance(x, dict) else x) for x in t] if isinstance(t, list) else str(t)) for k, t in d["truth"].items() if t is not None}))
        ok = [p for p in dec if not p[0].get("planted")]
        report[src] = dict(pages=len(exam), reader=table(rows), rules=table(rules), vision=table(vis) if vis else None,
                           routing=dict(auto=sum(x[2].auto for x in dec), auto_wrong=sum(x[2].auto and not all_right(x[1]) for x in dec), cut=routers[src].cut,
                                        failed_sum=sum(any(c.status == FAIL for c in x[2].checks) for x in dec),
                                        wrong_pages=sum(not all_right(x[1]) for x in dec), planted=sum(bool(x[0].get("planted")) for x in dec),
                                        planted_stopped=sum(bool(x[0].get("planted")) and not x[2].auto for x in dec), sound=len(ok), sound_auto=sum(x[2].auto for x in ok)))
        t = report[src]
        for who in ("rules", "reader", "vision"):
            if t[who]:
                print(src, who, " ".join(f"{k}={v['right']}/{v['of']}({v['right'] / max(v['of'], 1):.0%})" for k, v in t[who].items()))
        print(src, t["routing"], flush=True)
    name = "dev" if a.dev else "results"
    a.out.mkdir(exist_ok=True)
    (a.out / f"{name}.json").write_text(json.dumps(report, indent=1))
    (a.out / f"{name}_pages.json").write_text(json.dumps(pages, ensure_ascii=False, indent=0))
    if not a.dev:
        (ROOT / "models").mkdir(exist_ok=True)
        (ROOT / "models/reader.pkl").write_bytes(pickle.dumps(dict(reader=reader, routers=routers)))


if __name__ == "__main__":
    main()
