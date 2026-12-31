"""Read money amounts and dates out of messy text."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

_NUM = re.compile(r"(?<![A-Za-z0-9])(?<!\d[:/])(-\s?)?(?:(?:rm|rp|rs|inr|idr|myr|usd)\.?\s*|[₹$]\s*)?(-?)\(?(\d{1,3}(?:[ ]?[.,]\s?\d{2,3})+|\d+(?:[.,]\s?\d{1,2})?)\)?(-)?(?:\s?(?:SR|ZRL?|OS|S|Z|T|E|N)(?![A-Za-z0-9]))?(?![A-Za-z0-9%:/]|[.,]\d)", re.I)


_GAP = re.compile(r"^(\D{0,5}\d{1,3})[ :;'`](?=\d{3}\D{0,3}$)")


def to_amount(s: str) -> Decimal | None:
    """'1,18,520.00', 'Rp 25.000', 'RM9.00' and '45,500' to a number.

    A last group of three digits is thousands (25.000 is twenty-five thousand).
    A last group of one or two digits is the decimal part.
    """
    neg = "-" in s
    s = re.sub(r"[^\d.,]", "", s).strip(".,")
    if not s:
        return None
    m = re.match(r"^(.*)[.,](\d+)$", s)
    if m and len(m.group(2)) <= 2:
        s = re.sub(r"[.,]", "", m.group(1)) + "." + m.group(2)
    else:
        s = re.sub(r"[.,]", "", s)
    if not re.match(r"^\d+(\.\d+)?$", s):
        return None
    v = Decimal(s)
    return -v if neg else v


def find_amounts(text: str) -> list[tuple[int, int, Decimal, str]]:
    """Every amount in the text as (start, end, value, as written)."""
    text = _GAP.sub(r"\1,", text)       # "18 000" and "18:000" are eighteen thousand
    out = []
    for m in _NUM.finditer(text):
        raw = m.group(0).strip()
        v = to_amount(raw)
        if v is not None and abs(v) < 10 ** 10:
            out.append((m.start(), m.end(), v, raw))
    return out


_MON = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MON |= {"mei": 5, "agu": 8, "ags": 8, "okt": 10, "des": 12}
_D1 = re.compile(r"(?<!\d)(\d{1,2})\s?([/\-.])\s?(\d{1,2})\s?\2\s?(\d{4}|\d{2})(?!\d{3})")
_D2 = re.compile(r"(?<!\d)(20\d{2})\s?([/\-.])\s?(\d{1,2})\s?\2\s?(\d{1,2})(?!\d{3})")
_D3 = re.compile(r"(?<!\d)(\d{1,2})[\s\-/.,']*(" + "|".join(_MON) + r")[a-z]*[\s\-/.,']*(20\d{2}|\d{2})(?!\d{3})", re.I)
_D5 = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")
_D4 = re.compile(r"(" + "|".join(_MON) + r")[a-z]*[\s.\-]*(\d{1,2})[\s,]+(20\d{2})", re.I)


def _mk(y, m, d) -> dt.date | None:
    y, m, d = int(y), int(m), int(d)
    y += 2000 if y < 100 else 0
    if m > 12 and d <= 12:
        m, d = d, m
    try:
        out = dt.date(y, m, d)
    except ValueError:
        return None
    return out if 2000 <= out.year <= 2035 else None


def find_dates(text: str) -> list[tuple[int, int, dt.date, str]]:
    """Every date in the text. Day comes before month, as in India, Malaysia and Indonesia."""
    out, taken = [], []
    for rx, order in ((_D2, (1, 3, 4)), (_D1, (4, 3, 1)), (_D3, (3, 2, 1)), (_D4, (3, 1, 2)), (_D5, (1, 2, 3))):
        for m in rx.finditer(text):
            if any(m.start() < b and a < m.end() for a, b in taken):
                continue
            y, mo, d = (m.group(i) for i in order)
            mo = _MON.get(mo.lower()[:3], mo)
            v = _mk(y, mo, d)
            if v:
                taken.append((m.start(), m.end()))
                out.append((m.start(), m.end(), v, m.group(0)))
    return sorted(out)


def to_date(s: str) -> dt.date | None:
    got = find_dates(s)
    return got[0][2] if got else None
