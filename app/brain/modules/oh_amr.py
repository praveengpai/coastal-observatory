"""X6 One Health AMR: ward-level % ESBL E. coli per sector per quarter (entity ward; only where n >= 5, so no small
cells reach the brain) and sample-level flags (entity sample)."""
from ..registry import ONE_HEALTH, ModuleDef, obs
from ...onehealth import amr
from ...onehealth.common import SUPPRESS_BELOW


def extract(ctx):
    rows = amr.load_rows(ctx.db, since=ctx.since)
    for r in rows:
        if r["collected_on"] is None:
            continue
        base = {"entity_type": "sample", "entity_id": r["sample_code"], "observed_at": r["collected_on"],
                "ward_id": r["ward_id"], "site_code": r["site_code"], "source_ref": f"amr_isolate:{r['key']}"}
        if r["esbl"] is not None:
            yield {**base, "code": "amr.sample_esbl", "value": bool(r["esbl"])}
        yield {**base, "code": "amr.sample_carbapenem_resistant", "value": r["carbapenem_resistant"]}
        yield {**base, "code": "amr.sample_colistin_resistant", "value": r["colistin_resistant"]}
    for b in amr.esbl_by(rows, ("sector", "ward_id", "quarter"), True):
        if not b["ward_id"] or b["n"] < SUPPRESS_BELOW or not b["quarter"]:
            continue
        base = {"entity_type": "ward", "entity_id": str(b["ward_id"]), "ward_id": b["ward_id"],
                "observed_at": amr.quarter_start(b["quarter"]),
                "source_ref": f"amr_ward:{b['sector']}:{b['ward_id']}:{b['quarter']}"}
        yield {**base, "code": f"amr.esbl_pct.{b['sector']}", "value": b["pct"]}
        yield {**base, "code": f"amr.esbl_n.{b['sector']}", "value": b["n"]}


S, W = ("sample",), ("ward",)
MODULE = ModuleDef(
    name="oh_amr", label_en="One Health AMR (ESBL E. coli)", label_ml="വൺ ഹെൽത്ത് എഎംആർ (ഇഎസ്ബിഎൽ ഇ. കോളി)",
    entities=("ward", "sample"), extract=extract,
    observations=[
        *[obs(f"amr.esbl_pct.{s}", f"% ESBL among E. coli, {amr.SECTOR_LABEL[s]} isolates (ward, quarter)",
              f"ഇഎസ്ബിഎൽ ശതമാനം ({s})", unit="%", entity_types=W, roles=ONE_HEALTH, suppress=False,
              description="Ward x quarter; only emitted where n >= 5. Observed at quarter start.") for s in amr.SECTORS],
        *[obs(f"amr.esbl_n.{s}", f"E. coli isolates tested, {amr.SECTOR_LABEL[s]} (ward, quarter)",
              f"പരിശോധിച്ച ഐസൊലേറ്റുകൾ ({s})", entity_types=W, roles=ONE_HEALTH, suppress=False) for s in amr.SECTORS],
        obs("amr.sample_esbl", "ESBL E. coli found in sample", "ഇഎസ്ബിഎൽ ഇ. കോളി കണ്ടെത്തി", type="bool",
            entity_types=S, roles=ONE_HEALTH, suppress=False),
        obs("amr.sample_carbapenem_resistant", "Carbapenem-resistant isolate", "കാർബപെനെം പ്രതിരോധം", type="bool",
            entity_types=S, roles=ONE_HEALTH, suppress=False),
        obs("amr.sample_colistin_resistant", "Colistin-resistant isolate", "കോളിസ്റ്റിൻ പ്രതിരോധം", type="bool",
            entity_types=S, roles=ONE_HEALTH, suppress=False),
    ])
