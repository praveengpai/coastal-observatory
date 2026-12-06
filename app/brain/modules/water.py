"""Water samples and lab results (Aquadip / NIO lab). One sample = one source_ref; the entity is the household when
the sample is linked to one, else the water source, else the sample itself."""
from collections import defaultdict

from ..registry import ALL, ModuleDef, iter_chunks, obs
from ...models import LabResult, SampleLink, WaterSample


def _best(labs: dict):
    return labs.get("nio_lab") or labs.get("aquadip")


def extract(ctx):
    db = ctx.db
    q = db.query(WaterSample)
    if ctx.since:
        q = q.filter(WaterSample.collected_on >= ctx.since)
    samples = q.all()
    ids = [s.sample_id for s in samples]
    labs, link_hh = defaultdict(dict), {}
    for chunk in iter_chunks(ids):
        for r in db.query(LabResult).filter(LabResult.sample_id.in_(chunk)):
            labs[r.sample_id][r.method] = r
        for ln in db.query(SampleLink.sample_id, SampleLink.hh_id).filter(SampleLink.sample_id.in_(chunk),
                                                                          SampleLink.hh_id.isnot(None)):
            link_hh.setdefault(ln[0], ln[1])
    for s in samples:
        hh = s.hh_id or link_hh.get(s.sample_id)
        if hh:
            et, eid = "household", hh
        elif s.source_id:
            et, eid = "source", s.source_id
        else:
            et, eid = "sample", s.sample_id
        base = {"entity_type": et, "entity_id": eid, "observed_at": s.collected_on, "site_code": s.site_code,
                "hh_id": hh, "source_ref": f"water_sample:{s.sample_id}"}
        yield {**base, "code": "water.sampled", "value": True}
        if s.tds is not None:
            yield {**base, "code": "water.tds", "value": s.tds}
        if s.source:
            yield {**base, "code": "water.source_kind", "value": s.source}
        if s.flooded_7d is not None:
            yield {**base, "code": "water.flooded_7d", "value": s.flooded_7d}
        if s.rain_48h is not None:
            yield {**base, "code": "water.rain_48h", "value": s.rain_48h}
        r = _best(labs[s.sample_id])
        if r is None:
            continue
        if r.positive is not None or r.ecoli_cfu is not None:
            yield {**base, "code": "water.unsafe", "value": bool(r.positive) or (r.ecoli_cfu or 0) > 0,
                   "value_text": r.method}
        if r.ecoli_cfu is not None:
            yield {**base, "code": "water.ecoli_cfu", "value": r.ecoli_cfu}
        if r.coliform_cfu is not None:
            yield {**base, "code": "water.coliform_cfu", "value": r.coliform_cfu}
        if r.vibrio:
            yield {**base, "code": "water.vibrio_detected", "value": r.vibrio not in ("not_detected", "")}


W = ("household", "source", "sample")
MODULE = ModuleDef(
    name="water", label_en="Water samples and results", label_ml="ജല സാമ്പിളുകളും ഫലങ്ങളും",
    entities=W,
    observations=[
        obs("water.sampled", "Water sample taken", "ജല സാമ്പിൾ എടുത്തു", type="bool", entity_types=W, suppress=False),
        obs("water.unsafe", "Unsafe water (E. coli / Aquadip positive)", "സുരക്ഷിതമല്ലാത്ത വെള്ളം (ഇ. കോളി)",
            type="bool", entity_types=W, roles=ALL, suppress=False,
            description="Best result per sample: NIO lab if present, else Aquadip. value_text = method."),
        obs("water.ecoli_cfu", "E. coli (CFU/100 mL)", "ഇ. കോളി (CFU/100 mL)", unit="CFU/100mL", entity_types=W,
            suppress=False),
        obs("water.coliform_cfu", "Total coliforms (CFU/100 mL)", "കോളിഫോം (CFU/100 mL)", unit="CFU/100mL",
            entity_types=W, suppress=False),
        obs("water.tds", "TDS / salinity (ppm)", "ടിഡിഎസ് / ലവണാംശം (ppm)", unit="ppm", entity_types=W, suppress=False),
        obs("water.source_kind", "Kind of water source", "ജലസ്രോതസ്സിന്റെ തരം", type="text", entity_types=W,
            suppress=False),
        obs("water.flooded_7d", "Flooded in the past 7 days", "കഴിഞ്ഞ 7 ദിവസത്തിൽ വെള്ളപ്പൊക്കം", type="bool",
            entity_types=W, suppress=False),
        obs("water.rain_48h", "Rain in the 48 h before sampling", "സാമ്പിളിന് മുമ്പ് 48 മണിക്കൂറിൽ മഴ", type="bool",
            entity_types=W, suppress=False),
        obs("water.vibrio_detected", "Vibrio detected", "വിബ്രിയോ കണ്ടെത്തി", type="bool", entity_types=W,
            suppress=False),
    ],
    extract=extract)
