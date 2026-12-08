"""Browser smoke test of survey sets, "Save and exit" and "Continue survey" (Playwright, phone viewport).

    python -m tools.e2e_pending_flow [OUT_DIR]          (default /home/claude/build/out/pending_flow)

Loads the demo scenario into a temporary database, starts the app and, as the demo ASHA of ward 11 on an issued,
unregistered sticker: Register -> consent -> survey set (Essential / Priority / Full + small add-on link) ->
Essential -> household -> bottle (no sample) -> first NIO screen -> "Save and exit" -> the staff page shows
"Survey: X of Y done · Z pending" with "Continue survey" -> only pending questions, screen by screen -> save ->
"Survey complete". Then the "Houses with pending questions" list on the ASHA tab. Saves numbered screenshots and
Pending_flow.pdf. Exits non-zero on failure.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from tools.e2e_register_flow import PHONE, api, fill_visible, free_port, next_step, step_title

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/build/out/pending_flow")
SHOTS = []


def shot(page, name, caption, full=False):
    n = len(SHOTS) + 1
    path = OUT / f"{n:02d}_{name}.png"
    page.screenshot(path=str(path), full_page=full)
    SHOTS.append((path, caption))
    print(f"  [{n:02d}] {caption}")


def make_pdf(path: Path):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    W, Hh = A4
    for i, (img, cap) in enumerate(SHOTS, start=1):
        ir = ImageReader(str(img))
        iw, ih = ir.getSize()
        k = min((W - 120) / iw, (Hh - 150) / ih)
        w, h = iw * k, ih * k
        c.setFont("Helvetica-Bold", 13)
        c.drawString(60, Hh - 50, f"Survey sets, Save and exit, Continue survey: step {i} of {len(SHOTS)}")
        c.setFont("Helvetica", 10.5)
        line, y = "", Hh - 68
        for wd in cap.split():
            if c.stringWidth(line + " " + wd, "Helvetica", 10.5) > W - 120:
                c.drawString(60, y, line)
                y, line = y - 14, wd
            else:
                line = (line + " " + wd).strip()
        c.drawString(60, y, line)
        c.drawImage(ir, (W - w) / 2, 50, w, h)
        c.setStrokeGray(0.7)
        c.rect((W - w) / 2, 50, w, h)
        c.showPage()
    c.save()


def main():
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.png"):
        f.unlink()
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "demo.db"
    env = dict(os.environ, OBS_DATABASE_URL=f"sqlite:///{db}", OBS_ENVIRONMENT="staging",
               OBS_DEMO_PASSWORD_SEED="e2e-pending-flow", OBS_DEMO_CREDENTIALS_FILE=str(tmp / "logins.txt"),
               OBS_UPLOAD_DIR=str(tmp / "uploads"), PYTHONPATH=str(ROOT))
    print("Loading the demo scenario ...")
    subprocess.run([sys.executable, "-c", "from tools.demo_scenario import run; run(quiet=True)"], cwd=ROOT, env=env,
                   check=True)
    logins = (tmp / "logins.txt").read_text()
    pw = next(l.split()[1] for l in logins.splitlines() if l.startswith("asha.ward11 "))
    tries = [l.split()[0].rsplit("/h/", 1)[1] for l in logins.splitlines()
             if "/h/" in l and l.strip().endswith("as asha.ward11")]
    assert tries, "demo has no issued, unregistered ward-11 codes"
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level",
                            "warning"], cwd=ROOT, env=env)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            run(browser, base, tries[0], pw)
            browser.close()
    finally:
        srv.terminate()
        srv.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)
    make_pdf(OUT / "Pending_flow.pdf")
    print(f"OK: {len(SHOTS)} screenshots and Pending_flow.pdf in {OUT}")


def run(browser, base, code, pw):
    ctx = browser.new_context(**PHONE, geolocation={"latitude": 10.0921, "longitude": 76.2117, "accuracy": 8},
                              permissions=["geolocation"])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{base}/staff/hh/{code}")
    page.wait_for_selector("#login-form")
    page.fill("#u", "asha.ward11")
    page.fill("#p", pw)
    page.locator("#login-form button[type=submit]").click()
    page.wait_for_selector("#sec-register:not([hidden]) [data-r=start]")
    page.locator("[data-r=start]").click()
    page.wait_for_selector(".step-title")
    page.locator('input[data-consent][value="yes"]').check()
    shot(page, "consent", "First visit: consent. 'Save and exit' appears on every step once consent is given.")
    next_step(page)
    assert page.locator("[data-tier]").count() == 4, "three survey sets + the add-on link expected"
    shot(page, "survey_set", "Right after consent: three big buttons (Essential ≈5 min, Priority, Full; Malayalam "
                             "under each) and the small link 'NIO already filled their app – add-on only'.")
    page.locator("#lang-btn").click()
    page.wait_for_timeout(200)
    shot(page, "survey_set_ml", "The same screen in Malayalam.")
    page.locator("#lang-btn").click()
    page.wait_for_timeout(200)
    page.locator('[data-tier="essential"]').click()
    page.wait_for_timeout(200)
    assert "household" in step_title(page).lower(), step_title(page)
    assert page.locator('input[data-q="landmark"]:visible').count() == 0, "landmark is not in the Essential set"
    page.fill('input[data-q="head_name"]', "Demo Head (test)")
    page.fill('input[data-q="phone"]', "9000099922")
    for f, n in (("members_total", 4), ("n_under5", 1), ("n_over60", 1)):
        page.fill(f'input[data-q="{f}"]', str(n))
        page.dispatch_event(f'input[data-q="{f}"]', "input")
    shot(page, "essential_household", "Essential: only name, phone and the three counts on the household step.",
         full=True)
    next_step(page)
    page.locator("#reg-nosample").check()
    next_step(page)
    assert step_title(page).startswith("NIO"), step_title(page)
    fill_visible(page)
    shot(page, "essential_nio", f"Essential NIO questions ({step_title(page)}): only the set's questions are shown. "
                                "Then the family has to leave: she taps 'Save and exit' at the bottom.", full=True)
    page.locator('[data-r="save-exit"]').click()
    page.wait_for_selector(".done-box")
    page.wait_for_function("() => document.querySelector('.done-box').innerText.includes('left for a later visit')",
                           timeout=15000)
    shot(page, "saved_part_way", "Saved part-way through the same save (works offline too): the done screen says "
                                 "how many questions are left for a later visit.", full=True)
    pg = api(page, f"/api/hh/{code}/survey")["body"]
    assert pg["last_visit"]["partial"] and pg["pending_n"] > 0 and pg["mode"] == "essential", pg
    first_pending = pg["pending_n"]
    page.locator('[data-r="close"]').click()
    page.wait_for_selector("#prog-line")
    page.wait_for_timeout(800)
    page.evaluate("() => document.querySelector('#prog-line').scrollIntoView()")
    assert "pending" in page.locator("#prog-line").inner_text()
    shot(page, "staff_progress", "Back on the house page: 'Survey: X of Y done · Z pending · last visit <date> by "
                                 "<user>', with 'Continue survey', 'Complete Priority set' and 'Review / edit "
                                 "answers'.", full=True)
    page.locator('[data-r="cont-all"]').click()
    page.wait_for_selector(".step-title")
    seen = 0
    while "check" not in step_title(page).lower():
        fill_visible(page)
        if seen < 2:
            shot(page, f"continue_{seen}", f"Continue survey: only pending questions, grouped by section "
                                           f"({step_title(page)}); answered ones are never asked again. "
                                           "'Save and exit' is on every step.", full=seen == 0)
        seen += 1
        next_step(page)
        assert seen < 20, "too many continue steps"
    shot(page, "continue_review", "Continue: review of the answers given in this visit, then Save.", full=True)
    page.locator('.reg-nav [data-r="next"]').click()
    page.wait_for_selector(".done-box")
    page.wait_for_function("() => document.querySelector('.done-box').innerText.includes('complete')", timeout=15000)
    shot(page, "complete", "All pending questions answered: 'Survey complete for this house'.", full=True)
    pg = api(page, f"/api/hh/{code}/survey")["body"]
    assert pg["pending_n"] == 0 and pg["total"] > first_pending, pg
    page.locator('[data-r="close"]').click()
    page.wait_for_selector("#prog-line")
    page.wait_for_function("() => document.querySelector('#prog-line').innerText.includes('complete')")
    shot(page, "staff_complete", "The house page now says 'Survey complete' (Review / edit answers stays for "
                                 "corrections).", full=True)
    page.goto(f"{base}/")
    page.wait_for_selector("#view")
    page.wait_for_selector("text=Houses with pending questions", timeout=15000)
    page.locator("text=Houses with pending questions").scroll_into_view_if_needed()
    shot(page, "pending_list", "ASHA home: 'Houses with pending questions' in her wards, most pending first.")
    assert not errors, errors
    ctx.close()


if __name__ == "__main__":
    main()
