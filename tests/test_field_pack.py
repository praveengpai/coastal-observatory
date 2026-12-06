import csv
import os

import pytest

from app import ids
from tools import field_pack as fp


def test_barcode_svg_module_width_and_quiet_zone():
    svg = fp.barcode_svg(ids.make_bottle(26, 1))
    bars, total = fp.code128_modules(ids.make_bottle(26, 1))
    assert fp.MODULE_MM >= 0.33 and fp.QUIET_MODULES >= 10
    assert bars[0][0] == 0 and total > 90
    assert f'viewBox="0 0 {total + 2 * fp.QUIET_MODULES} 1"' in svg


def test_bottle_codes_valid_and_unique():
    codes = fp.bottle_codes(1, 300)
    assert len(set(codes)) == 300
    assert all(ids.parse_bottle(c) for c in codes)
    assert codes[122] == ids.make_bottle(26, 123)


def test_make_bottles_small_batch(tmp_path):
    pdf, reg = fp.make_bottles(1, 9, 26, str(tmp_path))
    assert os.path.getsize(pdf) > 5000 and open(pdf, "rb").read(4) == b"%PDF"
    rows = list(csv.DictReader(open(reg, encoding="utf-8")))
    assert [r["serial"] for r in rows] == [str(n) for n in range(1, 10)]
    assert rows[0]["display"] == ids.display_bottle(rows[0]["code"]) == "W26-000001-0"
    assert all(ids.parse_bottle(r["code"]) for r in rows)


def test_bad_range():
    with pytest.raises(SystemExit):
        fp.make_bottles(5, 1)


def test_addon_and_slip_pdfs(tmp_path):
    a = fp.make_addon(str(tmp_path))
    s = fp.make_slip(str(tmp_path))
    for p in (a, s):
        assert open(p, "rb").read(4) == b"%PDF"
    assert "MAGICS" in fp.addon_html() and "13 December 2026" in fp.slip_html()
