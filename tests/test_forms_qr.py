"""Household QR forms: obs_tag_house, obs_office_entry, and W codes in obs_water_sample."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
ADDON = ["consent", "members_total", "n_under5", "n_over60", "households_sharing", "sampled_source_kind",
         "ill_2wk", "ill_count", "ill_symptoms", "workdays_lost", "schooldays_lost"]
COMMON = ["hh_code", "sticker_status", "head_name", "phone", "house_name", "landmark", "flat_no",
          "premises_id", "nio_record_ref"] + ADDON
REPEAT = ["bottle_code", "scope", "source_kind"]


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    out = tmp_path_factory.mktemp("forms")
    subprocess.run([sys.executable, str(ROOT / "forms" / "build_forms.py"), str(out)], check=True, cwd=ROOT)
    return out


def rows(dist, form):
    ws = load_workbook(dist / f"{form}.xlsx")["survey"]
    head = [c.value for c in ws[1]]
    return [dict(zip(head, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]


def test_forms_build(dist):
    for f in ("obs_tag_house", "obs_office_entry", "obs_water_sample"):
        assert (dist / f"{f}.xlsx").exists()


@pytest.mark.parametrize("form", ["obs_tag_house", "obs_office_entry"])
def test_contract_fields(dist, form):
    names = {r["name"] for r in rows(dist, form)}
    for n in COMMON + REPEAT + ["bottles"]:
        assert n in names, n


def test_tag_house_has_one_geopoint_default_widget(dist):
    gp = [r for r in rows(dist, "obs_tag_house") if r["type"] == "geopoint"]
    assert [r["name"] for r in gp] == ["loc"]
    assert gp[0]["required"] == "yes"
    assert not gp[0]["appearance"]          # no placement-map: coordinates cannot be typed
    assert "warning-accuracy=50" in gp[0]["parameters"]


def test_office_entry_has_no_geopoint(dist):
    r = rows(dist, "obs_office_entry")
    assert not [x for x in r if "geo" in (x["type"] or "")]
    assert not [x for x in r if x["name"] in ("loc", "camp_gps", "gps")]
    names = {x["name"] for x in r}
    assert {"collected_on", "collector"} <= names
    assert next(x for x in r if x["name"] == "collected_on")["constraint"] == ". <= today()"


def test_addon_gated_on_consent_and_first(dist):
    r = rows(dist, "obs_tag_house")
    names = [x["name"] for x in r]
    assert names.index("consent") < names.index("members_total")
    for x in r:
        if x["name"] in ADDON[1:]:
            assert "${consent}='yes'" in x["relevant"], x["name"]


def test_symptoms_choices(dist):
    wb = load_workbook(dist / "obs_tag_house.xlsx")
    ch = [[c.value for c in row] for row in wb["choices"].iter_rows(min_row=2)]
    sym = {c[1] for c in ch if c[0] == "symptom"}
    assert sym == {"diarrhoea", "vomiting", "fever", "jaundice"}
    assert {c[1] for c in ch if c[0] == "sticker"} == {"on_wall", "inside_door", "pending", "refused"}
    assert {c[1] for c in ch if c[0] == "scope"} == {"this_house", "shared"}
    kinds = {c[1] for c in ch if c[0] == "source_kind"}
    assert {"piped", "open_well", "borewell", "public_well", "public_tap", "tanker", "sump", "pond",
            "backwater", "packaged", "rainwater", "other"} == kinds


def test_code_constraints_accept_kl_legacy_and_w(dist):
    r = {x["name"]: x for x in rows(dist, "obs_tag_house")}
    assert r["hh_scan"]["constraint"].count("KL[0-9]{13}") == 1
    assert "[A-Z]{2,5}-[0-9]{3,4}" in r["hh_scan"]["constraint"]
    r2 = {x["name"]: x for x in rows(dist, "obs_water_sample")}
    for con in (r["bottle_scan"]["constraint"], r2["sample_id"]["constraint"]):
        assert "W[0-9]{9}" in con and "WS-[0-9]{6}" in con
    assert r["phone"]["constraint"] == "regex(., '^[6-9][0-9]{9}$')"


def test_malayalam_labels(dist):
    for form in ("obs_tag_house", "obs_office_entry"):
        for x in rows(dist, form):
            if x["label::English (en)"] and x["type"] not in ("calculate",):
                assert x["label::Malayalam (ml)"], (form, x["name"])


@pytest.mark.parametrize("form", ["obs_tag_house", "obs_office_entry", "obs_water_sample"])
def test_pyxform_converts(dist, form):
    pytest.importorskip("pyxform")
    from pyxform.xls2xform import convert
    res = convert(xlsform=str(dist / f"{form}.xlsx"), validate=False)
    assert res.xform and f'id="{form}"' in res.xform


@pytest.mark.skipif(not shutil.which("java"), reason="ODK Validate needs Java")
@pytest.mark.parametrize("form", ["obs_tag_house", "obs_office_entry", "obs_water_sample"])
def test_odk_validate(dist, form):
    pytest.importorskip("pyxform")
    from pyxform.xls2xform import convert
    convert(xlsform=str(dist / f"{form}.xlsx"), validate=True)
