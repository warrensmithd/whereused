from decimal import Decimal as D

import pytest

from whereused.catalog import CatalogError, _use, load
from whereused.compute import impact, where_used

CAT = load()


def test_dilution_is_not_the_test():
    i = impact("P01", "R1", CAT)
    assert i.status == "affected"
    assert i.whole_product == "about 0.0099%"  # what dividing by the whole kettle would give: far under 0.1%
    assert i.findings[0].path == ["P01", "H1", "CORD-A"]


def test_four_levels_deep():
    hit = [f for f in impact("P12", "R1", CAT).findings if f.status == "above"]
    assert hit[0].path == ["P12", "HM1", "CB1", "H1", "CORD-A"]


def test_shared_harness_hits_five_current_products():
    hit = [i.product for i in where_used("R1", CAT) if i.status == "affected" and any("H1" in f.path for f in i.findings)]
    assert hit == ["P01", "P02", "P07", "P11", "P12"]


def test_old_revision_is_ignored():
    i = impact("P06", "R1", CAT)
    assert not any("H1" in f.path for f in i.findings) and "A" in CAT.products["P06"].old_revisions


def test_kilograms_are_converted_and_the_limit_is_inclusive():
    assert _use(["M01", 0.012, "kg"]).grams == D(12)
    f = impact("P09", "R1", CAT).findings[0]
    assert f.concentration == "0.1%" and f.status == "above"


def test_unknown_unit_is_refused():
    with pytest.raises(CatalogError):
        _use(["M01", 12, "oz"])


def test_sum_of_metals_not_each():
    f = impact("P03", "R2", CAT).findings[0]
    assert f.concentration == "105 ppm" and f.status == "above"


def test_alternates_disagree_so_cant_tell_naming_both():
    i = impact("P05", "R1", CAT)
    assert i.status == "cant_tell" and "PVC" in i.reason and "TPE" in i.reason


def test_proposal_is_pending_not_affected():
    i = impact("P08", "R3", CAT)
    assert i.status == "pending" and i.reason.startswith("Only if the proposal is adopted")
    assert impact("P08", "R1", CAT).status == "not_affected"  # its DEHP is "<0.1 %"


def test_missing_declaration_names_the_supplier():
    i = impact("P03", "R1", CAT)
    assert i.status == "cant_tell" and "Sample Supplier 19" in i.reason
