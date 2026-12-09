"""Lab and genomics link logic: partners, chain of custody, clusters across pillars, sample data."""
import json
import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session

from . import common
from .w3_genomics_tables import OhW3GenResult

CLUSTER_DAYS = 30
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,23}:[A-Za-z0-9][A-Za-z0-9._\-/]{0,34}$")   # module:sample id
ACCESSION_RE = re.compile(r"^[A-Za-z0-9._\-]{4,40}$")


@lru_cache(maxsize=1)
def partners() -> dict:
    with open(Path(__file__).with_name("w3_genomics_partners.json"), encoding="utf-8") as f:
        return json.load(f)


def partner_codes() -> set[str]:
    return {p["code"] for p in partners()["partners"]}


def key_of(r: dict) -> str | None:
    """Cluster key: pathogen plus ST if known, else lineage, else clade."""
    t = r.get("st") and f"ST{str(r['st']).removeprefix('ST')}" or r.get("lineage") or r.get("clade")
    return f"{r['pathogen']} {t}" if t else None


def clusters(results: list[dict]) -> list[dict]:
    """Samples sharing pathogen + ST/lineage within 30 days. cross_pillar = two or more of human/animal/environment."""
    by: dict[str, list[dict]] = {}
    for r in results:
        k = key_of(r)
        if k:
            by.setdefault(k, []).append(r)
    found = []
    for k, rs in by.items():
        rs.sort(key=lambda r: r["collected_on"])
        sets = []
        for a in rs:
            d0 = date.fromisoformat(a["collected_on"])
            grp = [r for r in rs if d0 <= date.fromisoformat(r["collected_on"]) <= d0 + timedelta(days=CLUSTER_DAYS)]
            if len(grp) >= 2:
                sets.append(frozenset(r["id"] for r in grp))
        for s in sets:
            if any(s < o for o in sets):
                continue
            if any(f["key"] == k and set(f["ids"]) == s for f in found):
                continue
            mem = [r for r in rs if r["id"] in s]
            pil = sorted({r["pillar"] for r in mem})
            amr = sorted({g for r in mem for g in r.get("amr_genes") or []})
            found.append({"key": k, "pathogen": mem[0]["pathogen"], "n": len(mem), "ids": sorted(s), "pillars": pil,
                          "cross_pillar": len(pil) >= 2, "first": mem[0]["collected_on"], "last": mem[-1]["collected_on"],
                          "amr_genes": amr, "sources": [r["source_ref"] for r in mem]})
    return sorted(found, key=lambda c: (not c["cross_pillar"], -c["n"]))


def result_rows(db: Session) -> list[dict]:
    return [{"id": r.id, "referral_id": r.referral_id, "source_ref": r.source_ref, "pillar": r.pillar, "pathogen": r.pathogen,
             "lineage": r.lineage, "clade": r.clade, "st": r.st, "amr_genes": r.amr_genes or [],
             "accession_db": r.accession_db, "accession": r.accession, "collected_on": r.collected_on.isoformat()}
            for r in db.query(OhW3GenResult).order_by(OhW3GenResult.collected_on.desc())]


def run_rules(db: Session) -> int:
    """Raise one cross-pillar signal per cluster that spans two or more pillars. Caller commits."""
    n = 0
    for c in clusters(result_rows(db)):
        if not c["cross_pillar"]:
            continue
        common.raise_signal(db, source_module="genomics", dedup_key=c["key"],
                            pillar="human" if "human" in c["pillars"] else c["pillars"][0], kind="genomic_cluster",
                            severity="warning" if c["n"] >= 3 else "watch",
                            title_en=f"Genomic link: {c['n']} {c['key']} isolates within {CLUSTER_DAYS} days across {', '.join(c['pillars'])}",
                            title_ml=f"ജീനോമിക് ബന്ധം: {c['key']}", ref_table="oh_w3_gen_result", ref_id=str(c["ids"][0]), detail=c)
        n += 1
    return n


def demo() -> tuple[list[dict], list[dict]]:
    """(referrals, results), invented."""
    t = date.today()
    d = lambda n: (t - timedelta(days=n)).isoformat()      # noqa: E731
    ecoli = ["blaCTX-M-15", "blaTEM-1", "qnrS1"]
    results = [
        {"id": 1, "referral_id": 1, "source_ref": "H5:DEMO-S101", "pillar": "human", "pathogen": "Escherichia coli", "lineage": None,
         "clade": None, "st": "131", "amr_genes": ecoli, "accession_db": "ENA", "accession": "PRJEB-DEMO-0001", "collected_on": d(20)},
        {"id": 2, "referral_id": 2, "source_ref": "A4:DEMO-V204", "pillar": "animal", "pathogen": "Escherichia coli", "lineage": None,
         "clade": None, "st": "131", "amr_genes": ecoli[:2], "accession_db": "pending", "accession": None, "collected_on": d(12)},
        {"id": 3, "referral_id": 3, "source_ref": "E1:DEMO-W310", "pillar": "environment", "pathogen": "Escherichia coli", "lineage": None,
         "clade": None, "st": "131", "amr_genes": ["blaCTX-M-15"], "accession_db": "NCBI", "accession": "SAMN-DEMO-0003", "collected_on": d(6)},
        {"id": 4, "referral_id": 4, "source_ref": "E1:DEMO-W311", "pillar": "environment", "pathogen": "Vibrio cholerae", "lineage": "7PET-demo",
         "clade": "O1", "st": None, "amr_genes": ["tetA"], "accession_db": "pending", "accession": None, "collected_on": d(45)},
        {"id": 5, "referral_id": 5, "source_ref": "H5:DEMO-S190", "pillar": "human", "pathogen": "Salmonella enterica", "lineage": None,
         "clade": None, "st": "19", "amr_genes": [], "accession_db": "pending", "accession": None, "collected_on": d(3)}]
    refs = [{"id": i + 1, "source_ref": r["source_ref"], "pillar": r["pillar"], "pathogen": r["pathogen"], "collected_on": r["collected_on"],
             "partner_code": ("SPHL-KL", "NIV-ALP", "NIO-MOL", "NIO-MOL", "SPHL-KL")[i], "status": "result",
             "history": [{"status": "referred", "on": r["collected_on"]}, {"status": "result", "on": d(1)}]}
            for i, r in enumerate(results)]
    refs += [{"id": 6, "source_ref": "A5:DEMO-B12", "pillar": "animal", "pathogen": "Influenza A (H5)", "collected_on": d(4), "partner_code": "NIV-ALP",
              "status": "received", "history": [{"status": "referred", "on": d(4)}, {"status": "received", "on": d(2)}]},
             {"id": 7, "source_ref": "E3:DEMO-C07", "pillar": "environment", "pathogen": "Vibrio parahaemolyticus", "collected_on": d(2),
              "partner_code": "NIO-MOL", "status": "referred", "history": [{"status": "referred", "on": d(2)}]}]
    return refs, results
