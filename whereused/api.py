"""The demo's handlers in plain Python. The claude.ai artifact runs this under Pyodide;
web/dev_server.py serves it locally. Requests and responses are plain dicts."""
from __future__ import annotations

from dataclasses import replace

import yaml

from . import pipeline
from .catalog import fmt_date, DATA, Catalog, load
from .compute import where_used

QUESTIONS = yaml.safe_load((DATA.parent / "bench" / "questions.yaml").read_text()) if (DATA.parent / "bench" / "questions.yaml").exists() else []
MAX_ROWS = 12


class ApiError(Exception):
    """A bad request; the message is safe to show."""


def config(provider: str) -> dict:
    cat = load()
    return {
        "provider": provider,
        "questions": [{"id": q["id"], "rule": q["rule"], "text": q["text"]} for q in QUESTIONS],
        "rules": [{"id": r.id, "name": r.name, "status": r.status, "starts": fmt_date(r.starts),
                   "limit": r.limit_text, "text": r.text} for r in cat.rules.values()],
        "materials": [{"id": m.id, "name": m.name, "supplier": m.supplier, "declaration": m.declaration,
                       "rows": [list(r) for r in m.rows]} for m in cat.materials.values()],
        "products": [{"id": p.id, "name": p.name} for p in cat.products.values()],
        "simulations": pipeline.SIMULATIONS,
    }


def with_edits(cat: Catalog, edits: dict | None) -> Catalog:
    """Replace a material's declaration with the visitor's rows. Nothing is stored."""
    if not edits:
        return cat
    mats = dict(cat.materials)
    for mid, rows in edits.items():
        if mid not in mats:
            raise ApiError(f"No material {mid}.")
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            raise ApiError(f"Give at most {MAX_ROWS} rows for {mid}.")
        clean = []
        for r in rows:
            if not (isinstance(r, list) and len(r) == 3) or any(len(str(x)) > 80 for x in r):
                raise ApiError("Each row needs a substance, a CAS number and a concentration.")
            if all(str(x).strip() for x in r):
                clean.append(tuple(str(x).strip() for x in r))
        mats[mid] = replace(mats[mid], rows=tuple(clean), declaration="full" if clean else mats[mid].declaration)
    return Catalog(mats, cat.parts, cat.products, cat.rules, cat.directory)


def _out(r: pipeline.Result, cat: Catalog, provider: str) -> dict:
    out = r.to_dict()
    out["provider"] = provider
    if r.rule:
        out["impacts"] = [i.to_dict() for i in where_used(r.rule, cat)]
    return out


def _check(body: dict) -> tuple[str, Catalog, str | None]:
    q = str(body.get("question", "")).strip()
    if not q or len(q) > 400:
        raise ApiError("Ask a question of up to 400 characters.")
    sim = body.get("simulate") or None
    if sim and sim not in pipeline.SIMULATIONS:
        raise ApiError("Unknown mistake.")
    return q, with_edits(load(), body.get("edits")), sim


def run(body: dict, llm) -> dict:
    q, cat, sim = _check(body)
    return _out(pipeline.run(q, llm, sim, cat), cat, llm.name)


async def run_async(body: dict, complete, provider: str) -> dict:
    q, cat, sim = _check(body)
    return _out(await pipeline.run_async(q, complete, sim, cat), cat, provider)
