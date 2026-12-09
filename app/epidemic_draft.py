"""Drafting for the Epidemic engine: plan summaries, advisories and situation reports.

PHASE 1 IS TEMPLATE-BASED. No external language model is called and nothing leaves the server.

The single seam for a future model is `draft_text(context)`. Whatever is plugged in with `set_drafter()` receives
ONLY the context dict, and `check_context()` refuses any context that carries personal data: no names, phones,
person ids, household codes or addresses, only ward-level counts, playbook text and team-written messages (spec,
"AI use"). Which model, if any, is an open decision for the project owner; until then the template renderer
below is used. Every draft is labelled "AI-drafted (rules/template)" until a person approves it.
"""
import html
import re
from . import ids as _ids

DRAFT_LABEL = "AI-drafted (rules/template)"

FORBIDDEN_KEYS = {"name", "names", "phone", "phones", "person_id", "person_ids", "hh_id", "hh_ids", "household",
                  "households", "address", "head_name", "house_name", "landmark", "case_ids", "lat", "lon"}
_HH_CODE = re.compile(rf"\b{_ids.PREFIX}-?\d{{2}}-?\d{{3}}-?\d{{3}}-?\d{{4}}-?\d\b|\b[A-Z]{{2,5}}\d?-\d{{3,4}}\b")
_PHONE = re.compile(r"(?<!\d)" + _ids._profile.phone_text_regex() + r"(?!\d)")
_PERSON = re.compile(r"\bOBS-P-\d+\b")


class UnsafeContext(ValueError):
    pass


def check_context(ctx, path="context"):
    """Raise UnsafeContext if the context could identify a person or a household."""
    if isinstance(ctx, dict):
        for k, v in ctx.items():
            if str(k).lower() in FORBIDDEN_KEYS:
                raise UnsafeContext(f"{path}.{k} is not allowed in a drafting context")
            check_context(v, f"{path}.{k}")
    elif isinstance(ctx, (list, tuple)):
        for i, v in enumerate(ctx):
            check_context(v, f"{path}[{i}]")
    elif isinstance(ctx, str):
        if _HH_CODE.search(ctx) or _PHONE.search(ctx) or _PERSON.search(ctx):
            raise UnsafeContext(f"{path} contains a household code, phone number or person id")


_drafter = None


def set_drafter(fn):
    """Plug in an approved drafting model: fn(context) -> str. Pass None to return to templates."""
    global _drafter
    _drafter = fn


def draft_text(context: dict) -> str:
    """The one drafting interface. Context: {"template": <name>, ...ward-level values}."""
    check_context(context)
    if _drafter is not None:
        try:
            out = _drafter(dict(context))
            if out:
                return out
        except Exception:
            pass            # a model failure never blocks a response: fall back to the template
    return TEMPLATES[context["template"]](context)


# ------------------------------------------------------------------ templates

def _plan_summary(c):
    return (f"{c['disease']} in {c['ward']}: {c['trigger']}. The plan follows the playbook "
            f"\"{c['playbook']}\" (version {c['playbook_version']}): {c['n_actions']} actions, "
            f"{c['n_households']} households to visit ({c['n_priority']} with older people, young children or "
            f"frailty flags first), {c['n_sources']} water sources to test. "
            f"Clinical measures are for the medical officer to decide per state protocol.")


def _table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(out)


def _sitrep(c):
    kind = c["kind"]
    title = "Situation report (48 hours)" if kind == "48h" else "Situation report (closure)"
    lines = [f"# {title}: {c['disease']}, {c['ward']}", "",
             f"**Status:** {c['label']}  ", f"**Prepared:** {c['prepared']}  ",
             f"**Response:** #{c['response_id']}, {c['status']}{' — OUTBREAK DECLARED by the DSO' if c['declared'] else ''}",
             "", "## 1. What triggered the response", "", c["trigger"], ""]
    lines += ["## 2. Cases (verified, ward level)", ""]
    lines.append(_table(["Week starting", "Verified cases"], c["weekly"]) if c["weekly"] else "No verified cases.")
    lines += ["", f"Total verified since the start: **{c['cases_total']}**. Age: {c['age_bands']}. "
              f"Sex: {c['sex']}. Admitted: {c['admitted']}. Deaths: {c['died']}.", ""]
    lines += ["## 3. Water", "",
              f"Water sources tested in the ward (latest result, past 30 days): {c['water_tested']}; "
              f"unsafe: {c['water_unsafe']}.", ""]
    lines += ["## 4. Actions", "", _table(["Action", "Owner", "Due", "Status"], c["actions"]) if c["actions"]
              else "No actions recorded.", ""]
    lines += [f"Household visits: {c['visits_done']} of {c['visits_total']} done. "
              f"Follow-ups (day 3 / day 7): {c['fu_done']} of {c['fu_total']} recorded; outcomes: {c['fu_outcomes']}. "
              f"Workdays lost reported: {c['work_days']}; school days lost: {c['school_days']}.", ""]
    lines += ["## 5. Timeline", "", _table(["Step", "When (UTC)", "By"], c["timeline"]), ""]
    if kind == "closure":
        lines += ["## 6. Closure", "", c.get("close_note") or "(closure note to be added)", "",
                  "Before / after comparison will be attached 2 and 4 weeks after closure.", ""]
    lines += ["---", "Ward-level counts only; no names or household identifiers. Official reporting continues "
              "through IHIP. This draft must be reviewed and approved by the DSO before it is sent."]
    return "\n".join(lines)


def _advisory(c):
    return c["text_en"]


TEMPLATES = {"plan_summary": _plan_summary, "sitrep": _sitrep, "advisory": _advisory}


# ------------------------------------------------------------------ Markdown -> printable HTML (tiny, safe)

def _inline(s):
    s = html.escape(s)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)


def markdown_to_html(md: str, title: str = "Situation report") -> str:
    out, para, in_list, table = [], [], False, []

    def flush():
        nonlocal para, in_list, table
        if para:
            out.append("<p>" + "<br>".join(_inline(p.rstrip()) for p in para) + "</p>")
            para = []
        if in_list:
            out.append("</ul>")
            in_list = False
        if table:
            rows = [r for r in table if not re.match(r"^\|(\s*-+\s*\|)+$", r)]
            cells = [[x.strip() for x in r.strip().strip("|").split("|")] for r in rows]
            body = "".join("<tr>" + "".join(f"<{'th' if i == 0 else 'td'}>{_inline(x)}</{'th' if i == 0 else 'td'}>"
                                            for x in r) + "</tr>" for i, r in enumerate(cells))
            out.append(f"<table>{body}</table>")
            table = []

    for line in md.splitlines():
        if line.startswith("|"):
            if para or in_list:
                flush()
            table.append(line)
            continue
        if table:
            flush()
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            flush()
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2))}</h{n}>")
        elif line.startswith("- "):
            if para:
                flush()
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line[2:])}</li>")
        elif line.strip() == "---":
            flush()
            out.append("<hr>")
        elif not line.strip():
            flush()
        else:
            para.append(line)
    flush()
    css = ("body{font-family:system-ui,sans-serif;max-width:800px;margin:2em auto;color:#111;line-height:1.45}"
           "table{border-collapse:collapse;margin:.5em 0}td,th{border:1px solid #999;padding:3px 8px;text-align:left}"
           "th{background:#eee}.draft{border:2px solid #b45309;color:#b45309;padding:4px 8px;display:inline-block}"
           "@media print{.noprint{display:none}}")
    return (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>{html.escape(title)}</title>"
            f"<style>{css}</style></head><body>{''.join(out)}</body></html>")
