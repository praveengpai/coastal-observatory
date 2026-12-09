"""One Health environment: Vibrio / HAB index per coastal cell (E4) and coastal observations (E3)."""
from ..registry import ModuleDef, obs
from ...onehealth.common import ENV_VIEW
from ...onehealth.env_tables import PARAMETERS, OhEnvObs, VibrioIndex
from ...security import ROLES

C = ("coastal_cell",)
ROLES_ENV = tuple(r for r in ENV_VIEW if r in ROLES and r not in ("surveyor", "citizen"))
LABELS = {"temp_c": ("Water temperature", "ജലത്തിന്റെ താപനില", "C"), "salinity_psu": ("Salinity", "ലവണത", "PSU"),
          "chlorophyll_mg_m3": ("Chlorophyll-a", "ക്ലോറോഫിൽ", "mg/m3"), "do_mg_l": ("Dissolved oxygen", "ലയിച്ച ഓക്സിജൻ", "mg/L"),
          "turbidity_ntu": ("Turbidity", "കലക്കം", "NTU"), "ph": ("pH", "പിഎച്ച്", None),
          "vibrio_total": ("Total Vibrio", "ആകെ വിബ്രിയോ", "CFU/mL"), "v_cholerae": ("V. cholerae (1 = detected)", "വി. കോളറേ", None),
          "v_parahaemolyticus": ("V. parahaemolyticus (1 = detected)", "വി. പാരാഹെമോലിറ്റിക്കസ്", None),
          "v_vulnificus": ("V. vulnificus (1 = detected)", "വി. വൾനിഫിക്കസ്", None),
          "hab_cells": ("Harmful algal cells", "ഹാനികരമായ ആൽഗ കോശങ്ങൾ", "cells/L")}


def extract(ctx):
    db = ctx.db
    q = db.query(VibrioIndex)
    if ctx.since:
        q = q.filter(VibrioIndex.day >= ctx.since)
    for r in q:
        base = {"entity_type": "coastal_cell", "entity_id": r.cell_code, "observed_at": r.day,
                "source_ref": f"oh_env_vibrio_index:{r.cell_code}:{r.day.isoformat()}"}
        yield {**base, "code": "oh_env.vibrio_score", "value": r.score}
        yield {**base, "code": "oh_env.vibrio_level", "value": r.level}
        yield {**base, "code": "oh_env.hab_level", "value": r.hab_level}
    q = db.query(OhEnvObs).filter(OhEnvObs.cell_code.isnot(None), OhEnvObs.qc == "ok")
    if ctx.since:
        q = q.filter(OhEnvObs.observed_at >= ctx.since_dt())
    for o in q:
        yield {"entity_type": "coastal_cell", "entity_id": o.cell_code, "observed_at": o.observed_at,
               "source_ref": f"oh_env_obs:{o.id}", "code": f"oh_env.{o.parameter}", "value": o.value}


MODULE = ModuleDef(
    name="oh_env", label_en="Coastal environment and Vibrio index", label_ml="തീരദേശ പരിസ്ഥിതിയും വിബ്രിയോ സൂചികയും",
    entities=C,
    observations=[
        obs("oh_env.vibrio_score", "Vibrio index (0-100)", "വിബ്രിയോ സൂചിക", entity_types=C, roles=ROLES_ENV, suppress=False),
        obs("oh_env.vibrio_level", "Vibrio risk level", "വിബ്രിയോ അപകടനില", type="text",
            allowed=("normal", "watch", "warning", "alert"), entity_types=C, roles=ROLES_ENV, suppress=False),
        obs("oh_env.hab_level", "Harmful algal bloom level", "ആൽഗ പൂക്കൽ നില", type="text",
            allowed=("normal", "watch", "warning", "alert"), entity_types=C, roles=ROLES_ENV, suppress=False),
    ] + [obs(f"oh_env.{p}", LABELS[p][0], LABELS[p][1], unit=LABELS[p][2], entity_types=C, roles=ROLES_ENV, suppress=False)
         for p in PARAMETERS],
    extract=extract)
