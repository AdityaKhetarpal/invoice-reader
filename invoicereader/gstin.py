"""Check an Indian GST number (GSTIN). Its last character is computed from the first 14."""
import re

CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SHAPE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]$")


def check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        p = CHARS.index(ch) * (2 if i % 2 else 1)
        total += p // 36 + p % 36
    return CHARS[(36 - total % 36) % 36]


def is_valid(gstin: str) -> bool:
    return bool(SHAPE.match(gstin)) and check_char(gstin[:14]) == gstin[14]


_DIGIT = str.maketrans("OQDILZSBG", "000112586")
_ALPHA = str.maketrans("0125867", "OIZSBGT")


def repair(text: str) -> str:
    """Fix letter and digit mix-ups (O and 0, S and 5) using the fixed shape of a GSTIN."""
    t = re.sub(r"[^0-9A-Z]", "", text.upper())
    if len(t) != 15:
        return t
    fixed = (t[:2].translate(_DIGIT) + t[2:7].translate(_ALPHA) + t[7:11].translate(_DIGIT)
             + t[11].translate(_ALPHA) + t[12] + "Z" + t[14])
    if is_valid(fixed):
        return fixed
    for a in {fixed[12], fixed[12].translate(_DIGIT), fixed[12].translate(_ALPHA)}:
        for b in {fixed[14], fixed[14].translate(_DIGIT), fixed[14].translate(_ALPHA)}:
            cand = fixed[:12] + a + "Z" + b
            if is_valid(cand):
                return cand
    return fixed
