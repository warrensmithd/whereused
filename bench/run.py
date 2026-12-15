"""Benchmark: a real model on three questions, two ways.

    python bench/run.py --runs 3
    python bench/summarize.py bench/results-<date>.json

pipeline: the model picks the rule, code builds the lists, the model explains, the gate checks.
raw:      the model gets the rule texts, the catalog and the declarations, and makes the lists itself.
Both answers are read back by the same gate and scored product by product against code's lists.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from whereused import agate, pipeline  # noqa: E402
from whereused.catalog import load  # noqa: E402
from whereused.llm import get_llm  # noqa: E402

QUESTIONS = yaml.safe_load((ROOT / "bench" / "questions.yaml").read_text())
CAT = load()


def use_catalog(directory: str | None) -> None:
    global CAT
    CAT = load(str(Path(directory).resolve())) if directory else load()


def score(answer: str, rule: str) -> dict:
    p = pipeline.packet(rule, CAT)
    g = agate.check(answer, p, CAT)
    truth = {e["id"]: k for k, es in p["lists"].items() for e in es}
    per = {pid: {"truth": t, "said": g.lists.get(pid)} for pid, t in truth.items()}
    return {"per_product": per, "violations": [vars(v) for v in g.violations],
            "right": sum(v["truth"] == v["said"] for v in per.values()),
            "missed": sorted(pid for pid, v in per.items() if v["truth"] in ("affected", "pending", "cant_tell")
                             and v["said"] in (None, "not_affected", "exempt"))}


def run_pipeline(q: dict, llm) -> dict:
    t0 = time.perf_counter()
    r = pipeline.run(q["text"], llm, cat=CAT)
    out = {"question": q["id"], "mode": "pipeline", "rule": q["rule"], "parsed_rule": r.rule, "source": r.source,
           "call": dict(getattr(llm, "last", {})),
           "answer": r.answer, "result": r.to_dict(), "s": round(time.perf_counter() - t0, 1)}
    if r.rule == q["rule"]:
        out["final"] = score(r.answer, q["rule"])
        out["first_draft"] = score(r.attempts[0].text, q["rule"])
    return out


def run_raw(q: dict, llm) -> dict:
    t0 = time.perf_counter()
    answer = llm.complete(pipeline.RAW_SYSTEM, pipeline.raw_prompt(q["text"], CAT))
    return {"question": q["id"], "mode": "raw", "rule": q["rule"], "answer": answer, "final": score(answer, q["rule"]),
            "call": dict(getattr(llm, "last", {})), "s": round(time.perf_counter() - t0, 1)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--provider")
    ap.add_argument("--mode", choices=["both", "pipeline", "raw"], default="both")
    ap.add_argument("--out")
    ap.add_argument("--data", help="a catalog folder, such as bench/large from bench/scale.py")
    a = ap.parse_args()
    use_catalog(a.data)
    llm = get_llm(a.provider)
    if llm.name == "mock":
        print("WARNING: provider is mock. The mock is always right, so these results measure nothing.\n"
              "Set WHEREUSED_PROVIDER=anthropic and ANTHROPIC_API_KEY to benchmark a real model.", flush=True)
    else:
        print(f"Provider: {llm.name} ({getattr(llm, 'model', '')})", flush=True)
    suffix = f"-{len(CAT.products)}" if a.data else ""
    out = Path(a.out or ROOT / "bench" / f"results-{date.today().isoformat()}{suffix}.json")
    modes = ["pipeline", "raw"] if a.mode == "both" else [a.mode]
    results, failures = [], 0
    for run in range(1, a.runs + 1):
        for q in QUESTIONS:
            for m in modes:
                try:
                    res = run_pipeline(q, llm) if m == "pipeline" else run_raw(q, llm)
                except Exception as e:
                    cause = e.__cause__ or e.__context__
                    res = {"question": q["id"], "mode": m, "error": repr(e) + (f" caused by {cause!r}" if cause else "")}
                res["run"] = run
                results.append(res)
                if "error" in res:
                    failures += 1
                    print(f"run {run} {q['id']} {m:8} ERROR {res['error']}", flush=True)
                    if failures >= 3 and len(results) == failures:
                        print("Stopping: the first three calls all failed. Fix the error above first.")
                        sys.exit(1)
                    continue
                f = res.get("final")
                tag = f"{f['right']}/{len(f['per_product'])} right, missed {len(f['missed'])}" if f else f"rule {res.get('parsed_rule')}"
                stop = res.get("call", {}).get("stop_reason")
                if stop and stop != "end_turn":
                    tag += f"  CUT OFF ({stop})"
                print(f"run {run} {q['id']} {m:8} {tag}", flush=True)
                out.write_text(json.dumps({"provider": llm.name, "model": getattr(llm, "model", None), "data": a.data or "data", "products": len(CAT.products),
                                           "results": results}, indent=1, ensure_ascii=False))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
