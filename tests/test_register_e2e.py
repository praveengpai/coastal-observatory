"""Browser walk-through of "Register this house" (tools/e2e_register_flow.py). About a minute: run with OBS_E2E=1."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.environ.get("OBS_E2E") != "1", reason="browser test: set OBS_E2E=1 (needs Playwright Chromium)")
def test_register_flow_in_a_phone_browser(tmp_path):
    pytest.importorskip("playwright")
    out = os.environ.get("OBS_E2E_OUT") or str(tmp_path)
    r = subprocess.run([sys.executable, "-m", "tools.e2e_register_flow", out], cwd=ROOT, capture_output=True, text=True,
                       timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    assert (Path(out) / "Register_flow.pdf").exists() and len(list(Path(out).glob("*.png"))) >= 15


@pytest.mark.skipif(os.environ.get("OBS_E2E") != "1", reason="browser test: set OBS_E2E=1 (needs Playwright Chromium)")
def test_pending_flow_in_a_phone_browser(tmp_path):
    """Essential set -> Save and exit -> Continue survey -> complete (tools/e2e_pending_flow.py)."""
    pytest.importorskip("playwright")
    r = subprocess.run([sys.executable, "-m", "tools.e2e_pending_flow", str(tmp_path)], cwd=ROOT, capture_output=True,
                       text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    assert (tmp_path / "Pending_flow.pdf").exists() and len(list(tmp_path.glob("*.png"))) >= 10
