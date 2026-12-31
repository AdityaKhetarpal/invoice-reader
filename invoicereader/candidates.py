"""List what could be the answer for each field, with a description the model can score."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .gstin import is_valid, repair
from .ocr import Page, Word
from .values import find_amounts, find_dates

LEXICON = {
    "total": r"t[o0]ta[l1i]|jumlah|jml|payable|amount due|nett?\b|balance due",
    "grand": r"grand|invoice (total|value)|bill amount|total due|after|nett?\b|payable|rounded|inclusive|incl",
    "sub": r"sub\s?-?t[o0]ta|subtotal|sub\b|taxable|assessable|before tax|value of goods|excl",
    "tax": r"\btax|gst|ppn|pb\s?-?1|pajak|vat|p\.?rest|sst",
    "cgst": r"cgst|c\.gst", "sgst": r"sgst|s\.gst|utgst", "igst": r"igst|i\.gst",
    "service": r"servi[cs]e|svc|serv\b|layanan|srv",
    "cash": r"cash|tunai|paid|bayar|tender|payment|dibayar|uang|received",
    "change": r"change|kembali|kmbl|kembal|baki",
    "round": r"round|adj|bulat",
    "disc": r"disc|diskon|potongan|promo|voucher|off\b|member|hemat",
    "card": r"card|visa|master|debit|credit|bca|edc|kartu|mandiri|gopay|ovo|e-?money|flazz",
    "qty": r"qty|item|pcs|count|quantity",
    "rate": r"@|\brate\b|u/?price|harga|unit",
    "words": r"words|rupees",
    "phone": r"tel|phone|fax|hp|hotline|reg|no\b|npwp|co\.",
}
_LEX = {k: re.compile(v, re.I) for k, v in LEXICON.items()}


@dataclass
class Cand:
    value: object
    raw: str
    words: list[Word]
    label: str            # the text near it, which usually says what it is
    feats: list[float]
    row: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def conf(self) -> float:
        return min(w.conf for w in self.words)

    @property
    def box(self) -> tuple[float, float, float, float]:
        b = self.extra.get("box")
        if b:
            return b
        return (min(w.x0 for w in self.words), min(w.y0 for w in self.words),
                max(w.x1 for w in self.words), max(w.y1 for w in self.words))


def row_text(row: list[Word]) -> str:
    return " ".join(w.text for w in row)


def _flags(text: str) -> list[float]:
    return [float(bool(rx.search(text))) for rx in _LEX.values()]


def _bounds(page: Page):
    ws = page.words
    return (min((w.x0 for w in ws), default=0), max((w.x1 for w in ws), default=1),
            min((w.y0 for w in ws), default=0), max((w.y1 for w in ws), default=1))


def _has_letters(s: str) -> bool:
    s = re.sub(r"\b(rm|rp|rs|inr|idr|sr|zrl?|x|pcs?)\b", " ", s, flags=re.I)
    return len(re.findall(r"[A-Za-z]", s)) >= 2


def amount_candidates(page: Page) -> list[Cand]:
    X0, X1, Y0, Y1 = _bounds(page)
    W, H = max(X1 - X0, 1e-3), max(Y1 - Y0, 1e-3)
    med_h = float(np.median([w.h for w in page.words])) if page.words else 0.01
    texts = [row_text(r) for r in page.rows]
    found = []
    for ri, row in enumerate(page.rows):
        for wi, w in enumerate(row):
            if find_dates(w.text) or re.search(r"\d{1,2}:\d{2}(?!\d)", w.text):
                continue
            for a, b, v, raw in find_amounts(w.text):
                n = max(len(w.text), 1)
                box = (w.x0 + (w.x1 - w.x0) * a / n, w.y0, w.x0 + (w.x1 - w.x0) * b / n, w.y1)
                found.append((ri, wi, w, a, v, raw, box))
    counts = Counter(f[4] for f in found)
    money = sorted({abs(f[4]) for f in found if re.search(r"[.,]\d", f[5])}) or sorted({abs(f[4]) for f in found}) or [1]
    per_row = Counter(f[0] for f in found)
    seen_row: Counter = Counter()
    out = []
    top = money[-1]
    first_total = next((i for i, t in enumerate(texts) if _LEX["total"].search(t) and find_amounts(t)), len(texts))
    for ri, wi, w, a, v, raw, box in found:
        row = page.rows[ri]
        left = " ".join(r.text for r in row[:wi]) + " " + w.text[:a]
        above = texts[ri - 1] if ri else ""
        below = texts[ri + 1] if ri + 1 < len(texts) else ""
        borrowed = 0.0
        label = left
        if not _has_letters(left):
            borrowed = 1.0
            label = above if _has_letters(above) else ""
        # the nearest heading above in the same column (for tables)
        head = ""
        for k in range(ri - 1, max(ri - 12, -1), -1):
            hit = [r for r in page.rows[k] if min(r.x1, box[2]) > max(r.x0, box[0]) and _has_letters(r.text) and not find_amounts(r.text)]
            if hit:
                head = hit[0].text
                break
        seen_row[ri] += 1
        cx = (box[0] + box[2]) / 2
        av = float(abs(v))
        f = [
            (box[0] - X0) / W, (box[2] - X0) / W, (cx - X0) / W, (w.cy - Y0) / H, ri / max(len(texts) - 1, 1),
            float(seen_row[ri] == per_row[ri]), per_row[ri], seen_row[ri], float(counts[v]),
            float(bool(re.search(r"[.,]\s?\d{2}\D*$", raw))), float(bool(re.search(r"[.,]\s?\d{3}\D*$", raw))), float(bool(re.search(r"[.,]", raw))),
            av / float(top) if top else 0, float(av > float(top)), sum(m < abs(v) for m in money) / len(money),
            np.log10(av + 0.001), float(v < 0), float(v == 0), len(re.sub(r"\D", "", raw)), w.h / med_h, w.conf,
            ri - first_total, float(bool(re.search(r"rm|rp|rs|₹|\$", raw, re.I))), borrowed, float(_has_letters(left)), len(left),
            float(w.text.strip() == raw), float(bool(re.search(r"^\s*(x|\*|pcs|@)", w.text[a + len(raw):], re.I) or re.search(r"[x*@]\s*$", w.text[:a], re.I))),
            *_flags(label), *_flags(above), *_flags(below), *_flags(head),
        ]
        out.append(Cand(v, raw, [w], f"{label} ¦ {head}"[-120:], f, ri, {"box": box, "order": seen_row[ri], "above": above}))
    return out


def date_candidates(page: Page) -> list[Cand]:
    out = []
    texts = [row_text(r) for r in page.rows]
    n = max(len(texts) - 1, 1)
    for ri, row in enumerate(page.rows):
        pieces = [(w.text, [w]) for w in row]
        if not any(find_dates(t) for t, _ in pieces) and len(row) > 1:
            pieces = [(texts[ri], row)]
        for t, ws in pieces:
            for a, _b, v, raw in find_dates(t):
                left = (" ".join(w.text for w in row if w.x1 <= ws[0].x0) + " " + t[:a]).strip()
                ctx = left or (texts[ri - 1] if ri else "")
                f = [ri / n, float(bool(re.search(r"dat|tgl|dated|tarikh", ctx, re.I))), float(bool(re.search(r"due|exp|valid|gst|print|before|until", texts[ri], re.I))),
                     float(bool(re.search(r"\d{1,2}:\d{2}", texts[ri]))), v.year, len(raw), len(out), min(w.conf for w in ws), float(not left), float(bool(re.search(r"inv|bill|doc", ctx, re.I)))]
                out.append(Cand(v, raw, ws, ctx[-60:], f, ri))
    tally = Counter(c.value for c in out)
    for c in out:
        c.feats += [tally[c.value], len(tally)]
    return out


_CO = re.compile(r"s?[do][nh]\.?\s?b[hn][da]|bhd|enterpri|trading|restora|restau|\bco\b|\bltd|llp|pvt|private|holding|mart|store|shop|cafe|hardware|industr|supplies|traders|kitchen|group|plt|resources", re.I)
_ADDR = re.compile(r"jalan|jln|lot\b|\bno\b\.?|taman|tmn|street|road|floor|\bflr|selangor|kuala|johor|\b\d{5}\b|kawasan|bandar|batu|persiaran|lorong|block|level|penang|perak|darul|ehsan|malaysia|sek(syen)?|sector|bazaar|chowk|market", re.I)
_NOT = re.compile(r"\btel|fax|phone|gst|reg|invoice|receipt|date|cash|bill|table|e-?mail|www|hours|@|welcome|thank", re.I)
_REGNO = re.compile(r"\(?\s?\d{4,7}\s?-?\s?[A-Z]\s?\)?")


def line_feats(page: Page, limit: int = 100) -> tuple[list[str], np.ndarray]:
    """Describe each row of text, used for names and addresses."""
    texts = [row_text(r) for r in page.rows][:limit]
    med_h = float(np.median([w.h for w in page.words])) if page.words else 0.01
    X0, X1, *_ = _bounds(page)
    base = []
    for i, t in enumerate(texts):
        row = page.rows[i]
        n = max(len(t), 1)
        base.append([i, i / max(len(texts), 1), len(t), sum(c.isdigit() for c in t) / n, sum(c.isupper() for c in t) / n,
                     float(bool(_CO.search(t))), len(_ADDR.findall(t)), float(bool(_NOT.search(t))), float(bool(_REGNO.search(t))),
                     float(bool(re.search(r"\b\d{5}\b", t))), t.count(","), float(t.rstrip().endswith(",")), float(bool(find_amounts(t) and re.search(r"\d[.,]\d{2}\b", t))),
                     float(bool(find_dates(t))), float(np.mean([w.h for w in row])) / med_h, ((row[0].x0 + row[-1].x1) / 2 - X0) / max(X1 - X0, 1e-3), float(np.mean([w.conf for w in row])), len(row)])
    a = np.array(base, float).reshape(len(texts), -1)
    pad = np.full((1, a.shape[1]), -1.0)
    up = np.vstack([pad, a[:-1]]) if len(a) else a
    dn = np.vstack([a[1:], pad]) if len(a) else a
    return texts, np.hstack([a, up, dn])


_INV = re.compile(r"[A-Z0-9][A-Z0-9/\-]*\d[A-Z0-9/\-]*", re.I)


def id_candidates(page: Page) -> list[Cand]:
    """Things that could be an invoice number."""
    out = []
    n = max(len(page.rows) - 1, 1)
    for ri, row in enumerate(page.rows[: max(20, len(page.rows) // 2)]):
        for wi, w in enumerate(row):
            if find_dates(w.text) and not re.search(r"inv|bill|no", w.text, re.I):
                continue
            for m in _INV.finditer(w.text):
                raw = m.group(0)
                left = (" ".join(r.text for r in row[:wi][-1:]) + " " + w.text[: m.start()]).strip()
                tight = w.text[: m.start()] or left
                f = [ri / n, float(bool(re.search(r"inv|bill|doc|serial", tight, re.I))), float(bool(re.search(r"\bn[o0]\b|#|number", tight, re.I))),
                     float(bool(re.search(r"gst|uin|tel|phone|reg", tight, re.I))), len(raw), sum(c.isdigit() for c in raw) / len(raw),
                     float("/" in raw), float("-" in raw), float(is_valid(repair(raw))), float(bool(find_dates(raw))), len(tight), w.conf, (w.x0 + w.x1) / 2]
                out.append(Cand(raw, raw, [w], tight[-40:], f, ri))
    return out


def gstins(page: Page) -> list[Cand]:
    out = []
    for ri, row in enumerate(page.rows):
        for w in row:
            t = re.sub(r"\s", "", w.text.upper())
            for m in re.finditer(r"(?=([0-9OQIZSB]{2}[A-Z0-9]{13})(?![A-Z0-9]))", t):
                raw, g = m.group(1), repair(m.group(1))
                looks = 1 <= int(g[:2]) <= 38 and raw[13] in "Z27" and sum(c.isalpha() for c in raw[2:7]) >= 3 if g[:2].isdigit() else False
                if looks and re.match(r"^\d{2}[A-Z]{5}\d{4}[A-Z]", g):
                    out.append(Cand(g, m.group(1), [w], "", [float(is_valid(g))], ri))
                    break
    return out
