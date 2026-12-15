"""Concentrations as intervals, in exact decimals.

A supplier writes "<0.1 %", "≤ 0.1 %", "0.05 - 0.15 %", "1500 ppm", "0,12 %" or ">= 10 - < 25 %".
Each becomes an interval [low, high] in percent by weight, with each end open or closed.
Nothing is rounded and nothing is guessed: text that can be read two ways is refused.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

PPM = Decimal("0.0001")  # 1 ppm = 0.0001 %
HUNDRED = Decimal(100)


class QuantityError(ValueError):
    """The text is not a concentration code can read without guessing."""


@dataclass(frozen=True)
class Quantity:
    low: Decimal
    high: Decimal
    low_closed: bool = True
    high_closed: bool = True
    text: str = ""

    @property
    def exact(self) -> bool:
        return self.low == self.high

    def describe(self) -> str:
        if self.exact:
            return f"{pct(self.low)}%"
        lo = "" if self.low == 0 and self.low_closed else f"{'≥' if self.low_closed else '>'} {pct(self.low)}% "
        hi = "" if self.high == HUNDRED and self.high_closed else f"{'≤' if self.high_closed else '<'} {pct(self.high)}%"
        return (lo + ("and " if lo and hi else "") + hi).strip()


def pct(v: Decimal) -> str:
    """0.1500 -> '0.15', 100 -> '100': no trailing zeros, never scientific notation."""
    s = f"{v.normalize():f}"
    return s


NUM = r"\d+(?:[.,]\d+)?"
OP = r"<=|>=|≤|≥|<|>|="
UNIT = r"%|ppm|mg/kg"
BOUND = re.compile(rf"^\s*({OP})?\s*({NUM})\s*({UNIT})?\s*$")
SPLIT = re.compile(r"\s+(?:-|–|to)\s+|(?<=\d)\s*[-–]\s*(?=[<>≤≥=]?\s*\d)")


def number(s: str) -> Decimal:
    """'0,12' is a decimal comma. '1,500' could be 1.5 or 1500, so it is refused."""
    if "," in s:
        whole, frac = s.split(",")
        if len(frac) == 3 and whole != "0":
            raise QuantityError(f"'{s}' could be a decimal comma or a thousands separator")
        s = f"{whole}.{frac}"
    return Decimal(s)


def _bound(part: str) -> tuple[str | None, Decimal, str | None]:
    m = BOUND.match(part)
    if not m:
        raise QuantityError(f"can't read '{part.strip()}' as a concentration")
    op = {"<=": "≤", ">=": "≥"}.get(m[1], m[1])
    return op, number(m[2]), m[3]


def parse(text: str) -> Quantity:
    raw = text.strip()
    parts = SPLIT.split(raw)
    if len(parts) > 2:
        raise QuantityError(f"can't read '{raw}' as one concentration")
    bounds = [_bound(p) for p in parts]
    units = {u for _, _, u in bounds if u}
    if len(units) > 1:
        raise QuantityError(f"'{raw}' mixes units")
    if not units:
        raise QuantityError(f"'{raw}' has no unit")
    scale = PPM if units.pop() in ("ppm", "mg/kg") else Decimal(1)
    vals = [(op, v * scale) for op, v, _ in bounds]

    if len(vals) == 1:
        op, v = vals[0]
        if op in (None, "="):
            q = Quantity(v, v, text=raw)
        elif op in ("<", "≤"):
            q = Quantity(Decimal(0), v, True, op == "≤", raw)
        else:
            q = Quantity(v, HUNDRED, op == "≥", True, raw)
    else:
        (op1, lo), (op2, hi) = vals
        if op1 in ("<", "≤") or op2 in (">", "≥"):
            raise QuantityError(f"'{raw}' has its bounds the wrong way round")
        q = Quantity(lo, hi, op1 != ">", op2 != "<", raw)
    if q.low > q.high or q.high > HUNDRED:
        raise QuantityError(f"'{raw}' is not a possible concentration")
    return q


def compare(q: Quantity, threshold: Decimal) -> str:
    """Reportable at or above the threshold. Returns above, below or cant_tell."""
    if q.low >= threshold:  # an open end at the threshold still means every value is above it
        return "above"
    if q.high < threshold or (q.high == threshold and not q.high_closed):
        return "below"
    return "cant_tell"
