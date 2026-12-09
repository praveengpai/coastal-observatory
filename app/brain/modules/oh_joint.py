"""One Health Event Desk (X3/X4): open signals by pillar per ward, and joint risk assessments completed per ward.
Current-state counts (not dated observations); no names, no households."""
from collections import Counter
from datetime import datetime

from ..registry import ONE_HEALTH, ModuleDef, obs
from ...onehealth.core_tables import OhSignal
from ...onehealth.joint_tables import OhJointEvent, OhJointJra

OPEN = ("new", "triage", "verified", "monitoring", "escalated")


def extract(ctx):
    db, now = ctx.db, datetime.utcnow()
    open_n = Counter((w, pl) for w, pl in db.query(OhSignal.ward_id, OhSignal.pillar)
                     .filter(OhSignal.ward_id.isnot(None), OhSignal.status.in_(OPEN)))
    for (w, pl), n in open_n.items():
        yield {"entity_type": "ward", "entity_id": w, "ward_id": w, "observed_at": now, "code": f"ohjoint.open_{pl}",
               "value": n, "source_ref": f"ohjoint:open_{pl}:{w}"}
    done = Counter(w for (w,) in db.query(OhJointEvent.ward_id).join(OhJointJra, OhJointJra.event_id == OhJointEvent.id)
                   .filter(OhJointJra.status == "actions_done", OhJointEvent.ward_id.isnot(None)))
    for w, n in done.items():
        yield {"entity_type": "ward", "entity_id": w, "ward_id": w, "observed_at": now, "code": "ohjoint.jra_completed",
               "value": n, "source_ref": f"ohjoint:jra_completed:{w}"}


W = ("ward",)
MODULE = ModuleDef(
    name="oh_joint", label_en="One Health Event Desk", label_ml="വൺ ഹെൽത്ത് ഇവന്റ് ഡെസ്ക്", entities=W,
    observations=[
        obs("ohjoint.open_human", "Open human-pillar signals in the ward", "വാർഡിലെ തുറന്ന മനുഷ്യ സൂചനകൾ", unit="signals",
            entity_types=W, roles=ONE_HEALTH, temporal=False),
        obs("ohjoint.open_animal", "Open animal-pillar signals in the ward", "വാർഡിലെ തുറന്ന മൃഗ സൂചനകൾ", unit="signals",
            entity_types=W, roles=ONE_HEALTH, temporal=False),
        obs("ohjoint.open_environment", "Open environment-pillar signals in the ward", "വാർഡിലെ തുറന്ന പരിസ്ഥിതി സൂചനകൾ",
            unit="signals", entity_types=W, roles=ONE_HEALTH, temporal=False),
        obs("ohjoint.jra_completed", "Joint risk assessments with all actions done (ward of the event)",
            "പൂർത്തിയായ സംയുക്ത അപകടസാധ്യതാ വിലയിരുത്തലുകൾ", unit="assessments", entity_types=W, roles=ONE_HEALTH,
            temporal=False),
    ],
    extract=extract)
