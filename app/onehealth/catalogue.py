"""The 47 modules: the 46 of the master plan plus E11, the Digital Biodiversity Register (added 12 Dec 2026) (master plan section 4; design brief badges).

status: live | pilot | wave1 (in build) | wave2 | wave3. `href` is filled in for modules that have a page.
Wave 1 modules built on branch wave1-one-health carry their page; flip status to "pilot" or "live" here as
partners start using them - the roadmap and navigation read this list.
"""

PILLAR_COLOURS = {"human": "#2F6FDE", "animal": "#9B4D96", "environment": "#0E8A7E", "onehealth": "#475569"}

MODULES = [
    {"code": "H1", "pillar": "human", "title": "Household registry and QR", "status": "live", "wave": 1, "href": None},
    {"code": "H2", "pillar": "human", "title": "Community illness reporting", "status": "live", "wave": 1, "href": None},
    {"code": "H3", "pillar": "human", "title": "Camps and screening", "status": "live", "wave": 1, "href": None},
    {"code": "H4", "pillar": "human", "title": "IDSP module", "status": "pilot", "wave": 1, "href": None},
    {"code": "H5", "pillar": "human", "title": "Programmes: NTEP, disaster, senior care", "status": "pilot", "wave": 1, "href": None},
    {"code": "H6", "pillar": "human", "title": "Programmes: nutrition, livelihood and silver economy", "status": "wave2", "wave": 2, "href": None},
    {"code": "H7", "pillar": "human", "title": "Vector-borne disease surveillance", "status": "wave2", "wave": 2, "href": None},
    {"code": "H8", "pillar": "human", "title": "Climate-sensitive illness", "status": "wave2", "wave": 2, "href": None},
    {"code": "H9", "pillar": "human", "title": "Occupational health of fishers and coastal workers", "status": "wave1", "wave": 1, "href": None},
    {"code": "H10", "pillar": "human", "title": "Clinic and lab sentinel network", "status": "wave2", "wave": 2, "href": None},
    {"code": "H11", "pillar": "human", "title": "Mental health and wellbeing after climate events", "status": "wave3", "wave": 3, "href": None},
    {"code": "A1", "pillar": "animal", "title": "Household animal census", "status": "wave1", "wave": 1, "href": None},
    {"code": "A2", "pillar": "animal", "title": "Animal event reporting", "status": "pilot", "wave": 1, "href": None},
    {"code": "A3", "pillar": "animal", "title": "Veterinary sentinel", "status": "wave1", "wave": 1, "href": None},
    {"code": "A4", "pillar": "animal", "title": "Rabies and dog bite", "status": "wave1", "wave": 1, "href": None},
    {"code": "A5", "pillar": "animal", "title": "Avian influenza watch", "status": "wave1", "wave": 1, "href": None},
    {"code": "A6", "pillar": "animal", "title": "Leptospirosis reservoirs", "status": "wave1", "wave": 1, "href": None},
    {"code": "A7", "pillar": "animal", "title": "Aquaculture and fish health", "status": "wave1", "wave": 1, "href": None},
    {"code": "A8", "pillar": "animal", "title": "Market and slaughter interface", "status": "wave2", "wave": 2, "href": None},
    {"code": "A9", "pillar": "animal", "title": "Wildlife and biodiversity interface", "status": "wave3", "wave": 3, "href": None},
    {"code": "A10", "pillar": "animal", "title": "National animal data connectors (NADRES)", "status": "wave1", "wave": 1, "href": None},
    {"code": "E1", "pillar": "environment", "title": "Household drinking water", "status": "live", "wave": 1, "href": None},
    {"code": "E2", "pillar": "environment", "title": "Weather, tide and advisories", "status": "live", "wave": 1, "href": None},
    {"code": "E3", "pillar": "environment", "title": "Coastal and backwater ecosystem", "status": "wave1", "wave": 1, "href": None},
    {"code": "E4", "pillar": "environment", "title": "Vibrio and harmful algal bloom index", "status": "wave1", "wave": 1, "href": None},
    {"code": "E5", "pillar": "environment", "title": "Vector surveillance", "status": "wave2", "wave": 2, "href": None},
    {"code": "E6", "pillar": "environment", "title": "Ward-level climate", "status": "wave2", "wave": 2, "href": None},
    {"code": "E7", "pillar": "environment", "title": "Wastewater and canal surveillance", "status": "wave1", "wave": 1, "href": None},
    {"code": "E8", "pillar": "environment", "title": "Recreational and bathing water", "status": "wave1", "wave": 1, "href": None},
    {"code": "E9", "pillar": "environment", "title": "Seafood and food safety", "status": "wave1", "wave": 1, "href": None},
    {"code": "E10", "pillar": "environment", "title": "Pollution and land use", "status": "wave3", "wave": 3, "href": None},
    {"code": "E11", "pillar": "environment", "title": "Digital biodiversity register", "status": "pilot", "wave": 1, "href": None},
    {"code": "X1", "pillar": "onehealth", "title": "Brain", "status": "live", "wave": 1, "href": None},
    {"code": "X2", "pillar": "onehealth", "title": "Brain extension: household-to-coast graph", "status": "wave1", "wave": 1, "href": None},
    {"code": "X3", "pillar": "onehealth", "title": "One Health Event Desk", "status": "wave1", "wave": 1, "href": None},
    {"code": "X4", "pillar": "onehealth", "title": "Signal fusion and joint risk assessment", "status": "wave1", "wave": 1, "href": None},
    {"code": "X5", "pillar": "onehealth", "title": "Epidemic engine", "status": "pilot", "wave": 1, "href": None},
    {"code": "X6", "pillar": "onehealth", "title": "One Health AMR", "status": "wave1", "wave": 1, "href": None},
    {"code": "X7", "pillar": "onehealth", "title": "Governance console", "status": "wave1", "wave": 1, "href": None},
    {"code": "X8", "pillar": "onehealth", "title": "Risk communication", "status": "live", "wave": 2, "href": None},
    {"code": "X9", "pillar": "onehealth", "title": "Community and citizen science", "status": "wave1", "wave": 1, "href": None},
    {"code": "X10", "pillar": "onehealth", "title": "Capacity building academy", "status": "wave2", "wave": 2, "href": None},
    {"code": "X11", "pillar": "onehealth", "title": "Research and open data", "status": "wave2", "wave": 2, "href": None},
    {"code": "X12", "pillar": "onehealth", "title": "Monitoring, evaluation and learning", "status": "wave1", "wave": 1, "href": None},
    {"code": "X13", "pillar": "onehealth", "title": "Economics and equity", "status": "wave2", "wave": 2, "href": None},
    {"code": "X14", "pillar": "onehealth", "title": "Federation", "status": "wave3", "wave": 3, "href": None},
    {"code": "X15", "pillar": "onehealth", "title": "MAGICS Project Hub link", "status": "wave2", "wave": 2, "href": None},
]


def by_code() -> dict:
    return {m["code"]: m for m in MODULES}


def set_href(code: str, href: str) -> None:
    """Called by a module's ext_ file at import time so the roadmap links to its page."""
    by = by_code()
    if code in by:
        by[code]["href"] = href


def summary() -> dict:
    from collections import Counter
    return {"total": len(MODULES), "by_status": dict(Counter(m["status"] for m in MODULES)),
            "by_pillar": dict(Counter(m["pillar"] for m in MODULES))}
