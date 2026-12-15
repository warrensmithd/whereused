"""Re-grade recorded answers with the current gate. No model calls.

    python bench/rescore.py bench/results-<date>.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402


def main(path: str) -> None:
    data = json.loads(Path(path).read_text())
    if data.get("data", "data") != "data":
        run.use_catalog(str(Path(__file__).resolve().parent.parent / data["data"]))
    before = after = 0
    for r in data["results"]:
        if "final" not in r:
            continue
        before += len(r["final"]["violations"])
        r["final"] = run.score(r["answer"], r["rule"])
        after += len(r["final"]["violations"])
        if "first_draft" in r:
            r["first_draft"] = run.score(r["result"]["attempts"][0]["text"], r["rule"])
    out = Path(path).with_name(Path(path).stem + "-rescored.json")
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    print(f"gate findings: {before} before, {after} now; wrote {out}")


if __name__ == "__main__":
    main(sys.argv[1])
