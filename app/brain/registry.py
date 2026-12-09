"""Module registry. A module is one Python file in app/brain/modules/ that defines `MODULE = ModuleDef(...)`.

A module declares the entities it touches, the observation codes it produces (label in English and Malayalam,
unit, value type, allowed values, PII flag, which roles may see it) and an extractor `extract(ctx)` that yields
plain dicts (see engine.py for the keys). Files are discovered automatically: adding a module needs no other edit.

External datasets (connectors.py) and model outputs (models_registry.py) are registered as modules too; their rows
are written directly (stored=True) instead of being pulled by an extractor.
"""
import importlib
import pkgutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from ..security import PII_ROLES, ROLES

ENTITY_TYPES = ("person", "household", "ward", "source", "sample", "camp", "region",
                # Wave 1 One Health (X2): animal holdings, coastal/backwater cells, facilities (vet hospitals, labs,
                # landing centres, markets), catchments (canal / drain stretches)
                "animal_holding", "coastal_cell", "facility", "catchment")
VALUE_TYPES = ("num", "bool", "text")
ALL = tuple(r for r in ROLES if r not in ("surveyor", "citizen"))     # surveyor and citizen have no brain access
ONE_HEALTH = ("admin", "coordinator", "scientist", "dso", "vet", "mo")   # joint review roles (Wave 1)
# Role groups used by module files (roles themselves are defined in app/security.py)
ANALYSTS = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol", "jphn")
CLINICAL = ANALYSTS + ("asha",)
IDSP_VIEW = ("admin", "coordinator", "scientist", "doctor", "asha", "jphn", "mo", "dso", "lab", "medcol")
ILLNESS_VIEW = ("admin", "coordinator", "scientist", "doctor", "asha", "ward", "medcol", "jphn", "mo", "dso")
MODEL_VIEW = ("admin", "dso", "scientist", "mo")
SENSITIVE_CLINICAL = ("admin", "coordinator", "scientist", "doctor", "mo", "medcol", "dso")
PERSONAL_ENTITIES = ("person", "household", "camp")


@dataclass
class ObsDef:
    code: str
    label_en: str
    label_ml: str = ""
    type: str = "num"                        # num | bool | text
    unit: str | None = None
    allowed: tuple = ()                      # allowed text values (filters/dropdowns)
    pii: bool = False                        # True: only PII roles may see it at all (still never a name/phone)
    roles: tuple = ALL                       # roles that may see it
    entity_types: tuple = ("person",)
    temporal: bool = True                    # False: a current state (date filters do not apply)
    suppress: bool | None = None             # small-cell suppression; default: person/household/camp entities
    experimental: bool = False
    count_value: bool = False                # the value itself counts people (suppress values 1-4, not entities)
    description: str = ""
    module: str = ""

    def __post_init__(self):
        assert self.type in VALUE_TYPES, self.code
        assert all(e in ENTITY_TYPES for e in self.entity_types), self.code
        if self.suppress is None:
            self.suppress = any(e in PERSONAL_ENTITIES for e in self.entity_types)

    def visible_to(self, role: str) -> bool:
        if role not in self.roles:
            return False
        return not self.pii or role in PII_ROLES

    def to_dict(self) -> dict:
        d = asdict(self)
        d["allowed"], d["roles"], d["entity_types"] = list(self.allowed), list(self.roles), list(self.entity_types)
        return d


@dataclass
class ModuleDef:
    name: str
    label_en: str
    label_ml: str = ""
    entities: tuple = ()
    observations: list = field(default_factory=list)
    extract: Callable | None = None              # extract(ctx) -> iterable of observation dicts
    links: Callable | None = None                # links(ctx) -> iterable of link dicts
    dynamic: Callable | None = None              # dynamic(db) -> list[ObsDef] (codes that depend on settings/data)
    kind: str = "module"                         # module | external | models
    stored: bool = False                         # rows written directly (never pruned by a full refresh)
    version: str = "1"

    def defs(self, db=None) -> list:
        out = list(self.observations)
        if self.dynamic and db is not None:
            try:
                out += list(self.dynamic(db))
            except Exception:                    # a module's settings table may be missing in a partial install
                db.rollback()
        for d in out:
            d.module = self.name
        return out


_REGISTRY: dict[str, ModuleDef] = {}


def register(mod: ModuleDef) -> ModuleDef:
    _REGISTRY[mod.name] = mod
    return mod


def _module_on(name: str) -> bool:
    """Deployment profile switch (modules.<key>.enabled). prog_<x> files follow the `programmes` switch."""
    from .. import profile
    if name.startswith("prog_") or name == "programmes_auto":
        return profile.module_enabled("programmes")
    return profile.module_enabled(name)


def discover(force: bool = False) -> dict[str, ModuleDef]:
    """Import every app/brain/modules/*.py and register its MODULE. Idempotent."""
    if _REGISTRY and not force:
        return _REGISTRY
    pkg = f"{__package__}.modules"
    for m in sorted(pkgutil.iter_modules([str(Path(__file__).parent / "modules")]), key=lambda x: x.name):
        if m.name.startswith("_") or not _module_on(m.name):
            continue
        mod = importlib.import_module(f"{pkg}.{m.name}")
        if force:
            mod = importlib.reload(mod)
        md = getattr(mod, "MODULE", None)
        if isinstance(md, ModuleDef):
            register(md)
    return _REGISTRY


def modules() -> dict[str, ModuleDef]:
    return discover()


def all_defs(db) -> dict[str, ObsDef]:
    """Every queryable code: module files (incl. dynamic codes), external datasets and model outputs."""
    out: dict[str, ObsDef] = {}
    for md in discover().values():
        for d in md.defs(db):
            out[d.code] = d
    from . import connectors, models_registry
    for d in connectors.dataset_defs(db):
        out[d.code] = d
    for d in models_registry.output_defs():
        out[d.code] = d
    return out


def sync(db) -> list[str]:
    """Mirror the registry into brain_module (labels, entities, codes). Returns module names."""
    from . import connectors, models_registry
    from .tables import BrainModule
    names = []
    rows = [(md.name, md.label_en, md.label_ml, md.kind, list(md.entities), [d.code for d in md.defs(db)], md.version)
            for md in discover().values()]
    rows += connectors.module_rows(db)
    rows.append(models_registry.module_row())
    for name, en, ml, kind, ents, codes, ver in rows:
        row = db.get(BrainModule, name) or BrainModule(name=name)
        row.label_en, row.label_ml, row.kind, row.entities, row.codes, row.version = en, ml, kind, ents, codes, ver
        row.active = True
        db.merge(row)
        names.append(name)
    db.commit()
    return names


def obs(code, label_en, label_ml="", **kw) -> ObsDef:
    """Short constructor used by module files."""
    return ObsDef(code=code, label_en=label_en, label_ml=label_ml, **kw)


def iter_chunks(seq: list, n: int = 500) -> Iterable[list]:
    for i in range(0, len(seq), n):
        yield seq[i:i + n]
