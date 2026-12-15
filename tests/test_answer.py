import pytest

from whereused import agate, pipeline
from whereused.catalog import load

CAT = load()
Q1 = "Which of our products are hit by the new phthalate restriction?"
Q2 = "Do any of our products fail the packaging heavy metals limit?"
Q3 = "If the DBP amendment goes through, which products would be affected?"


@pytest.mark.parametrize("q,rule", [(Q1, "R1"), (Q2, "R2"), (Q3, "R3")])
def test_mock_end_to_end_passes_first_time(q, rule):
    r = pipeline.run(q)
    assert r.rule == rule and r.source == "model"


@pytest.mark.parametrize("kind,q,fires", [
    ("dilute", Q1, "wrong_list"), ("stop_early", Q1, "wrong_list"), ("first_only", Q1, "wrong_list"),
    ("law", Q3, "wrong_list"), ("tidy", Q1, "wrong_list"),
])
def test_simulated_mistakes_are_caught_and_repaired(kind, q, fires):
    r = pipeline.run(q, simulate_kind=kind)
    assert fires in {v.kind for v in r.attempts[0].violations} and r.source == "repair"


def test_law_also_fails_to_say_proposed():
    r = pipeline.run(Q3, simulate_kind="law")
    assert "proposal_unnamed" in {v.kind for v in r.attempts[0].violations}


def test_natural_phrasing_is_read():
    p = pipeline.packet("R1", CAT)
    a = ("**Affected:** Kettle, hair dryer, hand mixer, the phone charger, toaster and the fan heater\n"
         "Can't tell: drill kit; desk lamp; extension cord\n"
         "Exempt: spare kettle cord\n"
         "Not affected: all other products\n\n"
         "The shared power cord is 0.2% DEHP, over the 0.1% limit, from July 1, 2027.")
    assert agate.check(a, p, CAT).passed


def test_spare_cord_is_not_the_kettle():
    said, *_ = agate.read_lists("Affected: Kettle power cord (spare part)", CAT)
    assert said == {"P10": "affected"}


def test_missing_and_unknown_products_are_named():
    p = pipeline.packet("R2", CAT)
    r = agate.check("Affected: Cordless drill kit, Blender\n\nFrom January 1, 2026.", p, CAT)
    kinds = [v.kind for v in r.violations]
    assert "unknown_product" in kinds and kinds.count("product_missing") == 11  # charger and 10 not-affected


def test_whole_product_dilution_number_is_allowed_for_contrast_only():
    p = pipeline.packet("R1", CAT)
    a = pipeline.render_facts(p) + " The kettle's cord is 0.2%, though DEHP is about 0.0099% of the whole kettle."
    assert agate.check(a, p, CAT).passed
    assert "unsupported_number" in {v.kind for v in agate.check(a.replace("0.0099%", "0.01%"), p, CAT).violations}


def test_wrong_date_is_caught_but_other_rule_dates_are_fine():
    p = pipeline.packet("R1", CAT)
    assert "wrong_date" in {v.kind for v in agate.check(pipeline.render_facts(p) + " It starts July 1, 2026.", p, CAT).violations}


def test_unknown_rule_question_gets_no_list():
    class Nope:
        name = "x"
        def complete(self, s, u):
            return '{"rule": "R9"}'
    assert pipeline.run("What about lead in paint?", Nope()).source == "no_rule"


def test_source_numbers_allowed_computed_ones_refused():
    # From the first real raw run: the model cited declaration figures (fine) and its own arithmetic (refused).
    p = pipeline.packet("R1", CAT)
    base = pipeline.render_facts(p)
    assert agate.check(base + " The cord has 40 g of a compound with 0.5% DEHP. The amendment would start January 1, 2028.", p, CAT).passed
    assert "unsupported_number" in {v.kind for v in agate.check(base + " That is 0.06 g of DEHP.", p, CAT).violations}


def test_cut_off_list_counts_every_unnamed_product_as_missing():
    # From the 500-product run: an answer that stopped at "Can't tell:" left those products in no list.
    p = pipeline.packet("R1", CAT)
    cut = pipeline.render_facts(p).split("Can't tell:")[0] + "Can't tell:"
    kinds = [v.kind for v in agate.check(cut, p, CAT).violations]
    assert kinds.count("product_missing") == 6  # 3 can't tell, 1 exempt, 2 not affected
