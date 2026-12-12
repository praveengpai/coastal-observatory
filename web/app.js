/* One Health Observatory dashboard client (branding, role names and module switches come from the deployment
   profile through web/i18n.js). No external libraries. */
(function () {
  "use strict";

  const S = {
    token: null, user: null, tab: null, layer: "combined", site: null, includeTest: false,
    scen: { rain_mm: 80, tide_m: 1.1, temp_c: 32, rh: 78 }, dataset: "samples", siteType: "",
    query: null, done: {}, cache: {}, rid: 0, rform: "", rdays: 90, wyear: "",
    iweek: null, istatus: "verified", hq: null, hxLast: null,
  };
  const TABS = { master: "Master dashboard", idsp: "IDSP surveillance", asha: "ASHA / field", ward: "Ward member",
    science: "Scientist / Health Dept / Medical College", reports: "Household reports", hh: "Households & samples", advisories: "Advisories", admin: "Admin",
    survey: "Field survey · സർവേ" };
  const ROLE_TABS = {
    admin: ["master", "idsp", "asha", "ward", "science", "reports", "hh", "advisories", "admin"],
    coordinator: ["master", "idsp", "asha", "ward", "science", "reports", "hh", "advisories", "admin"],
    scientist: ["master", "science", "idsp", "reports", "hh"], doctor: ["master", "idsp", "reports", "hh", "advisories", "asha"],
    asha: ["asha", "hh", "idsp", "reports", "advisories"], ward: ["ward", "reports"],
    jphn: ["idsp", "hh"], mo: ["idsp", "hh", "master"], dso: ["idsp", "master"], lab: ["idsp"],
    medcol: ["master", "asha", "science", "reports", "idsp"], surveyor: ["survey"],
  };
  const ROLE_NAMES = { admin: "Admin", coordinator: "Coordinator", scientist: "Scientist", doctor: "Doctor",
    asha: "ASHA", ward: "Ward member", jphn: "JPHN / JHI", mo: "Medical officer", dso: "District Surveillance Officer",
    lab: "Laboratory", medcol: "Medical college (Family Adoption Programme)", surveyor: "Field surveyor",
    vet: "Veterinarian (One Health)", citizen: "Citizen-science volunteer" };
  // Pages outside this dashboard (each has its own sign-in check on the server).
  const PAGE_LINKS = [
    { href: "/onboarding", module: "onboarding", roles: ["admin", "coordinator"], label: () => "Onboarding / ഓൺബോർഡിങ്" },
    { href: "/station-import", module: "station_import", roles: ["admin", "coordinator", "doctor", "scientist", "asha", "ward", "jphn", "mo", "dso", "lab", "medcol"],
      label: (r) => (["admin", "coordinator", "doctor"].includes(r) ? "Camp station import" : "Camp summary") },
    { href: "/programmes", module: "programmes", roles: ["admin", "coordinator", "scientist", "doctor", "asha", "jphn", "mo", "dso", "ward", "medcol", "lab"], label: () => "Programmes / പരിപാടികൾ" },
    { href: "/epidemic", module: "epidemic", roles: ["admin", "coordinator", "scientist", "doctor", "asha", "jphn", "mo", "dso", "ward", "medcol"], label: () => "Epidemic response" },
    { href: "/oh", module: "oh_core", roles: ["admin", "coordinator", "scientist", "doctor", "jphn", "mo", "dso", "medcol", "vet"], label: () => "One Health / ഏകാരോഗ്യം" },
    { href: "/map", module: "geo_map", roles: ["admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol", "jphn", "asha", "lab", "ward"], label: () => "Risk map" },
    { href: "/environment", module: "env_ward", roles: ["admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol", "jphn", "asha", "lab", "ward", "vet"], label: () => "Ward air & environment / വായു, പരിസ്ഥിതി" },
    { href: "/analysis", module: "analysis", roles: ["admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol"], label: () => "Survey & water analysis" },
    { href: "/biodiversity", module: "biodiversity", roles: ["admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol", "jphn", "asha", "lab", "ward", "vet", "citizen"], label: () => "Biodiversity register / ജൈവവൈവിധ്യ രജിസ്റ്റർ" },
    { href: "/queries", module: "queries", roles: ["admin", "coordinator", "mo", "dso", "jphn", "asha", "ward"], label: () => "Queries / ചോദ്യങ്ങൾ" },
  ];
  const ANALYSTS = ["admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol"];
  const LAYERS = [["combined", "Combined"], ["water", "Water"], ["illness", "Illness"], ["salinity", "Salinity"],
    ["heat", "Heat"], ["vulnerability", "Elder vulnerability"]];
  const LAYER_NOTE = { combined: "Highest of all layers", water: "Positive samples, 8 weeks (NIO lab, else Aquadip©)",
    illness: "Diarrhoea reports per 100 households visited, 4 weeks", salinity: "Median water TDS",
    heat: "Highest heat index, next 3 days", vulnerability: "Share of screened 60+ living alone, needing evacuation help or frail" };

  const $ = (sel) => document.querySelector(sel);
  const view = () => $("#view");

  // ---------------------------------------------------------------- helpers
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
  const num = (x, d = 0) => (x == null ? "–" : Number(x).toFixed(d));
  const lvClass = (l) => "lv-" + (l || "none");
  const lvLabel = (l) => (l ? l[0].toUpperCase() + l.slice(1) : "No data");
  const qs = () => (S.includeTest ? "?include_test=1" : "");
  const withQs = (path) => path + (path.includes("?") ? (S.includeTest ? "&include_test=1" : "") : qs());

  async function api(path, opts = {}) {
    const headers = Object.assign({ Authorization: "Bearer " + S.token }, opts.headers || {});
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
    const r = await fetch(path, Object.assign({}, opts, { headers }));
    if (r.status === 401) { logout(); throw new Error("Signed out"); }
    const ct = r.headers.get("content-type") || "";
    const body = ct.includes("json") ? await r.json() : await r.text();
    if (!r.ok) throw new Error((body && body.detail) || "Request failed");
    return body;
  }
  const get = (path) => api(withQs(path));
  const can = (...roles) => roles.includes(S.user.role);

  async function download(path, filename) {
    const r = await fetch(withQs(path), { headers: { Authorization: "Bearer " + S.token } });
    if (!r.ok) { alertMsg("Download failed."); return; }
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  function alertMsg(text) {
    const el = $("#flash");
    if (el) { el.textContent = text; }
  }
  const bar = (frac) => `<div class="bar"><i style="width:${Math.max(2, Math.min(100, Math.round((frac || 0) * 100)))}%"></i></div>`;
  const metric = (label, value, frac) => `<div class="metric"><div class="top-line"><span>${esc(label)}</span><b>${esc(value)}</b></div>${bar(frac)}</div>`;

  // ---------------------------------------------------------------- auth
  function showLogin() { $("#login").hidden = false; $("#shell").hidden = true; $("#u").focus(); }
  function logout() {
    S.token = null; S.user = null;
    try { sessionStorage.removeItem("obs_token"); } catch (e) { /* storage blocked */ }
    showLogin();
  }
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#login-error").textContent = "";
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("#u").value, password: $("#p").value }) });
      const body = await r.json();
      if (!r.ok) throw new Error(body.detail || "Sign-in failed");
      S.token = body.token;
      try { sessionStorage.setItem("obs_token", body.token); } catch (err) { /* storage blocked */ }
      $("#p").value = "";
      try { localStorage.setItem("obs_go_portal", $("#go-portal").checked ? "1" : "0"); } catch (err) { /* storage blocked */ }
      S.justSignedIn = true;
      await start();
    } catch (err) { $("#login-error").textContent = err.message; }
  });
  try { $("#go-portal").checked = localStorage.getItem("obs_go_portal") === "1"; } catch (e) { /* storage blocked */ }
  $("#logout").addEventListener("click", logout);
  $("#refresh").addEventListener("click", () => render());
  $("#include-test").addEventListener("change", (e) => { S.includeTest = e.target.checked; render(); });

  // Deployment profile (web/i18n.js): role names, surveillance programme name, switched-off modules.
  const TAB_MODULE = { idsp: "idsp", survey: "survey_answers" };
  async function applyProfile() {
    if (!window.I18N) return;
    const P = await I18N.ready;
    if (!P) return;
    Object.assign(ROLE_NAMES, (P.roles && P.roles.labels) || {});
    const surv = P.programmes && P.programmes.surveillance && P.programmes.surveillance.short;
    if (surv) TABS.idsp = `${surv} surveillance`;
    TABS.asha = `${ROLE_NAMES.asha} / field`;
    TABS.ward = ROLE_NAMES.ward;
    const disc = P.languages && P.languages.translation && P.languages.translation.disclaimer;
    const el = document.getElementById("mt-disclaimer");
    if (el) el.textContent = (disc && disc.en) || "";
    S.noTide = !I18N.module("tide");
    S.basemap = (P.geography && P.geography.basemap) || null;   // risk-map background tiles (null = none)      // non-coastal deployments: no tide slider or tide-table upload
  }
  const tabOn = (t) => !window.I18N || !TAB_MODULE[t] || I18N.module(TAB_MODULE[t]);
  const linkOn = (l) => !window.I18N || !l.module || I18N.module(l.module);

  async function start() {
    await applyProfile();
    S.user = await api("/api/me");
    $("#login").hidden = true; $("#shell").hidden = false;
    $("#who").textContent = `${S.user.name} · ${ROLE_NAMES[S.user.role] || S.user.role}` + (S.user.sites !== "*" && S.user.sites !== "NOSITE" ? ` · sites ${S.user.sites}` : "");
    $("#test-toggle").hidden = !can("admin", "coordinator");
    let acct = null;
    try { acct = await api("/api/onboarding/account"); } catch (e) { if (e.message === "Signed out") throw e; acct = null; }
    if (acct && acct.must_change_password) { showPasswordChange(); return; }
    const tabs = (ROLE_TABS[S.user.role] || []).filter(tabOn);
    S.tab = tabs.includes(S.tab) ? S.tab : tabs[0];
    // Role-aware portal link (/portal/<name>); optional redirect straight after sign-in.
    let portal = null;
    try { portal = await api("/api/portal/me"); } catch (e) { if (e.message === "Signed out") throw e; portal = null; }
    // Wave 1 One Health roles (vet, citizen) have no dashboard tabs: their home is a One Health page.
    if (portal && portal.home_href && portal.home_href.indexOf("/oh/") === 0) { location.href = portal.home_href; return; }
    const home = portal && portal.home ? portal.portals.find((x) => x.name === portal.home) : null;
    const justIn = S.justSignedIn; S.justSignedIn = false;
    if (home && justIn && $("#go-portal").checked) { location.href = home.href; return; }
    const links = (home ? [{ href: home.href, label: () => "Portal: " + home.title_en }] : []).concat(PAGE_LINKS.filter((l) => l.roles.includes(S.user.role) && linkOn(l)));
    $("#tabs").hidden = false;
    $("#tabs").innerHTML = tabs.map((t) => `<button type="button" class="btn" data-tab="${t}" aria-pressed="${t === S.tab}">${TABS[t]}</button>`).join("") +
      (links.length ? `<span class="tab-sep" aria-hidden="true"></span>` + links.map((l) => `<a class="btn" href="${l.href}">${esc(l.label(S.user.role))}</a>`).join("") : "");
    render();
  }

  // ---------------------------------------------------------------- first sign-in: change the one-time password
  function showPasswordChange() {
    $("#tabs").hidden = true; $("#tabs").innerHTML = "";
    view().innerHTML = `
    <section class="card pw-card" aria-label="Change password">
      <p class="lbl">First sign-in · ആദ്യ സൈൻ ഇൻ</p>
      <h2 style="font-size:22px">Choose your own password · സ്വന്തം പാസ്‌വേഡ് തിരഞ്ഞെടുക്കുക</h2>
      <p class="mut">You signed in with a one-time password. Choose a new one (at least 10 characters) before you continue.<br>
        ഒറ്റത്തവണ പാസ്‌വേഡ് ഉപയോഗിച്ചാണ് നിങ്ങൾ പ്രവേശിച്ചത്. തുടരുന്നതിന് മുമ്പ് പുതിയ പാസ്‌വേഡ് (കുറഞ്ഞത് 10 അക്ഷരങ്ങൾ) തിരഞ്ഞെടുക്കുക.</p>
      <form id="pw-form" class="pw-form" autocomplete="off">
        <label>Current (one-time) password · ഇപ്പോഴത്തെ പാസ്‌വേഡ്<input name="old" type="password" autocomplete="current-password" required></label>
        <label>New password · പുതിയ പാസ്‌വേഡ്<input name="new1" type="password" autocomplete="new-password" minlength="10" required></label>
        <label>New password again · പുതിയ പാസ്‌വേഡ് വീണ്ടും<input name="new2" type="password" autocomplete="new-password" minlength="10" required></label>
        <button class="btn primary" type="submit">Save password · സേവ് ചെയ്യുക</button>
        <p id="pw-msg" class="error" role="alert"></p>
      </form>
    </section>`;
    $("#pw-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target.elements;
      if (f.new1.value !== f.new2.value) { $("#pw-msg").textContent = "The two new passwords differ. · രണ്ട് പാസ്‌വേഡുകളും ഒന്നല്ല."; return; }
      if (f.new1.value.length < 10) { $("#pw-msg").textContent = "Use at least 10 characters. · കുറഞ്ഞത് 10 അക്ഷരങ്ങൾ."; return; }
      try {
        await api("/api/onboarding/password", { method: "POST", json: { old_password: f.old.value, new_password: f.new1.value } });
        await start();
      } catch (err) { $("#pw-msg").textContent = err.message; }
    });
  }
  $("#tabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]");
    if (!b) return;
    S.tab = b.dataset.tab;
    document.querySelectorAll("#tabs .btn").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.tab === S.tab)));
    render();
  });

  async function render() {
    const rid = ++S.rid;
    view().innerHTML = `<p class="mut">Loading…</p>`;
    try {
      await ({ master: renderMaster, idsp: renderIdsp, asha: renderAsha, ward: renderWard, science: renderScience,
        reports: renderReports, hh: renderHouseholds, advisories: renderAdvisories, admin: renderAdmin, survey: renderSurvey })[S.tab](rid);
    } catch (err) {
      if (err.message !== "Signed out") view().innerHTML = `<p class="error">${esc(err.message)}</p>`;
    }
  }

  // ---------------------------------------------------------------- charts (inline SVG)
  function siteMap(sites) {
    const pts = sites.filter((s) => s.lat != null && s.lon != null);
    if (!pts.length) return `<p class="empty">Add latitude and longitude to sites to see them on the map.</p>`;
    const lats = pts.map((s) => s.lat), lons = pts.map((s) => s.lon);
    const pad = 0.004, minLat = Math.min(...lats) - pad, maxLat = Math.max(...lats) + pad;
    const minLon = Math.min(...lons) - pad, maxLon = Math.max(...lons) + pad;
    const W = 560, H = 300;
    const X = (lon) => 30 + ((lon - minLon) / (maxLon - minLon || 1)) * (W - 60);
    const Y = (lat) => H - 30 - ((lat - minLat) / (maxLat - minLat || 1)) * (H - 60);
    const fill = { low: "#7CC7C4", watch: "#E8B45A", high: "#D9642F" };
    const dots = pts.map((s) => {
      const l = s.layers[S.layer];
      const sel = S.site === s.code;
      return `<g><circle cx="${X(s.lon).toFixed(1)}" cy="${Y(s.lat).toFixed(1)}" r="${sel ? 14 : 11}" fill="${fill[l] || "#C5D0D2"}" stroke="${sel ? "#12262E" : "#fff"}" stroke-width="${sel ? 3 : 2}"></circle>
      <text x="${(X(s.lon) + 16).toFixed(1)}" y="${(Y(s.lat) + 4).toFixed(1)}" font-size="12" fill="#12262E">${esc(s.code)}</text></g>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Sites placed by their coordinates, coloured by the selected layer" style="width:100%;height:auto;background:#EEF4F4;border-radius:8px">
      <text x="${W - 12}" y="20" font-size="11" text-anchor="end" fill="#4A5D63">N ↑ · positions to scale, no base map</text>${dots}</svg>`;
  }

  function trendChart(weeks) {
    const W = 560, H = 190, L = 34, R = 34, T = 14, B = 30;
    const n = weeks.length;
    const x = (i) => L + (i * (W - L - R)) / Math.max(1, n - 1);
    const maxD = Math.max(1, ...weeks.map((w) => w.diarrhoea));
    const yP = (v) => T + (1 - v) * (H - T - B);
    const yD = (v) => T + (1 - v / maxD) * (H - T - B);
    const line = (vals, y) => {
      let d = "", pen = false;
      vals.forEach((v, i) => { if (v == null) { pen = false; return; } d += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1) + " "; pen = true; });
      return d;
    };
    const labels = weeks.map((w, i) => (i % 2 === 0 ? `<text x="${x(i).toFixed(1)}" y="${H - 8}" font-size="11" text-anchor="middle" fill="#4A5D63">${esc(w.week.slice(5))}</text>` : "")).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Weekly share of positive water samples and diarrhoea reports" style="width:100%;height:auto">
      <g stroke="#E3EAEB">${[0, 0.5, 1].map((v) => `<line x1="${L}" x2="${W - R}" y1="${yP(v)}" y2="${yP(v)}"></line>`).join("")}</g>
      <text x="4" y="${yP(1) + 4}" font-size="11" fill="#0B6770">100%</text><text x="4" y="${yP(0) + 4}" font-size="11" fill="#0B6770">0%</text>
      <text x="${W - 4}" y="${yD(maxD) + 4}" font-size="11" text-anchor="end" fill="#A33E17">${maxD}</text>
      <path d="${line(weeks.map((w) => w.positivity), yP)}" fill="none" stroke="#0E7C86" stroke-width="2.5"></path>
      <path d="${line(weeks.map((w) => w.diarrhoea), yD)}" fill="none" stroke="#B8461A" stroke-width="2.5" stroke-dasharray="6 4"></path>
      ${weeks.map((w, i) => (w.positivity == null ? "" : `<circle cx="${x(i)}" cy="${yP(w.positivity)}" r="3.5" fill="#0E7C86"></circle>`)).join("")}
      ${labels}</svg>
      <div class="legend"><span><i class="sw" style="background:#0E7C86;height:3px"></i>Positive samples (%)</span><span><i class="sw" style="border-top:3px dashed #B8461A;background:none;height:0"></i>Diarrhoea reports (right scale)</span></div>`;
  }

  function scatter(points, fit) {
    if (points.length < 3) return `<p class="empty">Not enough linked readings yet (needs TDS and BP for the same household).</p>`;
    const W = 560, H = 210, L = 44, R = 14, T = 12, B = 34;
    const xs = points.map((p) => p.tds), ys = points.map((p) => p.sbp);
    const x0 = 0, x1 = Math.max(...xs) * 1.05, y0 = Math.min(90, ...ys) - 5, y1 = Math.max(...ys) + 5;
    const X = (v) => L + ((v - x0) / (x1 - x0)) * (W - L - R);
    const Y = (v) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
    const dots = points.map((p) => `<circle cx="${X(p.tds).toFixed(1)}" cy="${Y(p.sbp).toFixed(1)}" r="4" fill="#0E7C86" fill-opacity="0.6"></circle>`).join("");
    const fl = fit ? `<line x1="${X(x0)}" y1="${Y(fit.intercept + fit.slope * x0)}" x2="${X(x1)}" y2="${Y(fit.intercept + fit.slope * x1)}" stroke="#B8461A" stroke-width="2.5"></line>` : "";
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Household water TDS against systolic blood pressure in residents 60 and over" style="width:100%;height:auto">
      <line x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}" stroke="#9FB3B7"></line><line x1="${L}" x2="${L}" y1="${T}" y2="${H - B}" stroke="#9FB3B7"></line>
      ${[1000].map((v) => `<line x1="${X(v)}" x2="${X(v)}" y1="${T}" y2="${H - B}" stroke="#E8B45A" stroke-dasharray="4 4"></line><text x="${X(v) + 4}" y="${T + 10}" font-size="11" fill="#A33E17">1,000 mg/L</text>`).join("")}
      ${dots}${fl}
      <text x="${(L + W - R) / 2}" y="${H - 6}" font-size="11" text-anchor="middle" fill="#4A5D63">Household water TDS (mg/L)</text>
      <text x="6" y="${T + 8}" font-size="11" fill="#4A5D63">${Math.round(y1)}</text><text x="6" y="${H - B}" font-size="11" fill="#4A5D63">${Math.round(y0)}</text>
      </svg>`;
  }

  // ---------------------------------------------------------------- risk map (web/riskmap.js, docs/RISK_MAP.md)
  const MAP_ROLES = ["admin", "coordinator", "doctor", "mo", "medcol", "jphn", "asha", "scientist", "dso", "lab", "ward"];
  const mapOn = () => can(...MAP_ROLES) && (!window.I18N || I18N.module("geo_map"));
  const SITE_LV = { low: "normal", watch: "watch", high: "alert" };
  function mountRiskMap(sites) {
    const host = document.getElementById("riskmap-host");
    if (!host || !window.RiskMap) return;
    RiskMap.mount(host, {
      fetch: (path) => api(path), basemap: S.basemap,
      params: () => (S.includeTest ? { include_test: "1" } : {}),
      sites: sites.map((s) => ({ code: s.code, label: s.label, lat: s.lat, lon: s.lon,
        level: SITE_LV[s.layers[S.layer]] || null, note: LAYER_NOTE[S.layer] })),
    });
  }

  // ---------------------------------------------------------------- master view
  async function renderMaster(rid) {
    const analyst = can(...ANALYSTS);
    const [summary, sites, fc, ageing, quality, loop, queries, trend, sal, assoc, model, decisions] = await Promise.all([
      get("/api/summary?days=30"), get("/api/sites"), get("/api/forecast"), get("/api/ageing"), get("/api/quality"),
      get("/api/loop"), get("/api/queries"),
      analyst ? get("/api/stats/trend") : null, analyst ? get("/api/stats/salinity-bp") : null,
      analyst ? get("/api/stats/associations") : null, analyst ? get("/api/stats/model") : null,
      can("admin", "coordinator") ? get("/api/decisions") : [],
    ]);
    S.cache.sites = sites;
    if (rid !== S.rid) return;
    if (!S.site && sites.length) S.site = sites[0].code;
    const sel = sites.find((s) => s.code === S.site) || sites[0];

    if (rid !== S.rid) return;
    view().innerHTML = `
    <div id="flash" class="mut" role="status"></div>
    <section class="streams" aria-label="Data in the past ${summary.days} days">
      ${summary.streams.map((s) => `<div class="card"><p class="mut small">${esc(s.source)}</p><p class="num">${esc(s.value)}</p><p class="small" style="margin:0">${esc(s.what)}, ${summary.days} days</p></div>`).join("")}
    </section>

    ${window.RiskMap && mapOn() ? `<section class="card" aria-label="Risk map">
      <div class="form-row" style="justify-content:space-between"><h2>Risk map · households, wards, illness clusters and water</h2></div>
      <div id="riskmap-host"></div></section>` : ""}
    <div class="row">
      <section class="card grow" aria-label="Site risk map">
        <div class="form-row" style="justify-content:space-between"><h2>Site risk map</h2>
          <div class="chips" role="group" aria-label="Site layer">${LAYERS.map(([id, label]) => `<button type="button" class="btn small" data-act="layer" data-id="${id}" aria-pressed="${id === S.layer}">${label}</button>`).join("")}</div></div>
        ${window.RiskMap && mapOn() ? `<p class="mut small">Sites are drawn on the risk map above, coloured by the layer chosen here.</p>` : siteMap(sites)}
        <div class="tiles">${sites.map((s) => `<button type="button" class="tile ${lvClass(s.layers[S.layer])}" data-act="site" data-id="${esc(s.code)}" aria-pressed="${s.code === S.site}">
          <span><b>${esc(s.label)}</b><br><small>${esc(s.code)} · ${esc(s.site_type)}</small></span><span class="lv">${lvLabel(s.layers[S.layer])}</span></button>`).join("") || `<p class="empty">No sites yet. An administrator adds them on the Admin tab.</p>`}</div>
        <div class="legend"><span><i class="sw lv-low"></i>Low</span><span><i class="sw lv-watch"></i>Watch</span><span><i class="sw lv-high"></i>High</span><span><i class="sw lv-none"></i>No data</span><span style="margin-left:auto">${esc(LAYER_NOTE[S.layer])}</span></div>
      </section>
      <section class="card dark side" aria-label="Site detail">
        <p class="lbl">Site detail</p>
        ${sel ? `<h2 style="font-size:22px">${esc(sel.label)}</h2>
        <p class="mut">${esc(sel.code)} · ${esc(sel.site_type)}</p>
        <div class="kv">
          <div><span>Samples, 8 weeks</span><strong>${esc(sel.metrics.samples_8wk)}</strong></div>
          <div><span>Positive</span><strong>${pct(sel.metrics.positivity)}</strong></div>
          <div><span>Diarrhoea / 100 households</span><strong>${num(sel.metrics.diarrhoea_per_100hh_4wk, 1)}</strong></div>
          <div><span>Median TDS (mg/L)</span><strong>${num(sel.metrics.tds_median)}</strong></div>
          <div><span>Residents 60+</span><strong>${esc(sel.metrics.elders_registered)}</strong></div>
          <div><span>Vulnerable 60+</span><strong>${pct(sel.metrics.vulnerable_share)}</strong></div>
        </div>
        <div class="chips">${LAYERS.slice(1).map(([id, label]) => `<span class="status ${lvClass(sel.layers[id])}" style="color:#12262E;padding:4px 8px;border-radius:6px">${label}: ${lvLabel(sel.layers[id])}</span>`).join("")}</div>` : `<p class="mut">No site selected.</p>`}
      </section>
    </div>

    <section class="card" aria-label="Seven-day forecast">
      <div class="form-row" style="justify-content:space-between"><h2>Next 7 days: forecast risk</h2><p class="mut">Weather forecast and tide table × contamination model × heat index</p></div>
      ${fc.length ? `<div class="days">${fc.map((d) => `<div class="day ${lvClass(d.level)}"><b>${esc(new Date(d.day + "T00:00").toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }))}</b>
        <span>Rain ${num(d.rain_mm)} mm</span><span>High tide ${d.tide_m == null ? "–" : num(d.tide_m, 1) + " m"}</span><span>Heat index ${num(d.heat_index_c)} °C</span>
        <span class="status">${lvLabel(d.level)}</span><span>${d.actions.map(esc).join("; ")}</span></div>`).join("")}</div>`
        : `<p class="empty">No forecast loaded. A coordinator can fetch the weather and upload the tide table on the Admin tab.</p>`}
    </section>

    <div class="row">
      <section class="card grow" aria-label="Scenario model">
        <p class="lbl">Modelling</p><h2>What-if scenario</h2>
        <p class="mut">Move the levers to see the model’s estimate for the sites you can see.</p>
        <div class="sliders">
          <label><span>Rainfall in 48 h: <span id="v-rain">${S.scen.rain_mm}</span> mm</span><input type="range" data-scen="rain_mm" min="0" max="200" step="5" value="${S.scen.rain_mm}"></label>
          <label ${S.noTide ? "hidden" : ""}><span>High tide: <span id="v-tide">${S.scen.tide_m.toFixed(1)}</span> m</span><input type="range" data-scen="tide_m" min="0.4" max="1.8" step="0.1" value="${S.scen.tide_m}"></label>
          <label><span>Air temperature: <span id="v-temp">${S.scen.temp_c}</span> °C</span><input type="range" data-scen="temp_c" min="24" max="42" step="1" value="${S.scen.temp_c}"></label>
          <label><span>Relative humidity: <span id="v-rh">${S.scen.rh}</span> %</span><input type="range" data-scen="rh" min="40" max="98" step="1" value="${S.scen.rh}"></label>
        </div>
        <div class="outs" id="scen-out"></div>
        <p class="mut small" id="scen-note"></p>
      </section>
      <section class="card warm side" aria-label="Climate and ageing">
        <p class="lbl">Climate change and ageing</p><h2>Heat and flood exposure of residents 60+</h2>
        <div class="form-row"><span class="num" style="font-size:32px">${num(ageing.heat_index_next3d)} °C</span><b style="color:#A33E17">Heat index, next 3 days · ${esc(ageing.heat_band || "no forecast")}</b></div>
        ${metric("Residents 60+ registered", ageing.elders_registered, 1)}
        ${metric("Living alone", ageing.living_alone, ageing.living_alone / Math.max(1, ageing.elders_screened))}
        ${metric("Need help to evacuate", ageing.need_evacuation_help, ageing.need_evacuation_help / Math.max(1, ageing.elders_screened))}
        ${metric("Frail (CFS 5+)", ageing.frail_cfs5plus, ageing.frail_cfs5plus / Math.max(1, ageing.elders_screened))}
        ${metric("Heat symptoms this year", ageing.heat_symptoms, ageing.heat_symptoms / Math.max(1, ageing.elders_screened))}
        ${metric("Two or more falls", ageing.falls_2plus, ageing.falls_2plus / Math.max(1, ageing.elders_screened))}
        ${metric("Mini-Cog positive", ageing.minicog_positive, ageing.minicog_positive / Math.max(1, ageing.elders_screened))}
        ${metric("PHQ-2 positive", ageing.phq2_positive, ageing.phq2_positive / Math.max(1, ageing.elders_screened))}
        <p class="mut">${ageing.tide_alert ? `<b>High tide alert:</b> ${num(ageing.tide_next3d_m, 1)} m forecast. ` : ""}Feeds the elders’ heat–health plan and ward evacuation lists.</p>
      </section>
    </div>

    ${analyst ? `<div class="row">
      <section class="card third" aria-label="Trend"><p class="lbl">Statistics</p><h2>Water positivity and diarrhoea reports</h2>${trendChart(trend.weeks)}
        <p class="mut">${trend.lag1_correlation ? `Positivity this week vs diarrhoea next week: r = ${trend.lag1_correlation.r} (95% CI ${trend.lag1_correlation.ci.join(" to ")}, ${trend.lag1_correlation.n} weeks).` : "Lagged correlation appears after 4 weeks with both measures."}</p></section>
      <section class="card third" aria-label="Salinity and blood pressure"><p class="lbl">Statistics</p><h2>Water salinity and systolic BP, 60+</h2>${scatter(sal.points, sal.fit)}
        <p class="mut">${sal.correlation ? `r = ${sal.correlation.r} (95% CI ${sal.correlation.ci.join(" to ")}, n = ${sal.correlation.n})${sal.fit ? `; +${(sal.fit.slope * 500).toFixed(1)} mmHg per 500 mg/L` : ""}. Unadjusted.` : ""}</p></section>
    </div>
    <div class="row">
      <section class="card grow" aria-label="Associations"><p class="lbl">Statistics</p><h2>Key associations (odds ratios)</h2>
        <div class="scroll"><table><tr><th>Association</th><th>OR</th><th>95% CI</th><th>n</th></tr>
        ${assoc.map((a) => `<tr><td>${esc(a.name)}</td><td class="n">${a.or == null ? "–" : esc(a.or)}</td><td class="n">${a.ci ? esc(a.ci.join("–")) : "–"}</td><td class="n">${a.n == null ? "–" : esc(a.n)}</td></tr>`).join("")}</table></div>
        <p class="mut">2×2 tables with Woolf intervals; crude, not adjusted for confounders.</p></section>
      <section class="card side" aria-label="Contamination model"><p class="lbl">Model</p><h2>What predicts a positive sample?</h2>
        ${model.fitted ? `<div class="scroll"><table><tr><th>Term</th><th>OR</th><th>95% CI</th></tr>${model.terms.slice(1).map((t) => `<tr><td>${esc(t.term)}</td><td class="n">${esc(t.or)}</td><td class="n">${esc(t.ci.join("–"))}</td></tr>`).join("")}</table></div>
        <p class="mut">Logistic regression, n = ${model.n}, ${model.events} positive, AUC ${model.auc}.</p>` : `<p class="empty">${esc(model.reason)} (n = ${model.n}, ${model.events} positive)</p>`}</section>
    </div>` : ""}

    <div class="row">
      <section class="card third" aria-label="Loop closed"><p class="lbl">Loop closed</p><h2>Do results reach people?</h2>
        ${metric("Positive households given advice", `${loop.advised} of ${loop.positive_households}`, loop.advised_share)}
        ${metric("Referrals completed", `${loop.referrals_completed} of ${loop.referrals}`, loop.referral_share)}
        ${metric("Advisories reviewed by a doctor", pct(loop.advisories_reviewed_share), loop.advisories_reviewed_share)}
        <p class="mut">Median days from sample to advice: ${num(loop.median_days_to_advice)}</p></section>
      <section class="card third" aria-label="Data quality"><p class="lbl">Data quality</p><h2>Is the data publishable?</h2>
        ${metric("Registration completeness", pct(quality.registration_completeness), quality.registration_completeness)}
        ${metric("Measurement completeness", pct(quality.measurement_completeness), quality.measurement_completeness)}
        ${metric("Samples with GPS", pct(quality.samples_with_gps), quality.samples_with_gps)}
        ${metric("Samples confirmed by NIO lab", pct(quality.samples_lab_confirmed), quality.samples_lab_confirmed)}
        ${metric("Aquadip© agrees with NIO lab", pct(quality.aquadip_vs_lab.agreement), quality.aquadip_vs_lab.agreement)}
        <p class="mut">Aquadip© vs lab: ${quality.aquadip_vs_lab.pairs} pairs, kappa ${num(quality.aquadip_vs_lab.kappa, 2)}, sensitivity ${pct(quality.aquadip_vs_lab.sensitivity)}, specificity ${pct(quality.aquadip_vs_lab.specificity)}.</p></section>
      <section class="card third" aria-label="National systems"><p class="lbl">Feeds national systems</p><h2>Complements, never duplicates</h2>
        <table>${[["IHIP / IDSP", "Syndromic case counts"], ["JJM WQMIS", "Drinking-water results"], ["Kerala One Health", "Volunteer event reports"], ["K-CDC", "Monsoon surveillance grid"], ["NPCCHH", "Heat-related illness"]].map(([a, b]) => `<tr><td><b>${a}</b></td><td>${b}</td></tr>`).join("")}</table>
        <p class="mut">Data-sharing formats to be agreed with each system owner.</p></section>
    </div>

    <div class="row">
      ${can(...ANALYSTS, "asha") ? `<section class="card grow" aria-label="Ask the Observatory"><p class="lbl">Ask the Observatory</p><h2>Questions answered from the linked data</h2>
        <div class="chips">${queries.map((q) => `<button type="button" class="btn small" data-act="query" data-id="${esc(q.name)}" aria-pressed="${S.query === q.name}">${esc(q.question)}</button>`).join("")}</div>
        <div id="query-out"><p class="empty">Choose a question.</p></div></section>` : ""}
      <section class="card dark side" aria-label="Signals"><h2>This week’s signals</h2>
        ${fc.slice(0, 3).flatMap((d) => d.actions.filter((a) => !a.startsWith("Routine")).map((a) => [d, a])).slice(0, 3).map(([d, a]) => `<div class="signal"><p class="tag">Forecast · ${esc(d.day)}</p><p>${esc(a)}</p></div>`).join("")}
        ${decisions.filter((d) => d.status === "open").slice(0, 3).map((d) => `<div class="signal"><p class="tag">Decision · ${esc(d.site)}</p><p>${esc(d.title)}</p><p class="mut">${esc(d.reason)}</p></div>`).join("")}
        ${sites.filter((s) => s.layers.water === "high").slice(0, 3).map((s) => `<div class="signal"><p class="tag">Water · ${esc(s.code)}</p><p>${pct(s.metrics.positivity)} of samples positive in 8 weeks</p></div>`).join("")}
      </section>
    </div>`;
    mountRiskMap(sites);
    updateScenario();
    if (S.query) runQuery(S.query);
  }

  let scenTimer = null;
  async function updateScenario() {
    const out = $("#scen-out");
    if (!out) return;
    const r = await api(withQs("/api/model/scenario"), { method: "POST", json: S.scen });
    const lvl = (x) => (x >= 0.5 ? "High" : x >= 0.2 ? "Watch" : "Low");
    out.innerHTML = [
      ["Chance of contamination spike", pct(r.contamination_probability), r.contamination_probability, lvl(r.contamination_probability)],
      ["Households needing advisory", `${r.households_needing_advisory} of ${r.households_surveyed}`, r.households_needing_advisory / Math.max(1, r.households_surveyed), ""],
      ["Heat index", `${r.heat_index_c} °C`, Math.min(1, r.heat_index_c / 55), r.heat_band],
      ["Residents 60+ at heat risk", `${r.elders_at_heat_risk} of ${r.elders_registered}`, r.elders_at_heat_risk / Math.max(1, r.elders_registered), ""],
    ].map(([l, v, f, b]) => `<div class="out"><span class="mut small">${esc(l)}</span><span class="num">${esc(v)}</span>${bar(f)}<span class="status">${esc(b)}</span></div>`).join("");
    $("#scen-note").textContent = r.note;
  }

  async function runQuery(name) {
    const box = $("#query-out");
    if (!box) return;
    box.innerHTML = `<p class="mut">Looking…</p>`;
    const r = await get("/api/queries/" + encodeURIComponent(name));
    if (!r.rows.length) { box.innerHTML = `<p class="empty">None found.</p>`; return; }
    const cols = Object.keys(r.rows[0]);
    box.innerHTML = `<p><b>${r.count}</b> found.</p><div class="scroll"><table><tr>${cols.map((c) => `<th>${esc(c.replace(/_/g, " "))}</th>`).join("")}</tr>
      ${r.rows.slice(0, 50).map((row) => `<tr>${cols.map((c) => `<td>${esc(row[c] === true ? "yes" : row[c] === false ? "no" : row[c])}</td>`).join("")}</tr>`).join("")}</table></div>
      ${r.count > 50 ? `<p class="mut">Showing the first 50.</p>` : ""}`;
  }

  // ---------------------------------------------------------------- ASHA view
  function ashaLanding(mine, fu) {
    const dispHh = (c) => { const m = /^KL(\d{2})(\d{3})(\d{3})(\d{4})(\d)$/.exec(c || ""); return m ? "KL-" + m.slice(1).join("-") : c; };
    const hhLink = (code, disp) => `<a class="mono" href="/staff/hh/${encodeURIComponent(code)}">${esc(disp || dispHh(code))}</a>`;
    const fuRows = (fu && fu.rows) || [];
    const fuHtml = fuRows.length ? `<ul class="hlist">${fuRows.map((r) => `<li class="${r.due_now ? "due-now" : ""}">
        <b>${esc(r.title_en)}</b> <span class="mut">${esc(r.title_ml || "")}</span><br>
        ${r.hh_id ? hhLink(r.hh_id) : ""} ${r.head_name ? "· " + esc(r.head_name) : ""} ${r.house_name ? "· " + esc(r.house_name) : ""}
        <span class="mut small">· due / അവസാന തീയതി ${esc(r.due || "–")}${r.overdue ? ' · <b class="error">overdue / വൈകി</b>' : ""}</span></li>`).join("")}</ul>`
      : `<p class="empty">No follow-ups due. · തുടർ സന്ദർശനങ്ങൾ ഇല്ല.</p>`;
    const hhs = (mine && mine.households) || [];
    const sm = (mine && mine.summary) || {};
    const wards = ((mine && mine.wards) || []).map((w) => esc([w.lsgi_name, w.ward_no ? "ward " + Number(w.ward_no) : "", w.ward_name].filter(Boolean).join(" "))).join(", ");
    const hhHtml = hhs.length ? `<div class="scroll" style="max-height:420px;overflow:auto"><table><tr><th>House · വീട്</th><th>Head · കുടുംബനാഥൻ</th><th>Status</th><th>Location</th><th>Water</th><th>Issues</th></tr>
        ${hhs.map((h) => `<tr><td>${hhLink(h.code, h.display)}</td><td>${esc(h.head_name || "")} <span class="mut small">${esc(h.house_name || "")}</span></td>
          <td>${esc(h.status)}</td><td>${h.location_pending ? '<span class="pill warn">pending</span>' : "ok"}</td>
          <td>${h.latest_water ? (h.latest_water.positive || (h.latest_water.ecoli_cfu || 0) > 0 ? '<span class="pill red">unsafe</span>' : "safe") + ` <span class="mut small">${esc(h.latest_water.tested_on || "")}</span>` : '<span class="mut">–</span>'}</td>
          <td class="small">${esc((h.open_issues || []).join(", "))}</td></tr>`).join("")}</table></div>`
      : `<p class="empty">${esc((mine && mine.note) || "No households yet. · വീടുകൾ ഇല്ല.")}</p>`;
    return `<div class="row">
      <section class="card grow" aria-label="Follow-ups due"><p class="lbl">Follow-ups due · തുടർ സന്ദർശനങ്ങൾ</p>
        <h2 style="font-size:20px">${esc((fu && fu.due_now) || 0)} due now · ഇപ്പോൾ ചെയ്യേണ്ടവ</h2>
        <p class="mut small">Open the house (scan the sticker or tap the code) to record the visit. · വീട് തുറന്ന് സന്ദർശനം രേഖപ്പെടുത്തുക.</p>${fuHtml}</section>
      <section class="card grow" aria-label="My households"><p class="lbl">My households · എന്റെ വീടുകൾ</p>
        <h2 style="font-size:20px">${esc(sm.households || 0)} houses${wards ? " · " + wards : ""}</h2>
        <p class="mut small">${esc(sm.location_pending || 0)} location pending · ${esc(sm.with_issues || 0)} with issues · ${esc(sm.unsafe_water || 0)} unsafe water</p>${hhHtml}</section>
    </div>`;
  }

  async function renderAsha(rid) {
    let landing = "";
    if (S.user.role === "asha") {
      const [mine, fu, glance] = await Promise.all([get("/api/my/households").catch(() => null), get("/api/epidemic/followups/due").catch(() => null), wardsGlance().catch(() => "")]);
      landing = glance + ashaLanding(mine, fu);
    }
    const [tasks, pend] = await Promise.all([get("/api/tasks"), pendingSection()]);
    const groups = { report: "Illness reported this week", referral: "Referral follow-ups", advice: "Give water results and advice",
      resample: "Repeat water samples", elder: "Elder checks before tide or heat" };
    const done = tasks.filter((t, i) => S.done[taskKey(t, i)]).length;
    if (rid !== S.rid) return;
    view().innerHTML = landing + pend + `
    <div class="row">
      <section class="card grow" aria-label="Today's tasks"><p class="lbl">Field view</p><h2 style="font-size:22px">Tasks for your sites</h2>
        <p class="mut">${done} of ${tasks.length} ticked on this device. Record each visit in the ODK household-visit form; the task closes automatically after the next sync.</p>
        ${Object.entries(groups).map(([k, label]) => {
          const list = tasks.map((t, i) => [t, i]).filter(([t]) => t.kind === k);
          if (!list.length) return "";
          return `<h2 style="font-size:16px;margin-top:8px">${label} (${list.length})</h2>` + list.map(([t, i]) => {
            const key = taskKey(t, i);
            return `<div class="task"><input type="checkbox" id="t${i}" data-act="task" data-id="${esc(key)}" ${S.done[key] ? "checked" : ""}>
              <label for="t${i}"><b>${esc(t.title)}</b><span class="mut">${esc(t.detail)}${t.hh_id ? " · " + esc(t.hh_id) : ""} · ${esc(t.site)}${t.since ? " · since " + esc(t.since) : ""}</span></label></div>`;
          }).join("");
        }).join("") || `<p class="empty">Nothing pending. Well done.</p>`}
      </section>
      <section class="card side" aria-label="Send advisories"><h2>Approved messages to send</h2>
        <p class="mut">Download the list of doctor-approved messages with phone numbers, send them by WhatsApp, then mark them sent on the Advisories tab.</p>
        ${can("admin", "coordinator", "asha") ? `<button type="button" class="btn primary" data-act="sendlist">Download send list (CSV)</button>` : ""}
        <div id="flash" class="mut" role="status"></div>
      </section>
    </div>`;
  }
  // "My wards at a glance": counts only, from the brain (POST /api/brain/query). Codes are checked against the catalog
  // first, so a code the role cannot see (or one not collected yet) simply drops out.
  async function wardsGlance() {
    const cat = await api("/api/brain/catalog");
    const have = new Set(cat.codes.map((c) => c.code));
    const since = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
    const want = [
      { code: "hh.registered", agg: "count_entities", label: "Houses · വീടുകൾ" },
      { code: "water.unsafe", agg: "count_entities", op: "true", latest_per_entity: true, label: "Unsafe water (30 d) · മലിനജലം" },
      { code: "visit.done", agg: "count", label: "Home visits (30 d) · സന്ദർശനം" },
      { code: "illness.report", agg: "count_entities", label: "Ill people reported (30 d) · രോഗികൾ" },
    ].filter((m) => have.has(m.code));
    if (!want.length) return "";
    const measures = want.map(({ label, ...m }) => m);
    const [byWard, bySite] = await Promise.all([
      api("/api/brain/query", { method: "POST", json: { measures, group_by: ["ward"], date_from: since, filters: [{ dimension: "ward", op: "exists" }] } }),
      api("/api/brain/query", { method: "POST", json: { measures, group_by: ["site"], date_from: since, filters: [{ dimension: "ward", op: "eq", value: null }] } })]);
    const siteLabel = (c) => ((cat.dimensions.site || []).find((x) => x.code === c) || {}).label || c;
    const rows = byWard.rows.map((r) => ({ label: r.ward_label || "Ward " + r.ward, r })).concat(bySite.rows.filter((r) => r.site).map((r) => ({ label: siteLabel(r.site), r })));
    if (!rows.length) return "";
    const key = (m) => m.code + ":" + m.agg;
    return `<section class="card" aria-label="My wards at a glance"><p class="lbl">My wards at a glance · എന്റെ വാർഡുകൾ ഒറ്റനോട്ടത്തിൽ</p>
      <div class="glance">${rows.map(({ label, r }) => `<div class="glance-w"><b>${esc(label)}</b><dl>${want.map((m) => `<div><dt>${esc(m.label)}</dt><dd>${r[key(m)] == null ? "–" : esc(r[key(m)])}</dd></div>`).join("")}</dl></div>`).join("")}</div>
      <p class="mut small">Counts only. Open a house from My households for details. · എണ്ണം മാത്രം.</p></section>`;
  }
  const taskKey = (t) => [t.kind, t.person_id || "", t.hh_id || "", t.title].join("|");

  // ---------------------------------------------------------------- houses with pending survey questions
  // GET /api/survey/pending: an ASHA her wards, a surveyor their scope, coordinator / admin all. Most pending first.
  const FIELD_ROLES = ["admin", "coordinator", "asha", "doctor", "jphn", "mo", "surveyor"];
  async function pendingSection() {
    if (!FIELD_ROLES.includes(S.user.role)) return "";
    let r;
    try { r = await api("/api/survey/pending"); } catch (e) { return ""; }
    const setName = { essential: "Essential · അത്യാവശ്യം", priority: "Priority · മുൻഗണന", full: "Full · പൂർണ്ണം", addon: "Add-on · അധികം" };
    const rows = (r.houses || []).map((h) => `<tr><td><a class="mono" href="/staff/hh/${encodeURIComponent(h.code)}">${esc(h.display || h.code)}</a></td>
        <td>${esc(h.head_name || "")} <span class="mut small">${esc(h.house_name || "")}</span></td>
        <td class="small">${esc([h.ward && h.ward.lsgi_name, h.ward && h.ward.ward_no ? "ward " + Number(h.ward.ward_no) : ""].filter(Boolean).join(" · "))}</td>
        <td><b>${esc(h.pending)}</b> <span class="mut small">(${esc(h.done)}/${esc(h.total)})</span>${h.pending_priority ? ` <span class="pill warn" title="Priority set">P ${esc(h.pending_priority)}</span>` : ""}</td>
        <td class="small">${esc(setName[h.mode] || h.mode || "")}</td>
        <td class="small">${esc((h.last_visit_at || "").slice(0, 10))} ${esc(h.last_visit_by || "")}${h.last_partial ? ' <span class="pill warn">saved part-way · പാതിവഴി</span>' : ""}</td></tr>`).join("");
    return `<section class="card" aria-label="Houses with pending questions"><p class="lbl">Houses with pending questions · ചോദ്യങ്ങൾ ബാക്കിയുള്ള വീടുകൾ</p>
      <h2 style="font-size:20px">${esc(r.count || 0)} houses · വീടുകൾ</h2>
      <p class="mut">Open a house and tap <b>Continue survey</b>: only the questions still pending are asked. · വീട് തുറന്ന് <b>സർവേ തുടരുക</b> അമർത്തുക: ബാക്കിയുള്ള ചോദ്യങ്ങൾ മാത്രം ചോദിക്കും.</p>
      ${rows ? `<div class="scroll" style="max-height:420px;overflow:auto"><table><tr><th>House · വീട്</th><th>Head · കുടുംബനാഥൻ</th><th>Ward · വാർഡ്</th><th>Pending · ബാക്കി</th><th>Survey · സർവേ</th><th>Last visit · അവസാന സന്ദർശനം</th></tr>${rows}</table></div>`
        : `<p class="empty">No house has pending questions. · ബാക്കി ചോദ്യങ്ങളുള്ള വീടുകളില്ല.</p>`}
      ${r.truncated ? `<p class="mut small">Showing the first ${esc(r.houses.length)}.</p>` : ""}</section>`;
  }

  // ---------------------------------------------------------------- field surveyor view (GET /api/my/survey)
  async function renderSurvey(rid) {
    const [r, pend] = await Promise.all([api("/api/my/survey" + (S.svWard ? "?ward_id=" + encodeURIComponent(S.svWard) : "")), pendingSection()]);
    if (rid !== S.rid) return;
    const sm = r.summary || {};
    const wl = (w) => [w.lsgi_name, w.ward_no ? "ward " + Number(w.ward_no) : "", w.ward_name].filter(Boolean).join(" · ") || "ward " + w.ward_id;
    const link = (h) => `<a class="mono" href="/staff/hh/${encodeURIComponent(h.code)}">${esc(h.display || h.code)}</a>`;
    const who = (h) => `${esc(h.head_name || "")} <span class="mut small">${esc(h.house_name || "")}</span>`;
    const scope = { full: "survey", addon_only: "add-on only", refused: "refused", continue: "continue · തുടർ" };
    const mine = (r.mine || []).length ? `<div class="scroll" style="max-height:360px;overflow:auto"><table><tr><th>Date</th><th>House · വീട്</th><th>Head · കുടുംബനാഥൻ</th><th>Phone</th><th>Form</th><th>Bottle</th><th>Location</th></tr>
        ${r.mine.map((m) => `<tr><td class="small">${esc(m.collected_on || "")}</td><td>${link(m)}</td><td>${who(m)}</td><td class="small">${esc(m.phone || "")}</td>
          <td>${esc(scope[m.form_scope] || m.form_scope || m.mode || "")}</td><td class="mono small">${esc(m.bottle || "–")}</td>
          <td>${m.location_pending ? '<span class="pill warn">pending</span>' : "ok"}</td></tr>`).join("")}</table></div>`
      : `<p class="empty">Nothing registered yet. Scan a house QR to start. · ഇതുവരെ ഒന്നും രജിസ്റ്റർ ചെയ്തിട്ടില്ല.</p>`;
    const wards = r.wards || [];
    const houses = (r.households || []).length ? `<div class="scroll" style="max-height:420px;overflow:auto"><table><tr><th>House · വീട്</th><th>Head · കുടുംബനാഥൻ</th><th>Status</th><th>Location</th><th>By me</th></tr>
        ${r.households.map((h) => `<tr><td>${link(h)}</td><td>${who(h)}</td><td>${esc(h.status)}</td>
          <td>${h.location_pending ? '<span class="pill warn">pending</span>' : "ok"}</td><td>${h.registered_by_me ? "✓" : ""}</td></tr>`).join("")}</table></div>`
      : `<p class="empty">No houses issued in this ward yet.</p>`;
    view().innerHTML = `
    <section class="card" aria-label="Scan a house"><p class="lbl">Field survey · ഫീൽഡ് സർവേ</p>
      <h2 style="font-size:22px">Scan the house QR sticker · വീടിന്റെ QR സ്റ്റിക്കർ സ്കാൻ ചെയ്യുക</h2>
      <p class="mut">Open the phone camera and point it at the sticker on the wall; the house page opens. Tap <b>Register this house</b> there.
        No signal? The form saves on the phone and sends itself later. · സിഗ്നൽ ഇല്ലെങ്കിൽ ഫോണിൽ സൂക്ഷിച്ച് പിന്നീട് അയയ്ക്കും.</p>
      <form id="hx-lookup" class="form-row"><label>Or type the house code · അല്ലെങ്കിൽ കോഡ് ടൈപ്പ് ചെയ്യുക<input id="hx-code" autocomplete="off" autocapitalize="characters" placeholder="KL-07-045-012-0234-4" style="min-width:240px"></label>
        <button class="btn primary" type="submit">Open</button></form></section>
    <div class="row">
      <section class="card grow" aria-label="My registrations"><p class="lbl">My registrations · എന്റെ രജിസ്ട്രേഷനുകൾ</p>
        <h2 style="font-size:20px">${esc(sm.registered_total || 0)} houses · ${esc(sm.registered_today || 0)} today · ഇന്ന്</h2>${mine}</section>
      <section class="card grow" aria-label="Ward houses"><p class="lbl">Houses in the ward · വാർഡിലെ വീടുകൾ</p>
        ${wards.length ? `<label>Ward<select id="sv-ward">${wards.map((w) => `<option value="${esc(w.ward_id)}" ${w.ward_id === r.ward_id ? "selected" : ""}>${esc(wl(w))} (${esc(w.registered_by_me)}/${esc(w.households)})</option>`).join("")}</select></label>` : `<p class="empty">No wards in your sites yet.</p>`}
        ${wards.length ? houses : ""}</section>
    </div>${pend}`;
    const sel = $("#sv-ward");
    if (sel) sel.addEventListener("change", () => { S.svWard = sel.value; render(); });
  }

  // ---------------------------------------------------------------- ward view
  async function renderWard(rid) {
    const [decisions, sites, ageing] = await Promise.all([get("/api/decisions"), get("/api/sites"), get("/api/ageing")]);
    if (rid !== S.rid) return;
    view().innerHTML = `
    <div class="row">
      <section class="card grow" aria-label="Decisions needed"><p class="lbl">Ward member view</p><h2 style="font-size:22px">Decisions needed</h2>
        ${decisions.map((d) => `<div class="task" style="justify-content:space-between;flex-wrap:wrap">
          <div style="flex:1 1 320px;min-width:0"><b>${esc(d.title)}</b><p class="mut">${esc(d.reason)} · ${esc(d.site)}</p>
          <p class="status" style="margin:4px 0 0">${esc(d.status)}${d.decided_by ? " by " + esc(d.decided_by) : ""}</p></div>
          <div class="chips"><button type="button" class="btn small ${d.status === "approved" ? "ok" : ""}" data-act="decide" data-id="${d.id}" data-status="approved">Approve</button>
          <button type="button" class="btn small" data-act="decide" data-id="${d.id}" data-status="declined">Decline</button></div></div>`).join("") || `<p class="empty">No decisions waiting.</p>`}
      </section>
      <section class="card side" aria-label="Your sites"><h2>Your sites</h2>
        <table><tr><th>Site</th><th>Water</th><th>Illness</th><th>Heat</th></tr>${sites.map((s) => `<tr><td>${esc(s.label)}</td>${["water", "illness", "heat"].map((l) => `<td><span class="status ${lvClass(s.layers[l])}" style="padding:2px 6px;border-radius:4px">${lvLabel(s.layers[l])}</span></td>`).join("")}</tr>`).join("")}</table>
        <h2 style="margin-top:8px">Elders in your wards</h2>
        <p>${esc(ageing.need_evacuation_help)} need help to evacuate · ${esc(ageing.living_alone)} live alone · ${esc(ageing.frail_cfs5plus)} frail</p>
        <p class="mut">Names are held by the ASHA team; ask the coordinator for the evacuation list when a warning is issued.</p>
      </section>
    </div>`;
  }

  // ---------------------------------------------------------------- scientist view
  async function renderScience(rid) {
    const [rec, model, quality] = await Promise.all([
      get(`/api/records/${S.dataset}?limit=200${S.siteType ? "&site_type=" + encodeURIComponent(S.siteType) : ""}`),
      get("/api/stats/model"), get("/api/quality")]);
    const cols = rec.rows.length ? Object.keys(rec.rows[0]) : [];
    if (rid !== S.rid) return;
    view().innerHTML = `
    <div id="flash" class="mut" role="status"></div>
    <section class="card" aria-label="Linked records"><p class="lbl">Scientist view</p>
      <div class="form-row" style="justify-content:space-between"><h2 style="font-size:22px">Linked records (de-identified)</h2>
        <div class="form-row">
          <label>Dataset<select data-act="dataset">${["samples", "persons", "households", "screening", "visits"].map((d) => `<option value="${d}" ${d === S.dataset ? "selected" : ""}>${d}</option>`).join("")}</select></label>
          <label>Site type<select data-act="sitetype">${[["", "All"], ["village", "Villages"], ["colony", "Canal colonies"], ["flats", "Flats"], ["ward", "Wards"]].map(([v, l]) => `<option value="${v}" ${v === S.siteType ? "selected" : ""}>${l}</option>`).join("")}</select></label>
          ${can("admin", "coordinator", "scientist", "medcol") ? `<button type="button" class="btn primary" data-act="export">Export CSV</button>` : ""}
        </div></div>
      <p class="mut">${rec.total} records${rec.total > rec.rows.length ? `, first ${rec.rows.length} shown` : ""}. No names or phone numbers; GPS rounded to about 100 m; persons without research consent excluded.</p>
      <div class="scroll" style="max-height:480px;overflow:auto"><table><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>
      ${rec.rows.map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c] === true ? "yes" : r[c] === false ? "no" : r[c])}</td>`).join("")}</tr>`).join("")}</table></div>
    </section>
    <div class="row">
      <section class="card third"><p class="lbl">Model diagnostics</p><h2>Contamination model</h2>
        ${model.fitted ? `<table><tr><th>Term</th><th>Coef</th><th>SE</th><th>OR (95% CI)</th></tr>${model.terms.map((t) => `<tr><td>${esc(t.term)}</td><td class="n">${t.coef}</td><td class="n">${t.se}</td><td class="n">${t.or} (${t.ci.join("–")})</td></tr>`).join("")}</table>
        <p class="mut">n = ${model.n}, events ${model.events}, AUC ${model.auc}, converged: ${model.converged ? "yes" : "no"}.</p>` : `<p class="empty">${esc(model.reason)}</p>`}</section>
      <section class="card third"><p class="lbl">Method agreement</p><h2>Aquadip© vs NIO lab</h2>
        <table><tr><td>Paired samples</td><td class="n">${quality.aquadip_vs_lab.pairs}</td></tr><tr><td>Agreement</td><td class="n">${pct(quality.aquadip_vs_lab.agreement)}</td></tr>
        <tr><td>Cohen’s kappa</td><td class="n">${num(quality.aquadip_vs_lab.kappa, 2)}</td></tr><tr><td>Sensitivity</td><td class="n">${pct(quality.aquadip_vs_lab.sensitivity)}</td></tr><tr><td>Specificity</td><td class="n">${pct(quality.aquadip_vs_lab.specificity)}</td></tr></table>
        <p class="mut">This is the validation evidence for the CSR deliverable.</p></section>
      <section class="card third"><p class="lbl">Upload</p><h2>Lab results and tide table</h2>
        <label class="mut">NIO lab results CSV: sample_id, method, result, ecoli_cfu, coliform_cfu, vibrio, amr_note, tested_on
          <input type="file" accept=".csv" data-act="upload" data-path="/api/import/lab"></label>
        ${can("admin", "coordinator", "scientist") && !S.noTide ? `<label class="mut">Tide table CSV: date, high_tide_m<input type="file" accept=".csv" data-act="upload" data-path="/api/import/tides"></label>` : ""}
      </section>
    </div>`;
  }

  // ---------------------------------------------------------------- advisories
  async function renderAdvisories(rid) {
    const [list, siteList, tr] = await Promise.all([get("/api/advisories"), get("/api/sites"), get("/api/translate/status")]);
    S.cache.siteList = siteList; S.cache.tr = tr;
    const doctor = can("doctor", "admin");
    if (rid !== S.rid) return;
    view().innerHTML = `
    <div id="flash" class="mut" role="status"></div>
    <section class="card"><p class="lbl">Advisories</p><h2 style="font-size:22px">Household and community messages</h2>
      <p class="mut">Every message starts as a draft. A doctor approves it before anyone sends it.</p>
      <p class="mut small">Malayalam text is a machine-assisted translation for accessibility. English is the reference.</p>
      ${can("admin", "coordinator", "doctor") ? `<form id="custom-adv" class="card" style="background:#F4F7F7">
        <h2>Write a new message</h2>
        <div class="form-row"><label>Site<select name="site">${(S.cache.siteList || []).map((s) => `<option value="${esc(s.code)}">${esc(s.label)}</option>`).join("")}</select></label>
        <label>Household (optional)<input name="hh_id" placeholder="CVB-014"></label></div>
        <label class="mut" style="display:flex;flex-direction:column;gap:4px">Message in English<textarea name="text_en" rows="3" required minlength="5" maxlength="1500" style="font:inherit;padding:10px;border:1.5px solid #9FB3B7;border-radius:8px"></textarea></label>
        <label class="mut" style="display:flex;flex-direction:column;gap:4px">Malayalam (leave empty to translate automatically${S.cache.tr && S.cache.tr.enabled ? " with Sarvam AI" : "; translation service not configured"})<textarea name="text_ml" rows="3" lang="ml" maxlength="3000" style="font:inherit;padding:10px;border:1.5px solid #9FB3B7;border-radius:8px"></textarea></label>
        <button class="btn primary" type="submit">Save as draft</button></form>` : ""}
      ${list.map((a) => `<div class="task" style="flex-wrap:wrap;justify-content:space-between">
        <div style="flex:1 1 420px;min-width:0"><p class="status" style="margin:0">${esc(a.status)} · ${esc(a.kind)} · ${esc(a.site)}${a.hh_id ? " · " + esc(a.hh_id) : ""}${a.reviewed_by ? " · reviewed by " + esc(a.reviewed_by) : ""}</p>
          <p class="ml" lang="ml" style="margin:4px 0">${esc(a.text_ml)}</p><p class="mut">${esc(a.text_en)}</p></div>
        <div class="chips">
          ${doctor && a.status === "draft" ? `<button type="button" class="btn small ok" data-act="adv" data-id="${a.id}" data-status="approved">Approve</button><button type="button" class="btn small" data-act="adv" data-id="${a.id}" data-status="rejected">Reject</button>` : ""}
          ${a.status === "approved" && can("admin", "coordinator", "asha") ? `<button type="button" class="btn small" data-act="adv" data-id="${a.id}" data-status="sent">Mark sent</button>` : ""}
        </div></div>`).join("") || `<p class="empty">No advisories yet.</p>`}
    </section>`;
    const f = $("#custom-adv");
    if (f) f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(f).entries());
      if (!data.hh_id) delete data.hh_id;
      if (!data.text_ml) delete data.text_ml;
      try { await api("/api/advisories/custom", { method: "POST", json: data }); render(); }
      catch (err) { alertMsg(err.message); }
    });
  }

  // ---------------------------------------------------------------- household reports
  const fmtDT = (v) => (v ? new Date(v + (v.endsWith("Z") || v.includes("+") ? "" : "Z")).toLocaleString("en-IN",
    { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "never");

  function workdaysCard(wd) {
    const years = [new Date().getFullYear(), new Date().getFullYear() - 1];
    const big = (label, v) => `<div class="out"><span class="mut small">${esc(label)}</span><span class="num">${esc(v)}</span></div>`;
    return `<section class="card warm" aria-label="Workdays lost">
      <div class="form-row" style="justify-content:space-between"><div><p class="lbl">Productivity loss</p>
        <h2 style="font-size:22px">Days lost to water-related illness</h2></div>
        <label>Period<select data-act="wyear"><option value="">Past 12 months</option>${years.map((y) => `<option value="${y}" ${String(y) === String(S.wyear) ? "selected" : ""}>${y}</option>`).join("")}</select></label></div>
      <div class="outs">${big("Productive days lost", wd.productive_days)}${big("Workdays (the ill person)", wd.work_days)}
        ${big("Days family stayed home to care", wd.carer_days)}${big("School days missed", wd.school_days)}
        ${big("Episodes reported", wd.episodes)}${wd.value_rs != null ? big(`Value at ₹${wd.daily_wage_rs} a day`, "₹" + Number(wd.value_rs).toLocaleString("en-IN"))
          : `<div class="out"><span class="mut small">Value in rupees</span><span class="small">Shown once an admin sets a daily wage on the Admin tab.</span></div>`}</div>
      <div class="row">
        <div class="grow"><table><tr><th>Type of illness</th><th>Episodes</th><th>Workdays</th><th>Carer days</th><th>School days</th><th>Admitted</th></tr>
          ${wd.by_class.map((c) => `<tr><td>${esc(c.label)}</td><td class="n">${c.episodes}</td><td class="n">${c.work_days}</td><td class="n">${c.carer_days}</td><td class="n">${c.school_days}</td><td class="n">${c.admitted}</td></tr>`).join("") || `<tr><td colspan="6">No water-related illness reported in this period.</td></tr>`}</table></div>
        <div class="side"><table><tr><th>Site</th><th>Episodes</th><th>Productive days</th></tr>
          ${wd.by_site.map((x) => `<tr><td>${esc(x.site)}</td><td class="n">${x.episodes}</td><td class="n">${x.work_days + x.carer_days}</td></tr>`).join("") || `<tr><td colspan="3">None yet.</td></tr>`}</table></div>
      </div>
      <p class="mut">${wd.per_1000_people != null ? `${wd.per_1000_people} productive days lost per 1,000 registered people. ` : ""}${esc(wd.note)}</p>
    </section>`;
  }

  async function renderReports(rid) {
    const q = `/api/reports?days=${S.rdays}` + (S.rform ? `&form_id=${encodeURIComponent(S.rform)}` : "");
    const showWd = can(...ANALYSTS, "ward");
    const [rep, wd] = await Promise.all([get(q), showWd ? get("/api/stats/workdays" + (S.wyear ? `?year=${S.wyear}` : "")) : null]);
    if (rid !== S.rid) return;
    const rows = rep.rows;
    const who = (r) => r.name ? esc(r.name) : r.person_id ? esc(r.person_id) : `<span class="mut">${r.hh_id === null ? "–" : "Name not shared"}</span>`;
    view().innerHTML = `
    ${wd ? workdaysCard(wd) : ""}
    <section class="card" aria-label="Reports"><p class="lbl">Household reports</p>
      <div class="form-row" style="justify-content:space-between"><h2 style="font-size:22px">Reported from households</h2>
        <div class="form-row">
          <label>Form<select data-act="rform"><option value="">All forms you can see</option>${rep.forms.map((f) => `<option value="${esc(f.form_id)}" ${f.form_id === S.rform ? "selected" : ""}>${esc(f.title)}</option>`).join("")}</select></label>
          <label>Period<select data-act="rdays">${[[7, "Past week"], [30, "Past month"], [90, "Past 3 months"], [365, "Past year"]].map(([v, l]) => `<option value="${v}" ${v === S.rdays ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        </div></div>
      <p class="mut">Reported by ASHAs, volunteers and ward members after scanning the house sticker. ${S.user.role === "ward" ? "Names and household numbers are held by the health team." : can("scientist") ? "No names are shown in this view." : "Names appear only where the family agreed."}</p>
      ${rows.length ? `<div class="scroll" style="max-height:560px;overflow:auto"><table><tr><th>Date</th><th>Form</th><th>Site</th>${S.user.role === "ward" ? "" : "<th>Household</th><th>Person</th>"}<th>Age, sex</th><th>What</th><th>Water-related</th><th>Days ill</th><th>Workdays</th><th>Carer days</th><th>School days</th><th>Treatment</th><th>Reported by</th></tr>
        ${rows.map((r) => `<tr><td style="white-space:nowrap">${esc(r.date)}</td><td>${esc(r.form.replace("Report: ", ""))}</td><td>${esc(r.site)}</td>
          ${S.user.role === "ward" ? "" : `<td>${esc(r.hh_id || "–")}</td><td>${who(r)}</td>`}
          <td>${r.age == null ? "–" : esc(r.age)}${r.sex ? ", " + esc(r.sex) : ""}</td>
          <td>${r.danger ? '<b class="error">Danger signs</b> ' : ""}${esc(r.condition || (r.events || "").replace(/_/g, " ") || "–")}</td>
          <td>${esc(r.water_related || "–")}</td><td class="n">${r.days_ill == null ? "–" : r.days_ill}</td><td class="n">${r.work_days}</td>
          <td class="n">${r.carer_days}</td><td class="n">${r.school_days}</td><td>${esc(r.care || "–")}</td><td>${esc(r.reported_by || "–")}</td></tr>`).join("")}</table></div>`
        : `<p class="empty">No reports in this period.</p>`}
    </section>`;
  }

  // ---------------------------------------------------------------- IDSP surveillance
  const GROUP_COLOUR = { diarrhoeal: "#B8461A", fever: "#C98A12", respiratory: "#0E7C86", jaundice: "#7A5BA6", other: "#7A8B90" };
  const SEV_LABEL = { immediate: "Act today", high: "High", watch: "Watch" };
  const isoDay = (d) => d.toISOString().slice(0, 10);
  const shiftWeek = (iso, n) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + 7 * n); return isoDay(d); };
  const fmtDay = (iso) => (iso ? new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "–");
  const sexAge = (r) => [r.age == null ? null : r.age + " y", r.sex ? r.sex.toUpperCase() : null].filter(Boolean).join(", ") || "–";
  const IDSP_VERIFY = ["admin", "asha", "jphn", "mo"];
  const IDSP_ALERT = ["admin", "jphn", "mo", "dso"];
  const IDSP_EXPORT = ["admin", "coordinator", "mo", "dso"];

  function idspMap(m) {
    const pts = [...m.sites.map((s) => [s.lat, s.lon]), ...m.cases.map((c) => [c.lat, c.lon]), ...m.water.map((w) => [w.lat, w.lon])];
    if (!pts.length) return `<p class="empty">No household locations yet. Form S records the GPS point of each house.</p>`;
    const lats = pts.map((p) => p[0]), lons = pts.map((p) => p[1]);
    const pad = 0.002, minLat = Math.min(...lats) - pad, maxLat = Math.max(...lats) + pad;
    const minLon = Math.min(...lons) - pad, maxLon = Math.max(...lons) + pad;
    const W = 620, H = 340;
    const X = (lon) => 24 + ((lon - minLon) / (maxLon - minLon || 1)) * (W - 48);
    const Y = (lat) => H - 24 - ((lat - minLat) / (maxLat - minLat || 1)) * (H - 48);
    const water = m.water.map((w) => `<rect x="${(X(w.lon) - 4).toFixed(1)}" y="${(Y(w.lat) - 4).toFixed(1)}" width="8" height="8" rx="1.5"
      fill="${w.positive ? "#12262E" : "none"}" stroke="#12262E" stroke-width="1.2" opacity="${w.positive ? 0.9 : 0.45}"><title>Water sample ${esc(w.sample_id)}: ${w.positive ? "positive" : "negative"}</title></rect>`).join("");
    const cases = m.cases.map((c) => { const col = GROUP_COLOUR[c.group] || GROUP_COLOUR.other; const v = c.status === "verified";
      return `<circle cx="${X(c.lon).toFixed(1)}" cy="${Y(c.lat).toFixed(1)}" r="6.5" fill="${v ? col : "#fff"}" fill-opacity="${v ? 0.85 : 1}" stroke="${col}" stroke-width="${v ? 1.5 : 2.5}"><title>Case ${c.id} · ${esc(c.hh_id)} · ${v ? "verified" : "awaiting verification"}</title></circle>`; }).join("");
    const labels = m.sites.map((s) => `<text x="${X(s.lon).toFixed(1)}" y="${(Y(s.lat) - 12).toFixed(1)}" font-size="12" font-weight="600" text-anchor="middle" fill="#4A5D63">${esc(s.code)}</text>`).join("");
    const legend = Object.entries(GROUP_COLOUR).filter(([g]) => m.cases.some((c) => c.group === g))
      .map(([g, col]) => `<span><i class="sw" style="background:${col};border-radius:50%"></i>${esc(g[0].toUpperCase() + g.slice(1))}</span>`).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Households with IDSP cases and water samples in the past 30 days" style="width:100%;height:auto;background:#EEF4F4;border-radius:8px">
      <text x="${W - 10}" y="18" font-size="11" text-anchor="end" fill="#4A5D63">N ↑ · positions to scale, no base map</text>${labels}${water}${cases}</svg>
      <div class="legend">${legend}<span><i class="sw" style="background:#fff;border:2.5px solid #7A8B90;border-radius:50%"></i>Awaiting verification</span>
        <span><i class="sw" style="background:#12262E"></i>Positive water sample</span><span><i class="sw" style="border:1.2px solid #12262E;opacity:.5"></i>Negative</span>
        ${m.cases_without_location ? `<span class="mut">${m.cases_without_location} case(s) without a house location</span>` : ""}</div>`;
  }

  function idspTrend(trend, groups) {
    const W = 560, H = 200, L = 30, R = 10, T = 12, B = 28;
    const keys = Object.keys(groups);
    const tot = trend.map((w) => keys.reduce((a, k) => a + w[k], 0));
    const max = Math.max(4, ...tot);
    const bw = (W - L - R) / trend.length;
    const y = (v) => T + (1 - v / max) * (H - T - B);
    const bars = trend.map((w, i) => { let acc = 0;
      return keys.map((k) => { if (!w[k]) return ""; const y0 = y(acc), y1 = y(acc + w[k]); acc += w[k];
        return `<rect x="${(L + i * bw + 3).toFixed(1)}" y="${y1.toFixed(1)}" width="${(bw - 6).toFixed(1)}" height="${(y0 - y1).toFixed(1)}" fill="${GROUP_COLOUR[k]}"><title>Week ${w.week}: ${w[k]} ${esc(groups[k].toLowerCase())}</title></rect>`; }).join(""); }).join("");
    const ticks = [0, Math.round(max / 2), max].map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#E3EAEB"></line><text x="${L - 6}" y="${y(v) + 4}" font-size="11" text-anchor="end" fill="#4A5D63">${v}</text>`).join("");
    const lab = trend.map((w, i) => (i % 2 === 1 || i === trend.length - 1 ? `<text x="${(L + i * bw + bw / 2).toFixed(1)}" y="${H - 8}" font-size="11" text-anchor="middle" fill="#4A5D63">W${w.week}</text>` : "")).join("");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Verified IDSP cases per week by syndrome group, past 12 weeks" style="width:100%;height:auto">${ticks}${bars}${lab}</svg>
      <div class="legend">${keys.filter((k) => trend.some((w) => w[k])).map((k) => `<span><i class="sw" style="background:${GROUP_COLOUR[k]}"></i>${esc(groups[k])}</span>`).join("")}</div>`;
  }

  function formTable(rows, title, showZero) {
    const list = showZero ? rows : rows.filter((r) => r.total);
    const unknown = rows.some((r) => r.unknown);
    if (!list.length) return `<p class="empty">No ${esc(title)} cases this week.</p>`;
    return `<div class="scroll"><table class="ihip"><tr><th rowspan="2">${esc(title)}</th><th colspan="2" class="c">Male</th><th colspan="2" class="c">Female</th>${unknown ? `<th rowspan="2" class="c">Not recorded</th>` : ""}<th rowspan="2" class="c">Total</th></tr>
      <tr><th class="c">≤5 y</th><th class="c">&gt;5 y</th><th class="c">≤5 y</th><th class="c">&gt;5 y</th></tr>
      ${list.map((r) => `<tr class="${r.total ? "" : "zero"}"><td>${esc(r.label)}</td>${["m_le5", "m_gt5", "f_le5", "f_gt5"].concat(unknown ? ["unknown"] : []).map((k) => `<td class="n c">${r[k] || "·"}</td>`).join("")}<td class="n c"><b>${r.total || "·"}</b></td></tr>`).join("")}
      <tr class="tot"><td>Total</td>${["m_le5", "m_gt5", "f_le5", "f_gt5"].concat(unknown ? ["unknown"] : []).map((k) => `<td class="n c">${list.reduce((a, r) => a + r[k], 0)}</td>`).join("")}<td class="n c"><b>${list.reduce((a, r) => a + r.total, 0)}</b></td></tr></table></div>`;
  }

  function queueItem(c) {
    const who = c.name ? `${esc(c.name)}${c.phone ? " · " + esc(c.phone) : ""}` : c.person_id ? esc(c.person_id) : `<span class="mut">Name not shared</span>`;
    const act = can(...IDSP_VERIFY);
    return `<div class="qitem ${c.urgent ? "urgent" : ""}">
      <div class="qtop"><b>${esc(c.syndrome_label)}</b>${c.suspect ? ` <span class="pill warn">${esc(c.suspect)}</span>` : ""}${c.urgent ? ` <span class="pill red">Urgent</span>` : ""}${c.overdue ? ` <span class="pill red">Past deadline · with JPHN</span>` : ""}</div>
      <p class="mut">${esc(c.hh_id)} · ${who} · ${esc(sexAge(c))}</p>
      <p class="mut small">${esc(c.first_source)} by ${esc(c.reported_by || "–")} on ${fmtDay(c.first_reported)} · verify by ${fmtDay(c.due)} · case ${c.id}</p>
      ${act ? `<div class="chips"><input class="note" id="vn-${c.id}" placeholder="Note (optional)" maxlength="300" aria-label="Note for case ${c.id}">
        <button type="button" class="btn small ok" data-act="iverify" data-id="${c.id}" data-outcome="verified">Confirm</button>
        <button type="button" class="btn small" data-act="iverify" data-id="${c.id}" data-outcome="not_case">Not a case</button>
        <button type="button" class="btn small" data-act="iverify" data-id="${c.id}" data-outcome="unreachable">Could not reach</button>
        <button type="button" class="btn small" data-act="iverify" data-id="${c.id}" data-outcome="duplicate">Duplicate</button></div>` : ""}
    </div>`;
  }

  function alertItem(a) {
    const act = can(...IDSP_ALERT);
    const water = a.water.length ? `<details><summary class="small">Water sources linked (${a.water.length})</summary><table>${a.water.map((w) => `<tr><td>${esc(w.sample_id)}</td><td>${esc(w.hh_id || w.source || "–")}</td><td>${fmtDay(w.collected_on)}</td><td><b class="${w.result === "positive" ? "error" : ""}">${esc(w.result || "–")}</b> <span class="mut small">${esc(w.method)}</span></td></tr>`).join("")}</table></details>` : "";
    const state = a.status === "closed" ? `Closed by ${esc(a.closed_by)} after ${a.hours_open} h: ${esc(a.action_taken)}`
      : a.status === "acknowledged" ? `Acknowledged by ${esc(a.ack_by)} · open ${a.hours_open} h` : `Open ${a.hours_open} h · not yet acknowledged`;
    return `<div class="alert sev-${esc(a.severity)} ${a.status === "closed" ? "closed" : ""}">
      <div class="qtop"><span class="pill sev">${esc(SEV_LABEL[a.severity] || a.severity)}</span><b>${esc(a.title)}</b><span class="mut small">${esc(a.site)}</span></div>
      <p>${esc(a.reason)}</p>
      <p class="mut small">Send to: ${esc(a.send_to)} · Expected: ${esc(a.response)}${a.case_ids.length ? ` · Cases ${a.case_ids.map((x) => "#" + x).join(", ")}` : ""}</p>
      ${water}
      <p class="small status-line">${state}</p>
      ${act && a.status !== "closed" ? `<div class="chips">${a.status === "open" ? `<button type="button" class="btn small" data-act="ialert" data-id="${a.id}" data-action="acknowledge">Acknowledge</button>` : ""}
        <input class="note" id="an-${a.id}" placeholder="What was done (needed to close)" maxlength="500" aria-label="Action taken for alert ${a.id}">
        <button type="button" class="btn small ok" data-act="ialert" data-id="${a.id}" data-action="close">Close alert</button></div>` : ""}
    </div>`;
  }

  async function renderIdsp(rid) {
    if (!S.iweek) {
      const t = new Date(); const day = (t.getDay() + 6) % 7; t.setDate(t.getDate() - day - 7);
      S.iweek = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
    }
    const role = S.user.role;
    const seesQueue = !["scientist", "lab"].includes(role);
    const [ov, queue, alerts, meta, cases, th] = await Promise.all([
      get(`/api/idsp/overview?week=${S.iweek}`), seesQueue ? get("/api/idsp/queue") : [], get("/api/idsp/alerts"),
      get("/api/idsp/meta"), get(`/api/idsp/cases?week=${S.iweek}${S.istatus ? "&status=" + S.istatus : ""}`),
      get("/api/idsp/thresholds")]);
    S.cache.idspMeta = meta;
    if (rid !== S.rid) return;
    const k = ov.kpi, cm = ov.community, wk = ov.weekly, rsp = ov.response;
    const thisWeek = (() => { const t = new Date(); const day = (t.getDay() + 6) % 7; t.setDate(t.getDate() - day); return t; })();
    const canNext = new Date(shiftWeek(S.iweek, 1) + "T00:00:00") <= thisWeek;
    const openAlerts = alerts.filter((a) => a.status !== "closed"), closedAlerts = alerts.filter((a) => a.status === "closed");
    const tile = (label, value, sub, tone) => `<div class="card kpi ${tone || ""}"><p class="mut small">${esc(label)}</p><p class="num">${esc(value)}</p><p class="small" style="margin:0">${sub}</p></div>`;
    const stateClass = { "Reported": "lv-low", "Reported, no cases": "lv-low", "Nil report": "lv-low", "Not reported": "lv-high" };
    const pOpts = meta.p_diseases.map((d) => `<option value="${esc(d.code)}">${esc(d.label)}</option>`).join("");
    const lOpts = meta.lab_tests.map((d) => `<option value="${esc(d.code)}">${esc(d.label)}</option>`).join("");
    const caseActions = (c) => {
      if (c.status !== "verified") return "";
      let h = "";
      if (can("mo", "admin")) h += `<div class="chips"><select id="ip-${c.id}" aria-label="Form P disease for case ${c.id}"><option value="">Form P…</option>${pOpts}</select><button type="button" class="btn small" data-act="ip" data-id="${c.id}">Save</button></div>`;
      if (can("lab", "mo", "admin")) h += `<div class="chips"><select id="lt-${c.id}" aria-label="Test for case ${c.id}">${lOpts}</select>
        <select id="lr-${c.id}" aria-label="Result for case ${c.id}"><option value="pending">Pending</option><option value="positive">Positive</option><option value="negative">Negative</option></select>
        <input id="ls-${c.id}" placeholder="Specimen ID" maxlength="40" class="note short" aria-label="Specimen ID for case ${c.id}">
        <label class="small">Sample taken<input id="ld-${c.id}" type="date" value="${esc(c.lab_sample_on || "")}" aria-label="Sample date for case ${c.id}"></label><button type="button" class="btn small" data-act="il" data-id="${c.id}">Save result</button></div>`;
      return h ? `<details><summary class="small">${c.p_diagnosis || c.lab_test ? "Update" : "Add"} Form P or lab result</summary><div class="actbox">${h}</div></details>` : "";
    };
    view().innerHTML = `
    <div id="flash" class="mut" role="status" style="font-weight:600"></div>
    <section class="card dark idsp-head" aria-label="IDSP reporting week">
      <div><p class="lbl">Integrated Disease Surveillance Programme · household-level pilot</p>
        <h2 style="font-size:22px">IDSP surveillance</h2>
        <p class="mut">Only verified cases count. Reports from volunteers, ward members and camps wait here as signals until an ASHA, JPHN or medical officer confirms them.</p></div>
      <div class="weeknav" role="group" aria-label="Reporting week">
        <button type="button" class="btn small" data-act="iweek" data-dir="-1" aria-label="Previous week">‹</button>
        <div><b>${esc(wk.label)}</b><br><span class="small mut">IDSP week, Monday to Sunday${wk.complete ? "" : " · in progress"}</span></div>
        <button type="button" class="btn small" data-act="iweek" data-dir="1" aria-label="Next week" ${canNext ? "" : "disabled"}>›</button>
      </div>
    </section>

    <section class="streams" aria-label="Key figures">
      ${tile("Verified cases this week", k.verified_week, `${k.verified_prev_week} the week before`)}
      ${tile("Signals awaiting verification", k.awaiting, k.overdue ? `<b class="error">${k.overdue} past the deadline</b>` : "None past the deadline", k.overdue ? "warnc" : "")}
      ${tile("Urgent signals waiting", k.urgent_waiting, "Danger signs, admission, under-5 dysentery", k.urgent_waiting ? "warnc" : "")}
      ${tile("Open alerts", k.alerts_open, rsp.median_hours_to_acknowledge != null ? `Median ${num(rsp.median_hours_to_acknowledge, 1)} h to acknowledge` : "No alerts yet", k.alerts_open ? "warnc" : "")}
      ${tile("Reporting completeness", pct(k.completeness), "Wards with Form S or a nil report")}
      ${tile("Onset to report", k.median_onset_to_report_days == null ? "–" : num(k.median_onset_to_report_days, 1) + " days", "Median, verified cases, 90 days")}
    </section>

    <div class="row">
      ${seesQueue ? `<section class="card ${role === "asha" || role === "jphn" ? "grow" : "side"}" aria-label="Verification queue"><p class="lbl">Verification queue</p>
        <h2>Community signals to confirm (${queue.length})</h2>
        <p class="mut">Visit or call, then confirm. Filing Form S for the same person confirms it too. Unchecked signals pass to the JPHN after ${esc(th.verify_hours)} hours (${esc(th.urgent_verify_hours)} if urgent).</p>
        ${queue.map(queueItem).join("") || `<p class="empty">Nothing waiting. Every signal has been checked.</p>`}</section>` : ""}
      <section class="card ${seesQueue && (role === "asha" || role === "jphn") ? "side" : "grow"}" aria-label="Alerts"><p class="lbl">Early warning</p>
        <div class="form-row" style="justify-content:space-between"><h2>Alerts (${openAlerts.length} open)</h2>
          ${can("admin", "coordinator", "mo", "dso") ? `<button type="button" class="btn small" data-act="irun">Check thresholds now</button>` : ""}</div>
        <p class="mut">From verified cases only. Each alert names who acts and what is expected; closing it records what was done.</p>
        ${openAlerts.map(alertItem).join("") || `<p class="empty">No open alerts.</p>`}
        ${closedAlerts.length ? `<details><summary class="small">Closed in the past 30 days (${closedAlerts.length})</summary>${closedAlerts.map(alertItem).join("")}</details>` : ""}
      </section>
    </div>

    <div class="row">
      <section class="card grow" aria-label="Cases and water map"><p class="lbl">One Health view</p>
        <h2>Where the cases are, and what the water shows</h2>
        <p class="mut">Households with IDSP cases in the past 30 days, and water samples tested by NIO and Aquadip© in the same period.</p>
        ${idspMap(ov.map)}</section>
      <section class="card dark side" aria-label="Value of community reporting"><p class="lbl">Why community signals matter</p>
        <h2>Past 90 days</h2>
        <div class="kv">
          <div><span>Verified cases</span><strong>${esc(cm.verified_90d)}</strong></div>
          <div><span>First flagged by the community</span><strong>${pct(cm.share)}</strong></div>
          <div><span>Found only through the community</span><strong>${esc(cm.found_only_through_community)}</strong></div>
          <div><span>Days earlier than Form S (median)</span><strong>${cm.median_lead_days == null ? "–" : num(cm.median_lead_days, 1)}</strong></div>
          <div><span>Signals checked on time</span><strong>${pct(cm.verified_on_time_share)}</strong></div>
          <div><span>Signals that were not cases</span><strong>${esc(cm.not_cases)} of ${esc(cm.signals_checked)}</strong></div>
        </div>
        <p class="mut small">The IDSP form guidelines already include village volunteers' information in Form S. Here every such report is checked by a health worker before it counts.</p></section>
    </div>

    <section class="card" aria-label="Weekly IDSP forms"><div class="form-row" style="justify-content:space-between">
      <div><p class="lbl">Weekly report, IHIP layout</p><h2>Form S: syndromic cases · ${esc(wk.label)}</h2></div>
      ${can(...IDSP_EXPORT) ? `<div class="chips"><button type="button" class="btn small" data-act="idl" data-path="/api/idsp/weekly.csv?week=${esc(S.iweek)}" data-name="idsp-form-s-p-${esc(S.iweek)}.csv">Form S and P (CSV)</button>
        <button type="button" class="btn small" data-act="idl" data-path="/api/idsp/linelist.csv?week=${esc(S.iweek)}" data-name="idsp-line-list-${esc(S.iweek)}.csv">Line list (CSV)</button></div>` : ""}</div>
      <p class="mut">${wk.verified} verified · ${wk.pending} still awaiting verification (not counted) · ${wk.excluded} found not to be cases or duplicates. ${esc(wk.note)}</p>
      <div class="row">
        <div class="grow">${formTable(wk.form_s, "Syndrome (Form S)", true)}</div>
        <div class="side" style="display:flex;flex-direction:column;gap:14px">
          <div><h2 style="font-size:16px">Reporting units</h2><table>${wk.sites.map((s2) => `<tr><td>${esc(s2.label)}<br><span class="mut small">${esc(s2.site)}</span></td><td><span class="status ${stateClass[s2.state] || ""}" style="padding:2px 6px;border-radius:4px">${esc(s2.state)}</span></td><td class="n">${s2.cases}</td></tr>`).join("")}</table></div>
          <div><h2 style="font-size:16px">Form P: presumptive</h2>${formTable(wk.form_p, "Disease (Form P)", false)}</div>
          <div><h2 style="font-size:16px">Form L: laboratory</h2>${wk.form_l.length ? `<table><tr><th>Case</th><th>Test</th><th>Result</th></tr>${wk.form_l.map((l) => `<tr><td>#${l.id}<br><span class="mut small">${esc(l.provisional)}</span></td><td>${esc(l.test)}<br><span class="mut small">${esc(l.sample_id || "")}</span></td><td><b class="${l.result === "positive" ? "error" : ""}">${esc(l.result)}</b></td></tr>`).join("")}</table>` : `<p class="empty">No laboratory results this week.</p>`}</div>
        </div></div>
    </section>

    <div class="row">
      <section class="card grow" aria-label="Trend"><p class="lbl">Trend</p><h2>Verified cases per IDSP week</h2>${idspTrend(ov.trend, ov.groups)}</section>
      <section class="card warm side" aria-label="Productive days lost"><p class="lbl">Economic burden</p><h2>Water-borne illness, past 12 months</h2>
        <div class="outs"><div class="out"><span class="mut small">Verified episodes</span><span class="num">${esc(ov.workdays.episodes)}</span></div>
          <div class="out"><span class="mut small">Workdays lost</span><span class="num">${esc(ov.workdays.work_days)}</span></div>
          <div class="out"><span class="mut small">Days family stayed home</span><span class="num">${esc(ov.workdays.carer_days)}</span></div>
          <div class="out"><span class="mut small">School days missed</span><span class="num">${esc(ov.workdays.school_days)}</span></div></div>
        <p class="mut small">Diarrhoea, dysentery and jaundice. Each episode counted once, however many people reported it.</p>
        <p class="mut small">Alerts in 90 days: ${esc(rsp.alerts_90d)} · closed within 48 hours: ${pct(rsp.closed_within_48h_share)}</p></section>
    </div>

    <section class="card" aria-label="Line list"><div class="form-row" style="justify-content:space-between">
      <div><p class="lbl">Line list</p><h2>Cases first reported in ${esc(wk.label)}</h2></div>
      <label>Show<select data-act="istatus">${[["verified", "Verified"], ["unverified", "Awaiting verification"], ["not_case", "Not a case"], ["unreachable", "Could not be reached"], ["duplicate", "Duplicates"], ["", "All"]].map(([v, l]) => `<option value="${v}" ${v === S.istatus ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
      <p class="mut">${S.user && ["dso", "scientist", "lab"].includes(role) ? "Names are held by the ASHA, JPHN and medical officer." : "Names appear only where the family agreed."}</p>
      ${cases.length ? `<div class="scroll"><table><tr><th>Case</th><th>Household</th><th>Person</th><th>Age, sex</th><th>Form S</th><th>Tier</th><th>Form P / lab</th><th>Onset</th><th>Reported</th><th>Sources</th><th>Status</th>${can("mo", "lab", "admin") ? "<th>Medical officer / lab</th>" : ""}</tr>
        ${cases.map((c) => `<tr><td class="n">#${c.id}${c.urgent ? ' <b class="error">!</b>' : ""}</td><td>${esc(c.hh_id || "–")}<br><span class="mut small">${esc(c.site)}</span></td>
          <td>${c.name ? esc(c.name) : esc(c.person_id || "–")}</td><td>${esc(sexAge(c))}</td><td>${esc(c.syndrome_label)}${c.suspect ? `<br><span class="mut small">${esc(c.suspect)}</span>` : ""}</td>
          <td><span class="pill tier">${esc(c.status === "verified" ? c.tier : "–")}</span></td>
          <td>${esc(c.p_diagnosis || "–")}${c.lab_test ? `<br><span class="small">${esc(c.lab_test)}: <b class="${c.lab_result === "positive" ? "error" : ""}">${esc(c.lab_result)}</b></span>` : ""}</td>
          <td class="nw">${fmtDay(c.onset)}</td><td class="nw">${fmtDay(c.first_reported)}</td><td class="small">${c.sources.map(esc).join("<br>")}</td>
          <td class="small">${esc(c.status_label)}${c.verified_by ? `<br><span class="mut">${esc(c.verified_by)}</span>` : ""}${c.duplicate_of ? `<br><span class="mut">of #${c.duplicate_of}</span>` : ""}</td>
          ${can("mo", "lab", "admin") ? `<td>${caseActions(c)}</td>` : ""}</tr>`).join("")}</table></div>` : `<p class="empty">No cases with this status in this week.</p>`}
    </section>

    <section class="card" aria-label="Alert thresholds"><p class="lbl">Thresholds</p><h2>Alert thresholds agreed with the District Surveillance Officer</h2>
      <p class="mut">Starting values for the pilot. ${can("dso", "admin") ? "Change them here; every change is logged." : "Only the District Surveillance Officer can change them."}</p>
      <form id="th-form" class="thgrid">${meta.thresholds.map((t) => `<label>${esc(t.label)}<input name="${esc(t.key)}" type="number" min="1" step="1" value="${esc(th[t.key])}" ${can("dso", "admin") ? "" : "disabled"}></label>`).join("")}
        ${can("dso", "admin") ? `<button class="btn primary" type="submit">Save thresholds</button>` : ""}</form>
    </section>`;
    const tf = $("#th-form");
    if (tf && can("dso", "admin")) tf.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = Object.fromEntries([...new FormData(tf).entries()].map(([kk, v]) => [kk, Number(v)]));
      try { await api("/api/idsp/thresholds", { method: "POST", json: body }); alertMsg("Thresholds saved."); }
      catch (err) { alertMsg(err.message); }
    });
  }

  // ---------------------------------------------------------------- admin
  async function renderAdmin(rid) {
    const admin = can("admin");
    const [audit, summary, srcs, rforms, wd] = await Promise.all([
      admin ? get("/api/admin/audit?limit=50") : [], get("/api/summary"), get("/api/admin/sources"),
      admin ? get("/api/admin/report-forms") : [], admin ? get("/api/stats/workdays") : null]);
    if (rid !== S.rid) return;
    const roleBoxes = (name, chosen) => Object.entries(ROLE_NAMES).map(([r, l]) => `<label class="check"><input type="checkbox" name="${name}" value="${r}" ${chosen.includes(r) ? "checked" : ""} ${r === "admin" ? "checked disabled" : ""}> ${l}</label>`).join("");
    view().innerHTML = `
    <div id="flash" class="mut" role="status" style="font-weight:600"></div>
    <section class="card" aria-label="Data sources"><p class="lbl">Data sources</p><h2>Where the data comes from</h2>
      <div class="scroll"><table><tr><th>Source</th><th>Brings in</th><th>Key</th><th>Last updated</th><th>Status</th><th></th></tr>
      ${srcs.map((x) => {
        const failing = x.last_error && (!x.last_ok || x.last_attempt > x.last_ok);
        const key = x.needs_key ? (x.key_present ? "Present" : "Missing") : "Not needed";
        return `<tr><td><b>${esc(x.name)}</b><br><span class="mut small">${esc(x.schedule)}</span></td><td>${esc(x.what)}</td>
          <td><span class="status ${x.needs_key ? (x.key_present ? "lv-low" : "lv-watch") : ""}" style="padding:2px 6px;border-radius:4px">${key}</span></td>
          <td>${x.last_ok ? esc(fmtDT(x.last_ok)) : "never"}<br><span class="mut small">${esc(x.coverage || "")}</span></td>
          <td>${failing ? `<span class="error">${esc(x.last_error)}</span>` : x.last_ok ? esc(x.detail || "OK") : `<span class="mut">${x.needs_key && !x.key_present ? "Waiting for a key" : "Not run yet"}</span>`}</td>
          <td>${x.fetch ? `<button type="button" class="btn small" data-act="src-fetch" data-id="${esc(x.key)}">Fetch now</button>` : ""}</td></tr>`;
      }).join("")}</table></div>
      <p class="mut">Keys are kept in the server's settings file, never on this page. This page shows only whether each key is there.</p></section>
    <div class="row">
      <section class="card third"><p class="lbl">Data</p><h2>Run jobs</h2>
        <div class="chips"><button type="button" class="btn" data-act="job" data-path="/api/rules/run">Generate advisories and decisions</button></div>
        <table><tr><th>Form</th><th>Last sync</th><th>Total</th></tr>${summary.sync.map((s) => `<tr><td>${esc(s.form)}</td><td>${esc(s.last_run ? fmtDT(s.last_run) : "never")}</td><td class="n">${esc(s.total)}</td></tr>`).join("") || `<tr><td colspan="3">Not synced yet.</td></tr>`}</table>
        <p class="mut">Sync and weather also run on their own schedule.</p></section>
      ${admin ? `<section class="card third"><p class="lbl">Sites</p><h2>Upload sites.csv</h2>
        <p class="mut">The same file attached to the ODK forms: name, label, site_type, lat, lon. Run tools/publish_sites.py to update the forms on ODK Central.</p>
        <input type="file" accept=".csv" data-act="upload" data-path="/api/import/sites"></section>
      <section class="card third"><p class="lbl">Users</p><h2>Add or update a user</h2>
        <form id="user-form" class="form-row" style="flex-direction:column;align-items:stretch">
          <label>Username<input name="username" required pattern="[a-z0-9._-]{3,60}"></label>
          <label>Full name<input name="full_name" required></label>
          <label>Role<select name="role">${Object.entries(ROLE_NAMES).map(([r, l]) => `<option value="${r}">${r} (${esc(l)})</option>`).join("")}</select></label>
          <label>Sites (codes separated by spaces, or *)<input name="sites" value="*"></label>
          <label>Temporary password (10+ characters)<input name="password" type="password" minlength="10" required autocomplete="new-password"></label>
          <button class="btn primary" type="submit">Save user</button></form>
        <form id="signout-form" class="form-row"><label>Lost or changed phone: sign a user out of every device<input name="username" required placeholder="username, e.g. asha9000010011" autocomplete="off"></label>
          <button class="btn" type="submit">Sign out all devices</button></form>
        <p class="mut small">Saving a user again with a new temporary password also signs them out everywhere.</p></section>` : ""}
    </div>
    ${admin ? `<section class="card" aria-label="Report forms"><p class="lbl">Household report forms</p><h2>Who sees each report form</h2>
      <p class="mut">Ticked roles see that form's reports on the Household reports tab. Names still appear only for roles that care for people (ASHA, doctor, coordinator, admin); ward members never see names.</p>
      <div class="scroll"><table><tr><th>Form</th><th>Who can see the reports</th><th>Phones that can fill it</th><th>Reports</th><th>On</th><th></th></tr>
      ${rforms.map((f) => `<tr data-rf="${esc(f.form_id)}"><td><input name="title" value="${esc(f.title)}" style="min-width:220px"><br><span class="mut small">${esc(f.form_id)}</span></td>
        <td><div class="chips">${roleBoxes("roles", f.visible_roles)}</div></td><td class="small">${esc(f.phone_groups || "–")}</td>
        <td class="n">${f.reports}</td><td><input type="checkbox" name="active" ${f.active ? "checked" : ""} aria-label="Form in use"></td>
        <td><button type="button" class="btn small" data-act="rf-save" data-id="${esc(f.form_id)}">Save</button></td></tr>`).join("")}</table></div>
      <form id="rf-upload" class="card" style="background:#F4F7F7">
        <h2>Add a new report form, or update one</h2>
        <p class="mut">1. <button type="button" class="btn small" data-act="rf-template">Download the template</button> and edit it in Excel: change the title, the form_id (must start with obs_report_) and the questions in the middle. Keep the household, person and "effect on daily life" questions so workdays lost keep adding up.<br>
          2. Choose who sees its reports and which phones can fill it, then publish. The phones get it the next time they refresh their forms.</p>
        <label>Form file (.xlsx)<input type="file" name="file" accept=".xlsx" required></label>
        <p class="mut small" style="margin-top:6px">Who sees the reports</p><div class="chips">${roleBoxes("roles", ["coordinator", "doctor", "asha"])}</div>
        <p class="mut small" style="margin-top:6px">Phones that can fill it</p><div id="pg-box" class="chips"><button type="button" class="btn small" data-act="pg-load">Show phone accounts</button></div>
        <button class="btn primary" type="submit">Publish to the phones</button></form>
      <form id="wage-form" class="form-row"><label>Daily wage used to value lost workdays (₹)<input name="wage" type="number" min="0" step="1" value="${wd && wd.daily_wage_rs != null ? esc(wd.daily_wage_rs) : ""}" placeholder="e.g. a local daily wage"></label>
        <button class="btn" type="submit">Save</button><span class="mut small">Leave empty to show days only.</span></form>
    </section>` : ""}
    ${admin ? `<section class="card"><p class="lbl">Audit log</p><h2>Last 50 requests</h2><div class="scroll"><table><tr><th>Time (UTC)</th><th>User</th><th>Request</th><th>Status</th><th>IP</th></tr>
      ${audit.map((a) => `<tr><td>${esc(a.at)}</td><td>${esc(a.user || "–")}</td><td>${esc(a.method + " " + a.path)}</td><td class="n">${esc(a.status)}</td><td>${esc(a.ip)}</td></tr>`).join("")}</table></div></section>` : ""}`;
    const f = $("#user-form");
    if (f) f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(f).entries());
      try { await api("/api/admin/users", { method: "POST", json: data }); alertMsg(`Saved user ${data.username}.`); f.reset(); }
      catch (err) { alertMsg(err.message); }
    });
    const so = $("#signout-form");
    if (so) so.addEventListener("submit", async (e) => {
      e.preventDefault();
      const u = new FormData(so).get("username").trim();
      if (!u || !window.confirm(`Sign ${u} out on every phone and computer?`)) return;
      try { const r = await api(`/api/admin/users/${encodeURIComponent(u)}/devices/revoke-all`, { method: "POST" }); alertMsg(`${u}: ${r.revoked} device(s) signed out.`); so.reset(); }
      catch (err) { alertMsg(err.message); }
    });
    const up = $("#rf-upload");
    if (up) up.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData();
      fd.append("file", up.querySelector('input[name="file"]').files[0]);
      const roles = [...up.querySelectorAll('input[name="roles"]:checked')].map((x) => x.value).join(" ");
      const users = [...up.querySelectorAll('input[name="pg"]:checked')].map((x) => x.value).join(" ");
      alertMsg("Publishing…");
      try {
        const r = await api(`/api/admin/report-forms?visible_roles=${encodeURIComponent(roles)}&app_users=${encodeURIComponent(users)}`, { method: "POST", body: fd });
        alertMsg(`Published ${r.title}.`); render();
      } catch (err) { alertMsg(err.message); }
    });
    const wf = $("#wage-form");
    if (wf) wf.addEventListener("submit", async (e) => {
      e.preventDefault();
      const v = wf.querySelector('input[name="wage"]').value;
      try { await api("/api/admin/settings/wage", { method: "POST", json: { daily_wage_rs: v === "" ? null : Number(v) } }); alertMsg("Daily wage saved."); }
      catch (err) { alertMsg(err.message); }
    });
  }


  // ---------------------------------------------------------------- households & samples
  const HQ_KINDS = {
    location_pending: "Location pending", ward_review: "Ward review (after ward change)", location_conflict: "Phone and NIO locations differ", unknown_bottle: "Unknown bottle code",
    bottle_reused: "Bottle code reused", nio_unmatched: "NIO records without a household", nio_proposed: "NIO matches to confirm",
    unlinked_casesheet: "Case sheets not linked (30+ days)", bad_code: "Bad codes", gps_poor: "Weak GPS readings", test_requested: "Water test requested",
  };
  const HX_ACTORS = ["admin", "coordinator", "doctor", "asha", "jphn", "mo"];
  const geoNorm = (g) => {
    // Accepts nested (districts[].lsgis[].wards[]) or flat lists. Returns [{code,name,lsgis:[{no,name,wards:[{no,name}]}]}].
    if (!g) return [];
    const ds = g.districts || g.geo_district || (Array.isArray(g) ? g : []);
    const flatL = g.lsgis || g.lsgi || g.geo_lsgi || [], flatW = g.wards || g.geo_ward || [];
    return ds.map((d) => {
      const code = String(d.code || d.district_code || "");
      let ls = d.lsgis || d.lsgi || flatL.filter((l) => String(l.district_code) === code);
      return { code, name: d.name_en || d.name || code, lsgis: ls.map((l) => {
        let ws = l.wards || flatW.filter((w) => (w.lsgi_id != null && w.lsgi_id === l.id) || (w.lsgi_no != null && String(w.lsgi_no) === String(l.lsgi_no) && String(w.district_code || code) === code));
        return { no: String(l.lsgi_no || l.no || ""), name: l.name_en || l.lsgi_name_en || l.name || l.lsgi_no, type: l.lsgi_type || "",
          wards: ws.map((w) => ({ no: String(w.ward_no || w.no || ""), name: w.name_en || w.ward_name_en || w.name || "" })) };
      }) };
    });
  };
  const detailText = (d) => {
    if (d == null || typeof d !== "object") return d == null ? "" : String(d);
    const hidePii = !(S.user && S.user.pii);
    return Object.entries(d).filter(([k]) => !(hidePii && /name|phone|address|landmark|head/i.test(k)))
      .map(([k, v]) => `${k}: ${v !== null && typeof v === "object" ? JSON.stringify(v) : v}`).join("\n");
  };
  const wardRows = (w) => (Array.isArray(w) ? w : (w && (w.wards || w.rows || w.items)) || []);

  async function renderHouseholds(rid) {
    const actor = can(...HX_ACTORS), manager = can("admin", "coordinator");
    const [queues, water] = await Promise.all([
      get("/api/queues").catch((e) => ({ _err: e.message })),
      get("/api/wards/water").catch((e) => ({ _err: e.message })),
    ]);
    if (rid !== S.rid) return;
    const qerr = queues && queues._err;
    const kinds = qerr ? [] : Object.keys(queues).filter((k) => typeof queues[k] === "number");
    kinds.sort((a, b) => (queues[b] > 0) - (queues[a] > 0) || a.localeCompare(b));
    if (!S.hq || !kinds.includes(S.hq)) S.hq = kinds.find((k) => queues[k] > 0) || kinds[0] || null;
    const rows = wardRows(water);
    const werr = water && water._err;
    view().innerHTML = `
    <div id="flash" class="mut" role="status" style="font-weight:600"></div>
    <section class="card" aria-label="Household lookup"><p class="lbl">Household</p><h2>Open a household</h2>
      <form id="hx-lookup" class="form-row"><label>Household code (type, or paste the scanned link)<input id="hx-code" autocomplete="off" autocapitalize="characters" placeholder="KL-07-045-012-0234-4" style="min-width:260px"></label>
        <button class="btn primary" type="submit">Open</button></form>
      <p class="mut small">Opens the phone page for that house. Scan the wall sticker with the phone camera to get there directly.</p></section>
    <section class="card" aria-label="Data-quality queues"><p class="lbl">Data quality</p><h2>Work queues</h2>
      ${qerr ? `<p class="empty">Queues are not available yet (${esc(qerr)}).</p>` : `
      <div class="hx-grid">${kinds.map((k) => `<button type="button" class="hx-q ${queues[k] > 0 ? "has" : ""}" data-act="hq" data-id="${esc(k)}" aria-pressed="${k === S.hq}"><b>${esc(queues[k])}</b><span>${esc(HQ_KINDS[k] || k.replace(/_/g, " "))}</span></button>`).join("") || `<p class="empty">No open issues.</p>`}</div>
      <div id="hq-list"></div>`}
    </section>
    <section class="card" aria-label="Ward water picture"><p class="lbl">Water</p><h2>Ward water picture</h2>
      ${werr ? `<p class="empty">Ward water is not available yet (${esc(werr)}).</p>` : wardWaterTable(rows)}
    </section>
    ${manager ? `<div class="row">
      <section class="card third" aria-label="Bottle batch"><p class="lbl">Batches</p><h2>New bottle batch</h2>
        <p class="mut">Reserves a run of bottle codes (W + year + serial). A code counts as issued only if it is in a batch.</p>
        <form id="hx-bb" class="form-row"><label>How many bottles<input name="count" type="number" min="1" max="100000" required value="300"></label>
          <label>Year (2 digits, optional)<input name="year2" type="number" min="0" max="99" placeholder="26"></label>
          <button class="btn primary" type="submit">Create</button></form>
        <div id="hx-bb-out"></div></section>
      <section class="card third" aria-label="Household batch"><p class="lbl">Batches</p><h2>New household batch</h2>
        <p class="mut">Reserves house numbers in one ward so their QR stickers can be printed.</p>
        <form id="hx-hb" class="form-row" style="flex-direction:column;align-items:stretch"><p class="mut small" id="hx-geo-note">Loading geography…</p>
          <label>District<select name="district" id="hb-d" required></select></label>
          <label>LSGI (panchayat / municipality / corporation)<select name="lsgi_no" id="hb-l" required></select></label>
          <label>Ward<select name="ward_no" id="hb-w" required></select></label>
          <label>First house number (optional)<input name="start_house" type="number" min="1" max="9999"></label>
          <label>How many houses<input name="count" type="number" min="1" max="9999" required value="100"></label>
          <button class="btn primary" type="submit">Create</button></form>
        <div id="hx-hb-out"></div></section>
      <section class="card third" aria-label="Printing"><p class="lbl">Batches</p><h2>Batches made here</h2>
        <div id="hx-batches"><p class="empty">None created in this session.</p></div>
        <p class="mut small">The server keeps the batch record. Print on the machine that has the field pack:<br>
        <code class="hx-code">python -m tools.field_pack bottles FIRST LAST --year 26</code><br>
        <code class="hx-code">python -m tools.stickers kl DISTRICT LSGI WARD FIRST LAST</code></p></section></div>
    <section class="card" aria-label="Imports"><p class="lbl">Imports</p><h2>Upload CSV files</h2>
      <p class="mut">Each file is checked row by row. Rows with problems are listed below and the rest are saved.</p>
      <div class="row">${[["addon", "Add-on questions CSV", "One row per household visit (templates/csv/addon_entry.csv).", "/api/import/addon"],
        ["nio", "NIO app export CSV", "The export from NIO's app. New rows are matched to households by bottle code, household code or place and date.", "/api/import/nio"],
        ["geo", "Geography CSV", "Districts, LSGIs and wards (district_code, lsgi_no, lsgi_type, lsgi_name_en, ward_no, ...).", "/api/geo/upload"]].map(([k, title, help, path]) => `
        <form class="card third hx-imp" data-path="${path}" data-k="${k}" style="background:var(--bg)"><h2>${title}</h2><p class="mut small">${help}</p>
          <input type="file" name="file" accept=".csv,text/csv" required><button class="btn primary" type="submit">Upload</button><div class="hx-res" aria-live="polite"></div></form>`).join("")}</div>
    </section>` : ""}
    ${can("admin", "coordinator", "scientist") ? `<section class="card" aria-label="Download for NIO"><p class="lbl">Sharing with CSIR-NIO</p><h2>Download for NIO</h2>
      <p class="mut">Household surveys collected with MAGICS' combined form, in NIO's own column order. "Sample ID" holds our bottle code; one row per bottle. No names, phone numbers or household codes. Leave the dates empty for everything.</p>
      <form id="hx-nio-dl" class="form-row"><label>From<input name="from" type="date"></label><label>To<input name="to" type="date"></label>
        <button class="btn primary" type="submit" data-fmt="xlsx">Download for NIO (xlsx)</button>
        <button class="btn" type="submit" data-fmt="csv">CSV</button></form></section>` : ""}
    ${actor || manager ? "" : `<p class="mut small">Your role can view queues and ward results but not act on them.</p>`}`;
    if (S.hq && !qerr) loadQueue(S.hq, rid);
    if (manager) loadGeo();
    renderBatchLog();
  }

  function wardWaterTable(rows) {
    if (!rows.length) return `<p class="empty">No ward results yet.</p>`;
    const pick = (r, ...ks) => { for (const k of ks) if (r[k] != null) return r[k]; return null; };
    const out = rows.map((r) => {
      // /api/wards/water rows: {ward_id, district, district_name, lsgi_no, lsgi_name, ward_no, ward_name, period, tested, unsafe, status, updated}
      const label = [pick(r, "lsgi_name", "lsgi_name_en"), pick(r, "ward_no") != null ? "ward " + Number(pick(r, "ward_no")) : "", pick(r, "ward_name", "ward_name_en")].filter(Boolean).join(" · ") || pick(r, "label") || (r.ward_id != null ? "ward id " + r.ward_id : "–");
      const tested = pick(r, "tested", "n", "samples"), unsafe = pick(r, "unsafe", "positive");
      const collecting = r.status === "collecting" || tested == null || unsafe == null;
      return { label, tested, unsafe, collecting, status: r.status, period: pick(r, "period"), updated: pick(r, "updated") };
    });
    const W = 220, H = 14;
    const barSvg = (o) => {
      if (o.collecting) return `<span class="mut small">collecting (fewer than 5 samples)</span>`;
      const f = o.tested ? o.unsafe / o.tested : 0, w = Math.round(f * W);
      const fill = f >= 0.5 ? "#D9642F" : f >= 0.2 ? "#E8B45A" : "#0E7C86";
      return `<svg class="hx-wbar" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(Math.round(f * 100))}% of ${esc(o.tested)} samples unsafe" preserveAspectRatio="none"><rect width="${W}" height="${H}" rx="3" fill="#DCE5E6"></rect><rect width="${Math.max(w, f > 0 ? 3 : 0)}" height="${H}" rx="3" fill="${fill}"></rect></svg>`;
    };
    const pill = (o) => o.collecting ? `<span class="pill">collecting</span>` : o.status ? `<span class="pill ${o.status === "red" ? "red" : o.status === "amber" ? "amber" : "green"}">${esc(o.status)}</span>` : "";
    return `<div class="scroll"><table><tr><th>Ward</th><th>Period</th><th>Tested</th><th>Unsafe</th><th>Share unsafe</th><th></th></tr>
      ${out.map((o) => `<tr><td><b>${esc(o.label)}</b></td><td class="mut small">${esc(o.period || "")}</td><td class="n">${o.collecting ? "–" : esc(o.tested)}</td><td class="n">${o.collecting ? "–" : esc(o.unsafe)}</td><td style="min-width:150px">${barSvg(o)}</td><td>${pill(o)}</td></tr>`).join("")}</table></div>
      <p class="mut small">A ward shows numbers only once at least 5 samples have been tested in the period.</p>`;
  }

  async function loadQueue(kind, rid) {
    const box = $("#hq-list");
    if (!box) return;
    box.innerHTML = `<p class="mut">Loading…</p>`;
    let items;
    try { items = await get("/api/queues/" + encodeURIComponent(kind)); }
    catch (err) { if (rid === S.rid) box.innerHTML = `<p class="error">${esc(err.message)}</p>`; return; }
    if (rid !== S.rid) return;
    items = Array.isArray(items) ? items : (items && items.issues) || [];
    const actor = can(...HX_ACTORS);
    if (!items.length) { box.innerHTML = `<p class="empty">Nothing open in this queue.</p>`; return; }
    const hhDisp = (c) => { const m = /^KL(\d{2})(\d{3})(\d{3})(\d{4})(\d)$/.exec(String(c || "")); return m ? "KL-" + m.slice(1).join("-") : String(c || ""); };
    box.innerHTML = `<div class="scroll"><table><tr><th>Item and action</th><th>Detail</th><th>Opened</th></tr>${items.map((i) => {
      const d = i.detail || {};
      const hh = d.hh_id || d.proposed_hh_id || (/^(KL|[A-Z]{2,5}-)/.test(String(i.ref || "")) ? i.ref : "");
      const proposal = kind === "nio_proposed" || i.kind === "nio_proposed";
      const nioFree = kind === "nio_unmatched" || i.kind === "nio_unmatched";
      const dist = d.distance_m != null ? `${Math.round(d.distance_m)} m` : d.distance != null ? `${Math.round(d.distance)} m` : "";
      const when = d.date || d.collected_at || d.nio_date || "";
      const summary = proposal ? `<b>${esc(i.ref || "")}</b> → <span class="hx-code">${esc(hh ? hhDisp(hh) : "?")}</span><br><span class="mut">${dist ? "Distance " + esc(dist) : ""}${dist && when ? " · " : ""}${when ? "Date " + esc(String(when).slice(0, 16).replace("T", " ")) : ""}${(d.match_score ?? d.score) != null ? " · score " + esc(d.match_score ?? d.score) : ""}${d.reason || d.match_reason ? " · " + esc(d.reason || d.match_reason) : ""}</span>` : `<b class="hx-code">${esc(i.display || hhDisp(i.ref))}</b>`;
      const extra = detailText(Object.fromEntries(Object.entries(d).filter(([k, v]) => v != null && !(proposal && ["nio_id", "match_status", "matched_hh_id", "hh_id", "match_score", "match_reason", "distance_m", "date"].includes(k)))));
      const link = hh ? ` <a class="btn small" href="/staff/hh/${encodeURIComponent(String(hh).replace(/-/g, ""))}" style="text-decoration:none;display:inline-flex;align-items:center">Open house</a>` : "";
      // actions sit in the first cell so they stay on screen on a phone (the table scrolls sideways)
      return `<tr><td>${summary}<div class="hx-acts">${link}${actor ? (proposal ? `<button type="button" class="btn small ok" data-act="hq-do" data-id="${esc(i.id)}" data-do="confirm_match" data-hh="${esc(hh || "")}">Confirm match</button> <button type="button" class="btn small" data-act="hq-do" data-id="${esc(i.id)}" data-do="reject_match">Reject</button> ` : nioFree ? `<button type="button" class="btn small ok" data-act="hq-do" data-id="${esc(i.id)}" data-do="confirm_match" data-hh="">Match to household</button> <button type="button" class="btn small" data-act="hq-do" data-id="${esc(i.id)}" data-do="dismiss">Dismiss</button>` : `<button type="button" class="btn small" data-act="hq-do" data-id="${esc(i.id)}" data-do="resolve">Resolve</button> <button type="button" class="btn small" data-act="hq-do" data-id="${esc(i.id)}" data-do="dismiss">Dismiss</button>`) : ""}</div></td>
        <td>${extra ? `<pre class="hx-pre">${esc(extra)}</pre>` : ""}</td><td class="mut small nw">${esc(i.created_at ? fmtDT(i.created_at) : "")}</td></tr>`;
    }).join("")}</table></div>`;
  }

  async function loadGeo() {
    const note = $("#hx-geo-note");
    try {
      const geo = geoNorm(await get("/api/geo"));
      S.cache.geo = geo;
      if (!geo.length) throw new Error("No geography loaded. Upload the geography CSV below.");
      const d = $("#hb-d");
      d.innerHTML = `<option value="">Choose…</option>` + geo.map((x) => `<option value="${esc(x.code)}">${esc(x.code)} · ${esc(x.name)}</option>`).join("");
      if (note) note.hidden = true;
      fillLsgi();
    } catch (err) { if (note) note.textContent = err.message; }
  }
  function fillLsgi() {
    const geo = S.cache.geo || [], d = geo.find((x) => x.code === $("#hb-d").value);
    $("#hb-l").innerHTML = `<option value="">Choose…</option>` + (d ? d.lsgis.map((l) => `<option value="${esc(l.no)}">${esc(l.no)} · ${esc(l.name)}${l.type ? " (" + esc(l.type) + ")" : ""}</option>`).join("") : "");
    fillWard();
  }
  function fillWard() {
    const geo = S.cache.geo || [], d = geo.find((x) => x.code === $("#hb-d").value);
    const l = d && d.lsgis.find((x) => x.no === $("#hb-l").value);
    $("#hb-w").innerHTML = `<option value="">Choose…</option>` + (l ? l.wards.map((w) => `<option value="${esc(w.no)}">${esc(w.no)}${w.name ? " · " + esc(w.name) : ""}</option>`).join("") : "");
  }
  function renderBatchLog() {
    const box = $("#hx-batches");
    if (!box || !S.hxLast || !S.hxLast.length) return;
    box.innerHTML = `<table><tr><th>Kind</th><th>Batch</th><th>Range</th></tr>${S.hxLast.map((b) => `<tr><td>${esc(b.kind)}</td><td class="n">${esc(b.id)}</td><td class="hx-code">${esc(b.range)}</td></tr>`).join("")}</table>`;
  }
  function importResult(r) {
    const counts = Object.entries(r).filter(([, v]) => typeof v === "number").map(([k, v]) => `<span class="pill">${esc(k)}: ${esc(v)}</span>`).join(" ");
    const errs = Array.isArray(r.errors) ? r.errors : [];
    return `<div class="chips">${counts}</div>${errs.length ? `<p class="error">${errs.length} row problem(s):</p><div class="scroll"><table class="hx-errs"><tr><th>Row</th><th>Field</th><th>Problem</th></tr>${errs.slice(0, 200).map((e) => `<tr><td class="n">${esc(e.row)}</td><td>${esc(e.field || "")}</td><td>${esc(e.message || "")}</td></tr>`).join("")}</table></div>${errs.length > 200 ? `<p class="mut small">Showing the first 200.</p>` : ""}` : `<p class="mut small">No row problems.</p>`}`;
  }

  view().addEventListener("submit", async (e) => {
    const f = e.target;
    if (f.id === "hx-lookup") {
      e.preventDefault();
      let c = $("#hx-code").value.trim();
      if (c.includes("/h/")) c = c.split("/h/").pop().split("?")[0];
      c = c.replace(/[\s_/.]/g, "").toUpperCase();
      if (/^KL[-\d]+$/.test(c)) c = c.replace(/-/g, "");
      if (c) location.href = "/staff/hh/" + encodeURIComponent(c);
    } else if (f.id === "hx-bb") {
      e.preventDefault();
      const out = $("#hx-bb-out"), body = { count: Number(f.count.value) };
      if (f.year2.value !== "") body.year2 = Number(f.year2.value);
      out.innerHTML = `<p class="mut">Creating…</p>`;
      try {
        const r = await api("/api/bottles/batches", { method: "POST", json: body });
        const ser = (v) => { const m = /^W?\d{2}-?(\d{6})-?\d$/i.exec(String(v).replace(/\s/g, "")); return m ? Number(m[1]) : Number(v); };
        const a = ser(r.first), z = ser(r.last), yr = body.year2 != null ? body.year2 : (/^W?(\d{2})/i.exec(String(r.first)) || [])[1] || 26;
        const shownB = r.first_display && r.last_display ? `${r.first_display} to ${r.last_display}` : `${r.first} to ${r.last}`;
        S.hxLast = [{ kind: "bottles", id: r.batch_id, range: shownB }].concat(S.hxLast || []);
        out.innerHTML = `<p class="good-t" style="color:var(--teal-d);font-weight:600">Batch ${esc(r.batch_id)}: ${esc(shownB)}</p>${isFinite(a) && isFinite(z) ? `<p class="mut small">Print with:<br><code class="hx-code">python -m tools.field_pack bottles ${a} ${z} --year ${Number(yr)}</code></p>` : ""}`;
        renderBatchLog();
      } catch (err) { out.innerHTML = `<p class="error">${esc(err.message)}</p>`; }
    } else if (f.id === "hx-hb") {
      e.preventDefault();
      const out = $("#hx-hb-out");
      const body = { district: f.district.value, lsgi_no: f.lsgi_no.value, ward_no: f.ward_no.value, count: Number(f.count.value) };
      if (f.start_house.value !== "") body.start_house = Number(f.start_house.value);
      out.innerHTML = `<p class="mut">Creating…</p>`;
      try {
        const r = await api("/api/households/batches", { method: "POST", json: body });
        const range = r.first && r.last ? `${r.first} to ${r.last}` : `houses ${r.start_house || "?"} to ${r.end_house || "?"}`;
        S.hxLast = [{ kind: "households", id: r.batch_id || r.id, range: r.first_display && r.last_display ? `${r.first_display} to ${r.last_display}` : range }].concat(S.hxLast || []);
        const shown = r.first_display && r.last_display ? `${r.first_display} to ${r.last_display}` : range;
        out.innerHTML = `<p style="color:var(--teal-d);font-weight:600">Batch ${esc(r.batch_id || r.id || "")}: ${esc(shown)}</p>${r.district && r.start_house ? `<p class="mut small">Print the QR stickers with:<br><code class="hx-code">python -m tools.stickers kl ${esc(r.district)} ${esc(r.lsgi_no)} ${esc(r.ward_no)} ${esc(r.start_house)} ${esc(r.end_house)}</code></p>` : ""}`;
        renderBatchLog();
      } catch (err) { out.innerHTML = `<p class="error">${esc(err.message)}</p>`; }
    } else if (f.id === "hx-nio-dl") {
      e.preventDefault();
      const fmt = (e.submitter && e.submitter.dataset.fmt) || "xlsx";
      const qsd = ["from", "to"].filter((k) => f[k].value).map((k) => `${k}=${encodeURIComponent(f[k].value)}`).join("&");
      if (f.from.value && f.to.value && f.from.value > f.to.value) { alertMsg("The start date is after the end date."); return; }
      await download(`/api/export/nio-format.${fmt}${qsd ? "?" + qsd : ""}`,
        `nio-format${f.from.value ? "_" + f.from.value : ""}${f.to.value ? "_" + f.to.value : ""}.${fmt}`);
    } else if (f.classList.contains("hx-imp")) {
      e.preventDefault();
      const res = f.querySelector(".hx-res"), file = f.querySelector("input[type=file]").files[0];
      if (!file) return;
      const fd = new FormData(); fd.append("file", file);
      res.innerHTML = `<p class="mut">Uploading…</p>`;
      try { res.innerHTML = importResult(await api(f.dataset.path, { method: "POST", body: fd })); f.querySelector("input[type=file]").value = ""; }
      catch (err) { res.innerHTML = `<p class="error">${esc(err.message)}</p>`; }
    }
  });
  view().addEventListener("change", (e) => {
    if (e.target.id === "hb-d") fillLsgi();
    else if (e.target.id === "hb-l") fillWard();
  });

  // ---------------------------------------------------------------- events
  view().addEventListener("click", async (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const act = b.dataset.act, id = b.dataset.id;
    try {
      if (act === "layer") { S.layer = id; render(); }
      else if (act === "hq") {
        S.hq = id;
        document.querySelectorAll('[data-act="hq"]').forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.id === id)));
        loadQueue(id, S.rid);
      }
      else if (act === "hq-do") {
        const action = b.dataset.do, body = { action };
        let hh = b.dataset.hh;
        if (action === "confirm_match" && !hh) { hh = window.prompt("Which household code does this record belong to?"); if (!hh) return; }
        if (hh && action === "confirm_match") {
          hh = hh.trim().toUpperCase();
          if (hh.includes("/H/")) hh = hh.split("/H/").pop().split("?")[0];
          body.hh_id = /^KL[\s\d-]+$/.test(hh) ? hh.replace(/[\s-]/g, "") : hh.replace(/\s/g, "");   // legacy CVB-014 keeps its hyphen
        }
        b.disabled = true;
        await api(`/api/queues/${id}`, { method: "POST", json: body });
        await render(); alertMsg(`Issue ${id}: ${action.replace("_", " ")} done.`);
      }
      else if (act === "site") { S.site = id; render(); }
      else if (act === "query") {
        S.query = id;
        document.querySelectorAll('[data-act="query"]').forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.id === id)));
        runQuery(id);
      }
      else if (act === "decide") { await api(`/api/decisions/${id}`, { method: "POST", json: { status: b.dataset.status } }); render(); }
      else if (act === "adv") { await api(`/api/advisories/${id}`, { method: "POST", json: { status: b.dataset.status } }); render(); }
      else if (act === "sendlist") { await download("/api/advisories/send-list.csv", "send-list.csv"); }
      else if (act === "rf-template") { await download("/api/admin/report-form-template", "report_form_template.xlsx"); }
      else if (act === "src-fetch") {
        b.disabled = true; alertMsg("Fetching…");
        const r = await api(`/api/admin/sources/${encodeURIComponent(id)}/fetch`, { method: "POST" });
        await render(); alertMsg((r.ok ? "Done: " : "Not fetched: ") + r.result);
      }
      else if (act === "rf-save") {
        const row = document.querySelector(`tr[data-rf="${CSS.escape(id)}"]`);
        const body = { title: row.querySelector('input[name="title"]').value,
          visible_roles: [...row.querySelectorAll('input[name="roles"]:checked')].map((x) => x.value),
          active: row.querySelector('input[name="active"]').checked };
        await api(`/api/admin/report-forms/${encodeURIComponent(id)}`, { method: "POST", json: body });
        alertMsg("Saved.");
      }
      else if (act === "pg-load") {
        const users = await api("/api/admin/phone-groups");
        $("#pg-box").innerHTML = users.map((u) => `<label class="check"><input type="checkbox" name="pg" value="${u.id}"> ${esc(u.name)}</label>`).join("") || "No phone accounts found.";
      }
      else if (act === "export") { await download(`/api/export/${S.dataset}.csv`, `observatory-${S.dataset}.csv`); }
      else if (act === "iweek") { S.iweek = shiftWeek(S.iweek, Number(b.dataset.dir)); render(); }
      else if (act === "iverify") {
        const body = { outcome: b.dataset.outcome, note: ($("#vn-" + id) || {}).value || null };
        if (body.outcome === "duplicate") {
          const other = window.prompt("This signal repeats which case? Enter its case number.");
          if (!other) return;
          body.duplicate_of = Number(String(other).replace(/[^0-9]/g, ""));
        }
        b.disabled = true;
        await api(`/api/idsp/cases/${id}/verify`, { method: "POST", json: body });
        await render(); alertMsg(`Case ${id}: ${body.outcome.replace("_", " ")}.`);
      }
      else if (act === "ialert") {
        const note = ($("#an-" + id) || {}).value || null;
        b.disabled = true;
        await api(`/api/idsp/alerts/${id}`, { method: "POST", json: { action: b.dataset.action, note } });
        await render(); alertMsg(b.dataset.action === "close" ? "Alert closed." : "Alert acknowledged.");
      }
      else if (act === "irun") {
        b.disabled = true; alertMsg("Checking…");
        const r = await api(withQs("/api/idsp/run"), { method: "POST" });
        await render(); alertMsg(`Checked: ${r.alerts_created} new alert(s).`);
      }
      else if (act === "idl") { await download(b.dataset.path, b.dataset.name); }
      else if (act === "ip") {
        const v = $("#ip-" + id).value;
        if (!v) { alertMsg("Choose a Form P disease first."); return; }
        await api(`/api/idsp/cases/${id}/presumptive`, { method: "POST", json: { diagnosis: v } });
        await render(); alertMsg(`Case ${id}: Form P saved.`);
      }
      else if (act === "il") {
        const body = { test: $("#lt-" + id).value, result: $("#lr-" + id).value, sample_id: $("#ls-" + id).value || null,
          sample_on: $("#ld-" + id).value || null };
        await api(`/api/idsp/cases/${id}/lab`, { method: "POST", json: body });
        await render(); alertMsg(`Case ${id}: laboratory result saved.`);
      }
      else if (act === "job") {
        b.disabled = true; alertMsg("Working…");
        const r = await api(withQs(b.dataset.path), { method: "POST" });
        alertMsg("Done: " + JSON.stringify(r)); b.disabled = false;
      }
    } catch (err) { b.disabled = false; alertMsg(err.message); }
  });
  view().addEventListener("change", async (e) => {
    const t = e.target;
    if (t.dataset.act === "task") { S.done[t.dataset.id] = t.checked; }
    else if (t.dataset.act === "dataset") { S.dataset = t.value; render(); }
    else if (t.dataset.act === "sitetype") { S.siteType = t.value; render(); }
    else if (t.dataset.act === "rform") { S.rform = t.value; render(); }
    else if (t.dataset.act === "rdays") { S.rdays = Number(t.value); render(); }
    else if (t.dataset.act === "wyear") { S.wyear = t.value; render(); }
    else if (t.dataset.act === "istatus") { S.istatus = t.value; render(); }
    else if (t.dataset.act === "upload" && t.files.length) {
      const fd = new FormData();
      fd.append("file", t.files[0]);
      try { const r = await api(t.dataset.path, { method: "POST", body: fd }); alertMsg("Uploaded: " + JSON.stringify(r)); }
      catch (err) { alertMsg(err.message); }
      t.value = "";
    }
  });
  view().addEventListener("input", (e) => {
    const k = e.target.dataset.scen;
    if (!k) return;
    S.scen[k] = Number(e.target.value);
    const lab = { rain_mm: "#v-rain", tide_m: "#v-tide", temp_c: "#v-temp", rh: "#v-rh" }[k];
    $(lab).textContent = k === "tide_m" ? S.scen[k].toFixed(1) : S.scen[k];
    clearTimeout(scenTimer);
    scenTimer = setTimeout(updateScenario, 200);
  });

  // ---------------------------------------------------------------- boot
  fetch("/api/health").then((r) => r.json()).then((h) => { if (h.demo) $("#demo-banner").hidden = false; }).catch(() => {});
  (async function boot() {
    await (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null);
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { S.token = null; }
    if (!S.token) return showLogin();
    try { await start(); } catch (e) { showLogin(); }
  })();
})();
