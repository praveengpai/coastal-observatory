"""Platform-wide module preview (docs/WAVE3_BRIEF.md): every module opens, built or not. Registered automatically.

  GET /oh/preview/{code}        preview page (labelled; invented sample data)
  GET /api/oh/preview/{code}    preview spec + catalogue entry (status, href) + the page to open (href or spec page)
  GET /api/oh/previews          list of codes with title, pillar, status, href
Sample data is invented and fixed in app/onehealth/previews.py; nothing is read from or written to the database.
"""
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, JSONResponse

from .onehealth import catalogue, previews
from .security import Principal, current_user

router = APIRouter(tags=["one-health"])
WEB = Path(__file__).resolve().parent.parent / "web"


def _entry(code: str):
    code = code.upper()
    spec, mod = previews.SPECS.get(code), catalogue.by_code().get(code)
    return (spec, mod) if spec and mod else (None, None)


def _not_found():
    return JSONResponse({"detail": "Unknown module code"}, status_code=404)


@router.get("/oh/preview/{code}", include_in_schema=False)
def preview_page(code: str):
    if _entry(code)[0] is None:
        return _not_found()
    return FileResponse(WEB / "oh_preview.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/previews")
def preview_list(p: Principal = Depends(current_user)):
    return {"previews": [{"code": m["code"], "title": m["title"], "pillar": m["pillar"], "status": m["status"],
                          "href": m["href"] or previews.SPECS[m["code"]]["page"]}
                         for m in catalogue.MODULES if m["code"] in previews.SPECS]}


@router.get("/api/oh/preview/{code}")
def preview_spec(code: str, p: Principal = Depends(current_user)):
    spec, mod = _entry(code)
    if spec is None:
        return _not_found()
    return {"sample_data": True, "module": mod, "spec": spec, "open_href": mod["href"] or spec["page"],
            "pillar_colour": catalogue.PILLAR_COLOURS.get(mod["pillar"])}
