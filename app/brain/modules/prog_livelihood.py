"""Brain module for the livelihood programme: generic prog.livelihood.* codes plus the definition's own observations
(app/programmes/defs/livelihood.yaml). Built by app.programmes.framework.brain_module; customise here if needed.
A broken definition leaves MODULE = None (the brain carries on; GET /api/programmes reports the error)."""
from ...programmes.framework import brain_module

try:
    MODULE = brain_module("livelihood")
except Exception:
    MODULE = None
