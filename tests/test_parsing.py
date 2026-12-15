from decimal import Decimal as D

import pytest

from whereused import cas
from whereused.quantity import QuantityError, compare, parse


@pytest.mark.parametrize("n", ["7732-18-5", "64-17-5", "50-00-0", "117-81-7", "7439-92-1", "80-05-7", "1310-73-2"])
def test_real_cas_numbers_pass(n):
    assert cas.is_valid(n)


@pytest.mark.parametrize("n", ["117-81-8", "64-17-6", "7732-18", "1-23-4", "12345678-12-3", "Trade secret"])
def test_bad_cas_numbers_fail(n):
    assert not cas.is_valid(n)


@pytest.mark.parametrize("text,low,high,lc,hc", [
    ("<0.1 %", "0", "0.1", True, False),
    ("<= 0.1%", "0", "0.1", True, True),
    ("≤ 0.1 %", "0", "0.1", True, True),
    ("0.05 - 0.15 %", "0.05", "0.15", True, True),
    ("0.05 to 0.15%", "0.05", "0.15", True, True),
    ("1 – 5 %", "1", "5", True, True),
    ("1500 ppm", "0.15", "0.15", True, True),
    ("800 mg/kg", "0.08", "0.08", True, True),
    ("0,12 %", "0.12", "0.12", True, True),
    ("2,5 - 5 %", "2.5", "5", True, True),
    (">= 10 - < 25 %", "10", "25", True, False),
    ("> 5 %", "5", "100", False, True),
])
def test_parse(text, low, high, lc, hc):
    q = parse(text)
    assert (q.low, q.high, q.low_closed, q.high_closed) == (D(low), D(high), lc, hc)


@pytest.mark.parametrize("text", ["1,500 ppm", "0.1", "about 2 %", "5 % - 2 %", "120 %", "1 % - 5 ppm", "< 5 - 10 %"])
def test_refuses_to_guess(text):
    with pytest.raises(QuantityError):
        parse(text)


@pytest.mark.parametrize("text,verdict", [
    ("<0.1 %", "below"), ("≤ 0.1 %", "cant_tell"), ("0.1 %", "above"), ("0.05 - 0.15 %", "cant_tell"),
    ("0.09 %", "below"), ("> 0.1 %", "above"), (">= 0.1 %", "above"), ("1000 ppm", "above"), ("999 ppm", "below"),
])
def test_threshold_at_point_one(text, verdict):
    assert compare(parse(text), D("0.1")) == verdict


def test_no_float_rounding():
    # 0.1 + 0.2 is not 0.3 in floating point; in Decimal it is.
    assert parse("0.1 %").low + parse("0.2 %").low == parse("0.3 %").low
