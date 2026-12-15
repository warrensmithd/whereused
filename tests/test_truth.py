"""Code must reproduce the hand-written answer key for every product under every rule."""
import pytest
import yaml

from whereused.catalog import DATA, load
from whereused.compute import impact

TRUTH = yaml.safe_load((DATA / "truth.yaml").read_text())
CAT = load()
CASES = [(r, p) for r in TRUTH for p in CAT.products]


def expected(rule, product):
    t = TRUTH[rule]
    return t[product]["status"] if product in t else t.get("default")


@pytest.mark.parametrize("rule,product", CASES)
def test_answer_key(rule, product):
    assert impact(product, rule, CAT).status == expected(rule, product)


def test_every_rule_and_product_has_an_answer():
    assert all(expected(r, p) for r, p in CASES)
