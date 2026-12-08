/* Photo of the house (staff household page and the registration flow's "Saved" screen).
   Anyone visiting later can recognise the house from it. The phone shrinks the photo before sending
   (at most 1280 px, JPEG); the server re-encodes it and removes all metadata. Photos wait on the phone when there is
   no network and are sent automatically. API: /api/hh/{code}/photos (app/ext_house_photo.py). No external libraries. */
(function () {
  "use strict";
  const H = window.StaffHH;
  if (!H) return;
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const QKEY = "obs_photo_q_v1", MAX_Q = 12, SIDE = 1280;

  const T = {
    en: {
      h: "Photo of the house", none: "No photo yet. A photo helps anyone visiting later to find this house.",
      take: "📷 Take a photo of the house", replace: "📷 Take a new photo", tip: "Stand at the gate or road so the front and the door are seen. No people in the photo. Ask the household first.",
      taken: "Taken", by: "by", remove: "Remove", remove_q: "Remove this photo? (wrong house, or the household does not want it)",
      removed: "Photo removed", earlier: "Earlier photos", waiting: "Photo saved on this phone; it will be sent when there is network.",
      sent: "Photo saved", shrinking: "Preparing the photo…", failed: "Could not use this photo", full: "Too many photos waiting to send. Connect to the network first.",
      done_btn: "📷 Add a photo of the house", done_more: "📷 Add another photo", loading: "Loading photo…",
    },
    ml: {
      h: "വീടിന്റെ ഫോട്ടോ", none: "ഫോട്ടോ ഇല്ല. പിന്നീട് വരുന്നവർക്ക് വീട് തിരിച്ചറിയാൻ ഫോട്ടോ സഹായിക്കും.",
      take: "📷 വീടിന്റെ ഫോട്ടോ എടുക്കുക", replace: "📷 പുതിയ ഫോട്ടോ എടുക്കുക", tip: "ഗേറ്റിലോ റോഡിലോ നിന്ന് വീടിന്റെ മുൻവശവും വാതിലും കാണുന്ന വിധം എടുക്കുക. ഫോട്ടോയിൽ ആളുകൾ വേണ്ട. ആദ്യം വീട്ടുകാരുടെ അനുവാദം ചോദിക്കുക.",
      taken: "എടുത്തത്", by: "-", remove: "നീക്കുക", remove_q: "ഈ ഫോട്ടോ നീക്കണോ? (തെറ്റായ വീട്, അല്ലെങ്കിൽ വീട്ടുകാർക്ക് വേണ്ട)",
      removed: "ഫോട്ടോ നീക്കി", earlier: "മുമ്പത്തെ ഫോട്ടോകൾ", waiting: "ഫോട്ടോ ഈ ഫോണിൽ സേവ് ചെയ്തു; നെറ്റ്‌വർക്ക് കിട്ടുമ്പോൾ അയയ്ക്കും.",
      sent: "ഫോട്ടോ സേവ് ചെയ്തു", shrinking: "ഫോട്ടോ തയ്യാറാക്കുന്നു…", failed: "ഈ ഫോട്ടോ ഉപയോഗിക്കാൻ കഴിഞ്ഞില്ല", full: "അയയ്ക്കാനുള്ള ഫോട്ടോകൾ കൂടുതലാണ്. ആദ്യം നെറ്റ്‌വർക്കിൽ കണക്റ്റ് ചെയ്യുക.",
      done_btn: "📷 വീടിന്റെ ഫോട്ടോ ചേർക്കുക", done_more: "📷 മറ്റൊരു ഫോട്ടോ ചേർക്കുക", loading: "ഫോട്ടോ ലോഡ് ചെയ്യുന്നു…",
    },
  };
  const t = (k) => (T[H.lang()] || T.en)[k] || T.en[k] || k;

  const queue = () => { try { return JSON.parse(localStorage.getItem(QKEY) || "[]"); } catch (e) { return []; } };
  const setQueue = (q) => { try { localStorage.setItem(QKEY, JSON.stringify(q)); } catch (e) { /* storage full */ } };
  const cid = () => "p" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
  const authHeaders = () => ({ Authorization: "Bearer " + (H.token() || "") });

  // shrink on the phone: a 12 MP photo becomes ~150-250 KB, so it is quick to send and fits in the waiting list
  async function shrink(file) {
    let src;
    try { src = await createImageBitmap(file, { imageOrientation: "from-image" }); }
    catch (e) {
      src = await new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; const r = new FileReader(); r.onload = () => { i.src = r.result; }; r.onerror = bad; r.readAsDataURL(file); });
    }
    const w = src.width, h = src.height, k = Math.min(1, SIDE / Math.max(w, h));
    const c = document.createElement("canvas");
    c.width = Math.round(w * k); c.height = Math.round(h * k);
    c.getContext("2d").drawImage(src, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.8);
  }

  let sending = false;
  async function flush() {
    if (sending) return; sending = true;
    let sentAny = false;
    try {
      for (const it of queue()) {
        let r;
        try {
          r = await fetch("/api/hh/" + encodeURIComponent(it.code) + "/photos", { method: "POST",
            headers: Object.assign({ "Content-Type": "application/json" }, authHeaders()),
            body: JSON.stringify({ photo_b64: it.b64, client_id: it.cid, taken_at: it.taken_at }) });
        } catch (e) { break; }                                            // offline: try later
        if (r.ok || (r.status >= 400 && r.status < 500 && r.status !== 401 && r.status !== 408 && r.status !== 429)) {
          setQueue(queue().filter((x) => x.cid !== it.cid));              // saved, or refused for good (bad image)
          if (r.ok) sentAny = true; else H.flash(t("failed") + " (" + r.status + ")", true);
          continue;
        }
        break;                                                            // 401 / 5xx: try later
      }
    } finally { sending = false; }
    if (sentAny && H.code()) { H.flash(t("sent")); S.list = null; render(); }
    else renderWaiting();
  }

  // open the camera; returns true when a photo was queued
  function take(code) {
    return new Promise((resolve) => {
      const inp = document.createElement("input");
      inp.type = "file"; inp.accept = "image/*"; inp.setAttribute("capture", "environment"); inp.hidden = true;
      document.body.appendChild(inp);
      inp.addEventListener("change", async () => {
        const f = inp.files && inp.files[0]; inp.remove();
        if (!f) return resolve(false);
        if (queue().length >= MAX_Q) { H.flash(t("full"), true); return resolve(false); }
        H.flash(t("shrinking"));
        let b64;
        try { b64 = await shrink(f); } catch (e) { H.flash(t("failed"), true); return resolve(false); }
        const q = queue(); q.push({ cid: cid(), code, b64, taken_at: new Date().toISOString() }); setQueue(q);
        renderWaiting();
        resolve(true);
        flush();
      }, { once: true });
      inp.click();
    });
  }

  const CACHE = {};
  async function imgData(url) {                          // the page's rules allow data: images, not blob: ones
    if (CACHE[url]) return CACHE[url];
    const r = await fetch(url, { headers: authHeaders() });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const b = await r.blob();
    return await new Promise((ok, bad) => { const fr = new FileReader(); fr.onload = () => ok(CACHE[url] = fr.result); fr.onerror = bad; fr.readAsDataURL(b); });
  }
  const when = (iso) => { const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z"); return d.toLocaleDateString() + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); };

  let S = { code: null, list: null };
  function renderWaiting() {
    const el = $("#photo-wait"); if (!el) return;
    const n = queue().filter((x) => x.code === H.code()).length;
    el.hidden = !n; el.textContent = n ? t("waiting") : "";
  }
  async function render() {
    const sec = $("#sec-photo"); if (!sec) return;
    const hh = H.hh(), code = H.code();
    const show = !!(hh && hh.status && hh.status !== "issued");
    sec.hidden = !show || !!document.querySelector("#reg:not([hidden])");
    if (!show) return;
    if (S.code !== code || !S.list) {
      S.code = code; S.list = null;
      sec.innerHTML = `<p class="lbl">${esc(t("h"))}</p><p class="mut small">${esc(t("loading"))}</p>`;
      try { S.list = await H.api("/api/hh/" + encodeURIComponent(code) + "/photos"); } catch (e) { S.list = { photos: [] }; }
    }
    const ph = S.list.photos || [], top = ph[0];
    let h = `<p class="lbl">${esc(t("h"))}</p>`;
    if (top) {
      h += `<figure class="house-photo"><img id="photo-main" alt="${esc(t("h"))}"><figcaption class="mut small">${esc(t("taken"))} ${esc(when(top.taken_at))} ${esc(t("by"))} ${esc(top.taken_by_name || top.taken_by)}
        ${(S.list.can_remove_all || top.taken_by === S.list.me) ? ` · <button type="button" class="linkish" data-ph-rm="${top.id}">${esc(t("remove"))}</button>` : ""}</figcaption></figure>`;
      if (ph.length > 1) h += `<details class="small"><summary>${esc(t("earlier"))} (${ph.length - 1})</summary><div class="photo-strip">${ph.slice(1).map((x) => `<figure><img data-ph-src="${esc(x.url)}" alt=""><figcaption class="mut small">${esc(when(x.taken_at))} · ${esc(x.taken_by_name || x.taken_by)}${(S.list.can_remove_all || x.taken_by === S.list.me) ? ` · <button type="button" class="linkish" data-ph-rm="${x.id}">${esc(t("remove"))}</button>` : ""}</figcaption></figure>`).join("")}</div></details>`;
    } else h += `<p class="mut small">${esc(t("none"))}</p>`;
    h += `<p id="photo-wait" class="remind small" hidden></p>
      <button type="button" class="btn ${top ? "" : "primary"}" data-ph-take="1">${esc(top ? t("replace") : t("take"))}</button>
      <p class="mut small" style="margin:6px 0 0">${esc(t("tip"))}</p>`;
    sec.innerHTML = h;
    renderWaiting();
    if (top) imgData(top.url).then((d) => { const i = $("#photo-main"); if (i) i.src = d; }).catch(() => {});
    const det = sec.querySelector("details");
    if (det) det.addEventListener("toggle", () => {
      det.querySelectorAll("img[data-ph-src]").forEach((i) => { if (!i.src) imgData(i.dataset.phSrc).then((d) => { i.src = d; }).catch(() => {}); });
    }, { once: true });
  }

  document.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-ph-take],[data-ph-rm]");
    if (!b) return;
    if (b.dataset.phTake) { if (await take(H.code())) { S.list = null; setTimeout(render, 300); } return; }
    if (b.dataset.phRm) {
      if (!window.confirm(t("remove_q"))) return;
      try { await H.api(`/api/hh/${encodeURIComponent(H.code())}/photos/${b.dataset.phRm}`, { method: "DELETE" }); H.flash(t("removed")); S.list = null; render(); }
      catch (err) { H.flash(err.message, true); }
    }
  });
  window.addEventListener("online", flush);
  setInterval(() => { if (queue().length) flush(); }, 60000);

  window.HousePhoto = {
    take, flush, t, waiting: (code) => queue().filter((x) => x.code === code).length,
    onRender: () => { S.list = S.code === H.code() ? S.list : null; render(); },
    refresh: () => { S.list = null; render(); },
  };
  setTimeout(flush, 1500);
})();
