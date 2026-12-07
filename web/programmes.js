/* Programme admin page (docs/PROGRAMMES.md). No libraries, no inline scripts; the DOM is built with textContent only.
   Everything shown comes from /api/programmes/*, which checks the role again (names only where allowed; counts of
   1-4 hidden for roles that do not see names). */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const S = { token: null, list: [], key: null, prog: null, tab: "overview" };

  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "on") for (const [ev, fn] of Object.entries(v)) n.addEventListener(ev, fn);
      else if (k === "class") n.className = v;
      else if (k === "value") n.value = v;
      else if (k === "checked") n.checked = !!v;
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false)
      n.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    return n;
  }
  const clear = (n) => { while (n.firstChild) n.removeChild(n.firstChild); return n; };
  const bi = (en, ml) => [en, ml ? el("span", { class: "ml-t", lang: "ml" }, ml) : null];
  const fmt = (v) => (v === null || v === undefined ? "<5" : String(v));
  const dash = (v) => (v === null || v === undefined || v === "" ? "–" : Array.isArray(v) ? v.join(", ") : String(v));

  function flash(msg, bad) {
    const f = $("#flash"); f.textContent = msg; f.style.color = bad ? "#9a2a0b" : "";
    setTimeout(() => { if (f.textContent === msg) f.textContent = ""; }, 7000);
  }
  async function api(path, method, body) {
    const r = await fetch(path, { method: method || "GET",
      headers: Object.assign({ Authorization: "Bearer " + S.token }, body ? { "Content-Type": "application/json" } : {}),
      body: body ? JSON.stringify(body) : undefined });
    if (r.status === 401) { logout(); throw new Error("Please sign in again."); }
    const ct = r.headers.get("content-type") || "";
    const data = ct.includes("json") ? await r.json() : await r.text();
    if (!r.ok) { const e = new Error((data && data.detail) ? String(data.detail) : r.statusText); e.status = r.status; throw e; }
    return data;
  }
  async function act(fn, ok) { try { await fn(); if (ok) flash(ok); } catch (e) { flash(e.message, true); } }
  async function download(path, name) {
    const r = await fetch(path, { headers: { Authorization: "Bearer " + S.token } });
    if (!r.ok) { let m = "Download failed."; try { m = (await r.json()).detail || m; } catch (e) { /* */ } flash(m, true); return; }
    const url = URL.createObjectURL(await r.blob());
    const a = el("a", { href: url, download: name }); document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  function table(cols, rows, empty) {
    if (!rows.length) return el("p", { class: "mut" }, empty || "Nothing here yet.");
    return el("div", { style: "overflow:auto" }, el("table", { class: "pg" },
      el("thead", null, el("tr", null, cols.map((c) => el("th", { scope: "col", class: c.n ? "n" : null }, c.label)))),
      el("tbody", null, rows.map((r) => el("tr", null, cols.map((c) => { const v = c.get(r); return el("td", { class: c.n ? "n" : null }, v instanceof Node ? v : dash(v)); }))))));
  }

  // ------------------------------------------------------------------ fields (coded inputs only, no free text)
  function input(f, prefix) {
    const id = prefix + f.key;
    const lab = (x) => el("label", { for: id }, f.label_en || f.key, f.label_ml ? el("span", { class: "ml-t", lang: "ml" }, f.label_ml) : null, x);
    if (f.type === "bool") return lab(el("select", { id, "data-k": f.key, "data-t": "bool" }, el("option", { value: "" }, "–"), el("option", { value: "1" }, "Yes"), el("option", { value: "0" }, "No")));
    if (f.type === "num") return lab(el("input", { id, type: "number", step: "any", "data-k": f.key, "data-t": "num", min: f.min, max: f.max }));
    if (f.type === "date") return lab(el("input", { id, type: "date", "data-k": f.key, "data-t": "date" }));
    const opts = (f.options || []).map((o) => (typeof o === "object" ? o.key : o));
    if (f.type === "multi") return lab(el("select", { id, multiple: true, size: Math.min(6, opts.length), "data-k": f.key, "data-t": "multi" }, opts.map((o) => el("option", { value: o }, o.replace(/_/g, " ")))));
    return lab(el("select", { id, "data-k": f.key, "data-t": "select" }, el("option", { value: "" }, "–"), opts.map((o) => el("option", { value: o }, o.replace(/_/g, " ")))));
  }
  function readInputs(root) {
    const out = {};
    root.querySelectorAll("[data-k]").forEach((n) => {
      const t = n.getAttribute("data-t"), k = n.getAttribute("data-k");
      if (t === "multi") { const v = Array.from(n.selectedOptions).map((o) => o.value); if (v.length) out[k] = v; return; }
      if (n.value === "") return;
      out[k] = t === "bool" ? n.value === "1" : t === "num" ? Number(n.value) : n.value;
    });
    return out;
  }

  // ------------------------------------------------------------------ shell
  function showLogin() { $("#login").hidden = false; $("#app").hidden = true; }
  function logout() { S.token = null; try { sessionStorage.removeItem("obs_token"); } catch (e) { /* */ } showLogin(); }
  $("#logout").addEventListener("click", logout);
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault(); $("#login-error").textContent = "";
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("#u").value, password: $("#p").value }) });
      const b = await r.json();
      if (!r.ok) throw new Error(b.detail || "Sign-in failed");
      S.token = b.token; try { sessionStorage.setItem("obs_token", b.token); } catch (err) { /* */ }
      $("#p").value = ""; await start();
    } catch (err) { $("#login-error").textContent = err.message; }
  });

  async function start() {
    $("#login").hidden = true; $("#app").hidden = false;
    const me = await api("/api/me").catch(() => null);
    $("#who").textContent = me ? "· " + (me.username || "") + " (" + (me.role || "") + ")" : "";
    const d = await api("/api/programmes");
    S.list = d.programmes;
    const list = clear($("#prog-list"));
    S.list.forEach((p) => list.append(el("button", { type: "button", class: "btn", "data-key": p.key, on: { click: () => openProg(p.key) } },
      p.short_en || p.name_en, p.status === "draft" ? el("span", { class: "badge draft" }, " draft") : null)));
    const want = (location.hash.match(/p=([a-z_]+)/) || [])[1];
    const first = S.list.find((p) => p.key === want) || S.list.find((p) => p.enrols && p.status === "active") || S.list[0];
    if (first) await openProg(first.key); else clear($("#prog")).append(el("p", null, "No programmes are open to your role."));
    renderMyTasks();
  }

  async function openProg(key) {
    S.key = key; S.tab = "overview";
    history.replaceState(null, "", "#p=" + key);
    document.querySelectorAll("#prog-list button").forEach((b) => b.setAttribute("aria-current", b.getAttribute("data-key") === key ? "true" : "false"));
    await act(async () => { S.prog = await api("/api/programmes/" + key); renderProg(); });
  }

  function renderProg() {
    const p = S.prog, c = p.can, box = clear($("#prog"));
    const tabs = [["overview", "Overview", "അവലോകനം"]];
    if (p.states.length) {
      if (c.lists) tabs.push(["candidates", "Candidates to review", "പരിശോധിക്കേണ്ടവർ"], ["enrolments", "Enrolments", "ചേർത്തവർ"]);
      if (p.bands && p.bands.length) tabs.push(["priority", "Priority list", "മുൻഗണനാ പട്ടിക"]);
      if (c.screen) tabs.push(["screen", "Screening form", "സ്ക്രീനിങ് ഫോം"]);
    }
    tabs.push(["exports", "Exports and referral targets", "എക്സ്പോർട്ട്"]);
    if (c.relief) tabs.push(["relief", "Relief camps", "ദുരിതാശ്വാസ ക്യാമ്പ്"]);
    box.append(el("h2", null, p.name_en, p.status === "draft" ? el("span", { class: "badge draft" }, " draft: not for field use") : null,
      p.privacy.sensitivity === "high" ? el("span", { class: "badge sens" }, " sensitive") : null, el("span", { class: "ml-t", lang: "ml" }, p.name_ml || "")),
      el("div", { class: "tabs", role: "tablist" }, tabs.map(([k, en, ml]) => el("button", { type: "button", class: "btn small", role: "tab",
        "aria-selected": S.tab === k ? "true" : "false", on: { click: () => { S.tab = k; renderProg(); } } }, en, el("span", { class: "ml-t", lang: "ml" }, ml)))));
    const body = el("div", { style: "margin-top:10px" });
    box.append(body);
    ({ overview, candidates, enrolments, priority, screen: screenForm, exports: exportsTab, relief: reliefTab })[S.tab](body);
  }

  // ------------------------------------------------------------------ overview
  async function overview(body) {
    const p = S.prog;
    body.append(el("p", null, p.summary_en || ""), p.summary_ml ? el("p", { class: "ml-t", lang: "ml" }, p.summary_ml) : null,
      p.disclaimer_en ? el("p", { class: "warn" }, p.disclaimer_en, p.disclaimer_ml ? el("span", { class: "ml-t", lang: "ml" }, p.disclaimer_ml) : null) : null,
      el("p", null, el("b", null, "Owner: "), p.owner_agency || "–"),
      el("p", null, el("b", null, "Government portal: "), (p.portal.name || "–") + (p.portal.mode ? " (" + p.portal.mode.replace(/_/g, " ") + ")" : "")),
      p.magics_role_en ? el("p", null, el("b", null, "MAGICS role: "), p.magics_role_en) : null);
    if (p.links && p.links.length) body.append(el("p", null, p.links.map((l) => el("a", { class: "btn small", href: l.href }, l.label_en))));
    const ind = el("div", { class: "kpis" }, el("p", { class: "mut" }, "Loading indicators…"));
    body.append(el("h3", null, ...bi("Indicators", "സൂചകങ്ങൾ")), ind);
    api("/api/programmes/" + p.key + "/indicators").then((d) => {
      clear(ind).append(...d.indicators.map((i) => el("div", { class: "kpi" }, el("span", null, i.label_en),
        el("b", null, !i.available ? "n/a" : i.suppressed ? "<5" : i.value === null || i.value === undefined ? "–" :
          (i.measure.agg === "share_true" ? Math.round(i.value * 100) + "%" : Number(i.value).toFixed(i.measure.agg === "mean" ? 1 : 0))),
        i.label_ml ? el("span", { lang: "ml" }, i.label_ml) : null)));
    }).catch((e) => clear(ind).append(el("p", { class: "error" }, e.message)));
    if (!p.states.length) return;
    const sum = el("div");
    body.append(el("h3", null, ...bi("Enrolments by state", "ഘട്ടം തിരിച്ച്")), sum);
    act(async () => {
      const s = await api("/api/programmes/" + p.key + "/summary");
      const states = p.states.map((x) => x.key);
      clear(sum).append(el("div", { class: "kpis" },
        el("div", { class: "kpi" }, el("span", null, "Open candidates"), el("b", null, fmt(s.candidates))),
        el("div", { class: "kpi" }, el("span", null, "Tasks open"), el("b", null, fmt(s.tasks.open))),
        el("div", { class: "kpi" }, el("span", null, "Tasks overdue"), el("b", null, fmt(s.tasks.overdue)))),
        s.suppression.applies ? el("p", { class: "note" }, "Counts of 1-4 are shown as <5 for your role, and a total is hidden when one of its parts is.") : null,
        table([{ label: "Area", get: (r) => r.label }].concat(states.map((k) => ({ label: p.states.find((x) => x.key === k).label_en, n: true, get: (r) => fmt(r.states[k]) })),
          [{ label: "Total", n: true, get: (r) => fmt(r.total) }]), s.wards, "No enrolments yet."));
    });
    body.append(el("details", null, el("summary", null, "How this programme works (states, tasks, screening rules)"),
      el("p", null, el("b", null, "States: "), p.states.map((s) => s.label_en + (s.terminal ? " (end)" : "")).join(" → ")),
      el("ul", null, p.tasks.map((t) => el("li", null, t.title_en + " — " + t.owner_role + (t.on_state === "alert" ? ", on weather / tide alerts" : ", on entering " + t.on_state) +
        (t.every_days ? ", every " + t.every_days + " days × " + (t.count || 1) : "")))),
      el("p", null, el("b", null, "Screening rules: "), p.rules.map((r) => r.label_en + (r.weight !== 1 ? " (" + r.weight + ")" : "")).join("; ") || "–")));
  }

  // ------------------------------------------------------------------ candidates
  function wardFilter(onchange) {
    const sel = el("select", { on: { change: () => onchange(sel.value) } }, el("option", { value: "" }, "All my areas"), S.prog.wards.map((w) => el("option", { value: w.id }, w.label)));
    return el("label", null, "Ward", sel);
  }
  async function candidates(body) {
    const p = S.prog, list = el("div");
    const reasons = p.dismiss_reasons || [];
    async function load(ward) {
      const d = await api("/api/programmes/" + p.key + "/candidates" + (ward ? "?ward_id=" + ward : ""));
      clear(list).append(table([
        { label: "Who", get: (r) => el("span", null, r.name || "(name hidden)", el("span", { class: "ml-t" }, r.entity)) },
        { label: "Area", get: (r) => r.ward }, { label: "Score", n: true, get: (r) => r.score },
        { label: "Band", get: (r) => r.band ? el("span", { class: "badge " + r.band }, r.band) : "–" },
        { label: "Why proposed", get: (r) => r.reasons.map((x) => x.label_en).join("; ") },
        { label: "Since", get: (r) => r.first_proposed },
        { label: "Decision", get: (r) => p.can.review ? el("span", null,
          el("button", { type: "button", class: "btn small primary", on: { click: () => act(async () => { await api("/api/programmes/" + p.key + "/candidates/" + r.id + "/accept", "POST", {}); await load(ward); }, "Enrolled.") } }, "Accept"),
          " ", (() => { const s = el("select", null, reasons.map((x) => el("option", { value: x }, x.replace(/_/g, " ")))); return s; })(),
          el("button", { type: "button", class: "btn small", on: { click: (ev) => act(async () => { const reason = ev.target.previousSibling.value; await api("/api/programmes/" + p.key + "/candidates/" + r.id + "/dismiss", "POST", { reason }); await load(ward); }, "Dismissed.") } }, "Dismiss")) : "–" },
      ], d.candidates, "No open candidates."));
    }
    body.append(el("div", { class: "filters" }, wardFilter(load),
      p.can.run ? el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { const r = await api("/api/programmes/" + p.key + "/screening/run", "POST"); flash("Screening run: " + r.new + " new, " + r.updated + " updated, " + r.lapsed + " lapsed."); await load(""); }) } }, "Run screening now") : null),
      el("p", { class: "note" }, "Candidates come from rules over data already collected and from the screening form. Nobody is enrolled until you accept."), list);
    act(() => load(""));
  }

  // ------------------------------------------------------------------ enrolments
  async function enrolments(body) {
    const p = S.prog, list = el("div"), detail = el("div");
    let ward = "", state = "";
    async function load() {
      const q = new URLSearchParams(); if (ward) q.set("ward_id", ward); if (state) q.set("state", state);
      const d = await api("/api/programmes/" + p.key + "/enrolments?" + q.toString());
      clear(list).append(table([
        { label: "Ref", get: (r) => el("a", { href: "#", on: { click: (e) => { e.preventDefault(); show(r.id); } } }, r.ref) },
        { label: "Who", get: (r) => el("span", null, r.name || "(name hidden)", el("span", { class: "ml-t" }, r.entity)) },
        { label: "Area", get: (r) => r.ward }, { label: "State", get: (r) => r.state_label }, { label: "Since", get: (r) => r.state_since },
        { label: (p.portal.ref_label_en || "Ref"), get: (r) => r.external_ref }, { label: "Band", get: (r) => r.band }, { label: "ASHA", get: (r) => r.asha },
      ], d.enrolments, "No enrolments."));
    }
    async function show(id) {
      const e = await api("/api/programmes/" + p.key + "/enrolments/" + id);
      const form = el("div", { class: "form-grid" });
      const to = el("select", null, e.next_states.map((s) => el("option", { value: s }, (p.states.find((x) => x.key === s) || {}).label_en || s)));
      const extra = el("div", { class: "form-grid" });
      function needs() {
        clear(extra);
        const st = p.states.find((x) => x.key === to.value) || {};
        (st.requires || []).forEach((r) => {
          if (r === "external_ref") extra.append(el("label", null, p.portal.ref_label_en || "Reference", el("input", { id: "tr-ref", value: e.external_ref || "" })));
          if (r === "facility") extra.append(el("label", null, "Facility", el("select", { id: "tr-fac" }, el("option", { value: "" }, "–"), p.facilities.filter((f) => f.active).map((f) => el("option", { value: f.key }, f.name)))));
          if (r.startsWith("field.")) { const f = p.fields.find((x) => x.key === r.slice(6)); if (f) extra.append(input(f, "tr-")); }
        });
        if ((st.outcomes || []).length) extra.append(el("label", null, "Outcome", el("select", { id: "tr-out" }, st.outcomes.map((o) => el("option", { value: o }, o.replace(/_/g, " "))))));
      }
      to.addEventListener("change", needs); needs();
      p.fields.forEach((f) => form.append(input(f, "fd-")));
      clear(detail).append(el("h3", null, e.ref + " · " + (e.name || e.entity) + " · " + e.state_label),
        e.next_states.length ? el("div", null, el("h4", null, "Record a change"), el("label", null, "Move to", to), extra,
          el("button", { type: "button", class: "btn primary", on: { click: () => act(async () => {
            const b = { to_state: to.value, values: readInputs(extra) };
            const ref = $("#tr-ref"), fac = $("#tr-fac"), out = $("#tr-out");
            if (ref && ref.value) b.external_ref = ref.value; if (fac && fac.value) b.facility = fac.value; if (out) b.outcome = out.value;
            await api("/api/programmes/" + p.key + "/enrolments/" + id + "/transition", "POST", b); await load(); await show(id);
          }, "Saved.") } }, "Save change")) : el("p", { class: "mut" }, "Closed."),
        el("h4", null, "Details"), form, el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { await api("/api/programmes/" + p.key + "/enrolments/" + id, "PATCH", { values: readInputs(form) }); await show(id); }, "Saved.") } }, "Save details"),
        el("p", null, "Current: ", Object.entries(e.data || {}).map(([k, v]) => k + " = " + dash(v)).join("; ") || "–"),
        el("h4", null, "Tasks"), table([{ label: "Task", get: (t) => t.title_en }, { label: "Due", get: (t) => t.due }, { label: "Status", get: (t) => t.status }, { label: "Role", get: (t) => t.owner_role }], e.tasks, "No tasks."),
        el("h4", null, "History"), table([{ label: "On", get: (x) => x.on }, { label: "What", get: (x) => x.kind + (x.to_state ? " → " + x.to_state : "") }, { label: "By", get: (x) => x.by },
          { label: "Detail", get: (x) => Object.entries(x.data || {}).filter(([, v]) => v !== null).map(([k, v]) => k + ": " + dash(v)).join("; ") }], e.events));
    }
    const stSel = el("select", { on: { change: () => { state = stSel.value; act(load); } } }, el("option", { value: "" }, "All open"), S.prog.states.map((s) => el("option", { value: s.key }, s.label_en)));
    const direct = el("div", { class: "filters" });
    if (p.can.enrol) {
      const code = el("input", { placeholder: p.entity === "household" ? "Household code" : "Person ID (OBS-P-…)" });
      direct.append(el("label", null, "Enrol directly (" + p.entity + ")", code),
        el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { const r = await api("/api/programmes/" + p.key + "/enrolments", "POST", { entity_type: p.entity, entity: code.value }); code.value = ""; await load(); await show(r.enrolment_id); }, "Enrolled.") } }, "Enrol"));
    }
    body.append(el("div", { class: "filters" }, wardFilter((v) => { ward = v; act(load); }), el("label", null, "State", stSel)), direct, list, detail);
    act(load);
  }

  // ------------------------------------------------------------------ priority (bands)
  async function priority(body) {
    const p = S.prog;
    const d = await api("/api/programmes/" + p.key + "/priority").catch((e) => ({ error: e.message }));
    if (d.error) { body.append(el("p", { class: "error" }, d.error)); return; }
    if (!d.lists) {
      body.append(el("p", { class: "note" }, "Counts only for your role (1-4 shown as <5)."),
        table([{ label: "Area", get: (r) => r.label }].concat(p.bands.map((b) => ({ label: b.label_en, n: true, get: (r) => fmt(r.bands[b.key]) })), [{ label: "Total", n: true, get: (r) => fmt(r.total) }]), d.wards));
      return;
    }
    body.append(el("p", { class: "note" }, "Highest score first; unverified households are proposals until the ASHA visits. Print or export the register for the ward."));
    d.wards.forEach((w) => body.append(el("h3", null, w.label), table([
      { label: "#", n: true, get: (r) => w.households.indexOf(r) + 1 }, { label: "Who", get: (r) => el("span", null, r.name || "(name hidden)", el("span", { class: "ml-t" }, r.entity)) },
      { label: "Band", get: (r) => el("span", { class: "badge " + r.band }, r.band || "–") }, { label: "Score", n: true, get: (r) => r.score },
      { label: "Factors", get: (r) => r.factors.join("; ") }, { label: "Help to evacuate", get: (r) => r.help },
      { label: "Verified", get: (r) => (r.verified ? "yes" : "not yet") }], w.households)));
  }

  // ------------------------------------------------------------------ screening form
  function screenForm(body) {
    const p = S.prog;
    const grid = el("div", { class: "form-grid" }, p.form.map((f) => input(f, "sf-")));
    const code = el("input", { id: "sf-code", placeholder: p.entity === "household" ? "Household code" : "Person ID (OBS-P-…)" });
    const res = el("p");
    body.append(el("label", { for: "sf-code" }, (p.entity === "household" ? "Household" : "Person") + " (scan or type)", code), grid,
      el("button", { type: "button", class: "btn primary", on: { click: () => act(async () => {
        const r = await api("/api/programmes/" + p.key + "/screen", "POST", { entity_type: p.entity, entity: code.value, answers: readInputs(grid) });
        res.textContent = r.candidate_id ? "Proposed for review: " + r.reasons.join(", ") + ". Not enrolled until someone accepts." : "Saved. Not proposed (no screening rule met).";
      }, "Saved.") } }, "Save screening"), res);
  }

  // ------------------------------------------------------------------ exports and facilities
  function exportsTab(body) {
    const p = S.prog;
    body.append(el("h3", null, ...bi("Exports", "എക്സ്പോർട്ട്")),
      table([{ label: "Export", get: (x) => x.label_en }, { label: "For", get: (x) => x.portal }, { label: "Columns", get: (x) => x.columns.join(", ") },
        { label: "Download", get: (x) => p.can.exports.includes(x.key) ? el("button", { type: "button", class: "btn small", on: { click: () => download("/api/programmes/" + p.key + "/exports/" + x.key + ".csv", p.key + "_" + x.key + ".csv") } }, "CSV") : "not for your role" }],
      p.exports, "No exports declared."));
    body.append(el("h3", null, ...bi("Referral targets", "റഫറൽ കേന്ദ്രങ്ങൾ")),
      table([{ label: "Type", get: (t) => t.label_en }], p.referral_targets, "None."),
      table([{ label: "Facility", get: (f) => f.name }, { label: "Type", get: (f) => f.facility_type }, { label: "Area", get: (f) => f.area }, { label: "Active", get: (f) => (f.active ? "yes" : "no") }], p.facilities, "No local facilities yet."));
    if (p.can.facilities && p.referral_targets.length) {
      const k = el("input", { placeholder: "key e.g. dmc_vypin" }), n = el("input", { placeholder: "Name" }), a = el("input", { placeholder: "Area" });
      const t = el("select", null, p.referral_targets.map((x) => el("option", { value: x.key }, x.label_en)));
      body.append(el("div", { class: "filters" }, el("label", null, "Key", k), el("label", null, "Name", n), el("label", null, "Type", t), el("label", null, "Area", a),
        el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { await api("/api/programmes/" + p.key + "/facilities", "POST", { key: k.value, name: n.value, facility_type: t.value, area: a.value }); await openProg(p.key); }, "Saved.") } }, "Add / update")));
    }
  }

  // ------------------------------------------------------------------ relief camps
  async function reliefTab(body) {
    const d = await api("/api/programmes/relief/camps?status=all").catch((e) => ({ error: e.message }));
    if (d.error) { body.append(el("p", { class: "error" }, d.error)); return; }
    if (S.prog.can.relief_manage) {
      const n = el("input", { placeholder: "Camp name (school / hall)" });
      const w = el("select", null, el("option", { value: "" }, "–"), S.prog.wards.map((x) => el("option", { value: x.id }, x.label)));
      const t = el("select", null, d.triggers.map((x) => el("option", { value: x }, x)));
      body.append(el("div", { class: "filters" }, el("label", null, "Open a camp", n), el("label", null, "Ward", w), el("label", null, "Why", t),
        el("button", { type: "button", class: "btn small primary", on: { click: () => act(async () => { await api("/api/programmes/relief/camps", "POST", { name: n.value, ward_id: w.value ? Number(w.value) : null, trigger: t.value }); renderProg(); }, "Camp opened.") } }, "Open")));
    }
    d.camps.forEach((c) => {
      const needs = el("div", { class: "form-grid" }, d.needs.map((f) => input(f, "rn-" + c.id + "-")));
      const code = el("input", { placeholder: "Household code (blank if none)" }), persons = el("input", { type: "number", min: 1, value: "1" });
      body.append(el("div", { class: "card" }, el("h3", null, c.name + " · " + c.status + (c.trigger ? " · " + c.trigger : "")),
        el("div", { class: "kpis" }, ["households_now", "persons_now", "priority_households_now", "persons_total"].map((k) => el("div", { class: "kpi" }, el("span", null, k.replace(/_/g, " ")), el("b", null, dash(c[k]))))),
        el("p", null, el("b", null, "Needs now: "), Object.entries(c.needs).map(([k, v]) => k.replace(/_/g, " ") + " " + v).join(", ") || "–"),
        c.status === "open" ? el("details", null, el("summary", null, "Register arrival"), el("div", { class: "filters" }, el("label", null, "Household", code), el("label", null, "Persons", persons)), needs,
          el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { await api("/api/programmes/relief/camps/" + c.id + "/stays", "POST", { household: code.value || null, persons: Number(persons.value), needs: readInputs(needs) }); renderProg(); }, "Registered.") } }, "Register")) : null,
        c.status === "open" && S.prog.can.relief_manage ? el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { await api("/api/programmes/relief/camps/" + c.id + "/close", "POST"); renderProg(); }, "Closed.") } }, "Close camp") : null,
        table([{ label: "Household", get: (s) => s.household || "(not registered)" }, { label: "Persons", n: true, get: (s) => s.persons }, { label: "Band", get: (s) => s.band },
          { label: "Arrived", get: (s) => s.arrived_on }, { label: "Left", get: (s) => s.left_on },
          { label: "", get: (s) => (!s.left_on && c.status === "open" ? el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { await api("/api/programmes/relief/stays/" + s.id + "/leave", "POST"); renderProg(); }) } }, "Left") : "") }], c.stays || [])));
    });
    if (!d.camps.length) body.append(el("p", { class: "mut" }, "No relief camps yet."));
  }

  // ------------------------------------------------------------------ my tasks (all programmes)
  async function renderMyTasks() {
    const box = clear($("#mytasks"));
    box.append(el("h2", null, ...bi("My programme tasks", "എന്റെ ജോലികൾ")));
    const sel = el("select", { on: { change: () => load(sel.value) } }, [["week", "Due this week"], ["overdue", "Overdue"], ["month", "Next 31 days"], ["all", "All open"]].map(([v, l]) => el("option", { value: v }, l)));
    const list = el("div");
    box.append(el("div", { class: "filters" }, el("label", null, "Show", sel)), list);
    async function load(due) {
      const d = await api("/api/programmes/tasks?due=" + due);
      clear(list);
      if (!d.tasks.length) { list.append(el("p", { class: "mut" }, "Nothing due.")); return; }
      d.tasks.forEach((t) => {
        const form = el("div", { class: "form-grid" }, (t.form || []).map((f) => input(f, "tk-" + t.id + "-")));
        list.append(el("details", { class: "card" }, el("summary", null, (t.overdue ? "OVERDUE · " : "") + t.due + " · " + t.programme_name + " · " + t.title_en + " · " + (t.name || t.entity) + (t.ward ? " · " + t.ward : "")),
          t.title_ml ? el("p", { class: "ml-t", lang: "ml" }, t.title_ml) : null, form,
          el("button", { type: "button", class: "btn small primary", on: { click: () => act(async () => { await api("/api/programmes/tasks/" + t.id, "POST", { status: "done", answers: readInputs(form) }); await load(due); }, "Done.") } }, "Done"), " ",
          el("button", { type: "button", class: "btn small", on: { click: () => act(async () => { await api("/api/programmes/tasks/" + t.id, "POST", { status: "not_done" }); await load(due); }, "Saved.") } }, "Could not do")));
      });
    }
    act(() => load("week"));
  }

  (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null).then(() => {
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { /* */ }
    if (S.token) start().catch(() => showLogin()); else showLogin();
  });
})();
