"""Do the sums on the page agree? Each check says pass, fail or cannot tell, in plain words."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal as D
from itertools import product

from .gstin import is_valid
from .model import Reading

PASS, FAIL, SKIP = "pass", "fail", "skip"


@dataclass
class Check:
    name: str
    status: str
    detail: str


def money(v) -> str:
    v = D(v)
    return f"{v:,.0f}" if v == v.to_integral() and abs(v) >= 1000 else f"{v:,.2f}"


def _val(r: Reading, name: str) -> D | None:
    f = r.fields.get(name)
    return None if f is None else D(f.value)


def slack(total: D) -> D:
    """Rounding allowed: a few cents on small amounts, up to 1 unit when amounts have no cents."""
    return D("0.06") if total != total.to_integral() or total < 1000 else D("1")


def _tax_total(r: Reading) -> D | None:
    if r.kind == "invoice":
        parts = [_val(r, k) for k in ("cgst", "sgst", "igst")]
        parts = [p for p in parts if p is not None]
        return sum(parts, D(0)) if parts else _val(r, "tax")
    return _val(r, "tax")


def check_items(r: Reading) -> Check:
    name = "Items add up"
    target = _val(r, "subtotal") or _val(r, "total")
    if not r.items or target is None:
        return Check(name, SKIP, "No item prices were found to add.")
    s = sum((D(i["amount"]) for i in r.items), D(0))
    disc = abs(_val(r, "discount") or 0)
    goals = [target, target + disc]
    if _val(r, "subtotal") is None:
        extra = (_tax_total(r) or D(0)) + (_val(r, "service") or D(0))
        goals += [target - extra, target + disc - extra]
    if r.kind != "invoice":     # shops may print item prices with tax and the subtotal without it
        goals += [g for g in (target + (_tax_total(r) or D(0)), _val(r, "total")) if g is not None]
    tol = slack(target)
    sums = {s, s - sum((D(x) for x in r.line_discounts), D(0))}
    label = "subtotal" if _val(r, "subtotal") is not None else "total"
    if any(abs(x - g) <= tol for x in sums for g in goals):
        if not any(abs(x - g) <= tol for x in sums for g in (target, target + disc)):
            label = "total"
        return Check(name, PASS, f"{len(r.items)} item{'s' if len(r.items) != 1 else ''} add up to {money(s)}, which fits the {label}.")
    return Check(name, FAIL, f"The items add up to {money(s)} but the {label} says {money(target)}. The gap is {money(abs(s - target))}.")


def check_total(r: Reading) -> Check:
    name = "Subtotal and tax make the total"
    sub, tot = _val(r, "subtotal"), _val(r, "total")
    if sub is None or tot is None:
        return Check(name, SKIP, "There is no subtotal to start from.")
    tax, svc, disc, rnd = _tax_total(r) or D(0), _val(r, "service") or D(0), abs(_val(r, "discount") or 0), _val(r, "rounding") or D(0)
    tol = D("0.02") if r.kind == "invoice" else slack(tot)
    if r.kind == "invoice":
        ways = [(1, 1, 0, 1)]
    else:       # shops print the subtotal before or after tax, service and discount
        ways = list(product((1, 0), (1, 0), (1, 0), (1, 0)))
    for a, b, c, d in ways:
        for sign in ((1, -1) if rnd and r.kind != "invoice" else (1,)):
            if abs(sub + a * tax + b * svc - c * disc + sign * d * rnd - tot) <= tol:
                parts = [money(sub)] + [f"{w} {money(abs(v))}" for w, v, on in (("tax", tax, a), ("service", svc, b), ("less discount", disc, c), ("rounding", rnd, d)) if v and on]
                return Check(name, PASS, " + ".join(parts) + f" = {money(tot)}.")
    s = sub + tax + svc - disc + rnd
    return Check(name, FAIL, f"The parts make {money(s)} but the total says {money(tot)}. The gap is {money(abs(s - tot))}.")


def check_cash(r: Reading) -> Check:
    name = "Cash less change is the total"
    cash, chg, tot = _val(r, "cash"), _val(r, "change"), _val(r, "total")
    if cash is None or tot is None or (chg is None and abs(cash - tot) > slack(tot)):
        return Check(name, SKIP, "The page does not show both cash and change.")
    got = cash - abs(chg or 0)
    if abs(got - tot) <= max(slack(tot), D("0.05")):
        return Check(name, PASS, f"{money(cash)} paid less {money(abs(chg or 0))} change = {money(got)}.")
    return Check(name, FAIL, f"{money(cash)} paid less {money(abs(chg or 0))} change is {money(got)}, but the total says {money(tot)}.")


def check_lines(r: Reading) -> Check:
    name = "Quantity times rate"
    rows = [i for i in r.items if i.get("qty") and i.get("rate")]
    if not rows:
        return Check(name, SKIP, "No line shows a quantity and a rate.")
    for i in rows:
        if abs(D(i["qty"]) * D(i["rate"]) - D(i["amount"])) > D("0.02") + slack(D(i["amount"])) * (r.kind != "invoice"):
            return Check(name, FAIL, f"{i['name'] or 'One line'}: {i['qty']} x {money(i['rate'])} is {money(D(i['qty']) * D(i['rate']))}, not {money(i['amount'])}.")
    return Check(name, PASS, f"Quantity times rate matches on {len(rows)} line{'s' if len(rows) != 1 else ''}.")


def check_gst(r: Reading) -> list[Check]:
    if r.kind != "invoice":
        return []
    out = []
    s, b = (r.fields.get(k) for k in ("supplier_gstin", "buyer_gstin"))
    got = [f.value for f in (s, b) if f]
    if len(got) < 2:
        out.append(Check("GST numbers are valid", FAIL, "Only one GST number could be read."))
    elif all(is_valid(g) for g in got):
        out.append(Check("GST numbers are valid", PASS, "Both GST numbers have the right check character."))
    else:
        out.append(Check("GST numbers are valid", FAIL, "The check character is wrong on " + ", ".join(g for g in got if not is_valid(g)) + "."))
    c, g, i = (_val(r, k) for k in ("cgst", "sgst", "igst"))
    if len(got) == 2:
        same = got[0][:2] == got[1][:2]
        if same and i is None and c is not None and g is not None and abs(c - g) <= D("0.01"):
            out.append(Check("Right kind of GST", PASS, "Same state, so CGST and SGST are charged in equal parts."))
        elif not same and i is not None and c is None and g is None:
            out.append(Check("Right kind of GST", PASS, "Different states, so IGST is charged."))
        else:
            out.append(Check("Right kind of GST", FAIL, "Same state needs equal CGST and SGST." if same else "Different states need IGST only."))
    return out


def check_date(r: Reading, today: dt.date | None = None) -> Check:
    f = r.fields.get("date")
    if not f:
        return Check("Date makes sense", SKIP, "No date was found.")
    today = today or dt.date.today()
    if f.value > today:
        return Check("Date makes sense", FAIL, f"{f.value:%d %b %Y} is in the future.")
    return Check("Date makes sense", PASS, f"{f.value:%d %b %Y} is a real date in the past.")


def run_checks(r: Reading) -> list[Check]:
    items, lines = check_items(r), check_lines(r)
    if r.kind != "invoice" and items.status == PASS and lines.status == FAIL:
        # The prices are confirmed by the sum, so the quantity was paired with the wrong line.
        lines = Check(lines.name, SKIP, "Quantities could not be paired with prices on this page.")
    return [items, check_total(r), check_cash(r), lines, *check_gst(r), check_date(r)]
