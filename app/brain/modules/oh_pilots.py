"""E7/E8/E9 pilot results by site and H9 fisher illness counts by landing centre.

Canals and bathing sites are 'catchment' entities, landing centres are 'facility' entities (id = oh_site code).
Citizen samples count only after a scientist accepted them."""
from datetime import date, datetime, timedelta

from ..registry import ModuleDef, obs
from ...onehealth import pilots as P
from ...onehealth.core_tables import OhSite
from ...onehealth.pilots_tables import FisherReport, PilotResult, PilotSample

ENT = ("catchment", "facility")
ROLES = ("admin", "coordinator", "scientist", "dso", "mo", "vet", "doctor", "jphn")


def _ent(kind):
    return "facility" if kind == "landing_centre" else "catchment"


def extract(ctx):
    db = ctx.db
    kinds = dict(db.query(OhSite.code, OhSite.kind).filter(OhSite.kind.in_(P.SITE_KINDS)))
    q = db.query(PilotSample).filter(PilotSample.oh_site_code.isnot(None))
    if ctx.since:
        q = q.filter(PilotSample.collected_at >= datetime.combine(ctx.since, datetime.min.time())
                     if isinstance(ctx.since, date) and not isinstance(ctx.since, datetime) else PilotSample.collected_at >= ctx.since)
    for s in q:
        kind = kinds.get(s.oh_site_code)
        if kind is None or P.deferred(s):
            continue
        base = {"entity_type": _ent(kind), "entity_id": s.oh_site_code, "observed_at": s.collected_at}
        for r in db.query(PilotResult).filter_by(sample_code=s.sample_code):
            ref = f"oh_pilots:{s.sample_code}:{r.test_code}"
            if r.test_code == "ecoli_cfu" and r.value_num is not None:
                yield {**base, "code": "pilots.ecoli_cfu", "value": r.value_num, "source_ref": ref}
            if r.test_code in P.AMOEBA_CODES and r.result:
                yield {**base, "code": "pilots.amoeba_positive", "value": r.result == "pos", "value_text": r.test_code, "source_ref": ref}
            if r.test_code in P.VIBRIO_PATHOGENIC and r.result:
                yield {**base, "code": "pilots.vibrio_seafood_positive", "value": r.result == "pos", "value_text": r.test_code, "source_ref": ref}
            if r.test_code in P.PATHOGEN_CODES and r.result:
                yield {**base, "code": "pilots.pathogen_detected", "value": r.result == "pos", "value_text": r.test_code, "source_ref": ref}
    fq = db.query(FisherReport).filter(FisherReport.oh_site_code.isnot(None))
    if ctx.since:
        fq = fq.filter(FisherReport.reported_on >= (ctx.since.date() if isinstance(ctx.since, datetime) else ctx.since))
    per: dict = {}
    for r in fq:
        per[(r.oh_site_code, r.reported_on)] = per.get((r.oh_site_code, r.reported_on), 0) + 1
    for (site, day), n in per.items():
        yield {"entity_type": "facility", "entity_id": site, "observed_at": day, "code": "pilots.fisher_illness_count",
               "value": n, "source_ref": f"oh_pilots_fisher:{site}:{day.isoformat()}"}


MODULE = ModuleDef(
    name="oh_pilots", label_en="Pilot water and seafood results, fisher illness",
    label_ml="പൈലറ്റ് ജല, കടൽ വിഭവ ഫലങ്ങൾ, മത്സ്യത്തൊഴിലാളി രോഗം", entities=ENT,
    observations=[
        obs("pilots.ecoli_cfu", "E. coli at pilot site (CFU/100 mL)", "പൈലറ്റ് സൈറ്റിലെ ഇ. കോളി", unit="CFU/100mL",
            entity_types=ENT, roles=ROLES, suppress=False),
        obs("pilots.amoeba_positive", "Free-living amoeba positive", "അമീബ പോസിറ്റീവ്", type="bool", entity_types=ENT,
            roles=ROLES, suppress=False, description="value_text = test code (fla_amoeba, naegleria, acanthamoeba)."),
        obs("pilots.vibrio_seafood_positive", "Pathogenic Vibrio in fish / shellfish", "മത്സ്യത്തിൽ വിബ്രിയോ", type="bool",
            entity_types=ENT, roles=ROLES, suppress=False, description="value_text = test code."),
        obs("pilots.pathogen_detected", "Pathogen detected in canal / pilot water", "രോഗാണു കണ്ടെത്തി", type="bool",
            entity_types=ENT, roles=ROLES, suppress=False, description="value_text = test code."),
        obs("pilots.fisher_illness_count", "Fisher Vibrio-type illness reports per day", "മത്സ്യത്തൊഴിലാളി രോഗ റിപ്പോർട്ടുകൾ",
            entity_types=("facility",), roles=ROLES, suppress=False, count_value=True),
    ],
    extract=extract)
