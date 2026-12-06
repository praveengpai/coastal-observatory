"""Review workbook for a scanned counter sheet that a Claude agent has extracted to Excel (docs/SCAN_TO_EXCEL.md).

    python -m tools.validate_extraction station_eye.xlsx [--key eye] [--camp C-07-261213-1]
                                        [--registration registration.xlsx] [--out station_eye_review.xlsx]

Runs the same validation as the API dry run (app/station_check.py), plus: OPs missing from the registration file
(--registration), sheet/row gaps, and the cells the extractor marked unsure in the `_confidence` column
(`field` or `field=reason`, separated by `;`). Writes a copy of the workbook with cells coloured:
red = error (cannot be uploaded), amber = warning (check), yellow = extractor unsure (check against the paper),
plus an `_issues` column and an `issues` sheet. Exit code 1 if any error remains, 0 otherwise.
"""
import argparse
import re
import sys
from pathlib import Path

from app.station_check import FileProblem, check_registration_file, check_station_file, gap_warnings, read_table
from app.station_spec import KEYS

RED, AMBER, YELLOW = "F4B6B6", "FFD98A", "FFF2A8"


def key_from_name(path: Path) -> str | None:
    m = re.match(r"station_([a-z]+)", path.stem.lower())
    return m.group(1) if m and m.group(1) in KEYS else None


def parse_confidence(text: str) -> dict:
    """{field: reason} from a `_confidence` cell like 'sbp=smudged; va_r'."""
    out = {}
    for part in re.split(r"[;\n]", text or ""):
        part = part.strip()
        if part:
            m = re.match(r"([^=:]+?)\s*[=:]\s*(.*)", part)
            name, why = (m.group(1), m.group(2)) if m else (part, "")
            out[name.strip().lower()] = why.strip() or "unsure"
    return out


def registered_ops(path: Path) -> set:
    header, rows = read_table(path.read_bytes())
    res, _ = check_registration_file(header, rows, None)
    return {r["op_no"] for r in res if r["op_no"] and not r["errors"]}


def validate(path: Path, key: str, camp: str | None = None, registration: Path | None = None):
    """(results, file_warnings, extra_warnings, unsure) where unsure maps row -> {field: reason}."""
    raw = path.read_bytes()
    header, rows = read_table(raw)
    results, file_warn = check_station_file(key, header, rows, camp)
    extra = gap_warnings(results)
    if registration:
        reg = registered_ops(registration)
        for r in results:
            if r["op_no"] and r["op_no"] not in reg and not any(e["field"] == "op_no" for e in r["errors"]):
                r["warnings"].append({"row": r["row"], "field": "op_no",
                                      "message": f"OP {r['op_no']:03d} is not in the registration file"})
    unsure = {rownum: parse_confidence(raw.get("_confidence", "")) for rownum, raw in rows if raw.get("_confidence")}
    return results, file_warn, extra, unsure


def write_review(path: Path, out: Path, results, file_warn, extra, unsure):
    import openpyxl
    from openpyxl.comments import Comment
    from openpyxl.styles import PatternFill

    if path.suffix.lower() == ".xlsx":
        wb = openpyxl.load_workbook(path)
        ws = wb.worksheets[0]
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "data"
        header, rows = read_table(path.read_bytes())
        ws.append(header)
        for rownum, raw in rows:
            while ws.max_row < rownum - 1:
                ws.append([])
            ws.append([raw.get(h, "") for h in header])
    header = [str(c.value or "").strip().lower() for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(header) if h}
    if "_issues" not in col:
        col["_issues"] = len(header) + 1
        ws.cell(row=1, column=col["_issues"], value="_issues")
    fills = {k: PatternFill("solid", fgColor=v) for k, v in (("error", RED), ("warning", AMBER), ("unsure", YELLOW))}
    rank = {"unsure": 1, "warning": 2, "error": 3}
    marks = {}          # (row, col) -> (level, [messages])

    def mark(row, field, level, msg):
        c = col.get(field) or col.get("op_no", 1)
        cur = marks.get((row, c))
        if cur:
            level = level if rank[level] > rank[cur[0]] else cur[0]
        marks[(row, c)] = (level, (cur[1] if cur else []) + [msg])

    for w in file_warn + extra:
        mark(w["row"], w["field"], "warning", w["message"])
    for r in results:
        for e in r["errors"]:
            mark(r["row"], e["field"], "error", e["message"])
        for w in r["warnings"]:
            mark(r["row"], w["field"], "warning", w["message"])
    for row, fields in unsure.items():
        for f, why in fields.items():
            mark(row, f, "unsure", f"extractor unsure: {why}")
    row_msgs = {}
    for (row, c), (level, msgs) in marks.items():
        cell = ws.cell(row=row, column=c)
        cell.fill = fills[level]
        cell.comment = Comment("; ".join(msgs), "validate_extraction")
        if row > 1:
            row_msgs.setdefault(row, []).append(f"{ws.cell(row=1, column=c).value}: {'; '.join(msgs)}")
    for row, msgs in row_msgs.items():
        ws.cell(row=row, column=col["_issues"], value=" | ".join(msgs))
    sheet = wb.create_sheet("issues")
    sheet.append(["row", "level", "field", "message"])
    for (row, c), (level, msgs) in sorted(marks.items()):
        for m in msgs:
            sheet.append([row, level, ws.cell(row=1, column=c).value, m])
    wb.save(out)
    return marks


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--key", choices=KEYS)
    ap.add_argument("--camp")
    ap.add_argument("--registration")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    path = Path(a.file)
    key = a.key or key_from_name(path)
    if not key:
        print(f"Cannot tell the counter from the file name; use --key ({', '.join(KEYS)}).", file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else path.with_name(path.stem + "_review.xlsx")
    try:
        results, file_warn, extra, unsure = validate(path, key, a.camp, Path(a.registration) if a.registration else None)
    except FileProblem as exc:
        print(f"Cannot read {path.name}: {exc}", file=sys.stderr)
        return 2
    marks = write_review(path, out, results, file_warn, extra, unsure)
    n_err = sum(len(r["errors"]) for r in results)
    n_warn = sum(len(r["warnings"]) for r in results) + len(file_warn) + len(extra)
    n_unsure = sum(len(v) for v in unsure.values())
    print(f"{key}: {len(results)} rows, {n_err} errors, {n_warn} warnings, {n_unsure} cells the extractor was unsure of")
    print(f"Review workbook: {out}")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
