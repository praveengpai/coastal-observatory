"""Browser smoke test of the photo of the house (Playwright, phone viewport).

    python -m tools.e2e_house_photo [OUT_DIR]          (default /home/claude/build/out/house_photo)

Demo ASHA of ward 11 registers an issued sticker (Essential, Save and exit), adds a photo of the house from the
"Saved" screen, goes back to the house page (photo shown with date and who took it), takes a second photo
(the first moves to "Earlier photos"). Saves screenshots and House_photo.pdf. Exits non-zero on failure.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from tools import e2e_pending_flow as pf
from tools.e2e_register_flow import PHONE, api, fill_visible, free_port, next_step

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/build/out/house_photo")


def house_jpeg(path: Path, tint):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (2400, 1800), (170, 205, 235))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 1300, 2400, 1800], fill=(120, 160, 90))                 # ground
    d.rectangle([600, 700, 1800, 1400], fill=tint)                           # wall
    d.polygon([(500, 720), (1200, 250), (1900, 720)], fill=(150, 60, 40))   # roof
    d.rectangle([1080, 1000, 1320, 1400], fill=(90, 55, 30))                # door
    for x in (750, 1500):
        d.rectangle([x, 850, x + 180, 1030], fill=(220, 235, 245))           # windows
    img.save(path, "JPEG", quality=90)


def main():
    from playwright.sync_api import sync_playwright
    pf.OUT = OUT
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.png"):
        f.unlink()
    tmp = Path(tempfile.mkdtemp())
    env = dict(os.environ, OBS_DATABASE_URL=f"sqlite:///{tmp / 'demo.db'}", OBS_ENVIRONMENT="staging",
               OBS_DEMO_PASSWORD_SEED="e2e-house-photo", OBS_DEMO_CREDENTIALS_FILE=str(tmp / "logins.txt"),
               OBS_UPLOAD_DIR=str(tmp / "uploads"), PYTHONPATH=str(ROOT))
    subprocess.run([sys.executable, "-c", "from tools.demo_scenario import run; run(quiet=True)"], cwd=ROOT, env=env,
                   check=True)
    logins = (tmp / "logins.txt").read_text()
    pw = next(l.split()[1] for l in logins.splitlines() if l.startswith("asha.ward11 "))
    code = next(l.split()[0].rsplit("/h/", 1)[1] for l in logins.splitlines()
                if "/h/" in l and l.strip().endswith("as asha.ward11"))
    house_jpeg(tmp / "house1.jpg", (235, 215, 160))
    house_jpeg(tmp / "house2.jpg", (200, 225, 200))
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
            run(browser, base, code, pw, tmp)
            browser.close()
    finally:
        srv.terminate()
        srv.wait(10)
        shutil.rmtree(tmp, ignore_errors=True)
    pf.make_pdf(OUT / "House_photo.pdf")
    print(f"OK: {len(pf.SHOTS)} screenshots and House_photo.pdf in {OUT}")


def run(browser, base, code, pw, tmp):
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
    next_step(page)
    page.locator('[data-tier="essential"]').click()
    page.wait_for_timeout(200)
    page.fill('input[data-q="head_name"]', "Demo Head (photo test)")
    for f, n in (("members_total", 3), ("n_under5", 0), ("n_over60", 1)):
        page.fill(f'input[data-q="{f}"]', str(n))
        page.dispatch_event(f'input[data-q="{f}"]', "input")
    next_step(page)
    page.locator("#reg-nosample").check()
    next_step(page)
    fill_visible(page)
    page.locator('[data-r="save-exit"]').click()
    page.wait_for_selector(".done-box")
    page.wait_for_function("() => document.querySelector('.done-box').innerText.includes('left for a later visit')",
                           timeout=15000)
    page.locator('[data-r="house-photo"]').scroll_into_view_if_needed()
    pf.shot(page, "done_photo_button", "After saving the questionnaire, the 'Saved' screen offers 'Add a photo of the "
                                       "house', with the advice: from the gate or road, front and door visible, no "
                                       "people, ask the household first.", full=True)
    with page.expect_file_chooser() as fc:
        page.locator('[data-r="house-photo"]').click()
    fc.value.set_files(str(tmp / "house1.jpg"))
    page.wait_for_function("() => document.querySelector('.done-photo') && "
                           "document.querySelector('.done-photo').innerText.includes('Photo saved')", timeout=15000)
    pf.shot(page, "done_photo_saved", "The camera opens; the photo is shrunk on the phone and sent (or kept on the "
                                      "phone until there is network). The screen confirms 'Photo saved'.", full=True)
    page.locator('[data-r="close"]').click()
    page.wait_for_selector("#sec-photo:not([hidden]) #photo-main")
    page.wait_for_function("() => (document.querySelector('#photo-main').src || '').startsWith('data:image/jpeg')",
                           timeout=15000)
    page.locator("#sec-photo").scroll_into_view_if_needed()
    pf.shot(page, "house_page_photo", "Back on the house page (and for anyone who scans this QR later): the photo of "
                                      "the house with the date and who took it. 'Take a new photo' replaces it; "
                                      "the person who took it, or a coordinator, can remove it.")
    with page.expect_file_chooser() as fc:
        page.locator("[data-ph-take]").click()
    fc.value.set_files(str(tmp / "house2.jpg"))
    page.wait_for_function("() => document.querySelector('#sec-photo details')", timeout=15000)
    page.locator("#sec-photo details summary").click()
    page.wait_for_timeout(800)
    page.locator("#sec-photo").scroll_into_view_if_needed()
    pf.shot(page, "house_page_two", "A newer photo is shown first; earlier photos stay under 'Earlier photos'.")
    lst = api(page, f"/api/hh/{code}/photos")["body"]
    assert len(lst["photos"]) == 2 and max(lst["photos"][0]["width"], lst["photos"][0]["height"]) <= 1280, lst
    assert not errors, errors
    ctx.close()


if __name__ == "__main__":
    main()
