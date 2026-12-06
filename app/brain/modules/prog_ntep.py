"""Brain module for the ntep programme: generic prog.ntep.* codes plus the definition's own observations
(app/programmes/defs/ntep.yaml). Built by app.programmes.framework.brain_module; customise here if needed.
A broken definition leaves MODULE = None (the brain carries on; GET /api/programmes reports the error)."""
from ...programmes.framework import brain_module

try:
    MODULE = brain_module("ntep")
except Exception:
    MODULE = None
