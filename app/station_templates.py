"""CSV and XLSX templates for the registration register and each counter (docs/SCAN_TO_EXCEL.md).

The xlsx has data-validation dropdowns and number ranges, so a person reviewing in Excel can only pick valid
values. The data sheet is always the FIRST sheet (the importer reads the first sheet only)."""
import csv
import io

from .station_spec import KEYS, REG_COLS, STATIONS, columns

VA_COMMON = "6/6,6/9,6/12,6/18,6/24,6/36,6/60,3/60,CF,HM,PL,NPL"
MAX_ROWS = 1000
TEMPLATE_KEYS = ["registration"] + KEYS


def template_columns(key: str) -> list[str]:
    return REG_COLS if key == "registration" else columns(key)


def filename(key: str, ext: str) -> str:
    return f"{'registration' if key == 'registration' else 'station_' + key}.{ext}"


def build_csv(key: str) -> str:
    out = io.StringIO()
    csv.writer(out).writerow(template_columns(key))
    return out.getvalue()


def build_xlsx(key: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "data"
    cols = template_columns(key)
    ws.append(cols)
    for i, c in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E5F")
        ws.column_dimensions[get_column_letter(i)].width = max(10, len(c) + 3)
    ws.freeze_panes = "C2"
    guide = wb.create_sheet("guide")
    guide.append(["column", "allowed values"])

    def add(col, dv, note):
        dv.showErrorMessage = True
        dv.errorTitle = "Not allowed"
        ws.add_data_validation(dv)
        letter = get_column_letter(cols.index(col) + 1)
        dv.add(f"{letter}2:{letter}{MAX_ROWS}")
        guide.append([col, note])

    def lst(values, strict=True):
        dv = DataValidation(type="list", formula1='"' + values + '"', allow_blank=True)
        dv.error = "Pick a value from the list." if strict else "Unusual value: check against the paper."
        if not strict:
            dv.errorStyle = "warning"
        return dv

    def whole(lo, hi):
        dv = DataValidation(type="whole", operator="between", formula1=str(int(lo)), formula2=str(int(hi)),
                            allow_blank=True)
        dv.error = f"A whole number {lo:g}-{hi:g}."
        return dv

    def dec(lo, hi):
        dv = DataValidation(type="decimal", operator="between", formula1=str(lo), formula2=str(hi), allow_blank=True)
        dv.error = f"A number {lo:g}-{hi:g}."
        return dv

    if key == "registration":
        add("op_no", whole(1, 999), "whole number 1-999")
        add("age", whole(0, 120), "whole number 0-120")
        add("sex", lst("m,f,o"), "m, f or o")
        add("ward_no", whole(1, 99), "ward number")
    else:
        add("op_no", whole(1, 999), "whole number 1-999")
        add("sheet_no", whole(1, 999), "whole number")
        add("row_no", whole(1, 60), "whole number 1-60")
        for f in STATIONS[key]["fields"]:
            if f.kind == "flag":
                add(f.name, lst("1,0"), "1 = yes, 0 = no, blank = not done")
            elif f.kind == "enum":
                add(f.name, lst(",".join(f.choices)), " | ".join(f.choices))
            elif f.kind == "int":
                add(f.name, whole(f.lo, f.hi), f"whole number {f.lo:g}-{f.hi:g}  {f.en}".strip())
            elif f.kind == "float":
                add(f.name, dec(f.lo, f.hi), f"number {f.lo:g}-{f.hi:g}  {f.en}".strip())
            elif f.kind == "va":
                add(f.name, lst(VA_COMMON, strict=False), "Snellen like 6/6, 6/60, 3/60, or CF, HM, PL, NPL")
            else:
                guide.append([f.name, "free text, up to 200 characters"])
    guide.append(["camp_id", "the camp ID printed on the sheet, e.g. C-07-261213-1"])
    guide.append(["remarks", "free text, up to 500 characters"])
    guide.append(["_confidence", "optional (scan-to-Excel): lists cells the reader was unsure of; ignored on upload"])
    guide.column_dimensions["A"].width = 22
    guide.column_dimensions["B"].width = 80
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
