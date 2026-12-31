"""Decide which documents can go straight through and which need a person."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .checks import FAIL, PASS, Check, run_checks
from .model import Reading

NEEDED = {"receipt": ("total",), "invoice": ("company", "supplier_gstin", "buyer_gstin", "invoice_no", "date", "total")}
SUMS = ("Items add up", "Subtotal and tax make the total", "Cash less change is the total", "Quantity times rate")


@dataclass
class Decision:
    auto: bool
    sure: float                 # the calibrated chance that every field is right
    reasons: list[str] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)


def _lg(p: float) -> float:
    p = min(max(p, 0.002), 0.998)
    return float(np.log(p / (1 - p)))


def signals(r: Reading, checks: list[Check], names: tuple[str, ...]) -> list[float]:
    """What the router looks at: how sure the reader is, how clear the print is and what the sums say."""
    out = []
    for n in names:
        f = r.fields.get(n)
        out += [_lg(f.score), f.margin, f.ocr, 0.0] if f else [0.0, 0.0, 1.0, 1.0]
    st = {c.name: c.status for c in checks}
    out += [float(st.get(n) == PASS) for n in SUMS] + [float(st.get(n) == FAIL) for n in SUMS]
    out += [min([_lg(i["score"]) for i in r.items], default=0.0), min([i["ocr"] for i in r.items], default=1.0), len(r.items)]
    out += [min([_lg(f.score) for f in r.fields.values()], default=0.0), min([f.ocr for f in r.fields.values()], default=0.0)]
    return out


class Router:
    """Learns, from pages it was not trained on, how often a page with these signals is fully right."""

    def __init__(self, names: tuple[str, ...], target_wrong: float = 0.05):
        self.names, self.target_wrong, self.cut = names, target_wrong, 1.01
        self.m = make_pipeline(StandardScaler(), LogisticRegression(alpha=5.0, max_iter=2000))

    def fit(self, readings: list[Reading], right: list[bool], groups: list) -> "Router":
        from sklearn.model_selection import GroupKFold, cross_val_predict
        ch = [run_checks(r) for r in readings]
        X, y = np.array([signals(r, c, self.names) for r, c in zip(readings, ch)]), np.array(right, int)
        p = cross_val_predict(self.m, X, y, groups=groups, cv=GroupKFold(5), method="predict_proba")[:, 1]
        self.m.fit(X, y)
        ok = np.array([not self.blockers(r, c) for r, c in zip(readings, ch)])
        # the lowest cut-off at which the pages let through stay within the wrong share we accept
        for t in np.unique(np.round(p, 3)):
            take = ok & (p >= t)
            if take.sum() >= 10 and 1 - y[take].mean() <= self.target_wrong:
                self.cut = float(t)
                break
        self.curve = [(float(t), int((ok & (p >= t)).sum()), int((ok & (p >= t) & (y == 0)).sum())) for t in np.linspace(0, 1, 101)]
        return self

    @staticmethod
    def blockers(r: Reading, checks: list[Check]) -> list[str]:
        out = [c.detail for c in checks if c.status == FAIL]
        out += [f"No {n.replace('_', ' ')} was found." for n in NEEDED[r.kind] if n not in r.fields]
        return out

    def decide(self, r: Reading) -> Decision:
        checks = run_checks(r)
        why = self.blockers(r, checks)
        sure = float(self.m.predict_proba(np.array([signals(r, checks, self.names)]))[0, 1])
        if not why and sure < self.cut:
            weak = min(r.fields.items(), key=lambda kv: min(kv[1].score, kv[1].ocr), default=None)
            why.append(f"The reader is not sure enough, mostly about the {weak[0].replace('_', ' ')}." if weak else "Nothing could be read.")
        return Decision(not why, sure, why, checks)
