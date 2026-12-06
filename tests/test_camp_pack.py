import csv
import os
import shutil
import subprocess

import pytest

from tools import camp_pack as cp

BRIEF = {
    "vitals": "sbp dbp pulse spo2 temp_c weight_kg height_cm rbs hb",
    "ecg": "ecg_done ecg_result ecg_refer",
    "eye": "va_r va_l cataract retinopathy glaucoma_suspect other_eye spectacles_advised eye_refer",
    "dental": "caries_n missing_n periodontal oral_lesion dental_refer",
    "ent": "ear_wax ear_discharge nasal throat ent_refer",
    "hearing": "hearing_r hearing_l hearing_aid_advised hearing_refer",
    "genmed": "htn dm copd_asthma cad ckd anaemia thyroid arthritis epilepsy mental_health other_dx genmed_refer",
    "derm": "fungal scabies eczema psoriasis leprosy_suspect other_skin derm_refer",
    "fall": "falls_12m tug_seconds fear_of_falling fall_risk fall_refer",
    "dementia": "minicog cognitive_concern dementia_refer",
}
HAVE_PDF_TOOLS = bool(shutil.which("pdftoppm"))


def _pages(pdf):
    out = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout
    return int([l for l in out.splitlines() if l.startswith("Pages:")][0].split()[1])


def _decode(pdf, page, tmp_path, dpi=200):
    import zxingcpp
    from PIL import Image
    base = str(tmp_path / "pg")
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-f", str(page), "-l", str(page), pdf, base], check=True)
    f = [x for x in os.listdir(tmp_path) if x.startswith("pg") and x.endswith(".png")][0]
    img = Image.open(tmp_path / f)
    os.remove(tmp_path / f)
    return {(r.format.name, r.text) for r in zxingcpp.read_barcodes(img)}


def test_station_keys_and_fields_match_brief():
    assert list(cp.STATIONS) == list(BRIEF)
    for k, names in BRIEF.items():
        assert [f.name for f in cp.STATIONS[k][2]] == names.split()


def test_csv_templates_headers_equal_contract(tmp_path):
    cp.write_templates(str(tmp_path))
    for k, names in BRIEF.items():
        with open(tmp_path / f"station_{k}.csv", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        assert rows[0] == ["camp_id", "op_no", "sheet_no", "row_no"] + names.split() + ["remarks"]
        assert len(rows) == 2 and "EXAMPLE" in rows[1][-1] and len(rows[1]) == len(rows[0])
    with open(tmp_path / "registration.csv", encoding="utf-8") as fh:
        assert next(csv.reader(fh)) == "camp_id op_no name age sex phone hh_code".split()


def test_repo_templates_up_to_date(tmp_path):
    cp.write_templates(str(tmp_path))
    for f in os.listdir(tmp_path):
        assert open(tmp_path / f, encoding="utf-8").read() == open(os.path.join(cp.CSV_DIR, f), encoding="utf-8").read(), f


def test_op_range_validation():
    with pytest.raises(SystemExit):
        cp.make_case_sheets(0, 5, "/tmp")
    with pytest.raises(SystemExit):
        cp.make_stickers(5, 1000, out_dir="/tmp")


def test_case_sheets_small_range_and_decode(tmp_path):
    pdf = cp.make_case_sheets(47, 49, str(tmp_path))
    assert os.path.basename(pdf) == "case_sheets_OP047-049.pdf"
    if not HAVE_PDF_TOOLS:
        pytest.skip("poppler missing")
    assert _pages(pdf) == 3
    got = _decode(pdf, 1, tmp_path)
    assert ("Code128", "072612131047") in got        # same payload as the OP sticker labels


def test_stickers_both_layouts(tmp_path):
    for layout, per_page in (("84", 8), ("65", 5)):
        pdf = cp.make_stickers(1, per_page + 1, layout, False, str(tmp_path))
        if HAVE_PDF_TOOLS:
            assert _pages(pdf) == 2
    if HAVE_PDF_TOOLS:
        pdf = cp.make_stickers(1, 8, "84", False, str(tmp_path))
        got = {t for f, t in _decode(pdf, 1, tmp_path, 300) if f == "Code128"}
        assert {"072612131001", "072612131008"} <= got


def test_counter_sheets_and_register(tmp_path):
    pdfs = cp.make_counter_sheets(["vitals", "genmed"], str(tmp_path))
    reg = cp.make_register(str(tmp_path))
    if not HAVE_PDF_TOOLS:
        return
    for p in pdfs + [reg]:
        assert _pages(p) == 2
    assert ("QRCode", "C-07-261213-1|vitals|sheet") in _decode(pdfs[0], 1, tmp_path)
    assert ("QRCode", "C-07-261213-1|registration|sheet") in _decode(reg, 2, tmp_path)


def test_all_counter_pages_build_with_15_rows():
    for k in cp.STATION_KEYS:
        h = cp.counter_page(k)
        assert h.count("stick OP label here") == cp.N_ROWS


def test_water_reports_demo_db(tmp_path):
    db = cp.demo_session()
    rows = cp.collect_water_data(db)
    assert [r["overall"] for r in rows if r["ward_no"] == 7] == ["unsafe", "safe", "pending"]
    assert rows[-1]["hh_id"] == "CVB-014" and rows[-1]["overall"] == "unsafe"       # legacy ids sorted last, counts-only result
    assert [r["ward_no"] for r in rows if r["ward_no"]] == sorted(r["ward_no"] for r in rows if r["ward_no"])
    assert len(cp.collect_water_data(db, ward=12)) == 3
    import datetime as dt
    assert cp.collect_water_data(db, date_from=dt.date(2027, 1, 1)) == []
    res = cp.make_water_reports(db, str(tmp_path), sample=True)
    assert os.path.basename(res[0]) == "water_reports_SAMPLE.pdf"
    assert os.path.exists(res[1])


def test_classify_legacy_results():
    class R:
        def __init__(self, **k):
            self.positive = self.ecoli_cfu = self.coliform_cfu = self.vibrio = None
            self.__dict__.update(k)
    assert cp.classify_sample([])["status"] == "pending"
    assert cp.classify_sample([R()])["status"] == "pending"
    assert cp.classify_sample([R(positive=False)])["status"] == "safe"
    assert cp.classify_sample([R(positive=True)])["status"] == "unsafe"
    assert cp.classify_sample([R(ecoli_cfu=2)])["detail"] == "E. coli detected"
    assert cp.classify_sample([R(coliform_cfu=0, ecoli_cfu=0)])["status"] == "safe"
    assert cp.classify_sample([R(positive=False, coliform_cfu=5)])["status"] == "unsafe"   # contradiction -> conservative
