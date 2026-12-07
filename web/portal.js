/* Stakeholder portals: one page, role-routed sections (docs/PORTALS.md). Every number comes from the brain API or an
   existing module endpoint, which check the role again. Preset views name observation codes, but each degrades to a
   "not available" note when the role cannot see a code or it is not collected; the explorer builds everything from
   the catalog. No libraries, no inline scripts. */
(function () {
  "use strict";
  const OX = window.ObsExplorer;
  const h = OX.h;
  const $ = (s) => document.querySelector(s);
  const S = { token: null, me: null, gate: null, cat: null, name: null, explorer: null };
  const today = () => new Date().toISOString().slice(0, 10);
  const daysAgo = (n) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);

  // ------------------------------------------------------------------ shell
  function flash(msg, bad) {
    const f = $("#flash"); f.textContent = msg; f.className = "pt-flash " + (msg ? (bad ? "bad" : "good") : "");
    if (msg) setTimeout(() => { if (f.textContent === msg) { f.textContent = ""; f.className = "pt-flash"; } }, 7000);
  }
  function showLogin() { $("#login").hidden = false; $("#app").hidden = true; $("#u").focus(); }
  function logout() { S.token = null; try { sessionStorage.removeItem("obs_token"); } catch (e) { /* */ } showLogin(); }
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#login-error").textContent = "";
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("#u").value, password: $("#p").value }) });
      const body = await r.json();
      if (!r.ok) throw new Error(body.detail || "Sign-in failed");
      S.token = body.token;
      try { sessionStorage.setItem("obs_token", body.token); } catch (err) { /* */ }
      $("#p").value = "";
      await start();
    } catch (err) { $("#login-error").textContent = err.message; }
  });
  const api = (p, o) => OX.api(p, o);

  function card(title, ml, opts) {
    opts = opts || {};
    const body = h("div", { class: "pt-body" });
    const head = h("header", null, h("div", null, h("h3", null, title), ml ? h("span", { class: "ml-t", lang: "ml" }, ml) : null), opts.actions || null);
    const el = h("section", { class: "pt-card" + (opts.wide ? " wide" : "") + (opts.cls ? " " + opts.cls : ""), "aria-label": title }, head, opts.intro ? h("p", { class: "ox-note" }, opts.intro) : null, body);
    el.body = body;
    return el;
  }
  function section(title, ml, ...kids) {
    return [h("div", { class: "pt-sec-h" }, h("h2", null, title), ml ? h("span", { class: "ml-t", lang: "ml" }, ml) : null), ...kids];
  }
  /** A card that runs one preset view; "Open in explorer" copies its spec into the page's explorer. */
  function presetCard(p, opts) {
    const c = card(p.title, p.ml, Object.assign({ intro: p.intro }, opts || {}, {
      actions: S.explorerAllowed ? h("button", { type: "button", class: "btn small", onclick: () => openInExplorer(p) }, "Open in explorer") : null }));
    OX.runPreset(c.body, p, S.cat);
    return c;
  }
  function openInExplorer(p) {
    if (!S.explorer) return;
    const ad = OX.adapt(S.cat, p.spec);
    S.explorer.setState(OX.specToState(ad.spec, { chart: p.chart && p.chart !== "band" ? p.chart : "auto" }));
  }
  function explorerCard(title) {
    const c = card(title || "Explorer: ask your own question", "സ്വന്തം ചോദ്യം ചോദിക്കുക", { wide: true, cls: "pt-explorer",
      intro: "Pick measures, group-bys, filters and a cohort. Everything here comes from the catalog for your role; the link in the address bar reproduces the view." });
    S.explorer = OX.Explorer(c.body, S.cat, { hashKey: "x", csvName: "observatory-" + S.name, state: DEFAULT_X[S.name] });
    return c;
  }
  function kpis(items) {
    return h("div", { class: "pt-kpis" }, items.map((k) => h("div", { class: "pt-kpi" + (k.warn ? " warn" : "") }, h("span", null, k.label), h("b", null, k.value == null ? "–" : String(k.value)), k.note ? h("span", null, k.note) : null)));
  }
  function table(cols, rows) {
    return h("div", { class: "pt-scroll" }, h("table", { class: "pt-table" },
      h("thead", null, h("tr", null, cols.map((c) => h("th", { scope: "col", class: c.n ? "n" : null }, c.label)))),
      h("tbody", null, rows.map((r) => h("tr", null, cols.map((c) => { const v = c.get(r); return h("td", { class: c.n ? "n" : null }, v == null ? "–" : v); }))))));
  }
  const lvl = (l) => h("span", { class: "lvl " + (l || "none") }, l || "no data");
  async function safe(el, fn) {
    try { await fn(); } catch (e) { el.replaceChildren(h("p", { class: e.status === 403 ? "empty" : "error" }, e.status === 403 ? "Not available for your role." : e.message)); }
  }
  async function openHtml(path) {
    const r = await fetch(path, { headers: { Authorization: "Bearer " + S.token } });
    if (!r.ok) { flash("Could not open the report.", true); return; }
    const url = URL.createObjectURL(await r.blob());
    window.open(url, "_blank", "noopener");
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  async function downloadFile(path, name) {
    const r = await fetch(path, { headers: { Authorization: "Bearer " + S.token } });
    if (!r.ok) { let m = "Download failed."; try { m = (await r.json()).detail || m; } catch (e) { /* */ } flash(m, true); return; }
    const url = URL.createObjectURL(await r.blob());
    const a = h("a", { href: url, download: name }); document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  // Explorer starting views per portal (used only when the codes exist for the role; otherwise the explorer picks one).
  const DEFAULT_X = {
    magics: { measures: [{ code: "water.unsafe", agg: "share_true", latest: true }, { code: "hh.registered", agg: "count_entities" }], group_by: ["area"] },
    health: { measures: [{ code: "idsp.case", agg: "count_entities" }], group_by: ["area", "month"] },
    dso: { measures: [{ code: "idsp.case", agg: "count_entities" }], group_by: ["area", "month"] },
    nio: { measures: [{ code: "water.unsafe", agg: "share_true" }], group_by: ["area"] },
  };
  Object.keys(DEFAULT_X).forEach((k) => { const st = DEFAULT_X[k]; DEFAULT_X[k] = null; Object.defineProperty(DEFAULT_X, k, { enumerable: true, get: () => {
    const ok = S.cat && st.measures.every((m) => OX.codeDef(S.cat, m.code)); return ok ? st : null; } }); });

  // ------------------------------------------------------------------ shared preset views
  const P = {
    coverage: { id: "water-coverage", title: "Water clinic coverage by area", ml: "വാർഡ് തിരിച്ചുള്ള ജല പരിശോധന",
      spec: { measures: [{ code: "hh.registered", agg: "count_entities" }, { code: "hh.located", agg: "share_true", optional: true },
        { code: "water.sampled", agg: "count_entities", optional: true }, { code: "water.unsafe", agg: "share_true", latest_per_entity: true, optional: true }], group_by: ["area"] },
      measure: "water.unsafe:share_true", total: true, intro: "Households on record, share with a GPS location, households/sources sampled and the share whose latest result is unsafe." },
    wbBand: null,
    clinical: (dim) => ({ id: "camp-findings-" + dim, title: "Camp clinical findings by " + ({ area: "area", age_band: "age band", sex: "sex" }[dim]), ml: "ക്യാമ്പിലെ കണ്ടെത്തലുകൾ",
      spec: { measures: [
        { code: "camp.bp_high", agg: "share_true", optional: true },
        { code: "camp.dx_htn", agg: "share_true", optional: true },
        { code: "camp.glucose", agg: "share_true", op: "ge", value: 200, optional: true },
        { code: "camp.dx_dm", agg: "share_true", optional: true },
        { code: "camp.cataract", agg: "share_true", op: "nin", value: ["none"], optional: true },
        { code: "camp.falls_12m", agg: "share_true", op: "ge", value: 2, optional: true },
        { code: "camp.fall_risk", agg: "share_true", op: "eq", value: "high", optional: true },
        { code: "camp.minicog", agg: "share_true", op: "le", value: 2, optional: true },
        { code: "camp.cognitive_concern", agg: "share_true", optional: true }], group_by: [dim] },
      chart: "table", showTable: true,
      intro: "Share of people screened: BP ≥ 140/90, random sugar ≥ 200 mg/dL, cataract, 2+ falls in 12 months, Mini-Cog ≤ 2 (positive screen). Doctor diagnoses shown where recorded." }),
    riskBands: { id: "hh-risk-bands", title: "Household risk distribution", ml: "വീടുകളുടെ അപകടസാധ്യത",
      spec: { measures: [{ code: "model.hh_risk_band", agg: "count_entities" }], group_by: ["value"] }, chart: "bar", order: ["low", "medium", "high"], labels: { "model.hh_risk_band:count_entities": "Households" },
      intro: "Additive, fully visible score (unsafe water, no toilet, flooding, under-5s, 60+, recent water-borne illness). A low band with little data is not reassurance." },
    riskHighByArea: { id: "hh-risk-high", title: "Share of households in the high band, by area", ml: "ഉയർന്ന അപകടസാധ്യതയുള്ള വീടുകൾ",
      spec: { measures: [{ code: "model.hh_risk_high", agg: "share_true" }, { code: "model.hh_risk_score", agg: "mean", optional: true }], group_by: ["area"] }, chart: "bar" },
  };

  /** Programmes (docs/PROGRAMMES.md): one preset card per programme the role may open, built from the indicators
      in its definition file (brain codes prog.<key>.* or, for wrapper views like IDSP, the module's own codes). */
  function programmesSection(only) {
    const grid = h("div", { class: "pt-grid" }, h("p", { class: "empty" }, "Loading programmes…"));
    api("/api/programmes").then((d) => {
      const progs = d.programmes.filter((p) => (p.indicators || []).length && (!only || only.includes(p.key)));
      if (!progs.length) { grid.replaceChildren(h("p", { class: "empty" }, "No programmes for your role yet.")); return; }
      grid.replaceChildren(...progs.map((p) => {
        const labels = {};
        const measures = p.indicators.map((i) => { labels[i.key] = i.label_en; return Object.assign({}, i.measure, { as: i.key, optional: true }); });
        return presetCard({ id: "programme-" + p.key, title: (p.short_en || p.name_en) + (p.status === "draft" ? " (draft)" : ""), ml: p.name_ml,
          spec: { measures, group_by: ["area"] }, chart: "table", showTable: true, total: false, labels,
          intro: (p.portal && p.portal.name ? "Government portal: " + p.portal.name + ". " : "") + "Manage candidates, enrolments, tasks and exports on the Programmes page." }, { wide: true });
      }), h("div", { class: "pt-links" }, h("a", { class: "btn", href: "/programmes" }, "Open the Programmes page")));
    }).catch((e) => grid.replaceChildren(h("p", { class: e.status === 403 ? "empty" : "error" }, e.status === 403 ? "Not available for your role." : e.message)));
    return grid;
  }

  /** Expected vs observed water-borne episodes for one unit at a time, with the 95% interval and exceedances. */
  function wbCard() {
    const c = card("Water-borne illness: expected vs observed", "പ്രതീക്ഷിച്ചതും കണ്ടതും", { wide: true,
      intro: "Ward-week baseline (Poisson / negative-binomial GLM with season and last week's rain). Dots above the band are exceedances. Choose a unit; units are wards, or project sites for records without a ward." });
    const spec = { measures: [{ code: "model.wb_expected", agg: "sum" }, { code: "model.wb_lower95", agg: "sum" }, { code: "model.wb_upper95", agg: "sum" },
      { code: "model.wb_observed", agg: "sum" }, { code: "model.wb_exceed", agg: "count", op: "true", optional: true }], group_by: ["area", "week"] };
    const ad = OX.adapt(S.cat, spec);
    if (!ad.ok || ad.empty) { c.body.append(h("p", { class: "empty" }, ad.ok ? "The model has not run yet." : "Model outputs are for the MO, DSO and scientists.")); return c; }
    c.body.append(h("p", { class: "ox-muted" }, "Loading…"));
    OX.query(ad.spec, S.cat).then((res) => {
      const units = new Map();
      res.rows.forEach((r) => { const u = units.get(r.area) || { key: r.area, label: r.area_label || "Project area", ex: 0, obs: 0 }; u.ex += r["model.wb_exceed:count"] || 0; u.obs += r["model.wb_observed:sum"] || 0; units.set(r.area, u); });
      const list = [...units.values()].sort((a, b) => b.ex - a.ex || b.obs - a.obs);
      const out = h("div");
      const sel = h("select", { id: "wb-unit", onchange: () => draw(sel.value) }, list.map((u) => h("option", { value: u.key }, u.label + (u.ex ? " · " + u.ex + " exceedance" + (u.ex > 1 ? "s" : "") : ""))));
      const exRows = res.rows.filter((r) => (r["model.wb_exceed:count"] || 0) > 0).sort((a, b) => (a.week < b.week ? 1 : -1));
      c.body.replaceChildren(h("div", { class: "pt-inline" }, h("label", { for: "wb-unit" }, "Unit", sel)), out,
        h("details", { class: "ox-details" }, h("summary", null, "Exceedances (" + exRows.length + ")"),
          exRows.length ? table([{ label: "Unit", get: (r) => r.area_label || "Project area" }, { label: "Week", get: (r) => r.week },
            { label: "Observed", n: true, get: (r) => (OX.isSup(r, "model.wb_observed:sum") ? "<5" : OX.fmtNum(r["model.wb_observed:sum"], 0)) },
            { label: "Upper 95%", n: true, get: (r) => OX.fmtNum(r["model.wb_upper95:sum"], 1) }, { label: "Expected", n: true, get: (r) => OX.fmtNum(r["model.wb_expected:sum"], 1) }], exRows)
            : h("p", { class: "empty" }, "No week above the interval.")));
      function draw(key) {
        const rows = res.rows.filter((r) => r.area === key).map((r) => { const x = Object.assign({}, r); delete x.area; delete x.area_label; return x; });
        OX.renderResult(out, { rows, meta: Object.assign({}, res.meta, { group_by: ["week"] }) }, S.cat, {
          band: { line: "model.wb_expected:sum", lo: "model.wb_lower95:sum", hi: "model.wb_upper95:sum", points: "model.wb_observed:sum", flag: "model.wb_exceed:count" },
          showTable: "details", csvName: "wb-expected-observed" });
      }
      if (list.length) draw(list[0].key); else out.append(h("p", { class: "empty" }, "No model output yet."));
    }).catch((e) => c.body.replaceChildren(h("p", { class: "error" }, e.message)));
    return c;
  }

  /** Datasets (create / mapping / upload with dry run) and, for key managers, API keys and the brain audit. */
  function datasetsCard() {
    const c = card("External datasets", "പുറമെ നിന്നുള്ള ഡാറ്റ", { wide: true,
      intro: "Save a column → code mapping, then upload CSV/XLSX (check first with a dry run). Name, phone, address and ID columns are refused; unmapped columns are ignored." });
    safe(c.body, async () => {
      const d = await api("/api/brain/datasets");
      const listBox = h("div");
      const draw = (ds) => listBox.replaceChildren(ds.length ? table([{ label: "Key", get: (r) => r.key }, { label: "Label", get: (r) => r.label_en },
        { label: "Entity", get: (r) => r.entity_type }, { label: "Codes", get: (r) => r.codes.join(", ") }, { label: "Upload columns", get: (r) => r.upload_columns.join(", ") },
        { label: "Active", get: (r) => (r.active ? "yes" : "retired") }], ds) : h("p", { class: "empty" }, "No external datasets yet."));
      draw(d.datasets);
      // create
      const cols = [{ column: "", code: "", type: "num", unit: "", label_en: "" }];
      const colBox = h("div", { class: "ox-form" });
      const drawCols = () => colBox.replaceChildren(...cols.map((col, i) => h("div", { class: "pt-inline" },
        ...[["column", "File column"], ["code", "Code (a-z0-9_)"], ["unit", "Unit"], ["label_en", "Label (English)"]].map(([k, l]) => h("label", null, l, h("input", { value: col[k], "aria-label": l + " " + (i + 1), onchange: (e) => { col[k] = e.target.value; } }))),
        h("label", null, "Type", h("select", { onchange: (e) => { col.type = e.target.value; } }, (d.value_types || ["num", "bool", "text"]).map((t) => h("option", { value: t, selected: t === col.type }, t)))),
        cols.length > 1 ? h("button", { type: "button", class: "btn small", onclick: () => { cols.splice(i, 1); drawCols(); } }, "Remove") : null)),
        h("button", { type: "button", class: "btn small", onclick: () => { cols.push({ column: "", code: "", type: "num", unit: "", label_en: "" }); drawCols(); } }, "+ Column"));
      drawCols();
      const f = h("form", { class: "pt-form", onsubmit: async (e) => {
        e.preventDefault();
        const v = Object.fromEntries(new FormData(f).entries());
        const body = { key: v.key, label_en: v.label_en, label_ml: v.label_ml || null, entity_type: v.entity_type, id_column: v.id_column,
          date_column: v.date_column || null, ward_column: v.ward_column || null, site_column: v.site_column || null,
          suppress: !!v.suppress, columns: cols.filter((x) => x.column).map((x) => ({ column: x.column, code: x.code || null, type: x.type, unit: x.unit || null, label_en: x.label_en || null })) };
        try { await api("/api/brain/datasets", { method: "POST", json: body }); flash("Dataset saved: " + body.key); const nd = await api("/api/brain/datasets"); draw(nd.datasets); fillSel(nd.datasets); f.closest(".pt-body").querySelector("div[hidden]") && (f.closest(".pt-body").lastChild.hidden = false); }
        catch (err) { flash(err.message, true); }
      } },
        ...[["key", "Key (e.g. rain_gauge)", true], ["label_en", "Label (English)", true], ["label_ml", "Label (Malayalam, machine-assisted)"], ["id_column", "Id column", true],
          ["date_column", "Date column"], ["ward_column", "Ward column"], ["site_column", "Site column"]].map(([k, l, req]) => h("label", null, l, h("input", { name: k, required: !!req }))),
        h("label", null, "Entity type", h("select", { name: "entity_type" }, (d.entity_types || []).map((t) => h("option", { value: t }, t)))),
        h("label", { class: "ox-check" }, h("input", { type: "checkbox", name: "suppress", checked: true }), "Hide small cells"),
        h("div", { style: "grid-column:1/-1" }, h("p", { class: "ox-cl" }, "Columns"), colBox),
        h("button", { class: "btn primary", type: "submit" }, "Save dataset mapping"));
      // upload
      const sel = h("select", { id: "ds-up" });
      const fillSel = (ds) => sel.replaceChildren(...ds.filter((x) => x.active).map((x) => h("option", { value: x.key }, x.label_en + " (" + x.key + ")")));
      fillSel(d.datasets);
      const file = h("input", { type: "file", id: "ds-file", accept: ".csv,.xlsx" });
      const dry = h("input", { type: "checkbox", id: "ds-dry", checked: true });
      const res = h("div");
      const up = h("div", { class: "pt-inline" }, h("label", { for: "ds-up" }, "Dataset", sel), h("label", { for: "ds-file" }, "File (CSV UTF-8 or XLSX)", file),
        h("label", { class: "ox-check", for: "ds-dry" }, dry, "Dry run (check only)"),
        h("button", { type: "button", class: "btn primary", onclick: async () => {
          if (!sel.value || !file.files[0]) { flash("Choose a dataset and a file.", true); return; }
          const fd = new FormData(); fd.append("file", file.files[0]);
          try {
            const r = await api("/api/brain/datasets/" + encodeURIComponent(sel.value) + "/upload?dry_run=" + (dry.checked ? 1 : 0), { method: "POST", body: fd });
            res.replaceChildren(h("pre", { class: "pt-pre" }, JSON.stringify(r, null, 2)));
            flash(dry.checked ? "Checked: nothing saved." : "Uploaded.");
          } catch (err) { flash(err.message, true); }
        } }, "Upload"));
      const upBox = h("div", null, h("p", { class: "ox-cl" }, "Upload"), up, res);
      upBox.hidden = !d.datasets.some((x) => x.active);
      c.body.replaceChildren(listBox, h("details", { class: "ox-details" }, h("summary", null, "New dataset (column mapping)"), f), upBox);
    });
    return c;
  }
  function keysCard() {
    const c = card("Partner API keys", "പങ്കാളി API കീകൾ", { wide: true, intro: "Ingest keys write to named datasets; read keys see aggregates only (always suppressed). A new key is shown once." });
    safe(c.body, async () => {
      const box = h("div"); const shown = h("div");
      const draw = async () => { const d = await api("/api/brain/keys");
        box.replaceChildren(d.keys.length ? table([{ label: "Id", n: true, get: (r) => r.id }, { label: "Prefix", get: (r) => r.prefix }, { label: "Partner", get: (r) => r.partner },
          { label: "Kind", get: (r) => r.kind }, { label: "Scopes", get: (r) => (r.scopes || []).join(", ") }, { label: "Created", get: (r) => String(r.created_at || "").slice(0, 16) },
          { label: "Last used", get: (r) => String(r.last_used_at || "").slice(0, 16) || "–" },
          { label: "", get: (r) => (r.revoked_at ? "revoked " + String(r.revoked_at).slice(0, 10) : h("button", { type: "button", class: "btn small", onclick: async () => {
            if (!confirm("Revoke key " + r.prefix + " for " + r.partner + "? It stops working at once.")) return;
            try { await api("/api/brain/keys/" + r.id, { method: "DELETE" }); flash("Key revoked."); draw(); } catch (e) { flash(e.message, true); } } }, "Revoke")) }], d.keys)
          : h("p", { class: "empty" }, "No keys yet.")); };
      const f = h("form", { class: "pt-form", onsubmit: async (e) => {
        e.preventDefault();
        const v = Object.fromEntries(new FormData(f).entries());
        try {
          const r = await api("/api/brain/keys", { method: "POST", json: { partner: v.partner, kind: v.kind, scopes: v.scopes.split(",").map((s) => s.trim()).filter(Boolean) } });
          shown.replaceChildren(h("p", { class: "ox-cl" }, r.note), h("p", { class: "pt-secret", tabindex: "0" }, r.key),
            h("button", { type: "button", class: "btn small", onclick: async () => { try { await navigator.clipboard.writeText(r.key); flash("Copied."); } catch (er) { flash("Select the key and copy it.", true); } } }, "Copy"),
            h("button", { type: "button", class: "btn small", onclick: () => shown.replaceChildren() }, "I have stored it: hide"));
          f.reset(); draw();
        } catch (err) { flash(err.message, true); }
      } },
        h("label", null, "Partner", h("input", { name: "partner", required: true })),
        h("label", null, "Kind", h("select", { name: "kind" }, h("option", { value: "read" }, "read (aggregates)"), h("option", { value: "ingest" }, "ingest (datasets)"))),
        h("label", null, "Scopes (codes or * for read; dataset keys for ingest)", h("input", { name: "scopes", placeholder: "*" })),
        h("button", { class: "btn primary", type: "submit" }, "Create key"));
      c.body.replaceChildren(shown, f, box);
      await draw();
    });
    return c;
  }
  function auditCard() {
    const c = card("Brain audit trail", "ഓഡിറ്റ്", { wide: true });
    if (S.me.role !== "admin") { c.body.append(h("p", { class: "empty" }, "The audit trail is for administrators.")); return c; }
    safe(c.body, async () => {
      const d = await api("/api/brain/audit?limit=200");
      c.body.replaceChildren(d.rows.length ? table([{ label: "When", get: (r) => String(r.at || "").replace("T", " ").slice(0, 16) }, { label: "Actor", get: (r) => r.actor }, { label: "Via", get: (r) => r.via },
        { label: "Action", get: (r) => r.action }, { label: "Target", get: (r) => r.target }, { label: "Detail", get: (r) => (r.detail ? JSON.stringify(r.detail).slice(0, 120) : "") }], d.rows)
        : h("p", { class: "empty" }, "Nothing yet."));
    });
    return c;
  }
  function brainStatusCard() {
    const c = card("Brain status", "ബ്രെയിൻ നില", { wide: true });
    const go = async () => {
      const d = await api("/api/brain/status");
      const last = d.modules.map((m) => m.last_refresh).filter(Boolean).sort().slice(-1)[0];
      const errs = d.modules.filter((m) => m.last_result && m.last_result.error);
      c.body.replaceChildren(kpis([{ label: "Modules", value: d.modules.length }, { label: "Observations", value: OX.fmtNum(d.modules.reduce((a, m) => a + (m.rows || 0), 0), 0) },
        { label: "Last refresh", value: last ? String(last).replace("T", " ").slice(0, 16) : "never" }, { label: "Modules with errors", value: errs.length, warn: errs.length > 0 }]),
        h("details", { class: "ox-details" }, h("summary", null, "Per module"), table([{ label: "Module", get: (m) => m.label_en + " (" + m.name + ")" }, { label: "Kind", get: (m) => m.kind },
          { label: "Codes", n: true, get: (m) => m.codes }, { label: "Rows", n: true, get: (m) => OX.fmtNum(m.rows, 0) }, { label: "Last refresh", get: (m) => String(m.last_refresh || "").replace("T", " ").slice(0, 16) },
          { label: "Result", get: (m) => (m.last_result ? (m.last_result.error ? "error: " + m.last_result.error : ["inserted", "updated", "deleted"].map((k) => k + " " + (m.last_result[k] || 0)).join(", ")) : "") }], d.modules)));
    };
    const btn = h("button", { type: "button", class: "btn primary", onclick: async () => {
      btn.disabled = true; btn.textContent = "Refreshing…";
      try { const r = await api("/api/brain/refresh", { method: "POST", json: { run_models: true } }); flash("Brain refreshed" + (r.models ? " and models run." : ".")); S.cat = null; await go(); }
      catch (e) { flash(e.message, true); }
      btn.disabled = false; btn.textContent = "Refresh now (with models)";
    } }, "Refresh now (with models)");
    c.querySelector("header").append(btn);
    safe(c.body, go);
    return c;
  }

  // ------------------------------------------------------------------ MAGICS (admin, coordinator)
  async function renderMagics(main) {
    S.explorerAllowed = true;
    const links = h("div", { class: "pt-links" }, ["/onboarding|Onboarding", "/station-import|Camp station import", "/epidemic|Epidemic response", "/|Dashboard (all tabs)", "/portal/ward|Ward / LSGI view"]
      .map((x) => { const [href, l] = x.split("|"); return h("a", { class: "btn", href }, l); }));
    const camps = card("Camps", "ക്യാമ്പുകൾ", { wide: true, intro: "Registration, counters, referrals and abnormal findings per camp (from the station import)." });
    safe(camps.body, async () => {
      const d = await api("/api/station-import/camps");
      if (!d.camps.length) { camps.body.replaceChildren(h("p", { class: "empty" }, "No camps registered yet (Onboarding).")); return; }
      const sums = await Promise.all(d.camps.slice(0, 12).map((c) => api("/api/camp/" + encodeURIComponent(c.camp_id) + "/summary").catch(() => null)));
      const rows = d.camps.slice(0, 12).map((c, i) => Object.assign({}, c, { s: sums[i] }));
      const stations = d.stations.map((s) => s.key);
      camps.body.replaceChildren(table([{ label: "Camp", get: (r) => r.camp_id + (r.name ? " · " + r.name : "") }, { label: "Date", get: (r) => r.date },
        { label: "Registered", n: true, get: (r) => r.s && r.s.registered }, { label: "With findings", n: true, get: (r) => r.s && r.s.patients_with_findings },
        { label: "Referred (people)", n: true, get: (r) => r.s && r.s.referrals.patients }, { label: "Counter records", n: true, get: (r) => r.s && Object.values(r.s.counters).reduce((a, x) => a + x.records, 0) },
        { label: "Open issues", n: true, get: (r) => r.s && r.s.open_issues }], rows),
        h("details", { class: "ox-details" }, h("summary", null, "Counters per camp"), table([{ label: "Camp", get: (r) => r.camp_id }].concat(stations.map((k) => ({ label: d.stations.find((s) => s.key === k).label, n: true,
          get: (r) => (r.s && r.s.counters[k] ? r.s.counters[k].records + (r.s.counters[k].referrals ? " (" + r.s.counters[k].referrals + " ref.)" : "") : null) }))), rows)));
    });
    const loop = card("Follow-up completion", "തുടർ നടപടി", { intro: "Referral follow-ups (camp and field), advice to households with unsafe water, and epidemic day-3/day-7 follow-ups." });
    safe(loop.body, async () => {
      const [l, w] = await Promise.all([api("/api/loop"), api("/api/portal/ward/overview").catch(() => null)]);
      const fu = (w ? w.units : []).reduce((a, u) => { a.total += u.followups.total || 0; a.done += u.followups.done || 0; a.overdue += u.followups.overdue || 0; return a; }, { total: 0, done: 0, overdue: 0 });
      const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
      loop.body.replaceChildren(kpis([{ label: "Referrals completed", value: l.referrals_completed + " of " + l.referrals, note: pct(l.referral_share) },
        { label: "Unsafe-water households advised", value: l.advised + " of " + l.positive_households, note: pct(l.advised_share) },
        { label: "Epidemic follow-ups done", value: fu.done + " of " + fu.total, note: fu.overdue ? fu.overdue + " overdue" : "none overdue", warn: fu.overdue > 0 },
        { label: "Days sample → advice (median)", value: l.median_days_to_advice == null ? "–" : OX.fmtNum(l.median_days_to_advice, 1) }]));
    });
    const queues = card("Data-quality queues", "ഡാറ്റ ഗുണനിലവാരം", { intro: "Open items; work them on the dashboard's Households & samples tab." });
    safe(queues.body, async () => {
      const q = await api("/api/queues");
      queues.body.replaceChildren(kpis(Object.entries(q).map(([k, v]) => ({ label: k.replace(/_/g, " "), value: v, warn: v > 0 }))), h("div", { class: "pt-links" }, h("a", { class: "btn small", href: "/" }, "Open queues on the dashboard")));
    });
    const asha = presetCard({ id: "asha-activity", title: "ASHA activity: home visits by month", ml: "ആശാ പ്രവർത്തനം",
      spec: { measures: [{ code: "visit.done", agg: "count" }, { code: "illness.report", agg: "count_entities", optional: true }], group_by: ["area", "month"], date_from: daysAgo(180) },
      intro: "Home visits recorded (and illness reports raised) in the last six months, per area." }, { wide: true });
    const roster = card("ASHA roster", "ആശാ പട്ടിക");
    safe(roster.body, async () => {
      const r = await api("/api/onboarding/asha");
      const wards = new Set(r.map((x) => x.ward && x.ward.ward_name ? x.ward.lsgi_name + " " + x.ward.ward_no : JSON.stringify(x.ward)));
      roster.body.replaceChildren(kpis([{ label: "ASHA assignments", value: r.length }, { label: "Wards covered", value: wards.size },
        { label: "Still on one-time password", value: r.filter((x) => x.must_change_password).length, warn: r.some((x) => x.must_change_password) }]),
        h("div", { class: "pt-links" }, h("a", { class: "btn small", href: "/onboarding" }, "Manage the roster")));
    });
    const kp = presetCard({ id: "coverage-kpis", title: "Coverage at a glance", ml: "ഒറ്റനോട്ടത്തിൽ",
      spec: { measures: [{ code: "hh.registered", agg: "count_entities" }, { code: "hh.status", agg: "count_entities", op: "eq", value: "active", optional: true },
        { code: "hh.located", agg: "share_true", optional: true }, { code: "water.sampled", agg: "count_entities", optional: true },
        { code: "water.unsafe", agg: "share_true", latest_per_entity: true, optional: true }], group_by: [] }, chart: "tiles", showTable: false, csvName: false,
      labels: { "hh.registered:count_entities": "Households on record", "hh.status:count_entities": "Stickers active", "hh.located:share_true": "With GPS location", "water.sampled:count_entities": "Sampled (households / sources)", "water.unsafe:share_true": "Latest result unsafe" } }, { wide: true });
    main.append(h("div", { class: "pt-links" }, links),
      ...section("Operations", "പ്രവർത്തനങ്ങൾ", h("div", { class: "pt-grid" }, kp, camps, loop, queues, roster, asha)),
      ...section("Water clinics", "ജല ക്ലിനിക്കുകൾ", h("div", { class: "pt-grid" }, presetCard(P.coverage, { wide: true }))),
      ...section("Programmes", "പരിപാടികൾ", programmesSection()),
      ...section("Brain and data connections", "ഡാറ്റ ബന്ധങ്ങൾ", h("div", { class: "pt-grid" }, brainStatusCard(), datasetsCard(), keysCard(), auditCard())),
      ...section("Explorer", null, explorerCard()));
  }

  // ------------------------------------------------------------------ Health department (MO, JPHN, doctor, medcol)
  async function renderHealth(main) {
    S.explorerAllowed = true;
    const wbShare = card("Verified cases and water-borne share", "സ്ഥിരീകരിച്ച കേസുകൾ", { intro: "IDSP cases verified by health staff (community signals are not counted), last 12 weeks." });
    safe(wbShare.body, async () => {
      const spec = { measures: [{ code: "idsp.case", agg: "count_entities" }, { code: "idsp.water_borne_case", agg: "count_entities", optional: true }], group_by: [], date_from: daysAgo(84) };
      const ad = OX.adapt(S.cat, spec);
      if (!ad.ok) { wbShare.body.replaceChildren(h("p", { class: "empty" }, "IDSP cases are not visible to your role.")); return; }
      const r = await OX.query(ad.spec, S.cat);
      const row = r.rows[0] || {};
      const all = row["idsp.case:count_entities"], wb = row["idsp.water_borne_case:count_entities"];
      const sup = OX.isSup(row, "idsp.case:count_entities") || OX.isSup(row, "idsp.water_borne_case:count_entities");
      wbShare.body.replaceChildren(kpis([{ label: "People with a verified case", value: sup ? "<5" : OX.fmtNum(all, 0) },
        { label: "Water-borne syndromes", value: OX.isSup(row, "idsp.water_borne_case:count_entities") ? "<5" : OX.fmtNum(wb, 0) },
        { label: "Water-borne share", value: sup || !all ? "–" : Math.round((wb || 0) / all * 100) + "%", warn: all && wb / all > 0.5 }]));
    });
    const byWeek = presetCard({ id: "idsp-week", title: "Verified cases by week", ml: "ആഴ്ച തിരിച്ച്",
      spec: { measures: [{ code: "idsp.case", agg: "count_entities" }, { code: "idsp.water_borne_case", agg: "count_entities", optional: true }], group_by: ["week"], date_from: daysAgo(84) }, chart: "line" });
    const byArea = presetCard({ id: "idsp-area", title: "Verified cases by area (12 weeks)", ml: "പ്രദേശം തിരിച്ച്",
      spec: { measures: [{ code: "idsp.case", agg: "count_entities" }, { code: "idsp.water_borne_case", agg: "count_entities", optional: true }], group_by: ["area"], date_from: daysAgo(84) }, chart: "bar", total: true });
    const clin = card("Camp clinical findings", "ക്യാമ്പിലെ കണ്ടെത്തലുകൾ", { wide: true });
    const clinBody = h("div");
    const dimSel = h("select", { id: "clin-dim", onchange: () => OX.runPreset(clinBody, P.clinical(dimSel.value), S.cat) },
      [["area", "Area"], ["age_band", "Age band"], ["sex", "Sex"]].map(([v, l]) => h("option", { value: v }, l)));
    clin.body.append(h("div", { class: "pt-inline" }, h("label", { for: "clin-dim" }, "Break down by", dimSel)), clinBody);
    OX.runPreset(clinBody, P.clinical("area"), S.cat);
    const links = h("div", { class: "pt-links" }, h("a", { class: "btn", href: "/epidemic" }, "Epidemic responses"), h("a", { class: "btn", href: "/" }, "IDSP tab (dashboard)"), h("a", { class: "btn", href: "/station-import" }, "Camp summary"));
    main.append(links,
      ...section("Surveillance", "നിരീക്ഷണം", h("div", { class: "pt-grid" }, wbShare, byWeek, byArea, wbCard())),
      ...section("Camp findings", "ക്യാമ്പ്", h("div", { class: "pt-grid" }, clin)),
      ...section("Households", "വീടുകൾ", h("div", { class: "pt-grid" }, presetCard(P.riskBands), presetCard(P.riskHighByArea))),
      ...section("Programmes", "പരിപാടികൾ", programmesSection(["ntep", "senior", "disaster", "idsp", "nutrition"])),
      ...section("Explorer", null, explorerCard()));
  }

  // ------------------------------------------------------------------ DSO (no names)
  async function renderDso(main) {
    S.explorerAllowed = true;
    const risk = card("Ward risk this week", "ഈ ആഴ്ചത്തെ അപകടസാധ്യത", { wide: true, intro: "From the epidemic engine's weekly ranking: highest level per unit and disease. No names." });
    safe(risk.body, async () => {
      const d = await api("/api/epidemic/risk");
      const rows = (d.rows || []).slice().sort((a, b) => ({ high: 0, watch: 1, low: 2 }[a.level] - { high: 0, watch: 1, low: 2 }[b.level]) || (b.score || 0) - (a.score || 0));
      const n = (l) => rows.filter((r) => r.level === l).length;
      risk.body.replaceChildren(kpis([{ label: "Week from", value: d.week_start || "–" }, { label: "High", value: n("high"), warn: n("high") > 0 }, { label: "Watch", value: n("watch") }, { label: "Low", value: n("low") }]),
        rows.length ? table([{ label: "Unit", get: (r) => r.unit_label }, { label: "Disease", get: (r) => r.disease_en }, { label: "Level", get: (r) => lvl(r.level) },
          { label: "Previous", get: (r) => (r.prev_level ? lvl(r.prev_level) : "–") }, { label: "Score", n: true, get: (r) => OX.fmtNum(r.score, 1) },
          { label: "Why", get: (r) => (r.reasons || []).join("; ") }], rows.filter((r) => r.level !== "low").concat(rows.filter((r) => r.level === "low").slice(0, 10)))
          : h("p", { class: "empty" }, "No ranking this week yet."));
    });
    const models = card("Model outputs and accuracy", "മോഡലുകൾ", { wide: true });
    safe(models.body, async () => {
      const d = await api("/api/brain/models");
      models.body.replaceChildren(h("p", { class: "ox-note" }, d.label), h("div", { class: "pt-grid three" }, d.models.map((m) => {
        const mt = m.metrics || {};
        const facts = [["Version", m.version], ["Last run", String(m.last_run || "never").replace("T", " ").slice(0, 16)], ["Status", mt.status || "–"], ["Training window", m.training_window],
          ["Episodes in training", mt.episodes], ["Units", mt.units], ["Dispersion φ", mt.dispersion_phi], ["In-sample MAE", mt.mae_in_sample],
          ["95% interval coverage (in-sample)", mt.pi95_coverage_in_sample != null ? Math.round(mt.pi95_coverage_in_sample * 100) + "%" : null],
          ["Rate ratio per 10 mm rain (prev. week)", (m.params || {}).rate_ratio_per_10mm_prev_week], ["Households scored", mt.households], ["Rows written", m.rows_written]].filter(([, v]) => v != null && v !== "");
        return h("div", { class: "pt-card" }, h("header", null, h("h3", null, m.label_en), h("span", { class: "ox-badge exp" }, "experimental")),
          h("p", { class: "ox-note" }, m.description || ""), table([{ label: "", get: (r) => r[0] }, { label: "", n: true, get: (r) => (typeof r[1] === "number" ? OX.fmtNum(r[1], 3) : String(r[1])) }], facts),
          h("p", { class: "ox-note" }, m.key === "wb_expected" ? "Accuracy note: in-sample fit only; interval coverage near 95% means the band is calibrated on past weeks. Few episodes per ward make single-week exceedances noisy: look for repeats." :
            "Accuracy note: an additive checklist, not a fitted model; missing factors count as zero, so read the band with the number of factors that had data."));
      })));
    });
    const awaiting = card("Responses awaiting the DSO", "ഡിഎസ്ഒ അംഗീകാരം കാത്തിരിക്കുന്നവ", { intro: "Approve on the epidemic page. Only the DSO declares an outbreak." });
    const sitreps = card("Situation reports", "സ്ഥിതി റിപ്പോർട്ടുകൾ");
    safe(awaiting.body, async () => {
      const list = await api("/api/epidemic/responses");
      const mine = list.filter((r) => (r.needs || []).includes("dso"));
      const open = list.filter((r) => r.status !== "closed");
      awaiting.body.replaceChildren(kpis([{ label: "Awaiting you", value: mine.length, warn: mine.length > 0 }, { label: "Open responses", value: open.length }, { label: "Outbreaks declared", value: list.filter((r) => r.outbreak_declared).length }]),
        open.length ? table([{ label: "Response", get: (r) => r.title }, { label: "Status", get: (r) => r.status.replace(/_/g, " ") }, { label: "Needs", get: (r) => (r.needs || []).join(", ").toUpperCase() || "–" },
          { label: "DSO-level", get: (r) => (r.dso_level ? "yes" : "no") }, { label: "Triggered", get: (r) => String(r.triggered_at || "").slice(0, 10) }], open) : h("p", { class: "empty" }, "No open responses."),
        h("div", { class: "pt-links" }, h("a", { class: "btn small", href: "/epidemic" }, "Open the epidemic page")));
      const details = await Promise.all(list.slice(0, 20).map((r) => api("/api/epidemic/responses/" + r.id).catch(() => null)));
      const reps = [];
      details.filter(Boolean).forEach((d) => (d.sitreps || []).forEach((s) => reps.push(Object.assign({ response: d.title }, s))));
      reps.sort((a, b) => (a.drafted_at < b.drafted_at ? 1 : -1));
      sitreps.body.replaceChildren(reps.length ? table([{ label: "Response", get: (r) => r.response }, { label: "Kind", get: (r) => r.kind }, { label: "Status", get: (r) => r.status },
        { label: "Drafted", get: (r) => String(r.drafted_at || "").slice(0, 10) }, { label: "", get: (r) => h("button", { type: "button", class: "btn small", onclick: () => openHtml("/api/epidemic/sitreps/" + r.id + ".html") }, "Open") }], reps)
        : h("p", { class: "empty" }, "No situation reports yet."));
    });
    main.append(...section("District picture", "ജില്ല", h("div", { class: "pt-grid" }, risk, awaiting, sitreps)),
      ...section("Models (experimental)", "മോഡലുകൾ", h("div", { class: "pt-grid" }, wbCard(), models, presetCard(P.riskHighByArea))),
      ...section("Explorer", null, explorerCard()));
  }

  // ------------------------------------------------------------------ NIO (scientist)
  async function renderNio(main) {
    S.explorerAllowed = true;
    const kp = presetCard({ id: "water-kpis", title: "Water quality at a glance", ml: "ജലഗുണനിലവാരം",
      spec: { measures: [{ code: "water.sampled", agg: "count_entities" }, { code: "water.unsafe", agg: "share_true", latest_per_entity: true, optional: true },
        { code: "water.ecoli_cfu", agg: "median", optional: true }, { code: "water.tds", agg: "median", optional: true }, { code: "water.vibrio_detected", agg: "share_true", optional: true }], group_by: [] },
      chart: "tiles", showTable: false, csvName: false }, { wide: true });
    const unsafeMonth = presetCard({ id: "unsafe-area-month", title: "Unsafe share by area and month", ml: "മാസം തിരിച്ച്",
      spec: { measures: [{ code: "water.unsafe", agg: "share_true" }], group_by: ["area", "month"] }, chart: "multiples" }, { wide: true });
    const ecoli = presetCard({ id: "ecoli-dist", title: "E. coli distribution (CFU/100 mL)", ml: "ഇ. കോളി",
      spec: { measures: [{ code: "water.ecoli_cfu", agg: "count" }], group_by: [{ code: "water.ecoli_cfu", bins: [1, 10, 100, 1000] }] }, chart: "bar" });
    const coli = presetCard({ id: "coliform-dist", title: "Total coliform distribution (CFU/100 mL)", ml: "കോളിഫോം",
      spec: { measures: [{ code: "water.coliform_cfu", agg: "count" }], group_by: [{ code: "water.coliform_cfu", bins: [1, 10, 100, 1000] }] }, chart: "bar" });
    const tds = presetCard({ id: "tds-area-month", title: "TDS / salinity (median) by area and month", ml: "ലവണാംശം",
      spec: { measures: [{ code: "water.tds", agg: "median" }], group_by: ["area", "month"] }, chart: "multiples" }, { wide: true });
    const tdsBins = presetCard({ id: "tds-bands", title: "Samples by TDS band", ml: "TDS",
      spec: { measures: [{ code: "water.tds", agg: "count" }, { code: "water.unsafe", agg: "share_true", optional: true }], group_by: [{ code: "water.tds", bins: [500, 1000, 2000] }] }, chart: "bar", showTable: true });
    const src = presetCard({ id: "source-kind", title: "Unsafe share by source type", ml: "ജലസ്രോതസ്സ്",
      spec: { measures: [{ code: "water.unsafe", agg: "share_true" }, { code: "water.sampled", agg: "count", optional: true }], group_by: [{ code: "water.source_kind" }] }, chart: "bar", showTable: true });
    const rainWeek = presetCard({ id: "rain-week", title: "Rainfall by week (mm)", ml: "മഴ",
      spec: { measures: [{ code: "weather.rain_mm", agg: "sum" }], group_by: ["week"], date_from: daysAgo(84) }, chart: "line", intro: "Last 12 weeks, beside the unsafe share for the same weeks: two charts, one scale each (no dual axis)." });
    const unsafeWeek = presetCard({ id: "unsafe-week", title: "Unsafe share by week", ml: "ആഴ്ച തോറും",
      spec: { measures: [{ code: "water.unsafe", agg: "share_true" }], group_by: ["week"], date_from: daysAgo(84) }, chart: "line" });
    const flood = presetCard({ id: "unsafe-flood", title: "Unsafe share after flooding or rain", ml: "വെള്ളപ്പൊക്കം",
      spec: { measures: [{ code: "water.unsafe", agg: "share_true" }, { code: "water.sampled", agg: "count", optional: true }], group_by: [{ code: "water.flooded_7d" }] }, chart: "bar", showTable: true,
      intro: "Grouped by the sample's 'flooded in the past 7 days' answer. Swap for rain in 48 h in the explorer." });
    const wash = presetCard({ id: "wash-area", title: "WASH survey by area", ml: "WASH സർവേ",
      spec: { measures: [{ code: "wash.has_toilet", agg: "share_true", optional: true }, { code: "wash.flood_prone", agg: "share_true", optional: true },
        { code: "wash.septic_near_source", agg: "share_true", optional: true }, { code: "wash.handwash_soap", agg: "share_true", optional: true }, { code: "wash.tds_home", agg: "median", optional: true }], group_by: ["area"] }, chart: "table", showTable: true }, { wide: true });
    const drink = presetCard({ id: "drinking-source", title: "Drinking water sources (households)", ml: "കുടിവെള്ള സ്രോതസ്സ്",
      spec: { measures: [{ code: "wash.drinking_source", agg: "count_entities" }], group_by: ["value"] }, chart: "bar" });
    const diarr = presetCard({ id: "unsafe-x-diarrhoea", title: "Diarrhoea reports by household water result", ml: "വയറിളക്കവും വെള്ളവും",
      spec: { measures: [{ code: "illness.diarrhoea", agg: "rate", op: "true", denominator: "hh.registered", per: 1000 }, { code: "illness.diarrhoea", agg: "count_entities", op: "true" }],
        group_by: [{ code: "water.unsafe" }] }, chart: "bar", showTable: true,
      intro: "Households (per 1,000) with a diarrhoea report, grouped by the household's latest water result (yes = unsafe). Crude, unadjusted." });
    const cohort = presetCard({ id: "cohort-unsafe-diarrhoea", title: "Cohort: unsafe water AND diarrhoea in 14 days", ml: "കൂട്ടം",
      spec: { measures: [{ code: "hh.registered", agg: "count_entities" }], group_by: ["area"], cohort: { entity_type: "household", all: [{ code: "water.unsafe", op: "true" }, { code: "illness.diarrhoea", op: "true", days: 14 }], any: [], none: [] } },
      chart: "bar", total: true });
    const bp = presetCard({ id: "bp-by-tds", title: "Blood pressure by household water TDS band", ml: "BP-യും TDS-ഉം",
      spec: { measures: [{ code: "camp.bp_high", agg: "share_true" }, { code: "camp.sbp", agg: "mean", optional: true }], group_by: [{ code: "water.tds", bins: [500, 1000] }] }, chart: "bar", showTable: true,
      intro: "People screened at camps, grouped by their household's latest TDS. Unadjusted for age." });
    const dl = card("Downloads", "ഡൗൺലോഡുകൾ", { intro: "Every panel and the explorer download de-identified aggregates as CSV (small cells stay hidden). The NIO-format export is the household WASH survey in NIO's layout." });
    dl.body.append(h("div", { class: "pt-links" },
      h("button", { type: "button", class: "btn primary", onclick: () => downloadFile("/api/export/nio-format.xlsx", "nio-format.xlsx") }, "NIO-format export (XLSX)"),
      h("button", { type: "button", class: "btn", onclick: () => downloadFile("/api/export/nio-format.csv", "nio-format.csv") }, "NIO-format export (CSV)"),
      h("a", { class: "btn", href: "/" }, "De-identified records (dashboard, Scientist tab)")));
    main.append(...section("Water quality", "ജലഗുണനിലവാരം", h("div", { class: "pt-grid" }, kp, unsafeMonth, ecoli, coli, tds, tdsBins, src)),
      ...section("Rainfall and flooding", "മഴയും വെള്ളപ്പൊക്കവും", h("div", { class: "pt-grid" }, rainWeek, unsafeWeek, flood)),
      ...section("WASH survey", "WASH", h("div", { class: "pt-grid" }, wash, drink)),
      ...section("Across modules", "മൊഡ്യൂളുകൾക്ക് കുറുകെ", h("div", { class: "pt-grid" }, diarr, bp, cohort)),
      ...section("Downloads and external data", "ഡൗൺലോഡ്", h("div", { class: "pt-grid" }, dl, datasetsCard())),
      ...section("Explorer", null, explorerCard()));
  }

  // ------------------------------------------------------------------ Ward / LSGI (phone first, no names)
  async function renderWard(main) {
    S.explorerAllowed = false;
    if (S.me.role === "ward") $("#app").classList.add("phone");      // ward members: phone first; LSGI view: desktop
    const [ov, risk, water] = await Promise.all([api("/api/portal/ward/overview"), api("/api/epidemic/risk").catch(() => null),
      (async () => { const ad = OX.adapt(S.cat, { measures: [{ code: "water.unsafe", agg: "share_true", latest_per_entity: true }, { code: "water.sampled", agg: "count_entities", optional: true }], group_by: ["area"], date_from: daysAgo(90) });
        return ad.ok ? OX.query(ad.spec, S.cat) : null; })().catch(() => null)]);
    const units = ov.units;
    if (!units.length) { main.append(h("p", { class: "empty" }, "No wards are assigned to your account yet. Ask the coordinator.")); return; }
    const riskBy = {};
    ((risk && risk.rows) || []).forEach((r) => { const k = r.unit; const o = { high: 3, watch: 2, low: 1 }; if (!riskBy[k] || o[r.level] > o[riskBy[k].level]) riskBy[k] = r; });
    const waterBy = {};
    ((water && water.rows) || []).forEach((r) => { if (r.area) waterBy[r.area] = r; });
    const lsgis = [...new Set(units.filter((u) => u.lsgi).map((u) => u.lsgi))];
    const isCoord = S.me.role !== "ward";
    const pick = h("select", { id: "ward-pick" });
    const fill = (lsgi) => pick.replaceChildren(...units.filter((u) => !lsgi || u.lsgi === lsgi).map((u) => h("option", { value: u.key }, u.label)));
    const body = h("div", { class: S.me.role === "ward" ? "pt-unit" : "pt-grid three" });
    const lsgiSel = isCoord && lsgis.length ? h("select", { id: "lsgi-pick", onchange: () => { fill(lsgiSel.value); draw(); } }, h("option", { value: "" }, "All areas"), lsgis.map((l) => h("option", { value: l }, l))) : null;
    fill("");
    pick.addEventListener("change", () => draw());
    const unsafeKey = "water.unsafe:share_true", sampKey = "water.sampled:count_entities";
    function riskOf(u) { return riskBy[u.ward_id ? "W" + u.ward_id : "S:" + u.site_code]; }
    function draw() {
      const u = units.find((x) => x.key === pick.value) || units[0];
      const r = riskOf(u), w = waterBy[u.key];
      const unsafe = w ? w[unsafeKey] : null;
      const fu = u.followups;
      const bil = (en, ml) => [en, h("span", { class: "ml-t", lang: "ml" }, ml)];
      body.replaceChildren(
        h("section", { class: "pt-card" }, h("h3", null, ...bil("Risk level this week", "ഈ ആഴ്ചത്തെ അപകടനില")),
          r ? [h("p", { class: "pt-big" }, lvl(r.level), " ", r.disease_en), h("p", null, r.advice_en), h("p", { lang: "ml", class: "mut" }, r.advice_ml)] : h("p", { class: "empty" }, "No ranking for this area this week.")),
        h("section", { class: "pt-card" }, h("h3", null, ...bil("Drinking water (last 90 days)", "കുടിവെള്ളം (90 ദിവസം)")),
          w ? kpis([{ label: "Latest result unsafe", value: unsafe == null ? "–" : Math.round(unsafe * 100) + "%", warn: unsafe > 0.3 }, { label: "Households / sources tested", value: OX.isSup(w, sampKey) ? "<5" : w[sampKey] }])
            : h("p", { class: "empty" }, "Tests are still being collected for this area."),
          h("p", { class: "ox-note" }, "Aggregate only: individual homes are never shown here.")),
        h("section", { class: "pt-card" }, h("h3", null, ...bil("Advisories", "അറിയിപ്പുകൾ")),
          u.advisories.length ? u.advisories.map((a) => h("div", { class: "pt-adv" }, h("b", null, a.title_en), h("p", null, a.body_en), h("p", { lang: "ml", class: "mut" }, a.body_ml))) : h("p", { class: "empty" }, "No community advisories now.")),
        h("section", { class: "pt-card" }, h("h3", null, ...bil("Coming up", "വരാനിരിക്കുന്നവ")),
          u.events.length ? h("ul", { class: "pt-list" }, u.events.map((e) => h("li", null, h("b", null, e.date), " · ", e.title_en, e.title_ml ? h("span", { class: "ml-t", lang: "ml" }, e.title_ml) : null, e.venue ? h("span", { class: "mut" }, " · " + e.venue) : null))) : h("p", { class: "empty" }, "No events planned.")),
        h("section", { class: "pt-card" }, h("h3", null, ...bil("Follow-up visits (illness)", "തുടർ സന്ദർശനങ്ങൾ")),
          kpis([{ label: "Done", value: fu.done == null ? "<5" : fu.done }, { label: "Due / open", value: fu.open == null ? "<5" : fu.open }, { label: "Overdue", value: fu.overdue == null ? "<5" : fu.overdue, warn: fu.overdue > 0 },
            { label: "Completion", value: fu.completion == null ? (fu.total === 0 ? "–" : "hidden") : Math.round(fu.completion * 100) + "%" }]),
          h("p", { class: "ox-note" }, (fu.suppressed.length ? "Numbers of 1-4 are shown as <5 and the total is then left out. " : "") + ov.note_en), h("p", { class: "ox-note", lang: "ml" }, ov.note_ml)));
    }
    const head = h("section", { class: "pt-card" }, h("div", { class: "pt-inline" }, lsgiSel ? h("label", { for: "lsgi-pick" }, "LSGI · തദ്ദേശ സ്ഥാപനം", lsgiSel) : null, h("label", { for: "ward-pick" }, "Area · പ്രദേശം", pick)));
    main.append(head, body);
    if (isCoord) {
      const all = card("All areas at a glance", "എല്ലാ പ്രദേശങ്ങളും", { wide: true });
      all.body.append(table([{ label: "Area", get: (u) => u.label }, { label: "Risk", get: (u) => (riskOf(u) ? lvl(riskOf(u).level) : "–") },
        { label: "Unsafe (latest)", n: true, get: (u) => (waterBy[u.key] && waterBy[u.key][unsafeKey] != null ? Math.round(waterBy[u.key][unsafeKey] * 100) + "%" : "–") },
        { label: "Follow-ups done / open", n: true, get: (u) => (u.followups.done == null ? "<5" : u.followups.done) + " / " + (u.followups.open == null ? "<5" : u.followups.open) },
        { label: "Advisories", n: true, get: (u) => u.advisories.length }, { label: "Events", n: true, get: (u) => u.events.length }], units));
      main.append(all);
    }
    draw();
  }

  // ------------------------------------------------------------------ boot
  const RENDER = { magics: renderMagics, health: renderHealth, dso: renderDso, nio: renderNio, ward: renderWard };
  async function start() {
    OX.init({ token: S.token, onUnauthorized: logout });
    const m = location.pathname.match(/^\/portal\/?([a-z]*)/);
    S.name = m && m[1] ? m[1] : "";
    try { S.me = await api("/api/portal/me"); } catch (e) { if (e.status === 403) { showBlocked(e.message); return; } throw e; }
    if (!S.name) { location.replace(S.me.home_href); return; }
    $("#login").hidden = true; $("#app").hidden = false;
    const nav = $("#pt-nav");
    nav.replaceChildren(...S.me.portals.map((p) => h("a", { class: "btn small", href: p.href, "aria-current": p.name === S.name ? "page" : null }, p.title_en)),
      h("a", { class: "btn small", href: "/" }, "Dashboard"), h("button", { type: "button", class: "btn small", onclick: logout }, "Sign out"));
    $("#who").textContent = S.me.role + (S.me.suppressed ? " · no names; small cells hidden" : "");
    let gate;
    try { gate = await api("/api/portal/" + S.name); }
    catch (e) {
      const main = $("#main");
      $("#pt-title").textContent = "Not available";
      main.replaceChildren(h("section", { class: "pt-card" }, h("h3", null, e.status === 403 ? "This portal is not for your role." : e.message),
        h("p", null, "Your own page:"), h("div", { class: "pt-links" }, h("a", { class: "btn primary", href: S.me.home_href }, S.me.home ? "Go to my portal" : "Go to the dashboard"))));
      return;
    }
    S.gate = gate;
    $("#pt-title").replaceChildren(gate.title_en, h("span", { class: "ml-t", lang: "ml" }, gate.title_ml));
    document.title = gate.title_en + " · Coastal One Health Observatory";
    const main = $("#main");
    main.replaceChildren(h("p", { class: "ox-muted" }, "Loading…"));
    try { S.cat = await OX.catalog(); } catch (e) { main.replaceChildren(h("p", { class: "error" }, e.message)); return; }
    main.replaceChildren();
    try { await RENDER[S.name](main); } catch (e) { main.append(h("p", { class: "error" }, e.message)); }
  }
  function showBlocked(msg) { $("#login").hidden = true; $("#app").hidden = false; $("#main").replaceChildren(h("p", { class: "error" }, msg)); }
  (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null).then(() => {
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { S.token = null; }
    if (S.token) start().catch(() => showLogin()); else showLogin();
  });
})();
