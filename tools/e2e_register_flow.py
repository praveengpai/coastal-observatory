"""End-to-end smoke test of "Register this house" in a real browser (Playwright, phone viewport).

    python -m tools.e2e_register_flow [OUT_DIR]          (default /home/claude/build/out/register_flow)

Loads the demo scenario into a temporary database, starts the app, and as the demo ASHA of ward 11 (asha.ward11)
walks the whole field flow on issued-but-unregistered stickers:
  A. GPS allowed: public QR page -> Staff login (keep signed in) -> Register -> consent -> household -> bottle typed
     -> full survey (every NIO section) -> add-on -> review -> save -> done; then a new tab opened from the public
     page is still signed in (device session), and the JS relevance evaluator is checked against the Python one.
  B. GPS refused + network lost at the moment of saving: add-on only, no sample, 'Capture location now' step,
     save without location -> waits on the phone ("1 waiting to send") -> page reloaded online -> sent;
     the house is on the location-pending list.
Saves numbered screenshots and Register_flow.pdf (one screen per page, with a caption). Exits non-zero on failure.
"""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/build/out/register_flow")
PHONE = {"viewport": {"width": 360, "height": 740}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True,
         "user_agent": "Mozilla/5.0 (Linux; Android 12; SM-A135F) AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/120.0 Mobile Safari/537.36", "locale": "en-IN"}
SHOTS = []


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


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
        box_w, box_h = W - 120, Hh - 150
        k = min(box_w / iw, box_h / ih)
        w, h = iw * k, ih * k
        c.setFont("Helvetica-Bold", 13)
        c.drawString(60, Hh - 50, f"Register this house: step {i} of {len(SHOTS)}")
        c.setFont("Helvetica", 10.5)
        words, line, y = cap.split(), "", Hh - 68
        for wd in words:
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


def fill_visible(page, rnd_first=True):
    """Answer every visible, unanswered question on the current step with the first sensible choice."""
    for _ in range(4):                         # answers can reveal follow-ups: repeat a few passes
        boxes = page.locator(".reg-body .qbox:visible")
        for i in range(boxes.count()):
            b = boxes.nth(i)
            radios = b.locator("input[type=radio]")
            checks = b.locator("input[type=checkbox]")
            num = b.locator("input[type=number]")
            txt = b.locator("input[type=text], input[type=tel]")
            if radios.count():
                if not b.locator("input[type=radio]:checked").count():
                    b.locator(".opt").first.click()
            elif checks.count():
                if not b.locator("input[type=checkbox]:checked").count():
                    b.locator(".opt").first.click()
            elif num.count():
                if not num.first.input_value():
                    b.locator('button[data-step="1"]').click()
            elif txt.count():
                if not txt.first.input_value():
                    txt.first.fill("test")


def next_step(page):
    page.locator('.reg-nav [data-r="next"]').click()
    page.wait_for_timeout(150)


def step_title(page):
    return page.locator(".step-title").inner_text()


def main():
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.png"):
        f.unlink()
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "demo.db"
    env = dict(os.environ, OBS_DATABASE_URL=f"sqlite:///{db}", OBS_ENVIRONMENT="staging",
               OBS_DEMO_PASSWORD_SEED="e2e-register-flow", OBS_DEMO_CREDENTIALS_FILE=str(tmp / "logins.txt"),
               OBS_UPLOAD_DIR=str(tmp / "uploads"), PYTHONPATH=str(ROOT))
    print("Loading the demo scenario ...")
    subprocess.run([sys.executable, "-c", "from tools.demo_scenario import run; run(quiet=True)"], cwd=ROOT, env=env,
                   check=True)
    logins = (tmp / "logins.txt").read_text()
    pw = next(l.split()[1] for l in logins.splitlines() if l.startswith("asha.ward11 "))
    tries = [l.split()[0].rsplit("/h/", 1)[1] for l in logins.splitlines()
             if "/h/" in l and l.strip().endswith("as asha.ward11")]
    assert len(tries) >= 2, "demo has no issued, unregistered ward-11 codes"
    con = sqlite3.connect(db)
    used = {r[0] for r in con.execute("select sample_id from water_sample")}
    y2, start, end = con.execute("select year2, start_serial, end_serial from bottle_batch order by id").fetchone()
    con.close()
    sys.path.insert(0, str(ROOT))
    from app import ids, nio_schema
    bottle = next(ids.make_bottle(int(y2), s) for s in range(start, end + 1) if ids.make_bottle(int(y2), s) not in used)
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
            run_a(browser, base, tries[0], pw, bottle, nio_schema)
            run_b(browser, base, tries[1], pw)
            browser.close()
    finally:
        srv.terminate()
        srv.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)
    make_pdf(OUT / "Register_flow.pdf")
    print(f"OK: {len(SHOTS)} screenshots and Register_flow.pdf in {OUT}")


def api(page, path):
    return page.evaluate("""async (p) => { const t = sessionStorage.getItem('obs_token');
        const r = await fetch(p, {headers: {Authorization: 'Bearer ' + t}}); return {status: r.status, body: await r.json()}; }""",
                         path)


def run_a(browser, base, code, pw, bottle, nio_schema):
    print(f"A. GPS allowed, full survey: {ids_display(code)}")
    ctx = browser.new_context(**PHONE, geolocation={"latitude": 10.0921, "longitude": 76.2117, "accuracy": 8},
                              permissions=["geolocation"])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{base}/h/{code}")
    page.wait_for_selector("#staff-link")
    page.locator("#lang").click() if page.locator("html").get_attribute("lang") == "ml" else None
    shot(page, "public_page", "ASHA scans the new wall sticker with the phone camera: the public household page opens. "
                              "She taps 'Staff login' at the bottom.")
    page.locator("#staff-link").click()
    page.wait_for_selector("#login-form")
    assert page.locator("#remember-me").is_checked(), "keep-me-signed-in should be on by default on the staff page"
    page.fill("#u", "asha.ward11")
    page.fill("#p", pw)
    shot(page, "staff_login", "Staff sign-in. 'Keep me signed in on this phone' is ticked by default: she signs in "
                              "once and stays signed in until she signs out.")
    page.locator("#login-form button[type=submit]").click()
    page.wait_for_selector("#sec-register:not([hidden]) [data-r=start]")
    shot(page, "staff_page", "The staff page for this sticker: one big button, 'Register this house / "
                             "ഈ വീട് രജിസ്റ്റർ ചെയ്യുക'.")
    # the hop from a fresh tab: public page shows the staff button, the staff page opens already signed in
    p2 = ctx.new_page()
    p2.goto(f"{base}/h/{code}")
    p2.wait_for_selector("#staff-go")
    shot(p2, "public_staff_button", "Next time (new tab from the camera), the public page shows a big staff button "
                                    "because this phone is signed in.")
    p2.locator("#staff-go").click()
    p2.wait_for_selector("#sec-register:not([hidden]) [data-r=start]")
    assert p2.locator("#login").is_hidden(), "device session should sign the new tab in silently"
    p2.close()

    page.locator("[data-r=start]").click()
    page.wait_for_selector(".step-title")
    page.wait_for_timeout(600)
    shot(page, "consent", "Tapping Register opens the form at once and starts the GPS in the background (chip at the "
                          "top shows the accuracy). Step 1: consent.")
    page.locator('input[data-consent][value="yes"]').check()
    next_step(page)
    shot(page, "mode", "Step 2, right after consent: the survey set. Essential (about 5 min), Priority or Full, and "
                       "a small link for add-on only (NIO's team filled their app). Here: Full survey.")
    page.locator('[data-tier="full"]').click()
    page.wait_for_timeout(150)
    page.fill('input[data-q="head_name"]', "Mary Thomas (demo)")
    page.fill('input[data-q="phone"]', "9000099911")
    page.fill('input[data-q="house_name"]', "Puthenpurackal")
    page.fill('input[data-q="landmark"]', "Behind St. Mary's church")
    page.locator('input[name="q-in_building"][value="no"]').check()
    for f, n in (("members_total", 4), ("n_under5", 1), ("n_over60", 1)):
        page.fill(f'input[data-q="{f}"]', str(n))
        page.dispatch_event(f'input[data-q="{f}"]', "input")
    shot(page, "household", "Step 3: household details (name and phone go only to the restricted PII table), "
                            "members, under-5 and 60+.", full=True)
    page.locator("#lang-btn").click()
    page.wait_for_timeout(200)
    shot(page, "household_ml", "The same step in Malayalam (language button at the top); the other language is "
                               "always shown in small text under each question.")
    page.locator("#lang-btn").click()
    next_step(page)
    assert "bottle" in step_title(page).lower(), step_title(page)
    page.fill("#reg-bcode", ids_display_bottle(bottle))
    page.dispatch_event("#reg-bcode", "input")
    shot(page, "bottle", "Step 4: link the bottle. Camera scan (where the phone supports it), photo of the barcode, "
                         "or type it: the check digit is verified as she types.")
    next_step(page)
    seen = 0
    while step_title(page).startswith("NIO"):
        fill_visible(page)
        if seen in (0, 2):
            shot(page, f"nio_{seen}", f"Step {5 + seen}: NIO's questions, one section per screen, follow-ups appear "
                                      f"only when they apply ({step_title(page)}).", full=seen == 0)
        seen += 1
        next_step(page)
        if page.locator(".qbox.err").count():
            raise AssertionError("validation stopped the NIO section: " + step_title(page))
    assert seen == len(nio_schema.SECTIONS), seen
    page.locator('input[name="q-ill_2wk"][value="yes"]').check()
    fill_visible(page)
    shot(page, "addon", "MAGICS add-on: households sharing the source, main source, illness in the last 2 weeks "
                        "with symptoms and days lost.", full=True)
    next_step(page)
    assert "check" in step_title(page).lower(), "GPS was good: no location step expected, got " + step_title(page)
    shot(page, "review", "Review: everything on one screen with Edit buttons. GPS was good (8 m), so no "
                         "location step was needed.", full=True)
    # JS evaluator == Python evaluator on the real spec and the answers just given
    state = page.evaluate("() => Register.state().a")
    exprs = [(q.field, q.rel) for q in nio_schema.FORM_QUESTIONS if q.rel]
    js = page.evaluate("([es, a]) => es.map(([f, e]) => Register.evaluate(e, a))", [exprs, state])
    py = [bool(nio_schema.evaluate(e, state)) for _, e in exprs]
    assert js == py, [f for (f, _), a, b in zip(exprs, js, py) if a != b]
    page.locator('.reg-nav [data-r="next"]').click()
    page.wait_for_selector(".done-box")
    page.wait_for_function("() => !document.querySelector('.done-box').innerText.includes('automatically')")
    shot(page, "done", "Saved in one call. Done screen: summary, reminder to stick the slip copy and fill the ward "
                       "sheet row, and 'Next house' (opens the camera for the next QR).", full=True)
    r = api(page, f"/api/hh/{code}")
    assert r["status"] == 200 and r["body"]["status"] == "active" and not r["body"]["location"]["pending"], r
    assert r["body"]["samples"][0]["sample_id"] == bottle
    assert not errors, errors
    ctx.close()


def run_b(browser, base, code, pw):
    print(f"B. GPS refused, network lost while saving: {ids_display(code)}")
    ctx = browser.new_context(**PHONE, permissions=[])
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{base}/staff/hh/{code}")
    page.wait_for_selector("#login-form")
    page.fill("#u", "asha.ward11")
    page.fill("#p", pw)
    page.locator("#login-form button[type=submit]").click()
    page.wait_for_selector("[data-r=start]")
    page.locator("[data-r=start]").click()
    page.wait_for_selector(".step-title")
    page.locator('input[data-consent][value="yes"]').check()
    next_step(page)
    page.locator('[data-tier="addon"]').click()
    page.wait_for_timeout(150)
    page.fill('input[data-q="head_name"]', "Joseph K (demo)")
    page.locator('input[name="q-in_building"][value="yes"]').check()
    page.fill('input[data-q="flat_no"]', "2B")
    page.fill('input[data-q="premises_id"]', "Sea View Flats")
    for f, n in (("members_total", 2), ("n_under5", 0), ("n_over60", 2)):
        page.fill(f'input[data-q="{f}"]', str(n))
        page.dispatch_event(f'input[data-q="{f}"]', "input")
    next_step(page)
    page.locator("#reg-nosample").check()
    next_step(page)
    page.locator('input[name="q-ill_2wk"][value="no"]').check()
    fill_visible(page)
    next_step(page)
    assert "location" in step_title(page).lower(), step_title(page)
    page.wait_for_function("() => document.querySelector('#gps-chip') && !document.querySelector('#gps-chip').innerText.includes('…')")
    shot(page, "location_denied", "GPS refused on this phone: the last step asks her to stand at the house entrance "
                                  "and 'Capture location now', or save without location (the house goes to the "
                                  "location-pending list).")
    next_step(page)                                      # "Save without location"
    shot(page, "review_no_location", "Review without a location: Location shows 'pending'.", full=True)
    ctx.set_offline(True)
    page.locator('.reg-nav [data-r="next"]').click()
    page.wait_for_selector(".done-box")
    page.wait_for_selector("#q-badge:not([hidden])")
    assert "1" in page.locator("#q-badge").inner_text()
    shot(page, "offline_saved", "No network at the moment of saving: kept on the phone, badge '1 waiting to send'. "
                                "Nothing is lost if the page is closed or reloaded.")
    ctx.set_offline(False)
    page.reload()
    page.wait_for_selector("[data-r=start]")
    page.wait_for_function("() => document.querySelector('#q-badge').hidden", timeout=15000)
    r = api(page, f"/api/hh/{code}")
    assert r["status"] == 200 and r["body"]["status"] == "active" and r["body"]["location"]["pending"], r
    assert any(i["kind"] == "location_pending" for i in r["body"]["issues"])
    shot(page, "sent_after_reload", "Back online, page reloaded: the waiting registration was sent automatically. "
                                    "The house is active with location pending (open issue).", full=True)
    assert not errors, errors
    ctx.close()


def ids_display(code):
    from app import ids
    return ids.display_household(code)


def ids_display_bottle(code):
    from app import ids
    return ids.display_bottle(code)


if __name__ == "__main__":
    main()
