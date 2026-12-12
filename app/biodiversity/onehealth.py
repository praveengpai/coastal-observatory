"""Why a species matters for One Health, and which observatory module follows it up.

Keyed by scientific name (lower case). The register links an entry to the module page only when that module is
switched on in the deployment profile. Experts can propose additions; the list is knowledge, not deployment data,
so it lives here rather than in a profile. Sources: WHO vector-borne disease fact sheets; NCVBDC (India) vector
lists; ICMR/NIV Nipah reports; WHO guidance on toxic cyanobacteria and harmful algal blooms.
"""
ROLES = {
    "vector": ("Disease vector", "രോഗവാഹകർ"),
    "vector_habitat": ("Mosquito breeding habitat", "കൊതുക് പെരുകുന്ന ഇടം"),
    "biocontrol": ("Natural mosquito control", "കൊതുക് നിയന്ത്രണം"),
    "reservoir": ("Animal reservoir of infection", "രോഗാണു സംഭരണി"),
    "bloom": ("Harmful bloom", "ദോഷകരമായ ആൽഗ വളർച്ച"),
    "invasive_health": ("Invasive, with health effects", "അധിനിവേശ ജീവി"),
    "venomous": ("Venomous", "വിഷമുള്ളത്"),
    "food_safety": ("Food from the water: safety checks", "ഭക്ഷ്യസുരക്ഷ"),
    "sentinel": ("Early-warning sentinel", "മുന്നറിയിപ്പ് സൂചകം"),
    "pollinator": ("Pollinator", "പരാഗണകാരി"),
    "medicinal": ("Medicinal plant", "ഔഷധസസ്യം"),
    "coastal_protection": ("Protects the coast and fish nurseries", "തീര സംരക്ഷണം"),
}
# module key -> (page, catalogue code)
MODULES = {
    "w2_vector": ("/oh/vector", "E5"), "oh_zoo": ("/oh/zoo", "A6"), "oh_w3_wildlife": ("/oh/wildlife", "A9"),
    "oh_env": ("/oh/env", "E4"), "oh_pilots": ("/oh/pilots", "E9"), "oh_w3_pollution": ("/oh/pollution", "E10"),
}
LINKS = {
    "aedes albopictus": ("vector", "w2_vector", "Asian tiger mosquito: spreads dengue and chikungunya. Breeds in tyres, coconut shells and plant pots after rain."),
    "aedes aegypti": ("vector", "w2_vector", "Yellow fever mosquito: main urban vector of dengue, Zika and chikungunya. Breeds in stored water around houses."),
    "culex quinquefasciatus": ("vector", "w2_vector", "Southern house mosquito: spreads lymphatic filariasis. Breeds in drains and polluted water."),
    "culex tritaeniorhynchus": ("vector", "w2_vector", "Main vector of Japanese encephalitis. Breeds in paddy fields; pigs and herons carry the virus."),
    "mansonia uniformis": ("vector", "w2_vector", "Vector of Brugian filariasis in Kerala. Larvae attach to the roots of water lettuce and water hyacinth."),
    "pistia stratiotes": ("vector_habitat", "w2_vector", "Water lettuce: Mansonia mosquito larvae breathe through its roots. Clearing it from ponds cuts filariasis risk."),
    "eichhornia crassipes": ("vector_habitat", "w2_vector", "Water hyacinth: invasive; chokes canals and shelters Mansonia larvae."),
    "gambusia affinis": ("biocontrol", "w2_vector", "Mosquito fish: eats mosquito larvae; used in wells and tanks. Introduced, so keep it out of natural wetlands."),
    "aplocheilus lineatus": ("biocontrol", "w2_vector", "Striped panchax: a native fish that eats mosquito larvae; preferred over introduced species."),
    "pteropus medius": ("reservoir", "oh_w3_wildlife", "Indian flying fox: natural host of Nipah virus. Do not disturb roosts; do not eat fruit bitten by bats."),
    "rattus rattus": ("reservoir", "oh_zoo", "House rat: carries Leptospira in its urine; leptospirosis rises after floods."),
    "bandicota bengalensis": ("reservoir", "oh_zoo", "Lesser bandicoot rat: leptospirosis reservoir in paddy fields and canal banks."),
    "lissachatina fulica": ("invasive_health", "oh_zoo", "Giant African snail: invasive; carries rat lungworm (Angiostrongylus), a cause of meningitis. Do not handle without gloves."),
    "noctiluca scintillans": ("bloom", "oh_env", "Sea sparkle: blooms turn the sea green or red and can kill fish by using up oxygen."),
    "microcystis aeruginosa": ("bloom", "oh_env", "A cyanobacterium (blue-green alga) whose blooms make liver toxins (microcystins) in ponds and backwaters."),
    "daboia russelii": ("venomous", None, "Russell's viper: one of India's 'big four' venomous snakes. Snakebite is a neglected tropical disease (WHO)."),
    "dendrocygna javanica": ("sentinel", "oh_w3_wildlife", "Lesser whistling duck: a waterbird; unusual deaths can be an early sign of avian influenza."),
    "corvus splendens": ("sentinel", "oh_w3_wildlife", "House crow: crow deaths have preceded bird flu detection in Kerala; report clusters."),
    "scylla serrata": ("food_safety", "oh_pilots", "Mud crab: eaten widely; can carry Vibrio from warm backwaters if not cooked well."),
    "penaeus indicus": ("food_safety", "oh_pilots", "Indian white prawn: checked for Vibrio and antibiotic residues at landing centres."),
    "villorita cyprinoides": ("food_safety", "oh_pilots", "Black clam: filter feeder that concentrates bacteria and toxins from the water."),
    "perna viridis": ("food_safety", "oh_pilots", "Green mussel: filter feeder; can carry Vibrio and algal toxins."),
    "apis cerana": ("pollinator", None, "Asian honey bee: pollinates coconut, vegetables and fruit trees."),
    "ocimum tenuiflorum": ("medicinal", None, "Holy basil (tulsi): grown in most homes and used in traditional medicine."),
    "azadirachta indica": ("medicinal", None, "Neem: traditional medicine and natural insect repellent."),
    "rhizophora mucronata": ("coastal_protection", "oh_w3_pollution", "Mangrove: protects the shore from storm surge and is a nursery for fish and prawns."),
    "avicennia officinalis": ("coastal_protection", "oh_w3_pollution", "Mangrove: traps sediment and pollutants; nursery for fish and crabs."),
}


def link(scientific_name: str | None) -> dict | None:
    from .. import profile as P
    if not scientific_name:
        return None
    key = " ".join(scientific_name.lower().split()[:2])
    hit = LINKS.get(key)
    if not hit:
        return None
    role, module, note = hit
    href = code = None
    if module and P.module_enabled(module):
        href, code = MODULES[module]
    en, ml = ROLES[role]
    return {"role": role, "label_en": en, "label_ml": ml, "note_en": note, "module": module, "href": href, "code": code}


def names() -> list[str]:
    return list(LINKS)
