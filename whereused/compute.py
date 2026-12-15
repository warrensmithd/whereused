"""Which products does a rule hit? Code walks the bill of materials and does the arithmetic.

For every component (a part made of materials) code works out the rule's substance concentration
by mass: the sum of mass x concentration over the component's materials, divided by the
component's mass. Each concentration is an exact interval, so the result is one too, and a
range that straddles the limit stays "can't tell" all the way up to the product.

A product is affected if any component in its current bill of materials is at or over the limit;
can't tell if none is but one can't be decided; otherwise not affected. Alternates: if the parts
that may ship disagree, the product is can't tell, and both are named.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal

from .catalog import Catalog, Child, Part, Rule, load
from .quantity import Quantity, QuantityError, compare, parse, pct

ZERO = Quantity(Decimal(0), Decimal(0))
PPM = Decimal("0.0001")


def show(q: Quantity, rule: Rule, approx: bool = False) -> str:
    """An interval in the rule's own unit. Exact unless `approx`, which rounds for display only."""
    ppm = rule.limit_text.endswith("ppm")
    def one(v: Decimal) -> str:
        v = v / PPM if ppm else v
        if approx and v != 0:
            v = Decimal(f"{v:.2g}") if v < 1 else v.quantize(Decimal("0.01"))
        return f"{pct(v)}{' ppm' if ppm else '%'}"
    if q.exact:
        s = one(q.low)
    elif q.low == 0 and q.low_closed:
        s = f"{'≤' if q.high_closed else '<'} {one(q.high)}"
    else:
        s = f"{one(q.low)} to {one(q.high)}"
    return ("about " if approx and q.exact else "") + s


@dataclass
class Finding:
    path: list[str]          # product, then each part down to the component
    component: str
    component_name: str
    status: str              # above | below | cant_tell
    concentration: str | None
    reason: str
    alternate_of: str | None = None


@dataclass
class Impact:
    product: str
    name: str
    status: str              # affected | not_affected | cant_tell | exempt | pending
    reason: str
    findings: list[Finding] = field(default_factory=list)
    whole_product: str | None = None  # the substance as a share of the whole product, for contrast

    def to_dict(self) -> dict:
        return asdict(self)


def _sum(qs: list[tuple[Decimal, Quantity]]) -> Quantity:
    """Mass-weighted average of intervals. An open end anywhere makes that end of the sum open."""
    total = sum(m for m, _ in qs)
    lo = sum(m * q.low for m, q in qs) / total
    hi = sum(m * q.high for m, q in qs) / total
    return Quantity(lo, hi, all(q.low_closed for _, q in qs), all(q.high_closed for _, q in qs))


def material_level(cat: Catalog, mat_id: str, rule: Rule) -> tuple[Quantity | None, str]:
    """The rule's substance(s) in one material, as % by weight. None when there is no declaration."""
    m = cat.materials[mat_id]
    if m.declaration != "full":
        return None, f"{m.name} ({mat_id}) has no material declaration on file. Request one from {m.supplier}."
    found = []
    for _, cas in rule.substances:
        rows = [r for r in m.rows if r[1] == cas]
        found.append(parse(rows[0][2]) if rows else ZERO)
    if rule.each:
        # Several substances judged one by one: report the one closest to the limit.
        return max(found, key=lambda q: (q.high, q.low)), ""
    lo = sum(q.low for q in found)
    hi = sum(q.high for q in found)
    return Quantity(lo, hi, all(q.low_closed for q in found), all(q.high_closed for q in found)), ""


def judge_component(cat: Catalog, part: Part, rule: Rule) -> tuple[str, Quantity | None, str]:
    uses = []
    for u in part.materials:
        try:
            q, why = material_level(cat, u.material, rule)
        except QuantityError as e:
            return "cant_tell", None, f"A concentration in {u.material} can't be read: {e}."
        if q is None:
            return "cant_tell", None, why
        uses.append((u.grams, q))
    q = _sum(uses)
    s = compare(q, rule.limit)
    masses = ", ".join(f"{cat.materials[u.material].name} {u.printed}" for u in part.materials)
    verb = {"above": "is at or over", "below": "is under", "cant_tell": "may be on either side of"}[s]
    return s, q, f"The {part.name} ({masses}) has {show(q, rule)}, which {verb} the {rule.limit_text} limit."


def _in_scope(part: Part, rule: Rule) -> bool:
    return part.packaging if rule.scope == "packaging" else not part.packaging


def _walk(cat: Catalog, child: Child, rule: Rule, path: list[str], out: list[Finding], alt_of: str | None = None):
    part = cat.parts[child.part]
    here = path + [part.id]
    if part.is_component:
        if _in_scope(part, rule):
            s, q, why = judge_component(cat, part, rule)
            out.append(Finding(here, part.id, part.name, s, show(q, rule) if q else None, why, alt_of))
    else:
        for ch in part.children:
            _walk(cat, ch, rule, here, out)
    for alt in child.alternates:
        _walk(cat, Child(alt), rule, path, out, alt_of=child.part)


def _whole_product(cat: Catalog, bom: tuple[Child, ...], rule: Rule) -> str | None:
    """The same substance as a share of the whole product's mass: the number a model tends to compute."""
    uses: list[tuple[Decimal, Quantity]] = []

    def add(pid):
        p = cat.parts[pid]
        if p.packaging:
            return
        for u in p.materials:
            q, _ = material_level(cat, u.material, rule)
            if q is None:
                raise LookupError
            uses.append((u.grams, q))
        for ch in p.children:
            add(ch.part)
    try:
        for ch in bom:
            add(ch.part)
    except LookupError:
        return None
    return show(_sum(uses), rule, approx=True) if uses else None


def impact(product_id: str, rule_id: str, cat: Catalog | None = None) -> Impact:
    cat = cat or load()
    pr, rule = cat.products[product_id], cat.rules[rule_id]
    if pr.spare_part_for and "spare_parts" in rule.exemptions:
        return Impact(pr.id, pr.name, "exempt",
                      f"A spare part for {cat.products[pr.spare_part_for].name}, already on the market: exempt.")
    findings: list[Finding] = []
    for ch in pr.bom:
        _walk(cat, ch, rule, [pr.id], findings)

    hits = [f for f in findings if f.status == "above" and not _is_alt_group(f, findings)]
    groups = _alternate_groups(findings)
    undecided = [f for f in findings if f.status == "cant_tell" and not _is_alt_group(f, findings)]
    reasons = []
    status = "not_affected"
    if hits:
        status = "affected"
        reasons = [f"{' > '.join(f.path)}: {f.reason}" for f in hits]
    for main, fs in groups.items():
        st = {f.status for f in fs}
        if st == {"above"} and status != "affected":
            status, reasons = "affected", [f"{main} and its alternates are all at or over the limit."]
        elif "above" in st and st != {"above"} and status != "affected":
            status = "cant_tell"
            names = " or ".join(f"{f.component_name} ({f.status.replace('above', 'over').replace('below', 'under').replace('cant_tell', 'unclear')})" for f in fs)
            reasons.append(f"Either part may ship: {names}. Which one ships decides it.")
    if status != "affected" and undecided:
        status = "cant_tell"
        reasons += [f"{' > '.join(f.path)}: {f.reason}" for f in undecided]
    if status == "not_affected":
        n, kind = len(findings), "packaging component" if rule.scope == "packaging" else "component"
        reasons = [("Its " + kind + " is" if n == 1 else f"All {n} {kind}s are") + f" under the {rule.limit_text} limit."
                   if n else f"No {kind} in scope."]
    if rule.status != "final" and status == "affected":
        status = "pending"
        reasons = [f"Only if the proposal is adopted: {r}" for r in reasons]
    elif rule.status != "final" and status == "cant_tell":
        reasons = [f"Only if the proposal is adopted: {r}" for r in reasons]
    whole = _whole_product(cat, pr.bom, rule) if rule.scope == "component" else None
    return Impact(pr.id, pr.name, status, " ".join(reasons), findings, whole)


def _alternate_groups(findings: list[Finding]) -> dict[str, list[Finding]]:
    groups: dict[str, list[Finding]] = {}
    for f in findings:
        if f.alternate_of:
            groups.setdefault(f.alternate_of, [x for x in findings if x.component == f.alternate_of])
            groups[f.alternate_of].append(f)
    return groups


def _is_alt_group(f: Finding, findings: list[Finding]) -> bool:
    return bool(f.alternate_of) or any(x.alternate_of == f.component for x in findings)


def where_used(rule_id: str, cat: Catalog | None = None) -> list[Impact]:
    cat = cat or load()
    return [impact(p, rule_id, cat) for p in cat.products]
