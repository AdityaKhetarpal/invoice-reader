"""Load the three document sets and line their answers up with what the OCR found."""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

from rapidfuzz.fuzz import ratio

from .candidates import amount_candidates, row_text
from .ocr import Page
from .values import to_amount, to_date


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def alike(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    return ratio(a, b) / 100


def _line_labels(page: Page, target: str, longest: int) -> list[int] | None:
    """Mark the run of rows that best matches the answer."""
    texts = [row_text(r) for r in page.rows]
    n = len(norm(target))
    best = (0.0, 0, 0)
    for i in range(len(texts)):
        for j in range(i + 1, min(i + longest, len(texts)) + 1):
            t = norm(" ".join(texts[i:j]))
            if len(t) > 1.8 * n + 8:
                break
            s = alike(t, target)
            if s > best[0] + 0.005:
                best = (s, i, j)
    if best[0] < 0.7:
        return None
    return [int(best[1] <= k < best[2]) for k in range(len(texts))]


def sroie(root: Path, ocr: Path) -> list[dict]:
    docs = []
    for k in sorted((root / "key").glob("*.json")):
        t = json.loads(k.read_text())
        page = Page.load(ocr / k.name)
        truth = dict(company=t.get("company"), address=t.get("address"), date=to_date(t.get("date", "")), total=to_amount(t.get("total", "")))
        if None in truth.values() or not truth["company"]:
            continue        # one receipt has no total in the answers
        docs.append(dict(id=f"sroie-{k.stem}", source="sroie", page=page, truth=truth, group=norm(truth["company"])[:9],
                         amounts=amount_candidates(page), roles=None,
                         lines=dict(company=_line_labels(page, truth["company"], 2), address=_line_labels(page, truth["address"], 7))))
    return docs


def gst(root: Path) -> list[dict]:
    docs = []
    for k in sorted((root / "key").glob("*.json")):
        t = json.loads(k.read_text())
        page = Page.load(root / "ocr" / k.name)
        D = Decimal
        truth = dict(company=t["supplier"], buyer=t["buyer"], supplier_gstin=t["supplier_gstin"], buyer_gstin=t["buyer_gstin"], invoice_no=t["invoice_no"],
                     date=dt.date.fromisoformat(t["date"]), subtotal=D(t["taxable"]), total=D(t["total"]),
                     items=[dict(name=i["name"], qty=D(i["qty"]), rate=D(i["rate"]), amount=D(i["amount"])) for i in t["items"]])
        for n in ("cgst", "sgst", "igst"):
            if D(t[n]):
                truth[n] = D(t[n])
        if D(t["round_off"]):
            truth["rounding"] = D(t["round_off"])
        cs = amount_candidates(page)
        roles = []
        for c in cs:
            line = row_text(page.rows[c.row])
            it = max(truth["items"], key=lambda i: alike(i["name"], line[: len(i["name"]) + 6]))
            r = "other"
            if norm(it["name"])[:8] in norm(line) or alike(it["name"], line[: len(it["name"]) + 4]) > 0.75:
                last = c.extra["order"] == max(o.extra["order"] for o in cs if o.row == c.row)
                r = "item" if last and c.value == it["amount"] else "rate" if c.value == it["rate"] and re.search(r"[.,]\d\d$", c.raw) else "qty" if c.value == it["qty"] and c.box[0] > 0.3 else "other"
            elif re.search(r"[csi]\.?gst\b", line, re.I) and c.value in (truth.get("cgst"), truth.get("igst")):
                r = "tax"
            elif re.search(r"round", line, re.I) and c.value == truth.get("rounding"):
                r = "rounding"
            elif "words" in line.lower():
                r = "other"
            elif c.value == truth["subtotal"] and c.box[0] > 0.5:
                r = "subtotal"
            elif c.value == truth["total"] and c.box[0] > 0.4:
                r = "total"
            roles.append(r)
        docs.append(dict(id=k.stem, source="gst", page=page, truth=truth, group=k.stem, amounts=cs, roles=roles, layout=t["layout"], planted=t["planted"], scan=t["scan"],
                         lines=dict(company=_line_labels(page, t["supplier"], 1), buyer=_line_labels(page, t["buyer"], 1), address=None)))
    return docs


CORD_ROLE = {"menu.price": "item", "menu.sub.price": "item", "menu.cnt": "qty", "menu.sub.cnt": "qty", "menu.unitprice": "rate", "menu.sub.unitprice": "rate",
             "menu.discountprice": "linedisc", "sub_total.subtotal_price": "subtotal", "sub_total.tax_price": "tax", "sub_total.service_price": "service",
             "sub_total.othersvc_price": "service", "sub_total.discount_price": "discount", "total.total_price": "total", "total.cashprice": "cash",
             "total.creditcardprice": "cash", "total.emoneyprice": "cash", "total.changeprice": "change"}


def cord(root: Path) -> list[dict]:
    """CORD answers carry positions, so each number the OCR found can be matched to its meaning."""
    docs = []
    for k in sorted((root / "key").glob("*.json")):
        t = json.loads(k.read_text())
        if not (root / "ocr" / k.name).exists():
            continue
        page = Page.load(root / "ocr" / k.name)
        W, H = t["meta"]["image_size"]["width"], t["meta"]["image_size"]["height"]
        marks, answers = [], {}
        for line in t["valid_line"]:
            role = CORD_ROLE.get(line["category"])
            text = " ".join(w["text"] for w in line["words"])
            if line["category"] == "sub_total.etc" and re.search("round|bulat", " ".join(w["text"] for w in line["words"]), re.I):
                role = "rounding"
            ws = [w for w in line["words"] if not w["is_key"]] or line["words"]
            q = [w["quad"] for w in ws]
            box = (min(min(p["x1"], p["x4"]) for p in q) / W, min(min(p["y1"], p["y2"]) for p in q) / H,
                   max(max(p["x2"], p["x3"]) for p in q) / W, max(max(p["y3"], p["y4"]) for p in q) / H)
            v = to_amount(" ".join(w["text"] for w in ws))
            if role and v is not None:
                marks.append((box, role, v))
                answers.setdefault(role, []).append(v)
        cs = amount_candidates(page)
        roles = []
        for c in cs:
            x0, y0, x1, y1 = c.box
            best = ("other", 0.0)
            for (a0, b0, a1, b1), role, v in marks:
                ox, oy = min(x1, a1) - max(x0, a0), min(y1, b1) - max(y0, b0)
                if ox > 0 and oy > 0:
                    s = ox * oy / max(min((x1 - x0) * (y1 - y0), (a1 - a0) * (b1 - b0)), 1e-9) + (0.5 if abs(v) == abs(c.value) else 0)
                    if s > best[1] and s > 0.35:
                        best = (role, s)
            roles.append(best[0])
        truth = {r: v for r, v in answers.items() if r in ("total", "subtotal", "tax", "service", "discount", "cash", "change")}
        truth["items"] = answers.get("item", [])
        docs.append(dict(id=k.stem, source="cord", page=page, truth=truth, group=k.stem, amounts=cs, roles=roles, lines={}))
    return docs


def split_by_shop(docs: list[dict], seed: int = 7, test: float = 0.25, cal: float = 0.2) -> dict[str, list[dict]]:
    """Split so that no shop is in two parts. The test then shows how it does on shops it never saw."""
    import random
    sizes = Counter(d["group"] for d in docs)
    groups = sorted(sizes)
    random.Random(seed).shuffle(groups)
    out: dict[str, list[dict]] = {"test": [], "cal": [], "train": []}
    where, n = {}, Counter()
    for g in groups:
        part = "test" if n["test"] < test * len(docs) else "cal" if n["cal"] < cal * len(docs) else "train"
        where[g] = part
        n[part] += sizes[g]
    for d in docs:
        out[where[d["group"]]].append(d)
    return out
