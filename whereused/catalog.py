"""The catalog: materials, parts, products and rules, loaded from data/*.yaml.

A part is either a component (made of materials, with masses) or an assembly (made of parts).
Masses become exact grams here; a unit the code doesn't know is refused, never guessed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parent.parent / "data"
UNITS = {"g": Decimal(1), "kg": Decimal(1000), "mg": Decimal("0.001")}


def fmt_date(d: date) -> str:
    """"July 1, 2027", without platform-specific strftime flags (the browser demo runs on Pyodide)."""
    return f"{d:%B} {d.day}, {d.year}"


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    supplier: str
    declaration: str  # "full" or "none"
    rows: tuple[tuple[str, str, str], ...]  # (substance, CAS, concentration as printed)


@dataclass(frozen=True)
class Use:
    material: str
    grams: Decimal
    printed: str  # the mass as recorded, e.g. "0.012 kg"


@dataclass(frozen=True)
class Child:
    part: str
    alternates: tuple[str, ...] = ()


@dataclass(frozen=True)
class Part:
    id: str
    name: str
    packaging: bool = False
    materials: tuple[Use, ...] = ()
    children: tuple[Child, ...] = ()

    @property
    def is_component(self) -> bool:
        return bool(self.materials)


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    bom: tuple[Child, ...]
    revision: str | None = None
    old_revisions: dict = field(default_factory=dict, hash=False, compare=False)
    spare_part_for: str | None = None


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    status: str
    starts: date
    scope: str  # "component" or "packaging"
    substances: tuple[tuple[str, str], ...]  # (name, CAS)
    limit: Decimal  # in %
    limit_text: str
    each: bool  # True: each substance on its own; False: their sum
    exemptions: tuple[str, ...]
    text: str
    amends: str | None = None


def _child(c) -> Child:
    if isinstance(c, str):
        return Child(c)
    return Child(c["part"], tuple(c.get("alternates", [])))


def _use(entry) -> Use:
    mat, value = entry[0], entry[1]
    unit = entry[2] if len(entry) > 2 else "g"
    if unit not in UNITS:
        raise CatalogError(f"unknown mass unit '{unit}' for {mat}")
    v = Decimal(str(value))
    return Use(mat, v * UNITS[unit], f"{value} {unit}")


@dataclass
class Catalog:
    materials: dict[str, Material]
    parts: dict[str, Part]
    products: dict[str, Product]
    rules: dict[str, Rule]
    directory: Path = DATA

    def source_text(self) -> str:
        """The raw data files, as a person would read them."""
        return "\n".join((self.directory / f).read_text() for f in ("rules.yaml", "catalog.yaml", "materials.yaml"))


@lru_cache
def load(directory: str | None = None) -> Catalog:
    d = Path(directory) if directory else DATA
    mats = {k: Material(k, v["name"], v["supplier"], v["declaration"], tuple(tuple(r) for r in v["rows"]))
            for k, v in yaml.safe_load((d / "materials.yaml").read_text()).items()}
    cat = yaml.safe_load((d / "catalog.yaml").read_text())
    parts = {k: Part(k, v["name"], bool(v.get("packaging")), tuple(_use(m) for m in v.get("materials", [])),
                     tuple(_child(c) for c in v.get("children", []))) for k, v in cat["parts"].items()}
    products = {}
    for k, v in cat["products"].items():
        if "revisions" in v:
            cur = v["current"]
            products[k] = Product(k, v["name"], tuple(_child(c) for c in v["revisions"][cur]["bom"]), cur,
                                  {r: x for r, x in v["revisions"].items() if r != cur}, v.get("spare_part_for"))
        else:
            products[k] = Product(k, v["name"], tuple(_child(c) for c in v["bom"]), None, {}, v.get("spare_part_for"))
    rules = {}
    for k, v in yaml.safe_load((d / "rules.yaml").read_text()).items():
        lim = Decimal(v["limit"]["value"]) * (Decimal("0.0001") if v["limit"]["unit"] == "ppm" else 1)
        rules[k] = Rule(k, v["name"], v["status"], v["starts"], v["scope"],
                        tuple((s["name"], s["cas"]) for s in v["substances"]), lim,
                        f"{v['limit']['value']} {v['limit']['unit']}".replace(" %", "%"), v["limit"]["each"],
                        tuple(v.get("exemptions", [])), v["text"], v.get("amends"))
    c = Catalog(mats, parts, products, rules, d)
    _check(c)
    return c


def _check(c: Catalog) -> None:
    """Every reference must resolve; an assembly may not contain itself."""
    for p in c.parts.values():
        for u in p.materials:
            if u.material not in c.materials:
                raise CatalogError(f"{p.id} uses unknown material {u.material}")
        for ch in p.children:
            for x in (ch.part, *ch.alternates):
                if x not in c.parts:
                    raise CatalogError(f"{p.id} uses unknown part {x}")
    for pr in c.products.values():
        for ch in pr.bom:
            for x in (ch.part, *ch.alternates):
                if x not in c.parts:
                    raise CatalogError(f"{pr.id} uses unknown part {x}")

    def visit(pid, seen):
        if pid in seen:
            raise CatalogError(f"part {pid} contains itself")
        for ch in c.parts[pid].children:
            for x in (ch.part, *ch.alternates):
                visit(x, seen | {pid})
    for pid in c.parts:
        visit(pid, frozenset())
