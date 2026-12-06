"""Structured QR illness report: symptom -> IDSP syndrome mapping and the danger flag (pure functions)."""
from app import idsp
from app import symptom_report as sr


def syndromes(symptoms, fever_days=None, danger=()):
    return [idsp._from_condition(c, fever_days)[0] for c in sr.conditions(symptoms, fever_days, danger)]


def test_mapping_to_form_s_syndromes():
    assert sr.conditions(["fever"], 2) == ["fever"] and syndromes(["fever"], 2) == ["fever_lt7"]
    assert syndromes(["fever"], 8) == ["fever_ge7"]
    assert sr.conditions(["diarrhoea", "fever"], 1) == ["diarrhoea", "fever"]
    assert syndromes(["diarrhoea", "blood_stool"]) == ["lws_blood"]
    assert syndromes(["vomiting"]) == ["lws"]                          # as before: vomiting alone is diarrhoeal
    assert sr.conditions(["vomiting", "fever"], 1) == ["fever"]        # with fever: not a stools case
    assert syndromes(["jaundice"]) == ["jaundice"]
    assert syndromes(["cough_2w"]) == ["cough_2w"]
    assert syndromes(["cough_2w", "fever"], 20) == ["cough_fever_2w"]    # one respiratory case, not also a fever case
    assert syndromes(["fever", "rash"], 2) == ["fever_rash"]
    assert syndromes(["fever"], 2, ["bleeding"]) == ["fever_bleed"]
    assert syndromes(["fever"], 2, ["fits"]) == ["fever_altered"]
    assert syndromes(["fever", "breathless"], 2) == ["ili"]
    assert syndromes(["animal_bite"]) == ["animal_bite"]
    assert sr.conditions(["red_eyes"]) == ["other"] and sr.conditions(["joint_pain", "body_ache"]) == ["other"]
    for code in sr.SYMPTOMS:                     # every symptom alone maps to a syndrome or to 'other'
        for c in sr.conditions([code], 2):
            assert c == "other" or idsp._from_condition(c, 2)[0] in idsp.S_LABEL


def test_old_symptom_codes_still_valid():
    assert set(sr.LEGACY_SYMPTOMS) <= set(sr.SYMPTOMS)


def test_danger_flag():
    assert sr.is_danger(["drowsy"])
    assert not sr.is_danger([], ["diarrhoea"], age=3)
    assert sr.is_danger([], ["blood_stool"], age=3) and sr.is_danger([], ["blood_stool"], age_group="u5")
    assert not sr.is_danger([], ["blood_stool"], age_group="15_59")


def test_every_label_in_both_languages():
    for table in (sr.SYMPTOM_LABELS, sr.DANGER_LABELS, sr.AGE_GROUP_LABELS, sr.SEX_LABELS, sr.ONSET_LABELS,
                  sr.CARE_LABELS):
        for en, ml in table.values():
            assert en and ml and any("ഀ" <= ch <= "ൿ" for ch in ml)
