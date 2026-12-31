"""Label the numbers on receipts that only come with a known total.

SROIE says what the total is but not which number is the tax or the change. When the sums work out
(cash less change is the known total, the price column adds up to it) the meaning of each number is
clear, so those receipts can be used for training too. Receipts where the sums do not settle it are
left out. This is only used on training pages.
"""
from __future__ import annotations

from decimal import Decimal as D

from .candidates import _LEX, Cand, row_text
from .ocr import Page

CENT = D("0.05")


def label_from_total(page: Page, cs: list[Cand], total: D) -> list[str] | None:
    rows = {i: row_text(r) for i, r in enumerate(page.rows)}

    def has(c, *keys):
        text = c.label.split("¦")[0]
        return any(_LEX[k].search(text) for k in keys)
    roles = ["other"] * len(cs)
    cents = [c.value != 0 and "." in c.raw or "," in c.raw for c in cs]
    totals = [i for i, c in enumerate(cs) if abs(c.value - total) <= CENT and has(c, "total") and cents[i]]
    if not totals or not any(cs[i].value == total for i in totals):
        return None
    for i in totals:
        plain = cs[i].value == total and not has(cs[i], "sub")
        roles[i] = "total" if plain else "subtotal"
    cash = [i for i, c in enumerate(cs) if roles[i] == "other" and has(c, "cash", "card") and cents[i] and c.value >= total - CENT]
    change = [i for i, c in enumerate(cs) if roles[i] == "other" and has(c, "change") and cents[i]]
    for i in cash:
        fits = [j for j in change if abs(cs[i].value - abs(cs[j].value) - total) <= CENT]
        if fits:
            roles[i] = "cash"
            for j in fits:
                roles[j] = "change"
        elif abs(cs[i].value - total) <= CENT and not change:
            roles[i] = "cash"
    taxes = set()
    for i, c in enumerate(cs):
        if roles[i] != "other" or not cents[i]:
            continue
        if has(c, "round") and abs(c.value) <= CENT and not has(c, "total"):
            roles[i] = "rounding"
        elif c.value > 0 and abs(c.value - total * 6 / 106) <= D("0.03") and (has(c, "tax") or any(_LEX["tax"].search(rows.get(k, "")) for k in range(c.row - 3, c.row + 1))):
            roles[i] = "tax"
            taxes.add(c.value)
    for i, c in enumerate(cs):
        if roles[i] == "other" and cents[i] and taxes and any(abs(c.value + t - total) <= CENT for t in taxes) and has(c, "sub", "total"):
            roles[i] = "subtotal"
    # the price column: the last amount on each row above the first total
    first = min(cs[i].row for i, r in enumerate(roles) if r in ("total", "subtotal"))
    last: dict[int, int] = {}
    for i, c in enumerate(cs):
        if c.row < first and cents[i] and roles[i] == "other" and c.value > 0 and c.box[2] > 0.45:
            last[c.row] = i
    goals = [total] + [total - t for t in taxes]
    pick = list(last.values())
    edge = max((cs[i].box[2] for i in pick), default=0)
    for group in (pick, [i for i in pick if cs[i].box[2] > edge - 0.08]):
        if group and any(abs(sum(cs[i].value for i in group) - g) <= CENT for g in goals):
            for i in group:
                roles[i] = "item"
                near = [j for j, o in enumerate(cs) if abs(o.row - cs[i].row) <= 1 and roles[j] == "other" and j != i]
                for q in near:
                    r = next((j for j in near if j != q and cents[j] and not cents[q] and cs[q].value * cs[j].value == cs[i].value), None)
                    if r is not None:
                        roles[q], roles[r] = "qty", "rate"
                        break
            return roles
    return None
