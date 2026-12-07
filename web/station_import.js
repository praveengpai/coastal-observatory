/* Camp station import page: pick camp and counter, check a file (dry run), confirm, templates, summary, follow-up.
   No external libraries. Malayalam labels are machine-assisted; English is the reference. */
(function () {
  "use strict";
  const T = {
    en: { title: "Camp station import", username: "Username", password: "Password", signin: "Sign in", signout: "Sign out",
      dashboard: "Dashboard", camp: "Camp", counter: "Counter", upload: "Upload a sheet",
      how: "Download the template, fill or check it, then upload. Nothing is saved until you press Confirm.",
      tpl_csv: "Template (CSV)", tpl_xlsx: "Template (Excel, with dropdowns)", file: "CSV or Excel file",
      check: "Check file", confirm: "Confirm and save", summary: "Camp summary", abnormal: "Abnormal findings",
      followup: "Post-camp follow-up list", follow_note: "Referred patients. Contains names and phone numbers: keep it within the team.",
      inc_abn: "Also include abnormal findings without a referral", follow_csv: "Download CSV",
      registration: "Registration register", no_camp: "No camps yet", pick_file: "Choose a file first.",
      sess_end: "Session ended. Sign in again.", login_fail: "Sign-in failed.",
      rows: "rows", ok_rows: "will be saved", new_: "new", upd: "updated", skipped: "skipped", err_n: "errors", warn_n: "warnings",
      err_skip: "Rows with errors are not saved. Fix them in the file and check again, or confirm to save the rest.",
      saved: "Saved.", row: "Row", op: "OP", status: "Status", values: "Values", messages: "Messages",
      registered: "Registered", findings: "Patients with findings", unreg: "OPs with findings but not registered",
      referred: "Referred patients", records: "Records", referrals: "Referrals", none: "Nothing yet.",
      ecg_abnormal: "ECG abnormal", high_bp: "BP 140/90 or higher", rbs_ge_200: "RBS 200 or higher", cataract: "Cataract",
      minicog_le_2: "Mini-Cog 2 or less", high_fall_risk: "High fall risk",
      h_op: "OP", h_name: "Name", h_age: "Age/sex", h_phone: "Phone", h_wa: "WhatsApp", h_hh: "Household", h_ward: "Ward",
      h_counters: "Counters", h_reasons: "Reasons", unregistered: "not registered" },
    ml: { title: "ക്യാമ്പ് സ്റ്റേഷൻ ഇംപോർട്ട്", username: "ഉപയോക്തൃനാമം", password: "പാസ്‌വേഡ്", signin: "പ്രവേശിക്കുക",
      signout: "പുറത്തുകടക്കുക", dashboard: "ഡാഷ്ബോർഡ്", camp: "ക്യാമ്പ്", counter: "കൗണ്ടർ", upload: "ഷീറ്റ് അപ്‌ലോഡ് ചെയ്യുക",
      how: "ടെംപ്ലേറ്റ് ഡൗൺലോഡ് ചെയ്ത് പൂരിപ്പിക്കുക/പരിശോധിക്കുക, തുടർന്ന് അപ്‌ലോഡ് ചെയ്യുക. സ്ഥിരീകരിക്കുന്നതുവരെ ഒന്നും സേവ് ആകില്ല.",
      tpl_csv: "ടെംപ്ലേറ്റ് (CSV)", tpl_xlsx: "ടെംപ്ലേറ്റ് (എക്സൽ)", file: "CSV അല്ലെങ്കിൽ എക്സൽ ഫയൽ",
      check: "ഫയൽ പരിശോധിക്കുക", confirm: "സ്ഥിരീകരിച്ച് സേവ് ചെയ്യുക", summary: "ക്യാമ്പ് സംഗ്രഹം",
      abnormal: "അസാധാരണ കണ്ടെത്തലുകൾ", followup: "ക്യാമ്പിനു ശേഷമുള്ള ഫോളോ-അപ്പ് പട്ടിക",
      follow_note: "റഫർ ചെയ്ത രോഗികൾ. പേരും ഫോൺ നമ്പറും ഉള്ളതിനാൽ ടീമിനുള്ളിൽ മാത്രം സൂക്ഷിക്കുക.",
      inc_abn: "റഫറൽ ഇല്ലാത്ത അസാധാരണ കണ്ടെത്തലുകളും ഉൾപ്പെടുത്തുക", follow_csv: "CSV ഡൗൺലോഡ്",
      registration: "രജിസ്ട്രേഷൻ രജിസ്റ്റർ", no_camp: "ക്യാമ്പുകളില്ല", pick_file: "ആദ്യം ഒരു ഫയൽ തിരഞ്ഞെടുക്കുക.",
      sess_end: "സെഷൻ അവസാനിച്ചു. വീണ്ടും പ്രവേശിക്കുക.", login_fail: "പ്രവേശിക്കാനായില്ല.",
      rows: "വരികൾ", ok_rows: "സേവ് ചെയ്യും", new_: "പുതിയത്", upd: "പുതുക്കിയത്", skipped: "ഒഴിവാക്കി", err_n: "പിഴവുകൾ",
      warn_n: "മുന്നറിയിപ്പുകൾ", err_skip: "പിഴവുള്ള വരികൾ സേവ് ചെയ്യില്ല. ഫയലിൽ തിരുത്തി വീണ്ടും പരിശോധിക്കുക, അല്ലെങ്കിൽ ബാക്കിയുള്ളവ സേവ് ചെയ്യാൻ സ്ഥിരീകരിക്കുക.",
      saved: "സേവ് ചെയ്തു.", row: "വരി", op: "OP", status: "നില", values: "മൂല്യങ്ങൾ", messages: "സന്ദേശങ്ങൾ",
      registered: "രജിസ്റ്റർ ചെയ്തവർ", findings: "കണ്ടെത്തലുകളുള്ള രോഗികൾ", unreg: "രജിസ്റ്റർ ചെയ്യാത്ത OP-കൾ",
      referred: "റഫർ ചെയ്തവർ", records: "രേഖകൾ", referrals: "റഫറലുകൾ", none: "ഇതുവരെ ഒന്നുമില്ല.",
      ecg_abnormal: "ഇസിജി അസാധാരണം", high_bp: "BP 140/90 അല്ലെങ്കിൽ കൂടുതൽ", rbs_ge_200: "RBS 200 അല്ലെങ്കിൽ കൂടുതൽ",
      cataract: "തിമിരം", minicog_le_2: "Mini-Cog 2 അല്ലെങ്കിൽ കുറവ്", high_fall_risk: "ഉയർന്ന വീഴ്ച സാധ്യത",
      h_op: "OP", h_name: "പേര്", h_age: "പ്രായം/ലിംഗം", h_phone: "ഫോൺ", h_wa: "വാട്സ്ആപ്പ്", h_hh: "വീട്", h_ward: "വാർഡ്",
      h_counters: "കൗണ്ടറുകൾ", h_reasons: "കാരണങ്ങൾ", unregistered: "രജിസ്റ്റർ ചെയ്തിട്ടില്ല" },
  };
  const S = { token: null, user: null, lang: "en", info: null, last: null, followRows: [] };
  const $ = (s) => document.querySelector(s);
  const t = (k) => (T[S.lang][k] || T.en[k] || k);

  function el(tag, props, ...kids) {
    const e = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => { if (k === "class") e.className = v; else e.setAttribute(k, v); });
    kids.flat().forEach((k) => e.append(k instanceof Node ? k : document.createTextNode(String(k))));
    return e;
  }
  function flash(msg, kind) { const f = $("#flash"); f.textContent = msg || ""; f.className = "si-flash " + (kind || ""); }
  function applyLang() {
    document.documentElement.lang = S.lang;
    document.querySelectorAll("[data-i]").forEach((n) => { n.textContent = t(n.getAttribute("data-i")); });
    $("#lang-btn").textContent = S.lang === "en" ? "മലയാളം" : "English";
    if (S.info) fillSelects();
  }

  async function api(path, opts) {
    opts = opts || {};
    const headers = Object.assign({ Authorization: "Bearer " + S.token }, opts.headers || {});
    const r = await fetch(path, Object.assign({}, opts, { headers }));
    if (r.status === 401) { logout(); throw new Error(t("sess_end")); }
    if (opts.raw) { if (!r.ok) throw new Error("Request failed (" + r.status + ")"); return r; }
    const body = await r.json().catch(() => null);
    if (!r.ok) {
      let d = body && body.detail;
      if (Array.isArray(d)) d = d.map((x) => x.msg).join("; ");
      throw new Error(d || "Request failed (" + r.status + ")");
    }
    return body;
  }

  // ------------------------------------------------------------ login
  function showLogin() { $("#login").hidden = false; $("#app").hidden = true; applyLang(); }
  function logout() {
    S.token = null; S.user = null;
    try { sessionStorage.removeItem("obs_token"); } catch (e) { /* blocked */ }
    showLogin();
  }
  $("#logout").addEventListener("click", logout);
  $("#lang-btn").addEventListener("click", () => { S.lang = S.lang === "en" ? "ml" : "en"; applyLang(); if (S.last) renderReport(S.last); refreshAll(); });
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#login-error").textContent = "";
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("#u").value, password: $("#p").value }) });
      const body = await r.json();
      if (!r.ok) throw new Error(body.detail || t("login_fail"));
      S.token = body.token;
      try { sessionStorage.setItem("obs_token", body.token); } catch (err) { /* blocked */ }
      $("#p").value = "";
      await start();
    } catch (err) { $("#login-error").textContent = err.message; }
  });

  // ------------------------------------------------------------ selects
  function fillSelects() {
    const cur = $("#camp").value, curC = $("#counter").value;
    const camp = $("#camp"), counter = $("#counter");
    camp.textContent = ""; counter.textContent = "";
    if (!S.info.camps.length) camp.append(el("option", { value: "" }, t("no_camp")));
    S.info.camps.forEach((c) => camp.append(el("option", { value: c.camp_id }, c.camp_id + (c.name ? " · " + c.name : "") + (c.date ? " · " + c.date : ""))));
    counter.append(el("option", { value: "registration" }, t("registration")));
    S.info.stations.forEach((s) => counter.append(el("option", { value: s.key }, S.lang === "ml" && s.ml ? s.ml : s.label)));
    if (cur) camp.value = cur;
    if (curC) counter.value = curC;
  }
  function resetReport() { S.last = null; $("#report").hidden = true; $("#confirm").disabled = true; }
  $("#camp").addEventListener("change", () => { resetReport(); refreshAll(); });
  $("#counter").addEventListener("change", resetReport);
  $("#file").addEventListener("change", resetReport);

  // ------------------------------------------------------------ templates
  async function download(kind) {
    try {
      const r = await api("/api/camp/templates/" + $("#counter").value + "." + kind, { raw: true });
      const blob = await r.blob();
      const name = ($("#counter").value === "registration" ? "registration" : "station_" + $("#counter").value) + "." + kind;
      const a = el("a", { href: URL.createObjectURL(blob), download: name });
      document.body.append(a); a.click(); a.remove();
    } catch (e) { flash(e.message, "bad"); }
  }
  $("#dl-csv").addEventListener("click", () => download("csv"));
  $("#dl-xlsx").addEventListener("click", () => download("xlsx"));

  // ------------------------------------------------------------ check + confirm
  function importPath(dry) {
    const camp = encodeURIComponent($("#camp").value), c = $("#counter").value;
    return "/api/camp/" + camp + "/import/" + (c === "registration" ? "registration" : "station/" + c) + (dry ? "?dry_run=1" : "");
  }
  async function send(dry) {
    const f = $("#file").files[0];
    if (!f) { flash(t("pick_file"), "bad"); return null; }
    if (!$("#camp").value) return null;
    const fd = new FormData();
    fd.append("file", f);
    return api(importPath(dry), { method: "POST", body: fd });
  }
  function valuesText(v) {
    return Object.entries(v || {}).filter(([k]) => k !== "remarks").map(([k, x]) => k + "=" + x).join(" · ");
  }
  function renderReport(rep) {
    $("#report").hidden = false;
    const counts = $("#report-counts"); counts.textContent = "";
    [[t("rows"), rep.rows], [t("new_"), rep.inserted], [t("upd"), rep.updated], [t("skipped"), rep.skipped],
     [t("err_n"), rep.errors.length], [t("warn_n"), rep.warnings.length]]
      .forEach(([k, v]) => counts.append(el("span", { class: "si-chip" }, k + ": " + v)));
    const byRow = {};
    rep.errors.forEach((e) => { (byRow[e.row] = byRow[e.row] || []).push(["error", e]); });
    rep.warnings.forEach((e) => { (byRow[e.row] = byRow[e.row] || []).push(["warning", e]); });
    const tbl = $("#report-table"); tbl.textContent = "";
    tbl.append(el("thead", {}, el("tr", {}, ...["row", "op", "status", "values", "messages"].map((k) => el("th", {}, t(k))))));
    const body = el("tbody");
    const shown = new Set();
    rep.preview.forEach((p) => {
      shown.add(p.row);
      const msgs = (byRow[p.row] || []).map(([lvl, m]) => el("div", { class: "si-msg-" + lvl }, m.field + ": " + m.message));
      body.append(el("tr", { class: p.status }, el("td", {}, p.row), el("td", {}, p.op_no == null ? "" : String(p.op_no).padStart(3, "0")),
        el("td", {}, p.status), el("td", {}, valuesText(p.values)), el("td", {}, msgs)));
    });
    (byRow[1] || []).forEach(([lvl, m]) => body.append(el("tr", { class: lvl }, el("td", {}, 1), el("td", {}), el("td", {}, lvl), el("td", {}),
      el("td", {}, el("div", { class: "si-msg-" + lvl }, m.field + ": " + m.message)))));
    tbl.append(body);
    if (rep.errors.length) flash(t("err_skip"), "bad");
    $("#confirm").disabled = !(rep.inserted + rep.updated > 0) || !rep.dry_run || !S.info.can_import;
  }
  $("#check").addEventListener("click", async () => {
    flash("");
    try { const rep = await send(true); if (rep) { S.last = rep; renderReport(rep); } } catch (e) { flash(e.message, "bad"); }
  });
  $("#confirm").addEventListener("click", async () => {
    $("#confirm").disabled = true;
    try {
      const rep = await send(false);
      if (rep) { S.last = rep; renderReport(rep); flash(t("saved") + " " + rep.inserted + " " + t("new_") + ", " + rep.updated + " " + t("upd") + ".", "good"); refreshAll(); }
    } catch (e) { flash(e.message, "bad"); }
  });

  // ------------------------------------------------------------ summary + follow-up
  async function loadSummary() {
    const camp = $("#camp").value;
    const top = $("#sum-top"), tbl = $("#sum-counters"), abn = $("#sum-abn");
    top.textContent = ""; tbl.textContent = ""; abn.textContent = "";
    if (!camp) return;
    const s = await api("/api/camp/" + encodeURIComponent(camp) + "/summary");
    [[t("registered"), s.registered], [t("findings"), s.patients_with_findings], [t("referred"), s.referrals.patients],
     [t("unreg"), s.unregistered_ops_with_findings]].forEach(([k, v]) => top.append(el("span", { class: "si-chip" }, k + ": " + v)));
    tbl.append(el("thead", {}, el("tr", {}, el("th", {}, t("counter")), el("th", {}, t("records")), el("th", {}, t("referrals")))));
    const body = el("tbody");
    const names = {}; S.info.stations.forEach((x) => { names[x.key] = S.lang === "ml" && x.ml ? x.ml : x.label; });
    Object.entries(s.counters).forEach(([k, c]) => body.append(el("tr", {}, el("td", {}, names[k] || c.label), el("td", {}, c.records), el("td", {}, c.referrals))));
    tbl.append(body);
    Object.entries(s.abnormal).forEach(([k, v]) => abn.append(el("span", { class: "si-chip" }, t(k) + ": " + v)));
  }
  async function loadFollow() {
    const sec = $("#sec-follow");
    sec.hidden = !S.info.pii;
    const camp = $("#camp").value;
    if (!S.info.pii || !camp) return;
    const r = await api("/api/camp/" + encodeURIComponent(camp) + "/followup" + ($("#inc-abn").checked ? "?include_abnormal=1" : ""));
    S.followRows = r.rows;
    const tbl = $("#follow-table"); tbl.textContent = "";
    tbl.append(el("thead", {}, el("tr", {}, ...["h_op", "h_name", "h_age", "h_phone", "h_wa", "h_hh", "h_ward", "h_counters", "h_reasons"].map((k) => el("th", {}, t(k))))));
    const body = el("tbody");
    if (!r.rows.length) body.append(el("tr", {}, el("td", { colspan: "9" }, t("none"))));
    r.rows.forEach((x) => body.append(el("tr", {}, el("td", {}, String(x.op_no).padStart(3, "0")),
      el("td", {}, x.name || (x.registered ? "" : t("unregistered"))), el("td", {}, [x.age, x.sex].filter((v) => v != null).join(" / ")),
      el("td", {}, x.phone || ""), el("td", {}, x.whatsapp || ""), el("td", {}, x.household || ""), el("td", {}, x.ward_no || ""),
      el("td", {}, x.counters.join(", ")), el("td", {}, x.reasons.join("; ")))));
    tbl.append(body);
  }
  $("#inc-abn").addEventListener("change", () => loadFollow().catch((e) => flash(e.message, "bad")));
  $("#follow-csv").addEventListener("click", () => {
    const q = (v) => '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"';
    const head = ["op_no", "name", "age", "sex", "phone", "whatsapp", "household", "ward_no", "counters", "reasons"];
    const lines = [head.join(",")].concat(S.followRows.map((x) => [x.op_no, x.name, x.age, x.sex, x.phone, x.whatsapp, x.household, x.ward_no, x.counters.join(" "), x.reasons.join("; ")].map(q).join(",")));
    const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = el("a", { href: URL.createObjectURL(blob), download: "followup_" + $("#camp").value + ".csv" });
    document.body.append(a); a.click(); a.remove();
  });
  async function refreshAll() {
    try { await loadSummary(); await loadFollow(); } catch (e) { flash(e.message, "bad"); }
  }

  async function start() {
    S.user = await api("/api/me");
    S.info = await api("/api/station-import/camps");
    $("#login").hidden = true; $("#app").hidden = false;
    $("#sec-import").hidden = !S.info.can_import;
    applyLang();
    await refreshAll();
  }
  (async function init() {
    applyLang();
    await (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null);
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { S.token = null; }
    if (!S.token) return showLogin();
    try { await start(); } catch (e) { showLogin(); }
  })();
})();
