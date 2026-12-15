import asyncio

from whereused import api
from whereused.llm import MockLLM

M = MockLLM()
Q1 = "Which of our products are hit by the new phthalate restriction, and from when?"


def test_config_and_run():
    c = api.config("mock")
    assert len(c["questions"]) == 3 and len(c["materials"]) == 13
    r = api.run({"question": Q1}, M)
    assert r["rule"] == "R1" and r["source"] == "model" and len(r["impacts"]) == 12


def test_editing_a_declaration_changes_the_lists():
    rows = [["PVC resin", "9002-86-2", "60 - 70 %"], ["DEHP", "117-81-7", "0.05 %"]]
    r = api.run({"question": Q1, "edits": {"M01": rows}}, M)
    assert not [i for i in r["impacts"] if i["status"] == "affected"]  # the kettle, dryer, mixer, toaster, heater and charger all leave


def test_async_matches_sync():
    async def complete(s, u):
        return M.complete(s, u)
    a = api.run({"question": Q1, "simulate": "dilute"}, M)
    b = asyncio.run(api.run_async({"question": Q1, "simulate": "dilute"}, complete, "mock"))
    assert a["answer"] == b["answer"] and a["source"] == b["source"] == "repair"


def test_bad_requests():
    import pytest
    for body in ({"question": ""}, {"question": Q1, "simulate": "nope"}, {"question": Q1, "edits": {"M99": []}}):
        with pytest.raises(api.ApiError):
            api.run(body, M)
