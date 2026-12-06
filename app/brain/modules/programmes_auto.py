"""Safety net: registers a brain module for any programme definition (app/programmes/defs/) that has no
prog_<key>.py file of its own, so adding a programme needs only its definition file. Wrapper views (`brain: false`,
e.g. IDSP, which already has its own module) and broken definitions are skipped."""
from pathlib import Path

from ..registry import register

MODULE = None
try:
    from ...programmes.framework import brain_module, load_all
    for _key, _prog in load_all().items():
        if _prog.body.get("brain") is False or (Path(__file__).parent / f"prog_{_key}.py").exists():
            continue
        register(brain_module(_key))
except Exception:            # a definition error must not stop the other brain modules (the programme API reports it)
    pass
