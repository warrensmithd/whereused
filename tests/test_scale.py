"""The 500-product catalog: core products keep their answers, and the gate still reads every list."""
from pathlib import Path

import pytest

from whereused import agate, pipeline
from whereused.catalog import load
from whereused.compute import impact

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def large(tmp_path_factory):
    import importlib.util
    spec = importlib.util.spec_from_file_location("scale", ROOT / "bench" / "scale.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return load(str(m.build(500, out=tmp_path_factory.mktemp("large"))))


def test_core_answers_unchanged(large):
    small = load()
    for rule in small.rules:
        for pid in small.products:
            assert impact(pid, rule, large).status == impact(pid, rule, small).status


@pytest.mark.parametrize("rule", ["R1", "R2", "R3"])
def test_gate_reads_500_names(large, rule):
    p = pipeline.packet(rule, large)
    assert agate.check(pipeline.render_facts(p), p, large).passed


def test_gate_catches_a_dropped_product_among_500(large):
    p = pipeline.packet("R1", large)
    assert {v.kind for v in agate.check(pipeline.simulate("first_only", p), p, large).violations} == {"wrong_list"}
