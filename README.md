# Whereused

A rule changes. Which of our products does it hit, and from when?

Code walks the bill of materials from every material up to every finished product, works out each component's concentration by mass, and sorts products into **affected**, **not affected**, **can't tell** (with the missing data named) and **exempt**. A model takes the question in plain English and explains the answer; it never makes the list.

Everything is synthetic: a fictional appliance maker, 12 products, 30 parts, 13 materials and 3 fictional rules. Substances and CAS numbers are real. Nothing here is regulatory advice.

## The traps (`data/truth.yaml`)

| Product | Rule | Trap | Answer |
| --- | --- | --- | --- |
| Kettle | Phthalates | DEHP is 0.2% of the power cord, about 0.01% of the kettle; the limit is per component | Affected |
| Hair dryer, mixer, toaster, fan heater | Phthalates | One shared harness | Affected, all five with the kettle |
| Fan heater | Phthalates | Four levels deep | Affected |
| Drill kit | Phthalates | Grip material has no declaration | Can't tell |
| Desk lamp | Phthalates | "≤ 0.1 %" jacket | Can't tell |
| Extension cord | Phthalates | Approved alternate jacket: one PVC, one TPE | Can't tell |
| Coffee grinder | Phthalates | Old revision used the harness; current doesn't | Not affected |
| Phone charger | Phthalates | Mass recorded in kg; exactly 0.1% | Affected |
| Kettle spare cord | Phthalates | Spare part for a product already sold | Exempt |
| Drill kit, charger | Packaging metals | Each metal under 100 ppm; the sum is 105 | Affected |
| Garden hose | Proposed DBP amendment | A proposal, not law | Pending |

## Status

- [x] Catalog, rules and answer key
- [x] Code: where-used walk, unit handling, per-component interval roll-up, alternates, revisions, exemptions
- [x] Question to rule, fixed-format answer, and the answer gate (`whereused/pipeline.py`, `whereused/agate.py`)
- [x] Benchmark runner (`bench/`). First real run, 12 products: gated 108 of 108; raw 78 of 108 with no missed products (`bench/results-2026-12-15*.json`)
- [x] Large catalog run, 500 products (`bench/results-v3-500.json`): gated 4,500 of 4,500; raw 4,326 of 4,500, no product missed, every error a scope or label mismatch
- [x] Browser demo: [Whereused on claude.ai](https://claude.ai/artifact/7Xj5uGnroZKvreET3MuTCg). `python web/build_artifact.py` bundles it with Pyodide; `python web/dev_server.py` serves it locally with the mock

```
pip install -e ".[dev]"
pytest
```

## Benchmark with a real model

In a fresh virtual environment, one line at a time:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,anthropic]"
cp .env.example .env
open -e .env
```

Paste your key after `ANTHROPIC_API_KEY=`, save, then:

```
set -a && source .env && set +a
python bench/check_key.py
python bench/run.py --runs 3
python bench/summarize.py bench/results-2026-12-15.json
```

## License

MIT. See [LICENSE](LICENSE).
