"""Preview specs for all 47 modules (46 master-plan modules plus E11) (docs/WAVE3_BRIEF.md: no "coming soon", show a real preview).

Everything here is INVENTED SAMPLE DATA for illustration, never real observations. Data sources marked tbc=True are
placeholders still to be confirmed with partners. `page` is the module's real page when it lives outside /oh
(the catalogue href wins when set). Served by app/ext_oh_preview.py; the page is web/oh_preview.html.
Specs are built from compact tuples by _s() so the file stays data, not prose in code.
"""

W1 = "Wave 1 (Dec 2026 to Dec 2027)"
W2 = "Wave 2 (2028)"
W3 = "Wave 3 (2029 to 2030)"
_WAVE = {1: W1, 2: W2, 3: W3}
WK = ["Wk %d" % i for i in range(1, 13)]
MO = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

SPECS: dict = {}


def _s(code, wave, purpose, users, tools, sources, standards, done, metrics, cols, rows, trend, page=None, xs=None):
    """sources: [(name, tbc)] ; metrics: [(label, value, sub)] ; trend: (title, unit, [12 numbers])."""
    SPECS[code] = {
        "code": code, "purpose": purpose, "users": users, "planned_tools": tools,
        "sources": [{"name": n, "tbc": bool(t)} for n, t in sources], "standards": standards,
        "wave_label": _WAVE[wave], "done_when": done,
        "metrics": [{"label": a, "value": b, "sub": c} for a, b, c in metrics],
        "table": {"title": "Sample table", "columns": cols, "rows": rows},
        "trend": {"title": trend[0], "unit": trend[1], "points": [{"x": (xs or WK)[i], "y": v} for i, v in enumerate(trend[2])]},
        "page": page,
    }


# ---------------------------------------------------------------- HUMAN
_s("H1", 1, "Every household in a coastal ward gets a numbered record and a QR sticker. Field staff scan it to open the household, "
   "its members, water tests and visits. This is the base that every other module links to.",
   "ASHA workers, ward members, JPHN/JHI, coordinators", ["Household register and numbering", "QR sticker and bottle label printing",
   "Household page for staff and family", "Batch import of rosters", "Duplicate and missing-household checks"],
   [("Ward rosters from ASHA workers", False), ("LSGD ward and household lists", True)], ["LGD codes for LSGIs and wards", "CSV open format"],
   "Every household in the pilot LSGIs is registered and scanned at least once.",
   [("Households registered", "1,248", "sample"), ("QR stickers issued", "1,190", "95% of registered"), ("Visited this month", "412", "sample"), ("Wards covered", "12 of 16", "sample")],
   ["Ward", "Households", "QR issued", "Visited", "Gaps"],
   [["1", 98, 95, 40, 3], ["2", 112, 110, 51, 2], ["3", 87, 80, 22, 7], ["4", 130, 128, 60, 2], ["5", 76, 70, 18, 6], ["6", 104, 101, 47, 3]],
   ("Households registered per week", "households", [40, 85, 130, 190, 260, 340, 450, 560, 690, 840, 1010, 1248]), page="/")
_s("H2", 1, "Residents report fever, diarrhoea or other illness by phone or QR page. An ASHA verifies each report, so early cases reach the "
   "district before they spread. Reports feed the IDSP module and the Event Desk.",
   "Residents, ASHA workers, JPHN, medical officers", ["QR illness report form in Malayalam and English", "ASHA verification task list",
   "Cluster alert by ward", "Follow-up reminders", "Weekly summary for the medical officer"],
   [("Household QR reports", False), ("ASHA verification visits", False)], ["IDSP syndromic case definitions", "LGD ward codes"],
   "Reports are verified within 48 hours in at least 90% of cases.",
   [("Reports this week", 38, "sample"), ("Verified within 48 h", "87%", "sample"), ("Fever clusters", 2, "wards 3 and 7"), ("Awaiting visit", 6, "sample")],
   ["Ward", "Symptom", "Reports", "Verified", "Status"],
   [["3", "Fever", 11, 9, "Watch"], ["7", "Diarrhoea", 8, 8, "Normal"], ["4", "Rash with fever", 3, 2, "Watch"], ["1", "Cough", 6, 6, "Normal"], ["9", "Jaundice", 2, 1, "Watch"], ["5", "Diarrhoea", 8, 7, "Normal"]],
   ("Illness reports per week", "reports", [14, 18, 22, 19, 25, 31, 28, 35, 41, 38, 33, 38]), page="/")
_s("H3", 1, "Health camps record screening results by station: vitals, eye, dental, ECG, hearing and more. Scanned sheets are checked by a person "
   "and loaded, giving a camp summary and follow-up referrals.",
   "Camp coordinators, doctors, medical college teams", ["Printable station sheets", "Station import with validation", "Camp summary report",
   "Referral list for follow-up", "Compare camps over time"],
   [("Camp tick sheets (scanned)", False), ("Medical college Family Adoption Programme", True)], ["Station CSV templates", "LGD codes"],
   "Every camp is imported and summarised within a week.",
   [("Camps held", 6, "sample"), ("People screened", "1,430", "sample"), ("Referred", 212, "15%"), ("Raised BP", "28%", "of adults screened")],
   ["Camp", "Date", "Screened", "Referred", "Raised BP"],
   [["C-01", "13 Dec", 260, 41, "27%"], ["C-02", "20 Dec", 245, 38, "29%"], ["C-03", "10 Jan", 230, 30, "26%"], ["C-04", "24 Jan", 255, 36, "31%"], ["C-05", "07 Feb", 220, 34, "28%"], ["C-06", "21 Feb", 220, 33, "27%"]],
   ("People screened per camp", "people", [260, 245, 230, 255, 220, 220, 240, 250, 262, 270, 258, 265], ), page="/station-import")
_s("H4", 1, "Weekly counts of reportable illness (the S, P and L forms) are collected, checked and sent in the IDSP format. Alerts show when a "
   "ward passes its threshold.", "District Surveillance Officer, medical officers, JPHN", ["Case verification queue", "Weekly IDSP report",
   "Line list export", "Threshold alerts", "Lab result linking"], [("IDSP forms", False), ("Lab results", True)],
   ["IDSP case definitions and formats", "IHIP exports"], "A weekly report is produced for every active week without manual retyping.",
   [("Verified cases", 64, "sample"), ("Weekly reports sent", "11 of 12", "sample"), ("Open alerts", 2, "sample"), ("Pending lab", 9, "sample")],
   ["Disease", "Cases", "Verified", "Lab confirmed", "Alert"],
   [["Acute diarrhoeal disease", 22, 20, 4, "Watch"], ["Fever (unspecified)", 19, 17, 0, "Normal"], ["Dengue", 6, 6, 5, "Warning"], ["Leptospirosis", 4, 4, 3, "Watch"], ["Hepatitis A", 3, 3, 3, "Normal"], ["Typhoid", 2, 2, 2, "Normal"]],
   ("Verified cases per week", "cases", [4, 5, 6, 5, 7, 9, 8, 6, 7, 10, 8, 6]), page="/")
_s("H5", 1, "Programme registers for TB (NTEP), disaster preparedness and senior care, so field staff track people who need repeated follow-up in one place.",
   "ASHA workers, TB health visitors, panchayat disaster teams, palliative nurses", ["Programme enrolment lists", "Follow-up due list", "Disaster vulnerable-people list",
   "Senior care visit log", "Programme coverage report"], [("NTEP / Ni-kshay (placeholder link)", True), ("Panchayat senior lists", True)],
   ["NTEP definitions", "LGD codes"], "Each programme shows enrolment, follow-up and outcomes for every pilot ward.",
   [("People enrolled", 318, "sample"), ("Follow-ups due", 47, "sample"), ("Overdue", 9, "sample"), ("Programmes", 3, "NTEP, disaster, senior")],
   ["Programme", "Enrolled", "Due this week", "Overdue", "Ward with most"],
   [["TB treatment support", 42, 12, 2, "4"], ["Disaster: bedridden", 61, 8, 1, "2"], ["Senior care visits", 150, 21, 4, "6"], ["Disaster: oxygen/dialysis", 18, 3, 0, "2"], ["TB contact screening", 47, 3, 2, "4"]],
   ("Follow-up visits completed", "visits", [60, 72, 80, 95, 90, 110, 120, 118, 130, 140, 145, 152]), page="/programmes")
_s("H6", 2, "Nutrition, livelihood and silver-economy programmes for coastal families: child growth, anaemia, school meals, fisher household income and "
   "older-adult livelihood schemes, linked to household records.", "Anganwadi workers, ICDS supervisors, fisheries extension staff, panchayat",
   ["Child growth and anaemia tracking", "Mid-day meal and Anganwadi coverage", "Livelihood scheme enrolment", "Lean-season (monsoon) food risk map", "Silver-economy skills and income list"],
   [("Anganwadi growth registers", True), ("Fisheries department welfare lists", True), ("Kudumbashree units", True)], ["WHO growth standards", "LGD codes", "CSV open formats"],
   "Nutrition and livelihood indicators are reported for each pilot ward every quarter.",
   [("Children underweight", "14%", "sample"), ("Women with anaemia", "38%", "sample"), ("Households in schemes", "62%", "sample"), ("Monsoon food-risk wards", 3, "sample")],
   ["Ward", "Children measured", "Underweight", "Anaemia (women)", "Scheme coverage"],
   [["1", 64, "12%", "35%", "70%"], ["2", 71, "16%", "41%", "58%"], ["3", 55, "18%", "44%", "49%"], ["4", 80, "10%", "33%", "74%"], ["5", 49, "15%", "39%", "61%"], ["6", 60, "13%", "36%", "66%"]],
   ("Share of children underweight", "%", [17, 17, 16, 16, 16, 15, 15, 15, 14, 14, 14, 14], ), xs=MO)
_s("H7", 2, "Tracks mosquito-borne and rodent-borne illness: dengue, chikungunya, malaria, scrub typhus and leptospirosis. Cases are mapped by ward and "
   "read together with larval indices to give an early warning before the monsoon peak.", "District vector-borne disease officer, JPHN/JHI, medical officers, ASHA workers",
   ["Case line list by disease and ward", "Ward heat map of cases", "Larval index overlay (from E5)", "Rainfall-lag early warning", "Fever clinic follow-up list", "Weekly bulletin"],
   [("IDSP and IHIP case reports", False), ("Hospital fever clinics", True), ("District VBD unit", True)], ["IDSP case definitions", "NCVBDC guidelines", "LGD ward codes"],
   "Cases and larval indices are linked in every pilot ward and an early-warning bulletin is issued each week of the season.",
   [("Dengue cases (4 wks)", 18, "sample"), ("Leptospirosis", 7, "sample"), ("Scrub typhus", 2, "sample"), ("Wards at Warning", 3, "sample")],
   ["Ward", "Dengue", "Chikungunya", "Malaria", "Scrub typhus", "Lepto"],
   [["2", 5, 1, 0, 0, 2], ["4", 4, 0, 1, 0, 1], ["7", 3, 2, 0, 1, 0], ["9", 2, 0, 0, 0, 3], ["11", 3, 1, 0, 1, 1], ["13", 1, 0, 0, 0, 0]],
   ("Dengue cases per week", "cases", [1, 1, 2, 2, 3, 4, 6, 8, 9, 12, 10, 7]))
_s("H8", 2, "Links daily heat, humidity and rain to illness: heat exhaustion, heat stroke, skin and kidney complaints in fishers and outdoor workers. "
   "Ward heat alerts go to ASHA workers with simple advice.", "ASHA workers, medical officers, disaster management teams, fisher cooperatives",
   ["Heat index and alert by ward (from E6)", "Heat illness case log", "Vulnerable-people list for heat days", "Advice messages in Malayalam", "Seasonal summary report"],
   [("IMD station and forecast data", True), ("NPCCHH heat illness reporting", True), ("Primary health centres", True)], ["NPCCHH heat illness case definition", "IMD heat index", "LGD codes"],
   "A heat alert reaches ward staff on every Warning day and heat illness is counted by ward.",
   [("Heat days this season", 21, "sample"), ("Heat illness cases", 34, "sample"), ("Fishers affected", 12, "sample"), ("Wards on alert today", 4, "sample")],
   ["Date", "Max heat index", "Alert", "Cases", "Mostly affected"],
   [["02 Apr", 41, "Watch", 2, "Fishers"], ["09 Apr", 44, "Warning", 6, "Fishers"], ["16 Apr", 46, "Alert", 9, "Labourers"], ["23 Apr", 43, "Warning", 5, "Senior citizens"], ["30 Apr", 40, "Watch", 3, "Children"], ["07 May", 38, "Normal", 1, "Fishers"]],
   ("Heat index maximum", "heat index", [34, 35, 38, 41, 44, 46, 43, 40, 38, 36, 35, 34]), xs=MO)
_s("H9", 1, "Fishers and shore workers report illness after contact with seawater or catch. The module links their symptoms to the Vibrio and algal bloom index "
   "so a rising index can warn boats and landing centres.", "Fisher cooperatives, ASHA workers, medical officers, scientists",
   ["Fisher illness report", "Link to Vibrio index per coastal cell", "Landing-centre summary", "Occupational injury log", "Advice for fishers"],
   [("Landing-centre registers", True), ("E4 Vibrio index", False)], ["IDSP definitions", "LGD codes"], "Illness in fishers is linked to the daily index for each landing centre.",
   [("Fisher illness reports", 17, "sample"), ("Skin and wound infections", 9, "sample"), ("Landing centres", 4, "sample"), ("Index at Watch", 2, "cells")],
   ["Landing centre", "Reports", "Skin/wound", "Gut", "Index"],
   [["Munambam", 6, 4, 2, "Watch"], ["Chellanam", 4, 2, 2, "Normal"], ["Vypin", 3, 1, 2, "Normal"], ["Azhikode", 2, 1, 1, "Watch"], ["Njarakkal", 2, 1, 1, "Normal"]],
   ("Fisher illness reports per week", "reports", [1, 0, 2, 1, 3, 2, 4, 3, 2, 3, 1, 2]), page="/oh/fishers")
_s("H10", 2, "A small network of clinics and labs reports a few key syndromes and test results every week, so the observatory sees real clinical signal beyond household reports.",
   "Clinic doctors, lab technicians, medical officers, coordinators", ["Weekly sentinel reporting form", "Lab result upload", "Syndrome trends by clinic", "Missing-report reminders", "Quality feedback to clinics"],
   [("Participating clinics and labs", True), ("District public health lab", True)], ["IDSP definitions", "FHIR-style resources for exports", "LOINC test codes"],
   "At least 8 clinics and 2 labs report weekly with over 80% completeness.",
   [("Clinics reporting", "6 of 8", "sample"), ("Completeness", "81%", "sample"), ("Lab results this week", 54, "sample"), ("Positive rate", "11%", "sample")],
   ["Site", "Type", "Reported this week", "Fever cases", "Lab positives"],
   [["Clinic A", "Primary care", "Yes", 14, 2], ["Clinic B", "Private", "Yes", 9, 1], ["Clinic C", "Primary care", "Late", 11, 0], ["Lab 1", "District lab", "Yes", "-", 6], ["Clinic D", "Private", "No", "-", "-"], ["Lab 2", "Private lab", "Yes", "-", 3]],
   ("Sentinel completeness", "%", [55, 60, 62, 66, 70, 72, 75, 78, 80, 79, 82, 81]))
_s("H11", 3, "After floods, cyclones and heat waves, people may need mental health support. The module tracks stress, sleep and loss after an event and connects people to counselling.",
   "Counsellors, ASHA workers, medical officers, disaster teams", ["Short wellbeing check after an event (PHQ-style, consent first)", "Referral to counselling", "Ward-level stress summary (no names)",
   "Follow-up at 1, 3 and 6 months", "Training notes for ASHA workers"], [("District mental health programme", True), ("Counsellor network", True)],
   ["WHO mhGAP", "Consent and privacy rules", "LGD codes"], "A wellbeing follow-up runs after each declared climate event, with referral completion tracked.",
   [("People checked", 240, "sample"), ("Referred", 38, "16%"), ("Followed up at 3 months", "72%", "sample"), ("Wards with high stress", 2, "sample")],
   ["Ward", "Checked", "Referred", "Follow-up done", "Stress level"],
   [["3", 52, 11, "70%", "Warning"], ["5", 40, 6, "75%", "Watch"], ["2", 45, 5, "78%", "Watch"], ["8", 38, 7, "68%", "Warning"], ["6", 35, 4, "74%", "Normal"], ["1", 30, 5, "70%", "Normal"]],
   ("Share with high stress score", "%", [32, 30, 29, 27, 26, 25, 23, 22, 21, 20, 19, 18]), xs=MO)

# ---------------------------------------------------------------- ANIMAL
_s("A1", 1, "A census of the animals that share homes and yards: dogs, cats, poultry, cattle, goats and pigs. It shows where people and animals live close together and where vaccination is missing.",
   "ASHA workers, surveyors, veterinarians, panchayat", ["Household animal count form", "Vaccination status", "Map of animal-dense wards", "Stray feeding points", "Export for vet planning"],
   [("Household survey", False), ("Animal Husbandry Department livestock census", True)], ["Darwin Core style species names", "LGD codes"], "Every pilot ward has an animal census and a vaccination coverage figure.",
   [("Households with animals", "58%", "sample"), ("Dogs counted", 412, "sample"), ("Poultry flocks", 236, "sample"), ("Dogs vaccinated", "61%", "sample")],
   ["Ward", "Dogs", "Cats", "Poultry flocks", "Dogs vaccinated"], [["1", 48, 31, 22, "64%"], ["2", 55, 28, 30, "58%"], ["3", 62, 40, 35, "52%"], ["4", 41, 22, 28, "70%"], ["5", 58, 30, 18, "60%"], ["6", 37, 25, 41, "66%"]],
   ("Households censused", "households", [20, 60, 110, 170, 240, 320, 410, 500, 580, 660, 730, 790]), page="/oh/animal")
_s("A2", 1, "Anyone can report a sick or dead animal, bite, or fish kill. A vet or ASHA checks the report and it becomes an animal event that can trigger a joint review.",
   "Residents, ASHA workers, veterinarians, Event Desk team", ["Animal event report form", "Photo upload", "Vet triage", "Link to human cases", "Weekly event summary"],
   [("Household QR reports", False), ("Vet sentinel", False)], ["WOAH disease names", "LGD codes"], "Reports are triaged within 48 hours.",
   [("Events this month", 27, "sample"), ("Triaged in 48 h", "89%", "sample"), ("Poultry deaths", 9, "sample"), ("Dog bites", 11, "sample")],
   ["Date", "Ward", "Animal", "Event", "Status"], [["03 Mar", "4", "Chicken", "Sudden deaths", "Vet visit"], ["05 Mar", "2", "Dog", "Bite", "Verified"], ["08 Mar", "7", "Cow", "Fever", "Triage"], ["10 Mar", "5", "Fish", "Fish kill", "Joint review"], ["12 Mar", "3", "Dog", "Bite", "Closed"], ["14 Mar", "9", "Crow", "Dead birds", "Verified"]],
   ("Animal events per week", "events", [3, 4, 5, 6, 4, 7, 8, 6, 5, 9, 7, 6]), page="/oh/animal")
_s("A3", 1, "A partner veterinary hospital reports a short list of syndromes weekly, so unusual animal disease is seen even when no household reports it.",
   "Partner veterinarians, animal husbandry officers", ["Weekly vet portal", "Syndrome counts", "Lab sample tracking", "Missing-report reminder", "Trend by species"],
   [("Partner veterinary hospital", True), ("Animal Husbandry Department", True)], ["WOAH disease names", "LGD codes"], "The sentinel reports weekly with at least 90% completeness.",
   [("Weeks reported", "10 of 12", "sample"), ("Dog cases seen", 86, "sample"), ("Poultry cases", 31, "sample"), ("Samples sent", 7, "sample")],
   ["Species", "Syndrome", "Cases", "Change", "Sample sent"], [["Dog", "Skin disease", 22, "+3", "No"], ["Dog", "Neurological", 3, "+1", "Yes"], ["Poultry", "Sudden death", 14, "+5", "Yes"], ["Cattle", "Fever", 9, "0", "No"], ["Cat", "Respiratory", 6, "-1", "No"], ["Goat", "Diarrhoea", 5, "+2", "No"]],
   ("Cases seen per week", "cases", [28, 31, 26, 33, 30, 35, 29, 38, 34, 36, 32, 40]), page="/oh/vet")
_s("A4", 1, "Records dog bites, animal vaccination and post-exposure treatment for people, to prevent rabies deaths. Bite hot spots show where to vaccinate dogs.",
   "Veterinarians, medical officers, ASHA workers, panchayat", ["Bite register", "Post-exposure treatment tracking", "Dog vaccination drive planner", "Hot-spot map", "Rabies suspect alerts"],
   [("Primary health centres", True), ("Municipal dog catching teams", True)], ["WOAH disease names", "IDSP case definitions", "LGD codes"], "Every bite has a recorded treatment status and each hot-spot ward is vaccinated.",
   [("Bites this month", 24, "sample"), ("Completed treatment", "83%", "sample"), ("Dogs vaccinated", "64%", "sample"), ("Hot-spot wards", 3, "sample")],
   ["Ward", "Bites", "Treatment complete", "Dogs vaccinated", "Hot spot"], [["3", 7, 5, "52%", "Yes"], ["6", 5, 5, "61%", "Yes"], ["2", 4, 3, "58%", "Yes"], ["4", 3, 3, "70%", "No"], ["1", 3, 2, "64%", "No"], ["8", 2, 2, "66%", "No"]],
   ("Dog bites per month", "bites", [30, 26, 28, 32, 27, 25, 29, 31, 24, 26, 22, 24]), page="/oh/zoo", xs=MO)
_s("A5", 1, "Watches wild birds and poultry for avian influenza. Sudden deaths in a flock or dead crows trigger a sample and a joint alert.",
   "Veterinarians, poultry farmers, medical officers", ["Dead bird and flock-death reports", "Sample tracking", "Farm contact list", "Alert to Event Desk", "Migratory season calendar"],
   [("Animal husbandry reports", True), ("Citizen bird reports", False)], ["WOAH disease names", "Darwin Core for bird records"], "Every suspect flock is sampled and closed within 7 days.",
   [("Flocks reported", 8, "sample"), ("Samples sent", 5, "sample"), ("Positive", 0, "sample"), ("Dead-bird reports", 12, "sample")],
   ["Ward", "Report", "Birds affected", "Sample", "Result"], [["4", "Flock deaths", 40, "Sent", "Negative"], ["7", "Dead crows", 6, "Sent", "Pending"], ["2", "Flock deaths", 25, "Sent", "Negative"], ["9", "Dead duck", 3, "No", "-"], ["5", "Flock deaths", 60, "Sent", "Negative"]],
   ("Bird death reports per week", "reports", [1, 0, 2, 1, 3, 2, 1, 4, 2, 3, 1, 2]), page="/oh/zoo")
_s("A6", 1, "Rats, dogs and cattle can carry leptospira. This module tracks rodent trapping, flooded areas and animal cases so human leptospirosis can be predicted after rain.",
   "Veterinarians, JPHN, scientists", ["Rodent trapping results", "Flood contact map", "Animal serology log", "Link to human cases (H7)", "Rainfall warning"],
   [("Trapping teams", True), ("Veterinary lab", True)], ["WOAH disease names", "IDSP definitions"], "Reservoir and human cases are linked for each flooded ward.",
   [("Rats trapped", 64, "sample"), ("Positive", "9%", "sample"), ("Dogs tested", 38, "sample"), ("Flooded wards", 4, "sample")],
   ["Ward", "Rats trapped", "Positive", "Dogs tested", "Human cases"], [["2", 14, 2, 8, 2], ["4", 12, 1, 6, 1], ["7", 10, 1, 7, 0], ["9", 11, 2, 9, 3], ["11", 9, 0, 4, 0], ["13", 8, 0, 4, 0]],
   ("Share of rats positive", "%", [4, 5, 6, 5, 7, 9, 10, 9, 8, 9, 7, 6]), page="/oh/zoo")
_s("A7", 1, "Fish kills, disease on fish farms and shellfish illness are recorded with water quality so causes such as low oxygen or algal bloom can be found.",
   "Fisheries officers, fish farmers, scientists", ["Fish kill report", "Farm health check", "Water quality link (E3, E4)", "Shellfish illness link", "Farmer advice"],
   [("CMFRI and fisheries department", True), ("NIO stations", False)], ["WOAH aquatic disease names", "Darwin Core species names"], "Every fish kill is investigated with water results within 3 days.",
   [("Fish kills this year", 6, "sample"), ("Farms visited", 22, "sample"), ("Low oxygen cases", 3, "sample"), ("Bloom linked", 2, "sample")],
   ["Date", "Site", "Species", "Estimate", "Likely cause"], [["04 Jan", "Cheranallur", "Pearl spot", "400 kg", "Low oxygen"], ["19 Feb", "Munambam", "Mullet", "120 kg", "Bloom"], ["02 Apr", "Vypin", "Prawn farm", "1 pond", "Disease (to test)"], ["27 May", "Kadamakkudy", "Tilapia", "200 kg", "Low oxygen"], ["14 Jul", "Chellanam", "Sardine", "300 kg", "Bloom"]],
   ("Dissolved oxygen at fish farms", "mg/L", [6.1, 5.8, 5.2, 4.9, 4.4, 4.0, 3.6, 3.5, 4.1, 4.8, 5.4, 5.9]), page="/oh/zoo", xs=MO)
_s("A8", 2, "Live-bird markets, fish markets and slaughter points are where animal disease and food risk meet people. This module records inspections, hygiene and animal movement.",
   "Municipal health inspectors, veterinarians, market committees", ["Market inspection checklist", "Slaughter point register", "Animal movement log", "Hygiene scoring", "Alert on unusual deaths"],
   [("Municipal licensing records", True), ("Animal Husbandry check posts", True)], ["Food safety (FSSAI) checklists", "WOAH disease names", "LGD codes"], "Every market and slaughter point in pilot LSGIs is inspected each quarter.",
   [("Markets listed", 9, "sample"), ("Inspected this quarter", 7, "sample"), ("Hygiene score", "68%", "average"), ("Slaughter points", 14, "sample")],
   ["Market", "Type", "Last inspection", "Hygiene score", "Issue"], [["Market A", "Fish", "05 Mar", "72%", "Ice supply"], ["Market B", "Live poultry", "08 Mar", "55%", "Waste drain"], ["Market C", "Meat", "12 Mar", "81%", "None"], ["Market D", "Fish", "15 Mar", "64%", "Cold chain"], ["Market E", "Live poultry", "20 Mar", "60%", "Cage cleaning"], ["Slaughter pt 3", "Cattle", "22 Mar", "70%", "Waste"]],
   ("Average hygiene score", "%", [52, 54, 55, 58, 60, 62, 63, 65, 66, 67, 68, 68]), xs=MO)
_s("A9", 3, "Wild animals, migratory birds and mangrove species can carry disease and signal ecosystem change. This module records sightings and mortality from forest and wildlife staff and citizens.",
   "Forest and wildlife staff, bird watchers, veterinarians, scientists", ["Wildlife sighting and mortality records", "Migratory bird calendar", "Mangrove species checklist", "Link to avian influenza watch (A5)", "Shareable species list"],
   [("Forest Department", True), ("Kerala Biodiversity Board", True), ("Citizen bird counts (eBird style)", True)], ["Darwin Core for biodiversity records", "WOAH disease names", "CSV and GeoJSON"], "Wildlife records flow into the Brain with Darwin Core fields and a shared mortality alert.",
   [("Sightings logged", 320, "sample"), ("Species", 74, "sample"), ("Mortality events", 5, "sample"), ("Alerts shared", 1, "sample")],
   ["Species", "Count", "Place", "Month", "Notes"], [["Little cormorant", 40, "Backwater", "Jan", "Normal"], ["Brahminy kite", 3, "Beach", "Feb", "1 dead"], ["Otter", 2, "Mangrove", "Mar", "Healthy"], ["Pond heron", 28, "Paddy", "Mar", "Normal"], ["Crow", 9, "Market", "Apr", "5 dead (tested)"], ["Olive ridley", 2, "Beach", "May", "Stranded"]],
   ("Wildlife records per month", "records", [18, 22, 30, 28, 24, 20, 26, 35, 40, 38, 30, 29]), xs=MO)
_s("A10", 1, "Brings national animal disease forecasts (NADRES) into the observatory so local teams see the district risk next to their own animal reports.",
   "Veterinarians, coordinators, scientists", ["Forecast feed from NADRES", "District risk summary", "Compare forecast with local events", "Alert to vets", "Feed health check"],
   [("NADRES (ICAR-NIVEDI)", True)], ["WOAH disease names", "CSV and GeoJSON"], "The forecast feed is connected and shown beside local animal events.",
   [("Diseases forecast", 6, "sample"), ("High-risk this month", 2, "sample"), ("Latest feed", "3 days ago", "sample"), ("Matched local events", 4, "sample")],
   ["Disease", "District risk", "Month", "Local events", "Action"], [["Haemorrhagic septicaemia", "High", "Jul", 1, "Vaccinate"], ["Foot and mouth", "Medium", "Jul", 0, "Watch"], ["Rabies", "Medium", "Jul", 2, "Drive"], ["Avian influenza", "Low", "Jul", 0, "Watch"], ["Anthrax", "Low", "Jul", 0, "None"]],
   ("Forecast risk score", "score", [20, 22, 28, 35, 40, 55, 70, 68, 52, 40, 30, 24]), page="/oh/zoo", xs=MO)

# ---------------------------------------------------------------- ENVIRONMENT
_s("E1", 1, "Household drinking water samples are collected in labelled bottles and tested at CSIR-NIO. Results arrive automatically and are shown by ward with simple safe or unsafe advice.",
   "Water sample collectors, lab staff, ward members, medical officers", ["Bottle labels and chain of custody", "Automatic result intake", "Ward water map", "Unsafe-water follow-up list", "Advice to households"],
   [("CSIR-NIO lab results", True), ("JJM WQMIS", True)], ["BIS 10500 drinking-water limits", "LGD codes"], "Results from every collected bottle reach the household within 7 days.",
   [("Samples tested", 520, "sample"), ("Unsafe for drinking", "22%", "sample"), ("E. coli found", "18%", "sample"), ("Waiting for result", 34, "sample")],
   ["Ward", "Samples", "E. coli found", "High salinity", "Unsafe"], [["1", 48, "15%", "10%", "19%"], ["2", 52, "22%", "14%", "27%"], ["3", 44, "25%", "20%", "33%"], ["4", 60, "10%", "8%", "13%"], ["5", 41, "20%", "18%", "28%"], ["6", 55, "12%", "6%", "15%"]],
   ("Share of samples unsafe", "%", [14, 15, 17, 19, 22, 26, 28, 25, 22, 20, 18, 16]), page="/oh/env", xs=MO)
_s("E2", 1, "Daily weather, tides and rain for each coastal site, with advisories translated into simple messages for fishers and families.",
   "Coordinators, ward members, fishers, scientists", ["Daily weather and tide table", "Forecast per site", "Advisory approval and sending", "Rainfall alerts", "Tide-linked flooding warning"],
   [("IMD forecast", False), ("Tide tables (INCOIS)", True)], ["IMD alert colours", "LGD codes"], "Advisories are issued within 2 hours of a forecast warning.",
   [("Rain today", "12 mm", "sample"), ("High tide", "1.1 m", "14:20"), ("Advisories sent", 18, "this month"), ("Sites with alerts", 2, "sample")],
   ["Site", "Rain 24h", "High tide", "Wind", "Advisory"], [["Vypin", "14 mm", "1.1 m", "22 km/h", "Watch"], ["Munambam", "9 mm", "1.0 m", "26 km/h", "Watch"], ["Chellanam", "20 mm", "1.2 m", "30 km/h", "Warning"], ["Azhikode", "5 mm", "0.9 m", "15 km/h", "Normal"], ["Njarakkal", "12 mm", "1.1 m", "20 km/h", "Normal"]],
   ("Daily rain", "mm", [0, 2, 6, 14, 30, 12, 4, 18, 9, 0, 3, 12]), page="/", xs=["D%d" % i for i in range(1, 13)])
_s("E3", 1, "Coastal and backwater stations measure salinity, oxygen, temperature and chlorophyll so changes in the ecosystem are seen early.",
   "Scientists, fisheries officers, coordinators", ["Station readings table", "Cell-level map", "Satellite chlorophyll layer", "Threshold alerts", "Season comparison"],
   [("CSIR-NIO coastal stations", True), ("Satellite ocean colour product", True)], ["CSV and GeoJSON", "Darwin Core where species recorded"], "All stations send readings at least weekly.",
   [("Stations reporting", "5 of 6", "sample"), ("Salinity range", "8 to 33 psu", "sample"), ("Low oxygen cells", 1, "sample"), ("Chlorophyll high", 2, "sample")],
   ["Station", "Salinity", "Oxygen mg/L", "Temp C", "Chlorophyll"], [["Station 1", 28, 6.2, 29.1, "Low"], ["Station 2", 22, 5.1, 29.8, "Medium"], ["Station 3", 15, 4.2, 30.4, "High"], ["Station 4", 31, 6.5, 28.7, "Low"], ["Station 5", 9, 3.8, 30.9, "High"]],
   ("Salinity at Station 3", "psu", [30, 29, 27, 24, 18, 12, 8, 6, 10, 16, 22, 27]), page="/oh/env", xs=MO)
_s("E4", 1, "A daily index per coastal cell combines water temperature, salinity and algal bloom signals to estimate Vibrio risk, shown as Normal, Watch, Warning or Alert.",
   "Scientists, medical officers, fisher cooperatives", ["Daily index per cell", "Index history", "Link to fisher illness (H9)", "Alert messages", "Weights review by scientists"],
   [("E3 station data", False), ("Satellite sea-surface temperature", True)], ["Risk scale Normal/Watch/Warning/Alert"], "The index is calibrated against illness data for one full season.",
   [("Cells at Normal", 4, "sample"), ("Cells at Watch", 2, "sample"), ("Cells at Warning", 1, "sample"), ("Highest index", 71, "sample")],
   ["Cell", "Index", "Level", "Main driver", "Change"], [["C1", 32, "Normal", "Temperature", "0"], ["C2", 45, "Watch", "Salinity", "+6"], ["C3", 71, "Warning", "Bloom", "+12"], ["C4", 28, "Normal", "Temperature", "-2"], ["C5", 52, "Watch", "Temperature", "+3"], ["C6", 30, "Normal", "Salinity", "-1"]],
   ("Index for cell C3", "index", [22, 25, 30, 34, 40, 48, 55, 62, 68, 71, 66, 58]), page="/oh/env")
_s("E5", 2, "Counts mosquito larvae in homes and neighbourhoods. The House Index, Container Index and Breteau Index show where breeding is highest so teams act before dengue rises.",
   "JHIs, ASHA workers, district vector-borne disease officer, panchayat", ["Household larval survey form", "House, Container and Breteau indices by ward", "Hot-spot map of breeding", "Source reduction task list", "Link to dengue cases (H7)"],
   [("Health inspector surveys", False), ("Ovitrap and adult mosquito data", True), ("District VBD unit", True)], ["WHO larval indices (HI, CI, BI)", "NCVBDC guidelines", "LGD codes"],
   "Larval indices are reported for every pilot ward each month in season.",
   [("House Index", "14%", "sample"), ("Container Index", "9%", "sample"), ("Breteau Index", 31, "sample"), ("Wards over threshold", 3, "sample")],
   ["Ward", "Houses checked", "House Index", "Container Index", "Breteau Index"], [["2", 40, "20%", "12%", 42], ["4", 38, "16%", "10%", 34], ["7", 42, "12%", "8%", 25], ["9", 35, "9%", "6%", 18], ["11", 44, "18%", "11%", 38], ["13", 39, "8%", "5%", 15]],
   ("Breteau Index", "index", [12, 14, 18, 22, 28, 35, 40, 38, 33, 28, 22, 16]), xs=MO)
_s("E6", 2, "Temperature, heat index and rainfall for each ward, built from stations and satellites, so ward teams see local climate rather than only the district average.",
   "ASHA workers, ward members, scientists, disaster teams", ["Ward climate cards", "Heat and rain alerts", "Ward comparison table", "Link to heat illness (H8)", "Monthly climate bulletin"],
   [("IMD gridded data", True), ("Local automatic weather stations", True)], ["IMD heat index", "LGD ward codes", "CSV and GeoJSON"], "Every ward has a daily climate record and alerts feed the Event Desk.",
   [("Hottest ward", "Ward 6", "41 C"), ("Rain this month", "186 mm", "sample"), ("Wards on heat alert", 4, "sample"), ("Dry days", 9, "sample")],
   ["Ward", "Max temp C", "Heat index", "Rain mm", "Level"], [["1", 36, 41, 12, "Watch"], ["2", 37, 43, 9, "Warning"], ["3", 35, 39, 18, "Normal"], ["4", 38, 44, 7, "Warning"], ["5", 36, 40, 15, "Watch"], ["6", 39, 46, 5, "Alert"]],
   ("Average max temperature", "C", [31, 32, 34, 36, 37, 35, 31, 30, 31, 32, 32, 31]), xs=MO)
_s("E7", 1, "Samples canals and drains for bacteria, nutrients and sewage markers to see where wastewater reaches homes and the sea.",
   "Scientists, panchayat engineers, sanitation officers", ["Canal sampling log", "Pollution hot spots", "Link to diarrhoea cases", "Rain-after-sewage-overflow alert", "Open data export"],
   [("Pilot canal sites", True), ("CSIR-NIO lab", True)], ["Faecal indicator organisms", "CSV and GeoJSON"], "Canal data are compared with illness reports for every pilot canal.",
   [("Sites sampled", 8, "sample"), ("High faecal indicator", 3, "sample"), ("Overflow reports", 5, "sample"), ("Linked wards", 4, "sample")],
   ["Site", "Faecal indicator", "Ammonia", "Odour", "Level"], [["Canal A", "High", "1.8", "Yes", "Warning"], ["Canal B", "Medium", "0.9", "No", "Watch"], ["Drain C", "High", "2.4", "Yes", "Alert"], ["Canal D", "Low", "0.3", "No", "Normal"], ["Drain E", "Medium", "1.1", "Yes", "Watch"]],
   ("Faecal indicator, Canal A", "log count", [2.1, 2.4, 2.8, 3.4, 3.8, 3.6, 3.1, 2.9, 3.3, 3.9, 3.5, 3.0]), page="/oh/pilots", xs=MO)
_s("E8", 1, "Checks bathing wells, ponds and beaches for bacteria and for the amoeba that causes meningoencephalitis, and posts simple advice to bathers.",
   "Panchayat, scientists, medical officers", ["Bathing site sampling", "Amoeba screen results", "Closure or caution advice", "Public notice board", "Link to cases"],
   [("Pilot bathing sites", True), ("CSIR-NIO lab", True)], ["WHO recreational water guidance", "LGD codes"], "Every pilot bathing site has a posted status and a water test each month.",
   [("Sites tested", 7, "sample"), ("Caution", 2, "sample"), ("Closed", 1, "sample"), ("Amoeba positive", 1, "sample")],
   ["Site", "Type", "Bacteria", "Amoeba", "Advice"], [["Pond 1", "Pond", "Low", "Not found", "Open"], ["Well 2", "Well", "Medium", "Not found", "Caution"], ["Beach 3", "Beach", "Low", "Not tested", "Open"], ["Pond 4", "Pond", "High", "Found", "Closed"], ["Well 5", "Well", "Medium", "Not found", "Caution"]],
   ("Sites open", "sites", [6, 6, 5, 5, 4, 4, 4, 5, 5, 6, 6, 6]), page="/oh/pilots", xs=MO)
_s("E9", 1, "Tests fish and shellfish at landing centres for Vibrio and other hazards so unsafe catch is found before it is sold.",
   "Fisheries officers, food safety officers, scientists", ["Landing-centre sampling", "Vibrio in catch", "Cold-chain checks", "Seafood illness link", "Advice to sellers"],
   [("Landing-centre sampling", True), ("CSIR-NIO lab", True)], ["FSSAI limits", "Vibrio species names"], "Every pilot landing centre has a monthly catch test summary.",
   [("Samples tested", 96, "sample"), ("Vibrio found", "17%", "sample"), ("Shellfish positive", "26%", "sample"), ("Cold-chain failures", 4, "sample")],
   ["Landing centre", "Samples", "Vibrio found", "Cold chain", "Level"], [["Munambam", 28, "21%", "OK", "Watch"], ["Chellanam", 22, "14%", "Fail", "Watch"], ["Vypin", 18, "11%", "OK", "Normal"], ["Azhikode", 16, "25%", "OK", "Warning"], ["Njarakkal", 12, "8%", "OK", "Normal"]],
   ("Share of catch samples with Vibrio", "%", [8, 10, 12, 15, 20, 24, 28, 22, 18, 14, 11, 9]), page="/oh/pilots", xs=MO)
_s("E10", 3, "Combines land use, plastic and chemical pollution, industry and reclamation with health data, so planning decisions can consider health effects of pollution.",
   "Pollution control board, panchayat planners, scientists", ["Pollution source register", "Land use change layer", "Exposure map by ward", "Link to illness and fish kills", "Planner brief"],
   [("State Pollution Control Board", True), ("Land use satellite layers", True), ("LSGI plans", True)], ["CSV and GeoJSON", "LGD codes"], "Pollution layers are linked to health indicators for all onboarded LSGIs.",
   [("Registered sources", 42, "sample"), ("Wards with high exposure", 3, "sample"), ("Land use change", "4%", "in 5 years"), ("Linked incidents", 7, "sample")],
   ["Source type", "Count", "Nearest ward", "Exposure", "Linked events"], [["Seafood processing", 9, "4", "High", 3], ["Dumping site", 6, "7", "High", 2], ["Boat yard", 8, "2", "Medium", 1], ["Plastic waste heap", 11, "5", "Medium", 1], ["Hospital outfall", 3, "9", "Low", 0], ["Reclaimed land", 5, "6", "Medium", 0]],
   ("Registered pollution sources", "sources", [10, 14, 19, 23, 27, 31, 34, 36, 38, 40, 41, 42]), xs=MO)

_s("E11", 1, "A living register of the plants, animals and fungi of each panchayat and school, built with students, naturalists and the "
   "Biodiversity Management Committee and checked by experts. It shows which species matter for health (mosquito vectors, rat and bat "
   "reservoirs, toxic algal blooms, invasive snails) and links them to the vector, zoonosis, wildlife and water modules.",
   "Panchayats and Biodiversity Management Committees, schools, naturalists, experts, health and vector-control teams",
   ["Library and herbarium with scanned sheets", "Is this in my area? photo check", "Contributions with expert validation", "Acknowledgements and certificates",
    "Full change history", "Darwin Core export"],
   [("Schools, naturalists and the public", False), ("Panchayat biodiversity register (paper)", True), ("Partner herbarium and experts", True)],
   ["Darwin Core (GBIF)", "IUCN Red List categories", "People's Biodiversity Register format (NBA)"],
   "Every onboarded panchayat has its register online, with at least one school contributing and an expert reviewing.",
   [("Species in the register", 44, "demo"), ("Contributions accepted", 31, "demo"), ("One Health relevant species", 26, "demo"), ("Schools contributing", 2, "demo")],
   ["Group", "Species", "Seen at schools", "One Health relevant", "Awaiting expert"],
   [["Plants and algae", 14, 2, 8, 0], ["Insects", 10, 5, 5, 2], ["Crabs, clams, snails and spiders", 6, 2, 5, 0], ["Fish and amphibians", 4, 1, 2, 0],
    ["Reptiles, birds and mammals", 10, 1, 6, 1]],
   ("Species in the register", "species", [20, 22, 25, 27, 30, 32, 35, 37, 39, 41, 43, 44]), page="/biodiversity?demo=1", xs=MO)

# ---------------------------------------------------------------- ONE HEALTH TOOLS
_s("X1", 1, "The Brain joins household, human, animal and environment records in one safe place. It answers questions such as which wards have unsafe water and fever together.",
   "Scientists, coordinators, district officers", ["Question builder across datasets", "Entity timeline for a household", "Partner dataset upload and API keys", "Role-based access", "Saved questions"],
   [("All observatory modules", False), ("Partner datasets", True)], ["CSV and GeoJSON", "LGD codes", "FHIR-style export"], "Every module's data can be queried together by approved roles.",
   [("Datasets", 14, "sample"), ("Records", "86,400", "sample"), ("Saved questions", 23, "sample"), ("Partner keys", 3, "sample")],
   ["Dataset", "Source module", "Records", "Last refresh", "Access"], [["Household", "H1", "1,248", "Today", "Staff"], ["Illness reports", "H2", "3,120", "Today", "Staff"], ["Water samples", "E1", "5,200", "Yesterday", "Scientists"], ["Animal events", "A2", "410", "Today", "Vets"], ["Weather", "E2", "12,000", "Today", "All"]],
   ("Records in the Brain", "thousands", [8, 14, 22, 30, 38, 46, 54, 62, 70, 76, 82, 86]), xs=MO, page="/")
_s("X2", 1, "Extends the Brain from households to animals, sites, facilities and coastal cells, so one question can follow a pathogen from a canal to a dog to a person.",
   "Scientists, coordinators", ["Household-to-coast graph", "Entity pages for sites and facilities", "Neighbour search within 2 km", "Cross-pillar linkage rules", "Graph export"],
   [("Sites and facilities list", True), ("All module records", False)], ["LGD codes", "GeoJSON"], "Households, animals, sites and coastal cells are linked in one graph.",
   [("Entity types", 7, "sample"), ("Links", "21,300", "sample"), ("Sites", 38, "sample"), ("Cross-pillar matches", 14, "sample")],
   ["Entity type", "Count", "Linked to households", "Linked to cells", "Source"], [["Household", 1248, "-", "Yes", "H1"], ["Animal holding", 410, "Yes", "Yes", "A1"], ["Site", 38, "Near", "Yes", "X2"], ["Facility", 12, "Near", "Yes", "X2"], ["Coastal cell", 6, "Near", "-", "E4"], ["Catchment", 5, "Yes", "Yes", "E7"]],
   ("Links in the graph", "thousands", [2, 4, 6, 9, 11, 13, 15, 17, 18, 19, 20, 21]), xs=MO, page="/oh")
_s("X3", 1, "A shared inbox where all human, animal and environment signals arrive, are checked, linked and closed with a note on why.",
   "Event Desk team, DSO, vet, scientists", ["Signal inbox", "Triage with required note", "Linking signals", "Escalation", "Weekly digest"],
   [("Signals from every module", False)], ["IDSP and WOAH terms", "Audit log"], "Every signal has a status and a recorded decision.",
   [("Open signals", 12, "sample"), ("New today", 3, "sample"), ("Escalated", 1, "sample"), ("Median time to triage", "9 h", "sample")],
   ["Signal", "Pillar", "Module", "Status", "Age"], [["Fever cluster ward 3", "Human", "H2", "Triage", "2 h"], ["Chicken deaths ward 4", "Animal", "A5", "Verified", "1 d"], ["Canal A faecal high", "Environment", "E7", "New", "3 h"], ["Bloom cell C3", "Environment", "E4", "Monitoring", "2 d"], ["Dog bites ward 3", "Animal", "A4", "Escalated", "1 d"]],
   ("Signals per week", "signals", [6, 8, 7, 10, 9, 12, 11, 14, 10, 12, 9, 12]), page="/oh/desk")
_s("X4", 1, "When two pillars signal in the same place, such as a bloom and fisher illness, the system raises a joint signal for the monthly joint risk review.",
   "DSO, vet, NIO lead, medical officers", ["Fusion rules (same ward, cell or 2 km)", "Joint risk assessment form", "Monthly review agenda", "Minutes export", "Rule performance check"],
   [("Event Desk signals", False)], ["Risk scale Normal/Watch/Warning/Alert"], "Joint review is held monthly and decisions are recorded.",
   [("Joint signals", 4, "sample"), ("Assessments open", 2, "sample"), ("Reviews held", 3, "sample"), ("Actions closed", "75%", "sample")],
   ["Place", "Pillars", "Risk", "Decision", "Owner"], [["Cell C3", "Env + Human", "Warning", "Advise fishers", "NIO lead"], ["Ward 4", "Animal + Human", "Watch", "Sample flocks", "Vet"], ["Ward 3", "Env + Human", "Watch", "Test water", "DSO"], ["Canal A", "Env + Animal", "Watch", "Resample", "NIO lead"], ["Ward 9", "Human + Animal", "Watch", "Vaccinate dogs", "Vet"]],
   ("Joint signals per month", "signals", [0, 1, 1, 2, 2, 3, 4, 3, 5, 4, 4, 4]), xs=MO, page="/oh/review")
_s("X5", 1, "Guides the response to an outbreak: rules for each disease, response checklists, drafts of notices and a record of what was done and when.",
   "DSO, medical officers, response team", ["Disease playbooks", "Response checklist", "Draft notices", "Contact tracing sheets", "After-action review"],
   [("IDSP alerts", False), ("Brain data", False)], ["IDSP definitions", "State outbreak guidelines"], "Playbooks are used in drills and live events.",
   [("Active responses", 1, "sample"), ("Playbooks", 9, "sample"), ("Drills this year", 2, "sample"), ("Median to first action", "5 h", "sample")],
   ["Event", "Disease", "Stage", "Tasks done", "Lead"], [["Cluster ward 3", "Diarrhoea", "Investigation", "6 of 10", "MO"], ["Bites ward 3", "Rabies", "Response", "4 of 6", "Vet"], ["Dengue ward 2", "Dengue", "Control", "9 of 12", "JHI"], ["Drill 1", "Cholera", "Closed", "10 of 10", "DSO"], ["Drill 2", "Leptospirosis", "Closed", "8 of 8", "MO"]],
   ("Responses opened", "events", [0, 1, 0, 2, 1, 1, 3, 2, 1, 2, 1, 1]), xs=MO, page="/epidemic")
_s("X6", 1, "Tracks antimicrobial resistance across water, poultry and people with the WHO Tricycle method, and links antibiotic use to resistance findings.",
   "Scientists, veterinarians, microbiologists", ["ESBL E. coli results", "Antibiotic use survey", "Annual AMR report", "Resistance map", "Link to hospital data"],
   [("NIO and partner labs", True), ("Hospital lab", True)], ["WHO Tricycle protocol", "CLSI breakpoints"], "An annual AMR report is published.",
   [("Isolates tested", 180, "sample"), ("ESBL positive", "34%", "sample"), ("Poultry share", "52%", "sample"), ("Water share", "21%", "sample")],
   ["Source", "Tested", "ESBL positive", "Share", "Change"], [["Human", 60, 22, "37%", "+2"], ["Poultry", 50, 26, "52%", "-1"], ["Water", 40, 8, "20%", "+1"], ["Fish", 20, 5, "25%", "0"], ["Wastewater", 10, 6, "60%", "+3"]],
   ("ESBL positive share", "%", [28, 29, 31, 30, 32, 33, 33, 34, 35, 34, 34, 34]), xs=MO, page="/oh/amr")
_s("X7", 1, "Keeps the register of data-sharing agreements, MoUs, SOPs and ethics approvals, and warns when one is about to expire.",
   "Coordinators, partners, ethics committee", ["Agreement register", "Expiry reminders", "Linked data feeds", "Audit log", "Public summary"],
   [("Partner agreements", True)], ["Data protection rules", "Open formats"], "Every data flow has a current agreement.",
   [("Agreements", 11, "sample"), ("Expiring in 60 days", 2, "sample"), ("SOPs", 8, "sample"), ("Ethics approvals", 3, "sample")],
   ["Item", "Partner", "Type", "Expires", "Status"], [["Water data MoU", "CSIR-NIO", "MoU", "Mar 2028", "Active"], ["Vet sentinel", "Partner hospital", "Agreement", "Jun 2027", "Expiring"], ["IDSP sharing", "State IDSP", "Agreement", "Dec 2027", "Active"], ["Citizen science SOP", "Observatory", "SOP", "-", "Active"], ["Ethics approval", "IEC", "Approval", "Aug 2027", "Active"]],
   ("Agreements active", "agreements", [2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11, 11]), xs=MO, page="/oh/gov")
_s("X8", 2, "Turns warnings into clear messages for households, fishers, schools and the media, in Malayalam and English, after a doctor approves them.",
   "Coordinators, doctors, ward members, media officers", ["Message library", "Approval workflow", "WhatsApp send list", "Public alert page", "Reach and feedback"],
   [("Advisory rules", False), ("WhatsApp send list", False)], ["Plain-language standards", "Malayalam and English"], "Every alert has an approved message and reach tracking.",
   [("Messages sent", 240, "sample"), ("Approved in 2 h", "81%", "sample"), ("Languages", 2, "ml and en"), ("Replies", 36, "sample")],
   ["Topic", "Audience", "Language", "Approved", "Sent"], [["Heat alert", "Fishers", "ml", "Yes", 62], ["Boil water", "Ward 3", "ml", "Yes", 48], ["Dengue prevention", "Schools", "ml, en", "Yes", 75], ["Bloom caution", "Landing centres", "ml", "Yes", 31], ["Rabies drive", "Ward 6", "ml", "Pending", 0]],
   ("Messages sent per month", "messages", [8, 12, 15, 20, 22, 18, 25, 28, 30, 24, 22, 16]), xs=MO, page="/")
_s("X9", 1, "Volunteers record observations such as water colour, dead fish, mosquitoes and rain, pseudonymously. Scientists check each record before it is used.",
   "Citizen volunteers, scientists", ["Volunteer app", "Scientist QC queue", "Badges and feedback", "Open data export", "Training notes"],
   [("Volunteer submissions", False)], ["Darwin Core", "CSV and GeoJSON", "Consent and privacy rules"], "Volunteers contribute records that pass quality checks.",
   [("Volunteers", 74, "sample"), ("Records", 530, "sample"), ("Passed QC", "88%", "sample"), ("Active this month", 31, "sample")],
   ["Observation", "Count", "Passed QC", "Top ward", "Link"], [["Dead fish", 38, "92%", "5", "A7"], ["Mosquito breeding", 120, "85%", "2", "E5"], ["Water colour", 90, "80%", "3", "E1"], ["Rain gauge", 210, "95%", "4", "E2"], ["Bird deaths", 32, "88%", "7", "A5"]],
   ("Volunteer records per month", "records", [15, 22, 30, 40, 48, 55, 60, 52, 48, 50, 55, 55]), xs=MO, page="/oh/citizen")
_s("X10", 2, "Short courses and job aids for ASHA workers, JHIs, vets and panchayat members on One Health surveillance, in Malayalam and English.",
   "ASHA workers, JHIs, vets, panchayat staff, trainers", ["Course catalogue", "Short videos and job aids", "Quiz and certificate", "Field drills", "Training coverage by ward"],
   [("Training content from partners", True), ("Kerala health training institutes", True)], ["Plain-language standards", "Open educational formats"], "Staff in all pilot LSGIs complete the core course.",
   [("Learners", 210, "sample"), ("Completed core course", "64%", "sample"), ("Courses", 8, "sample"), ("Certificates", 134, "sample")],
   ["Course", "Audience", "Length", "Completed", "Language"], [["Community illness reporting", "ASHA", "45 min", 120, "ml"], ["Safe water testing", "ASHA, JHI", "30 min", 95, "ml"], ["Animal bites and rabies", "ASHA, vets", "40 min", 70, "ml, en"], ["Larval survey", "JHI", "60 min", 55, "ml"], ["Heat illness", "All", "25 min", 80, "ml, en"]],
   ("Certificates issued", "certificates", [5, 10, 18, 30, 44, 60, 75, 90, 105, 118, 128, 134]), xs=MO)
_s("X11", 2, "Shares cleaned, de-identified datasets and summary tables with researchers and the public, with data dictionaries and clear terms of use.",
   "Researchers, students, public health agencies", ["Open dataset catalogue", "Data dictionaries", "Request and approval workflow", "De-identification checks", "Citation guidance"],
   [("Observatory datasets", False), ("Research partners", True)], ["CSV and GeoJSON open formats", "Darwin Core", "FHIR-style resources"], "Open datasets are published with a dictionary and licence.",
   [("Open datasets", 9, "sample"), ("Downloads", 420, "sample"), ("Access requests", 12, "sample"), ("Papers using data", 2, "sample")],
   ["Dataset", "Pillar", "Rows", "Updated", "Licence"], [["Ward water quality", "Environment", "5,200", "Monthly", "CC BY"], ["Coastal stations", "Environment", "12,000", "Weekly", "CC BY"], ["Weekly illness counts", "Human", "800", "Weekly", "CC BY"], ["Animal events", "Animal", "410", "Monthly", "Request"], ["Larval indices", "Environment", "300", "Monthly", "CC BY"]],
   ("Dataset downloads per month", "downloads", [10, 14, 20, 28, 30, 34, 40, 38, 45, 50, 52, 59]), xs=MO)
_s("X12", 1, "Tracks whether the observatory is working: timeliness, completeness, actions taken and what the community says. Reports for funders and for learning.",
   "Coordinators, funders, evaluators", ["Indicator dashboard", "Quarterly report", "Learning log", "Community feedback", "OH-EpiCap self-assessment"],
   [("All modules", False), ("Funder indicator lists", True)], ["OH-EpiCap", "CSV open format"], "Quarterly reports use the same indicators every time.",
   [("Indicators tracked", 24, "sample"), ("On target", "71%", "sample"), ("Reports on time", "92%", "sample"), ("Learning notes", 18, "sample")],
   ["Indicator", "Target", "Now", "Status", "Owner"], [["Illness reports verified in 48 h", "90%", "87%", "Watch", "H2"], ["Water results in 7 days", "95%", "93%", "Watch", "E1"], ["Vet sentinel completeness", "90%", "92%", "Normal", "A3"], ["Joint reviews held", "12", "10", "Watch", "X4"], ["Households covered", "1,500", "1,248", "Watch", "H1"]],
   ("Indicators on target", "%", [40, 45, 50, 52, 58, 60, 62, 65, 66, 68, 70, 71]), xs=MO, page="/oh")
_s("X13", 2, "Counts the cost of illness and prevention, and checks who benefits: fishers, women, the elderly and poorer households, so action goes where it helps most.",
   "Economists, panchayat planners, funders", ["Cost of illness estimate", "Cost of response", "Equity breakdown by group", "Cost-effectiveness table", "Planner brief"],
   [("Programme budgets", True), ("Household survey income data", True), ("Hospital cost data", True)], ["WHO cost-effectiveness guidance", "LGD codes"], "A yearly cost and equity brief is shared with each LSGI.",
   [("Estimated illness cost", "Rs 18 lakh", "sample"), ("Prevention cost", "Rs 6 lakh", "sample"), ("Benefit per rupee", "Rs 3.0", "sample"), ("Lowest-coverage group", "Fisher women", "sample")],
   ["Group", "Illness cost per household", "Programme coverage", "Gap", "Priority"], [["Fisher households", "Rs 2,400", "54%", "High", "1"], ["Elderly living alone", "Rs 3,100", "48%", "High", "2"], ["Women-headed", "Rs 1,900", "62%", "Medium", "3"], ["Other households", "Rs 1,200", "78%", "Low", "5"], ["Migrant workers", "Rs 2,000", "35%", "High", "4"]],
   ("Illness cost avoided", "Rs lakh", [0.5, 0.9, 1.4, 2.0, 2.6, 3.2, 3.9, 4.5, 5.1, 5.8, 6.4, 7.0]), xs=MO)
_s("X14", 3, "Connects the observatory to national and state systems so data flows both ways: IHIP, the NOHM federated data system and the state One Health platform. Also onboards further coastal LSGIs.",
   "State and national surveillance teams, coordinators, evaluators", ["Connector status for IHIP, NOHM and state platform", "Data mapping and test exchange", "Onboarding checklist for new LSGIs", "Federation audit log", "External evaluation pack"],
   [("IHIP", True), ("NOHM federated data system", True), ("State One Health platform", True)], ["IHIP case definitions and formats", "FHIR-style resources", "LGD codes", "OH-EpiCap"], "At least 10 coastal LSGIs onboarded, data flow to IHIP and NOHM, external OH-EpiCap evaluation published.",
   [("LSGIs onboarded", "4 of 10", "sample"), ("Connectors live", "1 of 3", "sample"), ("Records exchanged", "12,400", "sample"), ("Evaluation", "Planned", "sample")],
   ["Connector", "Direction", "Mapped fields", "Test exchange", "Status"], [["IHIP", "Send", "18 of 22", "Passed", "Test"], ["NOHM", "Send and receive", "9 of 20", "Planned", "Not enabled"], ["State One Health platform", "Receive", "6 of 12", "Planned", "Not enabled"], ["Lab and genomics link", "Receive", "4 of 10", "Planned", "Not enabled"], ["External evaluation pack", "Export", "-", "Planned", "Not started"]],
   ("LSGIs onboarded", "LSGIs", [1, 1, 2, 2, 3, 3, 4, 5, 6, 7, 9, 10]), xs=MO)
_s("X15", 2, "Links the observatory to the MAGICS Project Hub so milestones, publications, funding and partner tasks can be seen next to the data.",
   "Programme managers, funders, partners", ["Milestone tracker", "Publication and output list", "Partner task list", "Funder summary", "Link to project hub"],
   [("MAGICS Project Hub", True)], ["Open formats", "Funder reporting templates"], "Milestones and outputs sync with the hub every month.",
   [("Milestones", 18, "sample"), ("Completed", 11, "sample"), ("Publications", 3, "sample"), ("Partner tasks open", 7, "sample")],
   ["Milestone", "Module", "Due", "Status", "Partner"], [["Water results pipeline", "E1", "Mar 2027", "Done", "NIO"], ["Vet sentinel live", "A3", "Jun 2027", "On track", "Vet partner"], ["Event Desk live", "X3", "Sep 2027", "On track", "DSO"], ["Open data release", "X11", "2028", "Planned", "Observatory"], ["Federation test", "X14", "2029", "Planned", "State"]],
   ("Milestones completed", "milestones", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11]), xs=MO)

assert len(SPECS) == 47, len(SPECS)
