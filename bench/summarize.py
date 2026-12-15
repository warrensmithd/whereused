"""Summarize a results file: python bench/summarize.py bench/results-<date>.json"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from whereused.catalog import load  # noqa: E402

LABEL = {"affected": "Affected", "pending": "Pending", "cant_tell": "Can't tell", "exempt": "Exempt",
         "not_affected": "Not affected", None: "(missing)"}


def main(path: str) -> None:
    data = json.loads(Path(path).read_text())
    cat = load(str((Path(path).resolve().parent.parent / data["data"]).resolve())) if data.get("data", "data") != "data" else load()
    rs = [r for r in data["results"] if "error" not in r and "final" in r]
    print(f"# Whereused benchmark: {data['provider']} {data.get('model') or ''}\n")
    print("| Setup | Products in the right list | Answers with a miss |\n| --- | --- | --- |")
    for mode, key, label in [("pipeline", "first_draft", "Pipeline, model's first draft"),
                             ("pipeline", "final", "Pipeline, gated (final answer)"), ("raw", "final", "Raw: model works it out")]:
        xs = [r[key] for r in rs if r["mode"] == mode and key in r]
        if xs:
            total = sum(len(x["per_product"]) for x in xs)
            missed = sum(len(x["missed"]) for x in xs)
            print(f"| {label} | {sum(x['right'] for x in xs)} of {total} | {sum(bool(x['missed']) for x in xs)} of {len(xs)} ({missed} products missed) |")
    raw = [r for r in rs if r["mode"] == "raw"]
    if raw and len(cat.products) > 20:
        print("\n## Raw errors by trap\n")
        c = Counter()
        for r in raw:
            for pid, v in r["final"]["per_product"].items():
                if v["said"] != v["truth"]:
                    c[(r["question"], LABEL[v["truth"]], LABEL[v["said"]])] += 1
        for (q, t, s_), n in sorted(c.items()):
            print(f"- {q}: truth {t}, said {s_}: {n}")
        raw = []
    if raw:
        print("\n## Raw, product by product (what it said, each run)\n")
        by = defaultdict(lambda: defaultdict(list))
        for r in raw:
            for pid, v in r["final"]["per_product"].items():
                by[r["question"]][pid].append(v)
        for q in sorted(by):
            print(f"\n### {q}\n\n| Product | Truth | Raw said |\n| --- | --- | --- |")
            for pid, vs in sorted(by[q].items()):
                said = ", ".join(LABEL[v["said"]] for v in vs)
                flag = "" if all(v["said"] == v["truth"] for v in vs) else " **x**"
                print(f"| {cat.products[pid].name} | {LABEL[vs[0]['truth']]} | {said}{flag} |")
        kinds = Counter(v["kind"] for r in raw for v in r["final"]["violations"])
        print(f"\nGate findings on raw answers: {dict(kinds)}")
    cut = [r for r in rs if r.get("call", {}).get("stop_reason") not in (None, "end_turn")]
    if cut:
        print(f"\n{len(cut)} answers were cut off before they finished: "
              + ", ".join(f"run {r['run']} {r['question']} {r['mode']} ({r['call']['stop_reason']})" for r in cut))
    pipe = [r for r in rs if r["mode"] == "pipeline"]
    if pipe:
        print(f"\nPipeline outcome: {dict(Counter(r['source'] for r in pipe))}; rule picked right: "
              f"{sum(r['parsed_rule'] == r['rule'] for r in pipe)} of {len(pipe)}")
    errs = [r for r in data["results"] if "error" in r]
    if errs:
        print(f"\n{len(errs)} errors: {[e['error'][:80] for e in errs[:3]]}")


if __name__ == "__main__":
    main(sys.argv[1])
