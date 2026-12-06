"""Generate docs/data_dictionary.md from the XLSForms (the single source of truth for field names).

    python -m tools.data_dictionary
"""
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"begin_group", "end_group", "note", "start", "end", "today", "deviceid"}


def main():
    out = ["# Data dictionary", "",
           "Generated from the ODK forms in `forms/dist`. Field names here are the column names in exports "
           "and the keys stored in the database. Do not rename a field once data has been collected.", ""]
    for path in sorted((ROOT / "forms" / "dist").glob("*.xlsx")):
        ws = load_workbook(path, read_only=True)["survey"]
        rows = list(ws.iter_rows(values_only=True))
        head = rows[0]
        ix = {h: i for i, h in enumerate(head)}
        out += [f"## {path.stem}", "", "| Field | Type | Question (English) | Shown when | Calculation |",
                "| --- | --- | --- | --- | --- |"]
        for r in rows[1:]:
            t = r[ix["type"]]
            if not t or t in SKIP:
                continue
            cell = lambda k: (r[ix[k]] or "").replace("|", "\\|").replace("\n", " ")  # noqa: E731
            out.append(f"| `{r[ix['name']]}` | {t} | {cell('label::English (en)')} | {cell('relevant')} | {cell('calculation')} |")
        out.append("")
    out += side_tables()
    (ROOT / "docs" / "data_dictionary.md").write_text("\n".join(out), encoding="utf-8")
    print("docs/data_dictionary.md written")


WAVE2_PREFIXES = ("onb_", "asha_ward", "custom_", "epi_", "casesheet_extra", "household_contact", "household_otp")
PII_COLUMNS = {("onb_asha_profile", "phone"), ("onb_event", "contact_phone"), ("casesheet_extra", "whatsapp"),
               ("casesheet_extra", "remarks"), ("household_contact", "whatsapp")}


def side_tables() -> list:
    """Database side tables of the wave-2 modules (no XLSForm behind them), from the SQLAlchemy models."""
    import sys
    sys.path.insert(0, str(ROOT))
    from app.db import Base, init_db  # noqa: F401
    from app import models, translate  # noqa: F401
    import importlib
    import pkgutil
    for m in pkgutil.iter_modules([str(ROOT / "app")]):
        if m.name.startswith("ext_"):
            importlib.import_module(f"app.{m.name}")
    out = ["# Database side tables (wave 2)", "",
           "Tables added by the onboarding, camp station import, contacts, OTP and epidemic modules. Columns marked "
           "PII are returned only to the roles that see names and phones.", ""]
    for name in sorted(Base.metadata.tables):
        if not name.startswith(WAVE2_PREFIXES):
            continue
        t = Base.metadata.tables[name]
        out += [f"## {name}", "", "| Column | Type | Key | Note |", "| --- | --- | --- | --- |"]
        for c in t.columns:
            key = "PK" if c.primary_key else ("FK " + ", ".join(f.target_fullname for f in c.foreign_keys)
                                              if c.foreign_keys else "")
            out.append(f"| `{c.name}` | {c.type} | {key} | {'PII' if (name, c.name) in PII_COLUMNS else ''} |")
        out.append("")
    return out


if __name__ == "__main__":
    main()
