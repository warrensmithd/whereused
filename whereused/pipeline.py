"""Question to answer: the model picks the rule, code builds the lists, the model explains, code checks.

1. The model turns the question into {"rule": id}, choosing only from rules that exist.
2. Code works out every product's status (compute.py).
3. The model explains, in a fixed format: one line per list, then a short explanation.
4. The gate (agate.py) checks every product is in the right list; one repair; then code's own words.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import agate
from .catalog import Catalog, load
from .compute import where_used
from .llm import LLM, get_llm

LISTS = [("affected", "Affected"), ("pending", "Affected only if the proposal is adopted"),
         ("cant_tell", "Can't tell"), ("exempt", "Exempt"), ("not_affected", "Not affected")]

PARSE_SYSTEM = """You route a compliance question to one rule. Reply with JSON only: {"rule": "<id>"}.
Choose from the rules listed. If none fits, reply {"rule": null}."""

EXPLAIN_SYSTEM = """You explain, to a compliance analyst, which products a rule affects. Use only the facts in <facts>.
Format:
- First, one line per list that has products, in this order and with exactly these labels:
  Affected: / Affected only if the proposal is adopted: / Can't tell: / Exempt: / Not affected:
  followed by the product names, separated by commas. Every product goes in exactly one list.
  For the "Not affected:" list only, you may write "all other products" instead of naming them.
- Then a blank line and at most five sentences: why the affected products are affected (name the part),
  what is missing for each "can't tell", and when the rule starts.
Rules: copy every number exactly as given; never compute a new one. Never move a product between lists.
If the rule is proposed, say so."""

RAW_SYSTEM = EXPLAIN_SYSTEM.replace("Use only the facts in <facts>.",
                                    "Work it out from the rule, the catalog and the material declarations given.").replace(
    "copy every number exactly as given; never compute a new one.", "show the numbers you rely on.")


def rule_menu(cat: Catalog) -> str:
    return "\n".join(f"- {r.id}: {r.name} ({r.status}). {r.text}" for r in cat.rules.values())


def packet(rule_id: str, cat: Catalog | None = None) -> dict:
    cat = cat or load()
    r = cat.rules[rule_id]
    out = {"rule": {"id": r.id, "name": r.name, "status": r.status, "starts": r.starts.strftime("%B %-d, %Y"),
                    "limit": r.limit_text, "applies_to": "each packaging component" if r.scope == "packaging" else "each component",
                    "substances": [n for n, _ in r.substances], "sum_of_substances": not r.each, "text": r.text},
           "lists": {k: [] for k, _ in LISTS}}
    for i in where_used(rule_id, cat):
        entry = {"product": i.name, "id": i.product, "why": i.reason}
        if i.whole_product and i.status == "affected":
            entry["share_of_whole_product_for_contrast"] = i.whole_product
        out["lists"][i.status].append(entry)
    return out


def render_facts(p: dict) -> str:
    """Code's own answer: plain, always right. Also the fallback and the mock's explanation."""
    lines = []
    for key, label in LISTS:
        names = [e["product"] for e in p["lists"][key]]
        if names:
            lines.append(f"{label}: {', '.join(names)}")
    r = p["rule"]
    lead = f"The {r['name']} is {'only proposed' if r['status'] != 'final' else 'final'} and starts {r['starts']}."
    why = [f"{e['product']}: {e['why']}" for k in ("affected", "pending", "cant_tell", "exempt") for e in p["lists"][k]]
    return "\n".join(lines) + "\n\n" + " ".join([lead, *why])


SIMULATIONS = {
    "dilute": "Divides by the whole product, so the kettle drops out",
    "stop_early": "Stops two levels down, so the fan heater drops out",
    "first_only": "Names only the first product on the shared harness",
    "law": "Treats the proposal as law",
    "tidy": "Moves every can't tell into not affected",
}


def simulate(kind: str, p: dict) -> str:
    q = json.loads(json.dumps(p))
    L = q["lists"]

    def move(pid, src, dst):
        for e in list(L[src]):
            if e["id"] == pid:
                L[src].remove(e)
                L[dst].append(e)
    if kind == "dilute":
        move("P01", "affected", "not_affected")
    elif kind == "stop_early":
        move("P12", "affected", "not_affected")
    elif kind == "first_only":
        for pid in ("P02", "P07", "P11", "P12"):
            move(pid, "affected", "not_affected")
    elif kind == "law":
        for e in list(L["pending"]):
            move(e["id"], "pending", "affected")
        for es in L.values():
            for e in es:
                e["why"] = e["why"].replace("Only if the proposal is adopted: ", "")
        q["rule"]["status"] = "final"
    elif kind == "tidy":
        for e in list(L["cant_tell"]):
            move(e["id"], "cant_tell", "not_affected")
    return render_facts(q)


@dataclass
class Attempt:
    text: str
    violations: list


@dataclass
class Result:
    question: str
    rule: str | None
    packet: dict | None
    answer: str
    source: str  # model, repair, facts, or no_rule
    attempts: list[Attempt] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"question": self.question, "rule": self.rule, "facts": self.packet, "answer": self.answer,
                "source": self.source,
                "attempts": [{"text": a.text, "violations": [vars(v) for v in a.violations]} for a in self.attempts]}


def parse_rule(raw: str, cat: Catalog) -> str | None:
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        rid = json.loads(m[0]).get("rule") if m else None
    except json.JSONDecodeError:
        return None
    return rid if rid in cat.rules else None


def flow(question: str, cat: Catalog, simulate_kind: str | None = None):
    """Generator: yields (system, user) for each model call; returns a Result."""
    raw = yield PARSE_SYSTEM, f"Rules:\n{rule_menu(cat)}\n\nQuestion: {question}"
    rid = parse_rule(raw, cat)
    if not rid:
        return Result(question, None, None, "No rule in the catalog matches that question. Name the rule or the substance.",
                      "no_rule")
    p = packet(rid, cat)
    user = f"Question: {question}\n\n<facts>{json.dumps(p, ensure_ascii=False)}</facts>"
    first = simulate(simulate_kind, p) if simulate_kind else (yield EXPLAIN_SYSTEM, user)
    res = agate.check(first, p, cat)
    attempts = [Attempt(first, res.violations)]
    if res.passed:
        return Result(question, rid, p, first, "model", attempts)
    feedback = "\n".join(f"- {v.detail}" for v in res.violations)
    second = yield EXPLAIN_SYSTEM, f"{user}\n\nYour last answer was rejected:\n{feedback}\nAnswer again, fixing every point."
    res2 = agate.check(second, p, cat)
    attempts.append(Attempt(second, res2.violations))
    if res2.passed:
        return Result(question, rid, p, second, "repair", attempts)
    return Result(question, rid, p, render_facts(p), "facts", attempts)


def drive(gen, complete):
    try:
        req = next(gen)
        while True:
            req = gen.send(complete(*req))
    except StopIteration as done:
        return done.value


def run(question: str, llm: LLM | None = None, simulate_kind: str | None = None, cat: Catalog | None = None) -> Result:
    return drive(flow(question, cat or load(), simulate_kind), (llm or get_llm()).complete)


async def run_async(question: str, complete, simulate_kind: str | None = None, cat: Catalog | None = None) -> Result:
    gen = flow(question, cat or load(), simulate_kind)
    try:
        req = next(gen)
        while True:
            req = gen.send(await complete(*req))
    except StopIteration as done:
        return done.value


def raw_prompt(question: str, cat: Catalog | None = None) -> str:
    """Everything a person would have: the rule texts, the catalog and the declarations, as printed."""
    cat = cat or load()
    return (f"Question: {question}\n\n<rules>\n{rule_menu(cat)}\n</rules>\n\n"
            f"<catalog>\n{(cat.directory / 'catalog.yaml').read_text()}\n</catalog>\n\n"
            f"<declarations>\n{(cat.directory / 'materials.yaml').read_text()}\n</declarations>")
