"""CAS Registry Numbers: format and check digit.

A CAS number is 2-7 digits, 2 digits, then 1 check digit. The check digit is the sum of
each preceding digit times its position counted from the right, mod 10.
Code here validates. It never repairs: a bad number stays bad and goes back to the supplier.
"""
from __future__ import annotations

import re

CAS_RE = re.compile(r"\b(\d{2,7})-(\d{2})-(\d)\b")


def check_digit(body: str) -> int:
    return sum(int(d) * i for i, d in enumerate(reversed(body), start=1)) % 10


def is_valid(cas: str) -> bool:
    m = CAS_RE.fullmatch(cas.strip())
    return bool(m) and check_digit(m[1] + m[2]) == int(m[3])


def find_all(text: str) -> list[str]:
    """Every CAS-shaped token, valid or not, in order."""
    return [m[0] for m in CAS_RE.finditer(text)]
