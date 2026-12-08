/* Onboarding page: camps/projects, geography (LSGD codes, wards), ASHA roster, custom fields. No external libraries.
   Malayalam labels are machine-assisted; English is the reference. */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const T = {
    en: {
      title: "Onboarding", username: "Username", password: "Password", signin: "Sign in", signout: "Sign out", dashboard: "Dashboard",
      ml_note: "Malayalam labels are machine-assisted; English is the reference.",
      tab_camp: "New camp", tab_geo: "Geography", tab_asha: "ASHA roster", tab_gchg: "Geography changes", tab_fields: "Custom fields",
      camp_h: "Register a camp or project", camp_help: "The camp ID (C-district-YYMMDD-N) is made from the date and the first LSGI.",
      camp_save: "Register", camp_list: "Registered camps and projects", camp_done: "Registered",
      lsgi_h: "Add an LSGI by LSGD code", lsgi_help: "G07036 = panchayat (LSGI 036); M07xxx = municipality (800 + serial); C07xxx = corporation (900 + serial).",
      lsgd_code: "LSGD code", name_en: "Name (English)", name_ml: "Name (Malayalam)", lgd_code: "LGD code (optional)",
      adopt: "Adopt an existing LSGI with this number", lsgi_save: "Save LSGI", wards_h: "Wards", pick_lsgi: "LSGI",
      ward_one: "Add or update one ward", ward_save: "Save ward", ward_csv: "Upload wards (CSV)", dl_template: "Download template",
      upload: "Upload", asha_h: "ASHA roster",
      asha_help: "Columns: lsgd_code (or lsgi_no), ward_no, ward_name, asha_name, asha_phone, role (primary or backup). New ASHAs get an account (username asha + phone) and a one-time password shown only once below.",
      asha_replace: "This file is the full roster for these wards (replace existing assignments)",
      asha_replace_help: "Ticked: in every ward named in the file, ASHAs not in the file are removed from that ward; a username whose phone changed is treated as a new person (password reset, signed out on all devices); ASHAs left with no ward are deactivated. If any row has a problem, nothing is changed.",
      replace_confirm: "Replace the ASHA assignments of every ward in this file?", not_applied: "Nothing was changed: fix the rows below and upload again.",
      rs_h: "Roster replaced", rs_added: "Assignments added", rs_ended: "Assignments ended", rs_renamed: "Names changed",
      rs_rephoned: "Phones changed", rs_pw: "Passwords reset", rs_sess: "Device sign-ins revoked", rs_deact: "Accounts deactivated (no ward left)",
      rs_wards: "Ward names corrected", rs_person: "New person on an existing username",
      chg_h: "Change a ward's ASHA", chg_help: "The ward's current ASHA is removed from the ward (kept in the history with today's date) and the new ASHA takes over its houses, pending lists, alerts and queries at once. Everything the previous ASHA entered stays credited to her. Her account is switched off only if she has no other ward.",
      chg_name: "New ASHA's name", chg_phone: "Mobile number", chg_user: "Username (optional, e.g. asha05)", chg_pw: "Password (optional, at least 10 characters)",
      chg_keep: "Keep the ward's backup ASHAs", chg_save: "Change ASHA", chg_btn: "Change ASHA", chg_confirm: "Change the ASHA of this ward?",
      chg_done: "ASHA changed", chg_prev: "Previous ASHA", chg_off: "Account switched off (no other ward)", chg_none: "none",
      chg_cred: "Login for the new ASHA",
      asha_list: "Assignments", fields_h: "Custom fields", fields_help: "New fields appear on these forms and in the CSV templates from now on.",
      entity: "For", e_camp: "Camp", e_ward: "Ward", e_asha: "ASHA", e_household: "Household", key: "Key (a-z, 0-9, _)",
      label_en: "Label (English)", label_ml: "Label (Malayalam)", type: "Type", options: "Options (for select, comma-separated)",
      order: "Order", required: "Required", field_save: "Add field", dl_hh_template: "Household values template",
      upload_hh: "Upload household values", deactivate: "Deactivate", saved: "Saved", choose_file: "Choose a CSV file first.",
      row: "Row", field: "Field", message: "Problem", no_errors: "No row errors.", errors_n: "rows with problems",
      creds_h: "New ASHA accounts: initial passwords (shown only now)",
      creds_note: "Copy or print this now and hand each password over in person. It will not be shown again. The ASHA must change it at first sign-in.",
      name: "Name", phone: "Phone", ward: "Ward", role: "Role", must_change: "Must change password", signout_all: "Sign out all devices",
      signout_all_help: "Lost or changed phone: the ASHA must sign in again with her password on every phone.",
      signout_confirm: "Sign this user out on every phone and computer?", signed_out: "Signed out of devices: ", public: "ASHA public",
      make_public: "Publish primary ASHA", make_private: "Hide ASHA", ashas: "ASHAs", site: "Site", id: "ID", date: "Date",
      venue: "Venue", time: "Time", wards: "Wards", lsgi: "LSGI", custom: "custom", remove: "Remove", none: "–",
      need_role: "This page is for admin and coordinator accounts.", next_id: "Next ID",
    },
    ml: {
      title: "ഓൺബോർഡിങ്", username: "യൂസർനെയിം", password: "പാസ്‌വേഡ്", signin: "സൈൻ ഇൻ", signout: "സൈൻ ഔട്ട്", dashboard: "ഡാഷ്ബോർഡ്",
      ml_note: "മലയാളം ലേബലുകൾ യന്ത്രസഹായത്തോടെ; ഇംഗ്ലീഷ് ആണ് ആധാരം.",
      tab_camp: "പുതിയ ക്യാമ്പ്", tab_geo: "ഭൂമിശാസ്ത്രം", tab_asha: "ആശ പട്ടിക", tab_gchg: "ഭൂമിശാസ്ത്ര മാറ്റങ്ങൾ", tab_fields: "അധിക ഫീൽഡുകൾ",
      camp_h: "ക്യാമ്പ് / പ്രോജക്ട് രജിസ്റ്റർ ചെയ്യുക", camp_help: "ക്യാമ്പ് ഐഡി (C-ജില്ല-YYMMDD-N) തീയതിയിൽ നിന്നും ആദ്യ തദ്ദേശ സ്ഥാപനത്തിൽ നിന്നും ഉണ്ടാക്കുന്നു.",
      camp_save: "രജിസ്റ്റർ ചെയ്യുക", camp_list: "രജിസ്റ്റർ ചെയ്ത ക്യാമ്പുകളും പ്രോജക്ടുകളും", camp_done: "രജിസ്റ്റർ ചെയ്തു",
      lsgi_h: "LSGD കോഡ് ഉപയോഗിച്ച് തദ്ദേശ സ്ഥാപനം ചേർക്കുക", lsgi_help: "G07036 = പഞ്ചായത്ത് (036); M07xxx = മുനിസിപ്പാലിറ്റി (800 + ക്രമനമ്പർ); C07xxx = കോർപ്പറേഷൻ (900 + ക്രമനമ്പർ).",
      lsgd_code: "LSGD കോഡ്", name_en: "പേര് (ഇംഗ്ലീഷ്)", name_ml: "പേര് (മലയാളം)", lgd_code: "LGD കോഡ് (ഐച്ഛികം)",
      adopt: "ഈ നമ്പറിലുള്ള നിലവിലെ സ്ഥാപനം ഏറ്റെടുക്കുക", lsgi_save: "സേവ് ചെയ്യുക", wards_h: "വാർഡുകൾ", pick_lsgi: "തദ്ദേശ സ്ഥാപനം",
      ward_one: "ഒരു വാർഡ് ചേർക്കുക / മാറ്റുക", ward_save: "വാർഡ് സേവ് ചെയ്യുക", ward_csv: "വാർഡുകൾ അപ്‌ലോഡ് (CSV)", dl_template: "ടെംപ്ലേറ്റ് ഡൗൺലോഡ്",
      upload: "അപ്‌ലോഡ്", asha_h: "ആശ പട്ടിക",
      asha_help: "കോളങ്ങൾ: lsgd_code (അല്ലെങ്കിൽ lsgi_no), ward_no, ward_name, asha_name, asha_phone, role (primary / backup). പുതിയ ആശമാർക്ക് അക്കൗണ്ടും ഒറ്റത്തവണ പാസ്‌വേഡും ലഭിക്കും; അത് താഴെ ഒരിക്കൽ മാത്രം കാണിക്കും.",
      asha_replace: "ഈ ഫയൽ ഈ വാർഡുകളുടെ മുഴുവൻ ആശ പട്ടികയാണ് (നിലവിലെ ചുമതലകൾ മാറ്റിസ്ഥാപിക്കുക)",
      asha_replace_help: "ടിക്ക് ചെയ്താൽ: ഫയലിലുള്ള ഓരോ വാർഡിലും ഫയലിൽ ഇല്ലാത്ത ആശമാരെ ആ വാർഡിൽ നിന്ന് നീക്കും; ഫോൺ മാറിയ യൂസർനെയിം പുതിയ ആളായി കണക്കാക്കും (പാസ്‌വേഡ് പുതുക്കും, എല്ലാ ഉപകരണങ്ങളിൽ നിന്നും സൈൻ ഔട്ട്); ഒരു വാർഡും ഇല്ലാതാകുന്ന ആശമാരുടെ അക്കൗണ്ട് നിർത്തും. ഏതെങ്കിലും വരിയിൽ പ്രശ്നമുണ്ടെങ്കിൽ ഒന്നും മാറ്റില്ല.",
      replace_confirm: "ഈ ഫയലിലെ എല്ലാ വാർഡുകളുടെയും ആശ ചുമതലകൾ മാറ്റിസ്ഥാപിക്കണോ?", not_applied: "ഒന്നും മാറ്റിയിട്ടില്ല: താഴെയുള്ള വരികൾ ശരിയാക്കി വീണ്ടും അപ്‌ലോഡ് ചെയ്യുക.",
      rs_h: "ആശ പട്ടിക മാറ്റിസ്ഥാപിച്ചു", rs_added: "ചേർത്ത ചുമതലകൾ", rs_ended: "അവസാനിപ്പിച്ച ചുമതലകൾ", rs_renamed: "പേര് മാറ്റിയവർ",
      rs_rephoned: "ഫോൺ മാറ്റിയവർ", rs_pw: "പാസ്‌വേഡ് പുതുക്കിയവർ", rs_sess: "റദ്ദാക്കിയ ഉപകരണ സൈൻ-ഇന്നുകൾ", rs_deact: "നിർത്തിയ അക്കൗണ്ടുകൾ (വാർഡ് ഇല്ല)",
      rs_wards: "തിരുത്തിയ വാർഡ് പേരുകൾ", rs_person: "നിലവിലെ യൂസർനെയിമിൽ പുതിയ ആൾ",
      chg_h: "വാർഡിലെ ആശയെ മാറ്റുക", chg_help: "വാർഡിലെ ഇപ്പോഴത്തെ ആശയെ വാർഡിൽ നിന്ന് മാറ്റും (ഇന്നത്തെ തീയതിയോടെ ചരിത്രത്തിൽ സൂക്ഷിക്കും). പുതിയ ആശയ്ക്ക് ആ വാർഡിലെ വീടുകൾ, ബാക്കിയുള്ള സർവേകൾ, അലേർട്ടുകൾ, ചോദ്യങ്ങൾ ഉടൻ ലഭിക്കും. മുൻ ആശ രേഖപ്പെടുത്തിയതെല്ലാം അവരുടെ പേരിൽ തന്നെ നിലനിൽക്കും. മറ്റൊരു വാർഡും ഇല്ലെങ്കിൽ മാത്രം അവരുടെ അക്കൗണ്ട് നിർത്തും.",
      chg_name: "പുതിയ ആശയുടെ പേര്", chg_phone: "മൊബൈൽ നമ്പർ", chg_user: "യൂസർനെയിം (ഐച്ഛികം, ഉദാ. asha05)", chg_pw: "പാസ്‌വേഡ് (ഐച്ഛികം, കുറഞ്ഞത് 10 അക്ഷരം)",
      chg_keep: "വാർഡിലെ ബാക്കപ്പ് ആശമാരെ നിലനിർത്തുക", chg_save: "ആശയെ മാറ്റുക", chg_btn: "ആശയെ മാറ്റുക", chg_confirm: "ഈ വാർഡിലെ ആശയെ മാറ്റണോ?",
      chg_done: "ആശയെ മാറ്റി", chg_prev: "മുൻ ആശ", chg_off: "അക്കൗണ്ട് നിർത്തി (മറ്റ് വാർഡില്ല)", chg_none: "ഇല്ല",
      chg_cred: "പുതിയ ആശയുടെ ലോഗിൻ",
      asha_list: "ചുമതലകൾ", fields_h: "അധിക ഫീൽഡുകൾ", fields_help: "പുതിയ ഫീൽഡുകൾ ഇനി മുതൽ ഫോമുകളിലും CSV ടെംപ്ലേറ്റുകളിലും വരും.",
      entity: "ഏതിന്", e_camp: "ക്യാമ്പ്", e_ward: "വാർഡ്", e_asha: "ആശ", e_household: "വീട്", key: "കീ (a-z, 0-9, _)",
      label_en: "ലേബൽ (ഇംഗ്ലീഷ്)", label_ml: "ലേബൽ (മലയാളം)", type: "തരം", options: "ഓപ്ഷനുകൾ (കോമ ഇട്ട്)",
      order: "ക്രമം", required: "നിർബന്ധം", field_save: "ഫീൽഡ് ചേർക്കുക", dl_hh_template: "വീട് മൂല്യങ്ങൾ ടെംപ്ലേറ്റ്",
      upload_hh: "വീട് മൂല്യങ്ങൾ അപ്‌ലോഡ്", deactivate: "നിർത്തുക", saved: "സേവ് ചെയ്തു", choose_file: "ആദ്യം ഒരു CSV ഫയൽ തിരഞ്ഞെടുക്കുക.",
      row: "വരി", field: "ഫീൽഡ്", message: "പ്രശ്നം", no_errors: "വരികളിൽ പ്രശ്നമില്ല.", errors_n: "വരികളിൽ പ്രശ്നം",
      creds_h: "പുതിയ ആശ അക്കൗണ്ടുകൾ: ആദ്യ പാസ്‌വേഡുകൾ (ഇപ്പോൾ മാത്രം)",
      creds_note: "ഇപ്പോൾ തന്നെ പകർത്തുക / പ്രിന്റ് ചെയ്യുക; ഓരോ പാസ്‌വേഡും നേരിട്ട് കൈമാറുക. ഇത് വീണ്ടും കാണിക്കില്ല. ആദ്യ സൈൻ-ഇന്നിൽ ആശ ഇത് മാറ്റണം.",
      name: "പേര്", phone: "ഫോൺ", ward: "വാർഡ്", role: "ചുമതല", must_change: "പാസ്‌വേഡ് മാറ്റണം", signout_all: "എല്ലാ ഉപകരണങ്ങളിൽ നിന്നും സൈൻ ഔട്ട്",
      signout_all_help: "ഫോൺ നഷ്ടപ്പെട്ടാലോ മാറ്റിയാലോ: ആശ എല്ലാ ഫോണിലും പാസ്‌വേഡ് ഉപയോഗിച്ച് വീണ്ടും പ്രവേശിക്കണം.",
      signout_confirm: "ഈ ഉപയോക്താവിനെ എല്ലാ ഫോണുകളിൽ നിന്നും കമ്പ്യൂട്ടറുകളിൽ നിന്നും സൈൻ ഔട്ട് ചെയ്യണോ?", signed_out: "സൈൻ ഔട്ട് ചെയ്ത ഉപകരണങ്ങൾ: ", public: "ആശ പൊതുവായി",
      make_public: "പ്രാഥമിക ആശയെ പ്രസിദ്ധീകരിക്കുക", make_private: "ആശയെ മറയ്ക്കുക", ashas: "ആശമാർ", site: "സൈറ്റ്", id: "ഐഡി", date: "തീയതി",
      venue: "സ്ഥലം", time: "സമയം", wards: "വാർഡുകൾ", lsgi: "തദ്ദേശ സ്ഥാപനം", custom: "അധികം", remove: "നീക്കുക", none: "–",
      need_role: "ഈ പേജ് അഡ്മിൻ, കോർഡിനേറ്റർ അക്കൗണ്ടുകൾക്ക് മാത്രം.", next_id: "അടുത്ത ഐഡി",
    },
  };
  let lang = "en";
  try { lang = localStorage.getItem("obs_lang") === "ml" ? "ml" : "en"; } catch (e) { /* blocked */ }
  const t = (k) => (T[lang] && T[lang][k]) || T.en[k] || k;
  const lbl = (f) => (lang === "ml" && f.label_ml) ? f.label_ml : f.label_en;
  const S = { token: null, user: null, tab: "camp", lsgis: [], sites: [], schema: {} };

  function flash(msg, bad) {
    const el = $("#flash");
    el.textContent = msg || "";
    el.className = "hh-flash" + (msg ? (bad ? " bad" : " good") : "");
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({ Authorization: "Bearer " + S.token }, opts.headers || {});
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts = Object.assign({}, opts, { body: JSON.stringify(opts.json) }); }
    const r = await fetch(path, Object.assign({}, opts, { headers }));
    if (r.status === 401) { logout(); throw new Error("Session ended. Please sign in again."); }
    const ct = r.headers.get("content-type") || "";
    const body = ct.includes("json") ? await r.json().catch(() => null) : await r.text();
    if (!r.ok) {
      let d = body && body.detail;
      if (Array.isArray(d)) d = d.map((x) => (x.loc ? x.loc.slice(-1)[0] + ": " : x.field ? x.field + ": " : "") + (x.msg || x.message || "")).join("; ");
      else if (d && typeof d === "object") d = JSON.stringify(d);
      throw new Error(d || "Request failed (" + r.status + ")");
    }
    return body;
  }

  // ------------------------------------------------------------ auth
  function showLogin() { $("#login").hidden = false; $("#app").hidden = true; }
  function logout() {
    S.token = null; S.user = null;
    try { sessionStorage.removeItem("obs_token"); } catch (e) { /* blocked */ }
    showLogin();
  }
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#login-error").textContent = "";
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("#u").value, password: $("#p").value }) });
      const body = await r.json();
      if (!r.ok) throw new Error(body.detail || "Wrong username or password.");
      S.token = body.token;
      try { sessionStorage.setItem("obs_token", body.token); } catch (err) { /* blocked */ }
      $("#p").value = "";
      await start();
    } catch (err) { $("#login-error").textContent = err.message; }
  });
  $("#logout-btn").addEventListener("click", logout);
  $("#lang-btn").addEventListener("click", () => {
    lang = lang === "en" ? "ml" : "en";
    try { localStorage.setItem("obs_lang", lang); } catch (e) { /* blocked */ }
    applyLang();
  });

  function applyLang() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-i]").forEach((el) => { el.textContent = t(el.dataset.i); });
    $("#lang-btn").textContent = lang === "ml" ? "English" : "മലയാളം";
    document.title = t("title") + " · Coastal One Health Observatory";
    if (S.user) { renderForms(); renderTables(); if (window.OBS_GEO) window.OBS_GEO.render(); }
  }

  // ------------------------------------------------------------ tabs
  document.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  function showTab(tab) {
    S.tab = tab;
    document.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
    document.querySelectorAll("[data-panel]").forEach((p) => { p.hidden = p.dataset.panel !== tab; });
    flash("");
  }

  // ------------------------------------------------------------ forms from the schema (custom fields included)
  function input(f, name, value) {
    const req = f.required ? " required" : "";
    const v = value == null ? "" : value;
    if (f.type === "select") {
      return `<select name="${esc(name)}"${req}><option value="">–</option>` +
        f.options.map((o) => `<option value="${esc(o)}"${o === v ? " selected" : ""}>${esc(o)}</option>`).join("") + "</select>";
    }
    if (f.type === "yes_no") {
      return `<select name="${esc(name)}"${req}><option value="">–</option><option value="1">Yes / ഉണ്ട്</option><option value="0">No / ഇല്ല</option></select>`;
    }
    const type = f.type === "number" ? "number" : f.type === "date" ? "date" : "text";
    return `<input type="${type}" name="${esc(name)}" value="${esc(v)}"${req}>`;
  }
  function fieldHtml(f, name, value, override) {
    return `<label><span class="${f.required ? "req" : ""}">${esc(lbl(f))}${f.custom ? ` <span class="onb-cust">(${esc(t("custom"))})</span>` : ""}</span>${override || input(f, name, value)}</label>`;
  }

  function renderForms() {
    const camp = S.schema.camp || [];
    const lsgiOpts = S.lsgis.filter((l) => l.lsgd_code).map((l) => `<option value="${esc(l.lsgd_code)}">${esc(l.lsgd_code)} · ${esc(lang === "ml" && l.name_ml ? l.name_ml : l.name_en)}</option>`).join("");
    const siteOpts = `<option value="">–</option>` + S.sites.map((s) => `<option value="${esc(s.code)}">${esc(s.code)} · ${esc(s.label)}</option>`).join("");
    $("#camp-fields").innerHTML = camp.map((f) => {
      const name = f.custom ? "custom." + f.key : f.key;
      if (f.key === "lsgd_codes") return fieldHtml(f, name, "", `<select name="lsgd_codes"><option value="">–</option>${lsgiOpts}</select>`);
      if (f.key === "ward_nos") return fieldHtml(f, name, "", `<input name="ward_nos" placeholder="1, 2, 3">`);
      if (f.key === "site_code") return fieldHtml(f, name, "", `<select name="site_code">${siteOpts}</select>`);
      if (["start_time", "end_time", "reg_close"].includes(f.key)) return fieldHtml(f, name, "", `<input type="time" name="${f.key}">`);
      if (f.key === "kind") return fieldHtml(f, name, "camp");
      return fieldHtml(f, name, "");
    }).join("");
    const ward = S.schema.ward || [];
    $("#ward-fields").innerHTML = ward.map((f) => {
      const name = f.custom ? "custom." + f.key : f.key;
      if (f.key === "site_code") return fieldHtml(f, name, "", `<select name="site_code">${siteOpts}</select>`);
      return fieldHtml(f, name, "");
    }).join("");
    const sel = $("#geo-lsgi"), cur = sel.value;
    sel.innerHTML = S.lsgis.map((l) => `<option value="${l.id}">${esc(l.lsgd_code || l.district + "-" + l.lsgi_no)} · ${esc(l.name_en)}</option>`).join("");
    if (cur) sel.value = cur;
  }

  function formValues(form) {
    const out = { custom: {} };
    new FormData(form).forEach((v, k) => {
      v = String(v).trim();
      if (k.startsWith("custom.")) { if (v !== "") out.custom[k.slice(7)] = v; }
      else out[k] = v;
    });
    return out;
  }

  // ------------------------------------------------------------ tables
  function errorTable(target, errors) {
    const el = $(target);
    if (!errors || !errors.length) { el.innerHTML = `<p class="onb-note">${esc(t("no_errors"))}</p>`; return; }
    el.innerHTML = `<p class="error">${errors.length} ${esc(t("errors_n"))}</p><table class="hx-errs"><thead><tr><th>${esc(t("row"))}</th><th>${esc(t("field"))}</th><th>${esc(t("message"))}</th></tr></thead><tbody>` +
      errors.map((e) => `<tr><td>${esc(e.row)}</td><td class="mono">${esc(e.field)}</td><td>${esc(e.message)}</td></tr>`).join("") + "</tbody></table>";
  }

  function renderTables() {
    const camps = S.camps || [];
    $("#camp-table").innerHTML = `<thead><tr><th>${t("id")}</th><th>${t("name")}</th><th>${t("date")}</th><th>${t("venue")}</th><th>${t("time")}</th><th>${t("lsgi")}</th><th>${t("wards")}</th><th>${t("site")}</th></tr></thead><tbody>` +
      camps.map((c) => `<tr><td class="mono">${esc(c.camp_id)}</td><td>${esc(c.name)}</td><td>${esc(c.date)}</td><td>${esc(c.venue || "")}</td>` +
        `<td>${esc([c.start_time, c.end_time].filter(Boolean).join("–"))}${c.reg_close ? " (reg. " + esc(c.reg_close) + ")" : ""}</td>` +
        `<td>${esc(c.lsgis.map((l) => l.lsgd_code || l.name_en).join(", "))}</td><td>${esc(c.wards.map((w) => Number(w.ward_no)).join(", "))}</td><td>${esc(c.site_code || "")}</td></tr>`).join("") + "</tbody>";

    const l = S.lsgis.find((x) => String(x.id) === $("#geo-lsgi").value) || S.lsgis[0];
    $("#ward-table").innerHTML = !l ? "" : `<thead><tr><th>${t("ward")}</th><th>${t("name_en")}</th><th>${t("name_ml")}</th><th>${t("site")}</th><th>${t("ashas")}</th><th>${t("public")}</th></tr></thead><tbody>` +
      l.wards.map((w) => `<tr><td>${Number(w.ward_no)}</td><td>${esc(w.name_en)}</td><td>${esc(w.name_ml || "")}</td><td>${esc(w.site_code || "")}</td><td>${w.ashas}</td>` +
        `<td><button class="btn small" type="button" data-public="${w.id}" data-ok="${w.asha_public_ok ? 0 : 1}">${esc(t(w.asha_public_ok ? "make_private" : "make_public"))}</button> <button class="btn small" type="button" data-chgward="${w.id}">${esc(t("chg_btn"))}</button></td></tr>`).join("") + "</tbody>";

    const roster = S.roster || [];
    $("#asha-table").innerHTML = `<thead><tr><th>${t("ward")}</th><th>${t("name")}</th><th>${t("phone")}</th><th>${t("role")}</th><th>${t("username")}</th><th>${t("must_change")}</th><th></th></tr></thead><tbody>` +
      roster.map((a) => `<tr><td>${esc(a.ward.lsgi_name || "")} ${a.ward.ward_no ? Number(a.ward.ward_no) : ""} ${esc(a.ward.ward_name || "")}</td><td>${esc(a.name)}</td><td class="mono">${esc(a.phone || "")}</td>` +
        `<td>${esc(a.role)}</td><td class="mono">${esc(a.username)}</td><td>${a.must_change_password ? "✔" : ""}</td><td><button class="btn small" type="button" data-unassign="${a.id}">${esc(t("remove"))}</button> <button class="btn small" type="button" data-signout="${esc(a.username)}" title="${esc(t("signout_all_help"))}">${esc(t("signout_all"))}</button></td></tr>`).join("") + "</tbody>";

    const sel = $("#chg-ward");
    if (sel) {
      const keep = sel.value;
      const cur = (wid) => roster.filter((a) => a.ward_id === wid && a.role === "primary").map((a) => a.name || a.username).join(", ");
      sel.innerHTML = (S.lsgis || []).map((l) => l.wards.map((w) => `<option value="${w.id}">${esc(l.name_en)} – ${Number(w.ward_no)} ${esc(w.name_en || "")}${cur(w.id) ? " (" + esc(cur(w.id)) + ")" : ""}</option>`).join("")).join("");
      if (keep) sel.value = keep;
    }

    const fields = S.fields || [];
    $("#field-table").innerHTML = `<thead><tr><th>${t("entity")}</th><th>${t("key")}</th><th>${t("label_en")}</th><th>${t("label_ml")}</th><th>${t("type")}</th><th>${t("options")}</th><th>${t("required")}</th><th></th></tr></thead><tbody>` +
      fields.map((f) => `<tr><td>${esc(t("e_" + f.entity))}</td><td class="mono">${esc(f.key)}</td><td>${esc(f.label_en)}</td><td>${esc(f.label_ml || "")}</td><td>${esc(f.type)}</td>` +
        `<td>${esc((f.options || []).join(", "))}</td><td>${f.required ? "✔" : ""}</td><td><button class="btn small" type="button" data-deactivate="${f.id}">${esc(t("deactivate"))}</button></td></tr>`).join("") + "</tbody>";
  }

  // ------------------------------------------------------------ loading
  async function loadAll() {
    const [geo, camps, roster, fields, sc, sw] = await Promise.all([
      api("/api/onboarding/lsgi"), api("/api/onboarding/camps"), api("/api/onboarding/asha"),
      api("/api/onboarding/custom-fields"), api("/api/onboarding/schema/camp"), api("/api/onboarding/schema/ward")]);
    S.lsgis = geo.lsgis; S.sites = geo.sites; S.camps = camps; S.roster = roster; S.fields = fields;
    S.schema = { camp: sc.fields, ward: sw.fields };
    renderForms(); renderTables();
    if (window.OBS_GEO) await window.OBS_GEO.refresh();
  }
  window.OBS_ONB = { api, esc, flash, S, T, lang: () => lang, reloadAll: () => loadAll() };

  async function start() {
    S.user = await api("/api/me");
    $("#login").hidden = true; $("#app").hidden = false;
    applyLang();
    if (!["admin", "coordinator"].includes(S.user.role)) { flash(t("need_role"), true); return; }
    showTab(S.tab);
    await loadAll();
  }

  // ------------------------------------------------------------ actions
  $("#camp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = formValues(e.target);
    const body = { kind: v.kind || "camp", name: v.name, date: v.date, venue: v.venue || null,
      start_time: v.start_time || null, end_time: v.end_time || null, reg_close: v.reg_close || null,
      lsgd_codes: v.lsgd_codes ? [v.lsgd_codes] : [], ward_nos: (v.ward_nos || "").split(/[,\s]+/).filter(Boolean),
      site_code: v.site_code || null, contact_name: v.contact_name || null, contact_phone: v.contact_phone || null, custom: v.custom };
    try {
      const r = await api("/api/onboarding/camps", { method: "POST", json: body });
      flash(t("camp_done") + ": " + r.camp_id);
      e.target.reset();
      await loadAll();
    } catch (err) { flash(err.message, true); }
  });
  $("#camp-form").addEventListener("change", async (e) => {
    if (!["date", "lsgd_codes", "kind"].includes(e.target.name)) return;
    const f = e.target.form, d = f.date && f.date.value;
    const code = f.lsgd_codes && f.lsgd_codes.value;
    if (!d || !code) { $("#camp-id-preview").textContent = ""; return; }
    try {
      const r = await api(`/api/onboarding/camps/next-id?date=${encodeURIComponent(d)}&district=${encodeURIComponent(code.slice(1, 3))}&kind=${encodeURIComponent(f.kind.value || "camp")}`);
      $("#camp-id-preview").textContent = t("next_id") + ": " + r.camp_id;
    } catch (err) { $("#camp-id-preview").textContent = ""; }
  });

  $("#lsgi-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      const r = await api("/api/onboarding/lsgi", { method: "POST", json: { lsgd_code: f.elements.lsgd_code.value, name_en: f.elements.name_en.value,
        name_ml: f.elements.name_ml.value || null, lgd_code: f.elements.lgd_code.value || null, adopt: f.elements.adopt.checked } });
      flash(`${t("saved")}: ${r.lsgd_code} → ${r.district}-${r.lsgi_no} (${r.action})`);
      f.reset(); $("#lsgd-preview").textContent = "";
      await loadAll();
      $("#geo-lsgi").value = String(r.id); renderTables();
    } catch (err) { flash(err.message, true); }
  });
  $("#lsgi-form").elements.lsgd_code.addEventListener("input", async (e) => {
    const v = e.target.value.trim();
    if (v.length < 6) { $("#lsgd-preview").textContent = ""; return; }
    try {
      const r = await api("/api/onboarding/lsgd/" + encodeURIComponent(v));
      $("#lsgd-preview").textContent = `→ district ${r.district}, LSGI ${r.lsgi_no} (${r.lsgi_type})`;
    } catch (err) { $("#lsgd-preview").textContent = err.message; }
  });
  $("#geo-lsgi").addEventListener("change", renderTables);

  $("#ward-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const lid = $("#geo-lsgi").value, v = formValues(e.target);
    try {
      await api(`/api/onboarding/lsgi/${lid}/wards`, { method: "POST", json: { ward_no: v.ward_no, name_en: v.ward_name_en || null,
        name_ml: v.ward_name_ml || null, site_code: v.site_code || null, custom: v.custom } });
      flash(t("saved")); e.target.reset();
      await loadAll(); $("#geo-lsgi").value = lid; renderTables();
    } catch (err) { flash(err.message, true); }
  });

  async function uploadFile(inputSel, url, extra) {
    const file = $(inputSel).files[0];
    if (!file) { flash(t("choose_file"), true); return null; }
    const fd = new FormData();
    fd.append("file", file);
    Object.entries(extra || {}).forEach(([k, v]) => fd.append(k, v));
    return api(url, { method: "POST", body: fd });
  }
  function replaceSummary(r) {
    if (r.mode !== "replace" || !r.applied) return "";
    const list = (xs, f) => xs.length ? xs.map(f).map(esc).join(", ") : t("none");
    const rows = [
      [t("rs_added"), r.assignments_added],
      [t("rs_ended"), list(r.assignments_ended, (a) => `${a.username} (${t("ward")} ${Number(a.ward_no)})`)],
      [t("rs_renamed"), list(r.users_renamed, (u) => `${u.username}: ${u.from || ""} → ${u.to}`)],
      [t("rs_rephoned"), list(r.users_rephoned, (u) => u)],
      [t("rs_person"), list(r.person_changed, (u) => u)],
      [t("rs_pw"), list(r.passwords_reset, (u) => u)],
      [t("rs_sess"), r.sessions_revoked],
      [t("rs_deact"), list(r.deactivated, (u) => u)],
      [t("rs_wards"), list(r.wards_renamed, (w) => `${Number(w.ward_no)}: ${w.from || ""} → ${w.to}`)],
    ];
    return `<div class="onb-creds"><h3>${esc(t("rs_h"))}</h3><table><tbody>` +
      rows.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${typeof v === "number" ? v : v}</td></tr>`).join("") + "</tbody></table></div>";
  }
  $("#ward-upload").addEventListener("click", async () => {
    const lid = $("#geo-lsgi").value;
    try {
      const r = await uploadFile("#ward-file", `/api/onboarding/lsgi/${lid}/wards/upload`);
      if (!r) return;
      flash(`${t("saved")}: +${r.wards_added} / ${r.wards_updated}`);
      errorTable("#ward-errors", r.errors);
      await loadAll(); $("#geo-lsgi").value = lid; renderTables();
    } catch (err) { flash(err.message, true); }
  });
  $("#asha-upload").addEventListener("click", async () => {
    try {
      const replace = $("#asha-replace").checked;
      if (replace && !window.confirm(t("replace_confirm"))) return;
      const r = await uploadFile("#asha-file", "/api/onboarding/asha/upload", replace ? { mode: "replace" } : null);
      if (!r) return;
      if (r.mode === "replace" && !r.applied) flash(t("not_applied"), true);
      else flash(`${t("saved")}: ${r.accounts_created} new, ${r.accounts_updated} updated, ${r.assignments} assignments`);
      $("#asha-summary").innerHTML = replaceSummary(r);
      errorTable("#asha-errors", r.errors);
      $("#asha-creds").innerHTML = !r.credentials.length ? "" :
        `<div class="onb-creds"><h3>${esc(t("creds_h"))}</h3><p>${esc(t("creds_note"))}</p><table><thead><tr><th>${t("name")}</th><th>${t("username")}</th><th>${t("password")}</th></tr></thead><tbody>` +
        r.credentials.map((c) => `<tr><td>${esc(c.name)}</td><td class="mono">${esc(c.username)}</td><td class="mono">${esc(c.initial_password)}</td></tr>`).join("") + "</tbody></table></div>";
      $("#asha-file").value = "";
      await loadAll();
    } catch (err) { flash(err.message, true); }
  });
  $("#hh-upload").addEventListener("click", async () => {
    try {
      const r = await uploadFile("#hh-file", "/api/onboarding/households/custom/upload");
      if (!r) return;
      flash(`${t("saved")}: ${r.saved}`);
      errorTable("#hh-errors", r.errors);
    } catch (err) { flash(err.message, true); }
  });

  $("#field-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    const body = { entity: f.elements.entity.value, key: f.elements.key.value.trim(), label_en: f.elements.label_en.value, label_ml: f.elements.label_ml.value || null,
      type: f.elements.type.value, options: f.elements.options.value.split(",").map((s) => s.trim()).filter(Boolean),
      required: f.elements.required.checked, order: Number(f.elements.order.value || 0) };
    try {
      await api("/api/onboarding/custom-fields", { method: "POST", json: body });
      flash(t("saved")); f.reset();
      await loadAll();
    } catch (err) { flash(err.message, true); }
  });

  document.addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    try {
      if (b.dataset.template) {
        const r = await fetch(`/api/onboarding/templates/${b.dataset.template}.csv`, { headers: { Authorization: "Bearer " + S.token } });
        if (!r.ok) throw new Error("Download failed (" + r.status + ")");
        const url = URL.createObjectURL(await r.blob());
        const a = document.createElement("a");
        a.href = url; a.download = b.dataset.template + ".csv";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 2000);
      } else if (b.dataset.deactivate) {
        await api(`/api/onboarding/custom-fields/${b.dataset.deactivate}/deactivate`, { method: "POST" });
        await loadAll();
      } else if (b.dataset.public) {
        await api(`/api/onboarding/wards/${b.dataset.public}/asha-public`, { method: "POST", json: { ok: b.dataset.ok === "1" } });
        const lid = $("#geo-lsgi").value; await loadAll(); $("#geo-lsgi").value = lid; renderTables();
      } else if (b.dataset.signout) {
        if (!window.confirm(t("signout_confirm") + " (" + b.dataset.signout + ")")) return;
        const r = await api(`/api/admin/users/${encodeURIComponent(b.dataset.signout)}/devices/revoke-all`, { method: "POST" });
        flash(t("signed_out") + r.revoked);
      } else if (b.dataset.chgward) {
        showTab("asha");
        const sel = $("#chg-ward"); sel.value = b.dataset.chgward;
        $("#chg-form").scrollIntoView({ behavior: "smooth" }); $("#chg-form [name=asha_name]").focus();
      } else if (b.dataset.unassign) {
        await api(`/api/onboarding/asha-ward/${b.dataset.unassign}`, { method: "DELETE" });
        await loadAll();
      }
    } catch (err) { flash(err.message, true); }
  });

  $("#chg-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    const v = { asha_name: f.asha_name.value.trim(), asha_phone: f.asha_phone.value.trim(),
      username: f.username.value.trim() || null, password: f.password.value.trim() || null, keep_backups: f.keep_backups.checked };
    if (!window.confirm(t("chg_confirm"))) return;
    try {
      const r = await api(`/api/onboarding/wards/${f.ward_id.value}/change-asha`, { method: "POST", json: v });
      const cred = (r.credentials || []).filter((c) => !/as given/.test(c.initial_password)).map((c) => `<li class="mono">${esc(c.username)} / ${esc(c.initial_password)}</li>`).join("");
      $("#chg-result").innerHTML = `<div class="onb-note"><b>${esc(t("chg_done"))}</b>: ${esc((r.ward && (r.ward.lsgi_name + " " + Number(r.ward.ward_no))) || "")}` +
        `<br>${esc(t("chg_prev"))}: ${esc((r.previous || []).join(", ") || t("chg_none"))}` +
        ((r.deactivated || []).length ? `<br>${esc(t("chg_off"))}: ${esc(r.deactivated.join(", "))}` : "") +
        (cred ? `<br>${esc(t("chg_cred"))}:<ul>${cred}</ul>` : "") + "</div>";
      f.asha_name.value = ""; f.asha_phone.value = ""; f.username.value = ""; f.password.value = "";
      flash(t("chg_done"));
      await loadAll();
    } catch (err) { flash(err.message, true); }
  });

  // ------------------------------------------------------------ boot
  (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null).then(() => {
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { S.token = null; }
    applyLang();
    if (S.token) start().catch(() => showLogin()); else showLogin();
  });
})();
