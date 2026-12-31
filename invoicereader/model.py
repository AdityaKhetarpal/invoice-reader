"""The trained part: score every candidate, pick one per field, and say how sure it is."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import make_pipeline

from .candidates import Cand, amount_candidates, date_candidates, gstins, id_candidates, line_feats
from .ocr import Page

ROLES = ["other", "item", "qty", "rate", "subtotal", "discount", "service", "tax", "rounding", "total", "cash", "change", "linedisc"]


@dataclass
class Field:
    value: object
    raw: str = ""
    score: float = 0.0          # the model's own score, 0 to 1
    margin: float = 0.0         # gap to the runner-up
    ocr: float = 1.0            # lowest OCR confidence among the words used
    box: tuple | None = None
    sure: float | None = None   # calibrated chance that the value is right (set by the router)


@dataclass
class Reading:
    kind: str                   # "receipt" or "invoice"
    fields: dict[str, Field] = field(default_factory=dict)
    items: list[dict] = field(default_factory=list)
    taxes: list[Field] = field(default_factory=list)
    line_discounts: list = field(default_factory=list)


def same(truth, value) -> bool:
    """CORD can list more than one accepted answer for a field."""
    if isinstance(truth, list):
        return any(abs(t) == abs(value) for t in truth)
    return truth == value


def _hgb(seed=0, **kw):
    return HistGradientBoostingClassifier(max_iter=180, learning_rate=0.06, max_leaf_nodes=15, min_samples_leaf=12, l2_regularization=1.0, random_state=seed, **kw)


def _text_model():
    return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=3, sublinear_tf=True, max_features=20000),
                         OneVsRestClassifier(LogisticRegression(solver="liblinear", alpha=0.25, class_weight="balanced")))


class TextAndLayout:
    """Two steps. A linear model reads the words near a candidate; boosted trees add position and size."""

    def __init__(self):
        self.text = _text_model()
        self.trees = _hgb()

    def fit(self, texts, X, y, groups):
        y = np.asarray(y)
        texts = np.asarray(texts, object)
        self.classes_ = np.unique(y)
        oof = np.zeros((len(y), len(self.classes_)))
        for tr, te in GroupKFold(4).split(X, y, groups):
            m = _text_model().fit(texts[tr], y[tr])
            cols = [int(np.where(self.classes_ == c)[0][0]) for c in m.classes_]
            oof[np.ix_(te, cols)] = m.predict_proba(texts[te])
        self.text.fit(texts, y)
        self.trees.fit(np.hstack([X, oof]), y)
        return self

    def predict_proba(self, texts, X):
        t = self.text.predict_proba(np.asarray(texts, object))
        return self.trees.predict_proba(np.hstack([X, t]))


def is_invoice(page: Page) -> bool:
    """Indian GST invoices carry a 15-character GST number. Receipts from other countries do not."""
    return bool(gstins(page))


def _best_group(cands: list[Cand], p: np.ndarray) -> Field | None:
    """Candidates with the same value support each other, so compare values and not places."""
    if not len(cands):
        return None
    g: dict = defaultdict(list)
    for i, c in enumerate(cands):
        g[c.value].append(i)
    ranked = sorted(((1 - np.prod([1 - min(p[i], 0.999) for i in ix]), v, ix) for v, ix in g.items()), key=lambda t: -t[0])
    s, v, ix = ranked[0]
    top = cands[max(ix, key=lambda i: p[i])]
    return Field(v, top.raw, float(s), float(s - (ranked[1][0] if len(ranked) > 1 else 0)), max(cands[i].conf for i in ix), top.box)


class Reader:
    """Everything needed to read a page once the text has been found."""

    def __init__(self):
        self.models: dict = {}

    # ---- training -------------------------------------------------------
    def fit(self, docs: list[dict]):
        """docs: [{page, group, roles?, truth}] where roles labels each amount candidate."""
        texts, X, y, g = [], [], [], []
        tt, tX, ty, tg = [], [], [], []
        for d in docs:
            cs = d["amounts"]
            if d.get("roles") is not None:
                for c, r in zip(cs, d["roles"]):
                    texts.append(c.label), X.append(c.feats), y.append(r), g.append(d["group"])
            tot = d["truth"].get("total")
            if tot is not None and any(same(tot, c.value) for c in cs):
                for c in cs:
                    tt.append(c.label), tX.append(c.feats), ty.append(int(same(tot, c.value))), tg.append(d["group"])
        if y:
            self.models["roles"] = TextAndLayout().fit(texts, np.array(X, float), y, g)
        self.models["total"] = TextAndLayout().fit(tt, np.array(tX, float), ty, tg)

        for name, fn in (("date", date_candidates), ("invoice_no", id_candidates)):
            X, y = [], []
            for d in docs:
                if d["truth"].get(name) is not None:
                    for c in fn(d["page"]):
                        X.append(c.feats), y.append(int(c.value == d["truth"][name]))
            if y and sum(y) > 5:
                self.models[name] = _hgb().fit(np.array(X, float), y)
        for name in ("company", "address", "buyer"):
            T, X, y, g = [], [], [], []
            for d in docs:
                if d.get("lines", {}).get(name) is not None:
                    t, f = line_feats(d["page"])
                    T += t
                    X.append(f)
                    y += list(d["lines"][name][: len(t)])
                    g += [d["group"]] * len(t)
            if y and sum(y) > 5:
                self.models[name] = TextAndLayout().fit(T, np.vstack(X), y, g)
        return self

    # ---- reading --------------------------------------------------------
    def read(self, page: Page, amounts: list[Cand] | None = None) -> Reading:
        inv = is_invoice(page)
        out = Reading("invoice" if inv else "receipt")
        cs = amount_candidates(page) if amounts is None else amounts
        if cs:
            X, texts = np.array([c.feats for c in cs], float), [c.label for c in cs]
            pt = self.models["total"].predict_proba(texts, X)[:, 1]
            out.fields["total"] = _best_group(cs, pt)
            if "roles" in self.models:
                P = self.models["roles"].predict_proba(texts, X)
                self._roles(out, page, cs, P)
                self._settle(out, page, cs, pt, P)
        d = date_candidates(page)
        if d and "date" in self.models:
            out.fields["date"] = _best_group(d, self.models["date"].predict_proba(np.array([c.feats for c in d], float))[:, 1])
        t, f = line_feats(page)
        if t:
            for name in ("company", "address") + (("buyer",) if inv else ()):
                if name in self.models:
                    got = self._span(page, t, self.models[name].predict_proba(t, f)[:, 1], 1 if name != "address" else 8, name)
                    if got:
                        out.fields[name] = got
        if inv:
            gs = gstins(page)
            for name, c in zip(("supplier_gstin", "buyer_gstin"), gs):
                out.fields[name] = Field(c.value, c.raw, c.feats[0], c.feats[0], c.conf, c.box)
            ids = id_candidates(page)
            if ids and "invoice_no" in self.models:
                out.fields["invoice_no"] = _best_group(ids, self.models["invoice_no"].predict_proba(np.array([c.feats for c in ids], float))[:, 1])
        out.fields = {k: v for k, v in out.fields.items() if v is not None}
        return out

    def _roles(self, out: Reading, page: Page, cs: list[Cand], P: np.ndarray):
        names = list(self.models["roles"].classes_)
        col = {r: P[:, names.index(r)] if r in names else np.zeros(len(cs)) for r in ROLES}
        arg = [names[i] for i in P.argmax(1)]
        for r in ("subtotal", "discount", "service", "rounding", "cash", "change"):
            ix = [i for i in range(len(cs)) if arg[i] == r]
            if ix:
                out.fields[r] = _best_group([cs[i] for i in ix], col[r][ix])
        seen: set = set()
        for i, c in enumerate(cs):
            if arg[i] == "tax":
                kind = next((k for k in ("cgst", "sgst", "igst") if re.search(k[0] + r"\.?gst", c.label.split("¦")[0], re.I)), "tax")
                if (kind, c.value) not in seen:
                    seen.add((kind, c.value))
                    f = Field(c.value, c.raw, float(col["tax"][i]), 0, c.conf, c.box)
                    out.taxes.append(f)
                    if kind not in out.fields or out.fields[kind].score < f.score:
                        out.fields[kind] = f
        out.line_discounts = [abs(c.value) for i, c in enumerate(cs) if arg[i] == "linedisc"]
        out.items = self._items(page, cs, arg, col, [i for i in range(len(cs)) if arg[i] == "item" and cs[i].value != 0])

    @staticmethod
    def _items(page, cs, arg, col, chosen) -> list[dict]:
        items = []
        for i in chosen:
            c = cs[i]
            row = [j for j, o in enumerate(cs) if o.row == c.row and j != i]
            near = [j for j, o in enumerate(cs) if abs(o.row - c.row) <= 1 and j != i]
            pick = {}
            for r in ("qty", "rate"):
                pool = [j for j in row if arg[j] == r] or [j for j in near if arg[j] == r and not any(cs[k].row == cs[j].row for k in chosen)]
                pick[r] = cs[max(pool, key=lambda j: col[r][j])].value if pool else None
            items.append(dict(name=_item_name(page, c), qty=pick["qty"], rate=pick["rate"], amount=c.value, score=float(col["item"][i]), ocr=c.conf, box=c.box, row=c.row))
        return items

    def _settle(self, out: Reading, page: Page, cs: list[Cand], pt: np.ndarray, P: np.ndarray):
        """When the first reading's sums fail, try the model's next best guesses and keep them if the sums then work.

        Only numbers printed on the page are tried, and the model must already think them plausible.
        """
        from .checks import FAIL, PASS, run_checks

        names = list(self.models["roles"].classes_)
        col = {r: P[:, names.index(r)] if r in names else np.zeros(len(cs)) for r in ROLES}
        arg = [names[i] for i in P.argmax(1)]

        def points():
            st = [c.status for c in run_checks(out)[:4]]
            s = 1.5 * st.count(PASS) - 1.5 * st.count(FAIL)
            t, sub, rnd, cash, chg = (out.fields.get(k) for k in ("total", "subtotal", "rounding", "cash", "change"))
            if t and rnd and rnd.value and sub and abs(sub.value) != 0:       # the amount to pay is after rounding
                s += 1.0 * (abs(abs(t.value - sub.value) - abs(rnd.value)) < 0.001)
            if t and cash and chg and cash.value != t.value:
                s += 1.0 * (cash.value - abs(chg.value) == t.value)
            return s
        item_sets = [out.items]
        used = {tuple(sorted(i["row"] for i in out.items))}
        for cut in (0.7, 0.3, 0.15, 0.07):
            ix = [i for i in range(len(cs)) if col["item"][i] >= cut and cs[i].value != 0 and (arg[i] == "item" or cut < 0.5)]
            key = tuple(sorted(cs[i].row for i in ix))
            if ix and key not in used:
                used.add(key)
                item_sets.append(self._items(page, cs, arg, col, ix))
        totals = [out.fields["total"]]
        if out.kind == "receipt":
            left = list(range(len(cs)))
            for _ in range(3):
                left = [i for i in left if cs[i].value != totals[-1].value]
                nxt = _best_group([cs[i] for i in left], pt[left]) if left else None
                if nxt is None or nxt.score < 0.04:
                    break
                totals.append(nxt)
        best = None
        for t in totals:
            for n, items in enumerate(item_sets):
                out.fields["total"], out.items = t, items
                s = points() + float(np.log(max(t.score, 1e-3))) - 0.4 * (n > 0)
                if best is None or s > best[0] + 1e-9:
                    best = (s, t, items)
        _, out.fields["total"], out.items = best

    @staticmethod
    def _span(page, texts, p, longest, name) -> Field | None:
        """The run of rows most likely to be the answer (one row for a name, up to eight for an address)."""
        z = np.log(np.clip(p, 1e-4, 1 - 1e-4) / np.clip(1 - p, 1e-4, 1))
        best = max(((z[i:j].sum(), i, j) for i in range(len(z)) for j in range(i + 1, min(i + longest, len(z)) + 1)), default=None)
        if best is None:
            return None
        _, i, j = best
        ws = [w for r in page.rows[i:j] for w in r]
        others = np.delete(p, range(i, j))
        s = float(np.min(p[i:j]))
        return Field(clean_name(" ".join(texts[i:j])) if name != "address" else " ".join(texts[i:j]), " ".join(texts[i:j]), s, s - float(others.max() if len(others) else 0),
                     min(w.conf for w in ws), (min(w.x0 for w in ws), min(w.y0 for w in ws), max(w.x1 for w in ws), max(w.y1 for w in ws)))


def clean_name(s: str) -> str:
    """Drop a company registration number written after the name."""
    return re.sub(r"\s*[\(\[]?\s*\d{4,}\s?-?\s?[A-Z0-9]?\s*[\)\]]?[\s,.\-]*$", "", s).strip(" ,.-")


def _item_name(page: Page, c: Cand) -> str:
    def words(ri):
        out = []
        for w in page.rows[ri]:
            t = re.sub(r"^\s*\d+\s*[xX]?\s+", "", w.text)
            if len(re.findall(r"[A-Za-z]", t)) >= 2 and w.x0 < c.box[0]:
                out.append(t)
        return " ".join(out)
    t = words(c.row)
    if len(re.sub(r"[^A-Za-z]", "", t)) < 3 and c.row:
        t = words(c.row - 1) or t
    return t.strip()
