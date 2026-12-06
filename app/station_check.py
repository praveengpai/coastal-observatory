"""File-level reading and validation for station and registration uploads. No database, no web framework, so
tools/validate_extraction.py runs exactly the checks the API dry run runs."""
import csv
import io

from .station_spec import (KEY_COLS, REG_COLS, REG_OPTIONAL, STATIONS, columns, findings, parse_int, validate_registration_row,
                           validate_station_row)

MAX_BYTES = 5_000_000


class FileProblem(ValueError):
    """The file cannot be processed at all (unreadable, wrong columns). Message is for the user."""


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, bool):
        return "1" if v else "0"
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if hasattr(v, "hour") else v.isoformat()
    return str(v).strip()


def read_table(raw: bytes) -> tuple[list[str], list[tuple[int, dict]]]:
    """(header, [(row_number, {column: text})]) from CSV or the FIRST sheet of an xlsx. Blank rows are dropped."""
    if len(raw) > MAX_BYTES:
        raise FileProblem("File too large (5 MB maximum).")
    if raw[:2] == b"PK":
        import openpyxl
        try:
            ws = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
            grid = [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]
        except Exception:
            raise FileProblem("Could not read this Excel file; save it as CSV UTF-8 and upload again.")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise FileProblem("This does not look like a CSV UTF-8 file; save it as CSV UTF-8 (or upload .xlsx).")
        grid = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]
    if not grid or not any(grid[0]):
        raise FileProblem("The file is empty: the first row must be the column names.")
    header = [h.strip().lower() for h in grid[0]]
    rows = []
    for i, r in enumerate(grid[1:], start=2):
        if not any(c for c in r):
            continue
        rows.append((i, {header[j]: (r[j] if j < len(r) else "") for j in range(len(header)) if header[j]}))
    return header, rows


def _header_checks(header, expected, need):
    miss = [c for c in need if c not in header]
    if miss:
        raise FileProblem(f"Missing columns: {', '.join(miss)}. Download the template and keep its column names.")
    unknown = [h for h in header if h and h not in expected and not h.startswith("_")]
    return [{"row": 1, "field": h, "message": "unknown column, ignored"} for h in unknown]


def _key_checks(raw: dict, camp_id: str | None, seen: dict, rownum: int, errors: list):
    """Validates camp_id and op_no; returns op_no or None. Duplicates within a file are errors on the later row."""
    cid = (raw.get("camp_id") or "").strip().upper()
    if camp_id and cid and cid != camp_id.upper():
        errors.append(("camp_id", f"is {cid} but this upload is for camp {camp_id.upper()}"))
    op = None
    try:
        op = parse_int((raw.get("op_no") or "").strip(), 1, 999, "OP number, a whole number")
    except ValueError as exc:
        errors.append(("op_no", str(exc) if (raw.get("op_no") or "").strip() else "OP number is required (1-999)"))
    if op is not None:
        if op in seen:
            errors.append(("op_no", f"OP {op:03d} already appears on row {seen[op]} of this file"))
        else:
            seen[op] = rownum
    return op


def check_station_file(key: str, header: list[str], rows: list[tuple[int, dict]], camp_id: str | None):
    """Validate every row. Returns (results, file_warnings). Each result: {row, op_no, values, errors, warnings,
    skipped}; errors/warnings are lists of {row, field, message}. Raises FileProblem if columns are unusable."""
    if key not in STATIONS:
        raise FileProblem(f"Unknown counter '{key}'.")
    file_warn = _header_checks(header, columns(key), ["op_no"])
    seen, results = {}, []
    sheet_row = {}
    for rownum, raw in rows:
        errs, warns = [], []
        op = _key_checks(raw, camp_id, seen, rownum, errs)
        vals, e2, w2 = validate_station_row(key, raw)
        errs += e2
        warns += w2
        skipped = False
        if not errs and not findings(key, vals):
            warns.append(("op_no", "no findings recorded on this row: skipped"))
            skipped = True
        sr = (vals.get("sheet_no"), vals.get("row_no"))
        if None not in sr:
            if sr in sheet_row:
                warns.append(("row_no", f"sheet {sr[0]} row {sr[1]} also on row {sheet_row[sr]}"))
            else:
                sheet_row[sr] = rownum
        results.append({"row": rownum, "op_no": op, "values": vals, "skipped": skipped,
                        "errors": [{"row": rownum, "field": f, "message": m} for f, m in errs],
                        "warnings": [{"row": rownum, "field": f, "message": m} for f, m in warns]})
    return results, file_warn


def check_registration_file(header: list[str], rows: list[tuple[int, dict]], camp_id: str | None):
    file_warn = _header_checks(header, REG_COLS + REG_OPTIONAL, ["op_no"])
    seen, results = {}, []
    for rownum, raw in rows:
        errs = []
        op = _key_checks(raw, camp_id, seen, rownum, errs)
        vals, e2, w2 = validate_registration_row(raw)
        errs += e2
        results.append({"row": rownum, "op_no": op, "values": vals, "skipped": False,
                        "errors": [{"row": rownum, "field": f, "message": m} for f, m in errs],
                        "warnings": [{"row": rownum, "field": f, "message": m} for f, m in w2]})
    return results, file_warn


def gap_warnings(rows_info: list[dict]) -> list[dict]:
    """Sheet/row gaps for the scan-to-Excel review: within each sheet_no, row_no should run 1..max without holes,
    and sheet numbers should run 1..max. Each entry of rows_info: {row, values}."""
    out = []
    by_sheet = {}
    for r in rows_info:
        s, n = r["values"].get("sheet_no"), r["values"].get("row_no")
        if s is not None:
            by_sheet.setdefault(s, []).append((n, r["row"]))
    if by_sheet:
        for s in range(1, max(by_sheet) + 1):
            if s not in by_sheet:
                out.append({"row": 1, "field": "sheet_no", "message": f"no rows for sheet {s} (sheets run 1-{max(by_sheet)})"})
    for s, items in sorted(by_sheet.items()):
        nums = {n for n, _ in items if n is not None}
        if nums:
            for n in range(1, max(nums) + 1):
                if n not in nums:
                    out.append({"row": min(r for _, r in items), "field": "row_no",
                                "message": f"sheet {s}: row {n} is missing (rows run 1-{max(nums)})"})
    return out
