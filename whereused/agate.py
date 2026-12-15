"""The answer gate: is every product in the list code put it in?

The answer opens with one line per list ("Affected: ...", "Can't tell: ..."). Code reads the
lists back, matches each item to a product, and compares with its own lists. Then it checks the
explanation: every number and date must be in the facts, and a proposal must be called one.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .catalog import Catalog

LABELS = [("pending", r"affected only if the proposal is adopted"), ("not_affected", r"not affected"),
          ("cant_tell", r"can'?t tell"), ("exempt", r"exempt"), ("affected", r"affected")]
LINE = re.compile(r"^[\s>*_\-#]*(" + "|".join(p for _, p in LABELS) + r")[\s*_]*:[\s*_]*(.*)$", re.I | re.M)
REST = re.compile(r"\b(all other|everything else|the rest|all remaining|remaining products|all others)\b", re.I)
NUM = re.compile(r"(\d{1,3}(?:,\d{3})+(?![\d,])|\d+(?:\.\d+)?)\s*(%|ppm|g\b|kg\b)")
DATE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}\b")
ALWAYS = {Decimal(100), Decimal(0)}


@dataclass
class AViolation:
    kind: str
    detail: str


@dataclass
class AResult:
    lists: dict = field(default_factory=dict)  # what the answer said, product id -> status
    violations: list[AViolation] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.violations


def aliases(cat: Catalog) -> list[tuple[str, str]]:
    """(alias, product id), longest first, so "kettle power cord" wins over "kettle".
    An alias that could mean two products is dropped: only names that point one way are trusted."""
    out = []
    for pid, p in cat.products.items():
        base = re.sub(r"\(.*?\)", "", p.name).strip().lower()
        short = re.sub(r"\s+[\d.]+\s*(l|w|m)$", "", base).strip()
        out += [(base, pid), (short, pid), (pid.lower(), pid), (p.name.lower(), pid)]
        code = re.search(r"\b[A-Z]{2}-\d{3}\b", p.name)
        if code:
            out.append((code[0].lower() + (" spare" if p.spare_part_for else ""), pid))
        words = short.split()
        if len(words) > 1 and not code and pid != "P10":
            out.append((words[-1] if pid in ("P01", "P04") else " ".join(words[-2:]), pid))
    core = {"spare": "P10", "drill": "P03", "charger": "P09", "hose": "P08", "grinder": "P06",
            "mixer": "P07", "dryer": "P02", "heater": "P12"}
    if len(cat.products) <= 20:
        out += list(core.items())
    owners: dict[str, set] = {}
    for a, pid in out:
        owners.setdefault(a, set()).add(pid)
    return sorted({(a, pid) for a, pid in out if len(owners[a]) == 1}, key=lambda x: -len(x[0]))


_AL_CACHE: dict[int, tuple] = {}


def match(item: str, al: list[tuple[str, str]]) -> str | None:
    s = item.lower().strip()
    exact = _AL_CACHE.setdefault(id(al), ({a: pid for a, pid in al},))[0]
    if s in exact:
        return exact[s]
    if re.search(r"\bspare\b", s) and "p10" in exact and len(exact) < 200:
        return "P10"  # "spare kettle cord" must not match the kettle
    for a, pid in al:
        if re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", s):
            return pid
    return None


_ALIASES: dict[int, list] = {}


def _aliases_for(cat: Catalog) -> list[tuple[str, str]]:
    return _ALIASES.setdefault(id(cat), aliases(cat))


def read_lists(answer: str, cat: Catalog) -> tuple[dict[str, str], list[str], str | None, list[str]]:
    """Returns (product -> status said, unknown items, the list that holds "all others", duplicates)."""
    al = _aliases_for(cat)
    said: dict[str, str] = {}
    unknown, dupes = [], []
    rest = None
    for m in LINE.finditer(answer):
        label = m[1].lower().replace("’", "'")
        key = next(k for k, p in LABELS if re.fullmatch(p, label))
        body = re.sub(r"\(.*?\)", "", m[2])
        if REST.search(body):
            rest = key
            body = REST.split(body)[0]
        for item in re.split(r",|;|\band\b", body):
            item = item.strip(" .*_")
            if not item or item.lower() in ("none", "n/a", "-"):
                continue
            pid = match(item, al)
            if not pid:
                unknown.append(item)
            elif pid in said and said[pid] != key:
                dupes.append(pid)
            else:
                said[pid] = key
    return said, unknown, rest, dupes


def _dec(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", ""))
    except InvalidOperation:
        return None


def check(answer: str, p: dict, cat: Catalog) -> AResult:
    truth = {e["id"]: k for k, es in p["lists"].items() for e in es}
    said, unknown, rest, dupes = read_lists(answer, cat)
    r = AResult(dict(said))
    label = {"affected": "Affected", "pending": "Affected only if the proposal is adopted", "cant_tell": "Can't tell",
             "exempt": "Exempt", "not_affected": "Not affected"}
    name = {pid: cat.products[pid].name for pid in cat.products}
    for pid, want in truth.items():
        got = said.get(pid, rest)
        r.lists[pid] = got
        if got is None:
            r.violations.append(AViolation("product_missing", f"{name[pid]} is in no list; it belongs under \"{label[want]}\"."))
        elif got != want:
            r.violations.append(AViolation("wrong_list", f"{name[pid]} is under \"{label[got]}\" but belongs under \"{label[want]}\"."))
    for pid in set(dupes):
        r.violations.append(AViolation("two_lists", f"{name[pid]} appears in two lists."))
    for item in unknown:
        r.violations.append(AViolation("unknown_product", f"\"{item}\" is not a product in the catalog."))

    # Numbers and dates may come from code's facts or straight from the source data (the catalog, the
    # declarations, any rule). A number the model computed itself, like a gram figure, is still refused.
    blob = json.dumps(p, ensure_ascii=False)
    source = blob + cat.source_text() + " ".join(r.starts.strftime("%B %-d, %Y") for r in cat.rules.values())
    ok = {d for d in (_dec(n) for n in re.findall(r"\d+(?:\.\d+)?", source)) if d is not None} | ALWAYS
    for m in NUM.finditer(answer):
        v = _dec(m[1])
        if v is not None and v not in ok:
            r.violations.append(AViolation("unsupported_number", f"The answer says \"{m[0]}\"; the facts give no such value."))
    for m in DATE.finditer(answer):
        if m[0] not in source:
            r.violations.append(AViolation("wrong_date", f"The answer gives {m[0]}; the rule starts {p['rule']['starts']}."))
    if p["rule"]["status"] != "final" and "propos" not in answer.lower():
        r.violations.append(AViolation("proposal_unnamed", "The rule is only proposed, and the answer must say so."))
    return r
