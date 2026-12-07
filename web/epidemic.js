/* Epidemic response page (Phase 1). No external libraries; builds the DOM with textContent only. */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const S = { token: null, meta: null, tab: "risk", lang: "en", resp: null, sitrep: null };

  // ------------------------------------------------------------ language (field-facing parts)
  const T = {
    en: { followups: "Follow-ups and verifications due", tasks: "My tasks", due: "Due", house: "Household",
      outcome: "Outcome", days_ill: "Days ill", work_days: "Workdays lost", school_days: "School days lost",
      care: "Care sought", notes: "Notes", save: "Save", done: "Done", not_done: "Not done", verify: "Verify",
      confirmed: "Confirmed ill", not_case: "Not a case", unreachable: "Could not reach", overdue: "overdue",
      none: "Nothing due.", day: "Day", reason: "Why", visit: "Visit", lang: "മലയാളം",
      verify_all: "Verify all for this household", verify_all_help: "Same report or visit: one choice for every person below.",
      verify_all_done: "Saved for all." },
    ml: { followups: "തുടർ സന്ദർശനങ്ങളും സ്ഥിരീകരണങ്ങളും", tasks: "എന്റെ ജോലികൾ", due: "അവസാന തീയതി",
      house: "വീട്", outcome: "ഫലം", days_ill: "അസുഖ ദിവസങ്ങൾ", work_days: "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ",
      school_days: "നഷ്ടപ്പെട്ട സ്കൂൾ ദിവസങ്ങൾ", care: "ചികിത്സ തേടിയത്", notes: "കുറിപ്പ്", save: "സേവ് ചെയ്യുക",
      done: "ചെയ്തു", not_done: "ചെയ്തില്ല", verify: "സ്ഥിരീകരിക്കുക", confirmed: "അസുഖം സ്ഥിരീകരിച്ചു",
      not_case: "രോഗമല്ല", unreachable: "ബന്ധപ്പെടാനായില്ല", overdue: "വൈകി", none: "ഒന്നുമില്ല.", day: "ദിവസം",
      reason: "കാരണം", visit: "സന്ദർശനം", lang: "English",
      verify_all: "ഈ വീട്ടിലെ എല്ലാം സ്ഥിരീകരിക്കുക", verify_all_help: "ഒരേ റിപ്പോർട്ട് / സന്ദർശനം: താഴെയുള്ള എല്ലാവർക്കും ഒരേ തീരുമാനം.",
      verify_all_done: "എല്ലാവർക്കും സേവ് ചെയ്തു." },
  };
  const CARE_ML = { none: "ഒന്നുമില്ല", home: "വീട്ടിൽ", pharmacy: "ഫാർമസി", govt: "സർക്കാർ ആശുപത്രി",
    private: "സ്വകാര്യ ആശുപത്രി", admitted: "അഡ്മിറ്റ്" };
  const t = (k) => (T[S.lang] && T[S.lang][k]) || T.en[k] || k;

  // ------------------------------------------------------------ helpers
  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "on") for (const [ev, fn] of Object.entries(v)) n.addEventListener(ev, fn);
      else if (k === "class") n.className = v;
      else if (k === "value") n.value = v;
      else if (k in n && typeof v !== "string") n[k] = v;
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false)
      n.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    return n;
  }
  const clear = (n) => { while (n.firstChild) n.removeChild(n.firstChild); return n; };
  function flash(msg, bad) {
    const f = $("#flash"); f.textContent = msg; f.style.color = bad ? "#9a2a0b" : "";
    setTimeout(() => { if (f.textContent === msg) f.textContent = ""; }, 6000);
  }
  async function api(path, method, body) {
    const r = await fetch(path, { method: method || "GET",
      headers: Object.assign({ Authorization: "Bearer " + S.token }, body ? { "Content-Type": "application/json" } : {}),
      body: body ? JSON.stringify(body) : undefined });
    if (r.status === 401) { logout(); throw new Error("Please sign in again."); }
    const ct = r.headers.get("content-type") || "";
    const data = ct.includes("json") ? await r.json() : await r.text();
    if (!r.ok) throw new Error((data && data.detail) ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : r.statusText);
    return data;
  }
  async function act(fn, ok) {
    try { await fn(); if (ok) flash(ok); } catch (e) { flash(e.message, true); }
  }
  const lvl = (l, ml) => el("span", { class: "lvl " + l }, l + (ml && S.lang === "ml" ? " · " + ml : ""));
  const can = (k) => S.meta && S.meta.can[k];
  const short = (iso) => iso ? iso.replace("T", " ").slice(0, 16) : "-";

  // ------------------------------------------------------------ auth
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
  $("#logout").addEventListener("click", logout);
  $("#lang-btn").addEventListener("click", () => { S.lang = S.lang === "en" ? "ml" : "en"; $("#lang-btn").textContent = t("lang"); render(); });
  $("#tabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]"); if (!b) return;
    S.tab = b.dataset.tab; render();
  });

  async function start() {
    S.meta = await api("/api/epidemic/meta");
    $("#login").hidden = true; $("#app").hidden = false;
    $("#who").textContent = `${S.meta.username} (${S.meta.role})`;
    const show = { risk: can("risk"), responses: can("responses"), tasks: can("tasks"), playbooks: can("responses") || S.meta.role === "asha",
      settings: can("run") || S.meta.role === "scientist" };
    document.querySelectorAll("#tabs [data-tab]").forEach((b) => { b.hidden = !show[b.dataset.tab]; });
    if (!show[S.tab]) S.tab = Object.keys(show).find((k) => show[k]) || "risk";
    render();
  }

  function render() {
    document.querySelectorAll("#tabs [data-tab]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === S.tab)));
    ["risk", "responses", "tasks", "playbooks", "settings"].forEach((k) => { $("#tab-" + k).hidden = k !== S.tab; });
    ({ risk: renderRisk, responses: renderResponses, tasks: renderTasks, playbooks: renderPlaybooks, settings: renderSettings })[S.tab]()
      .catch((e) => flash(e.message, true));
  }

  // ------------------------------------------------------------ 1. ward risk
  async function renderRisk() {
    const box = clear($("#tab-risk"));
    const d = await api("/api/epidemic/risk");
    box.appendChild(el("div", { class: "ep-bar" },
      el("h2", {}, "Ward risk this week", el("span", { class: "ml-t" }, "ഈ ആഴ്ചയിലെ വാർഡ് അപകടസാധ്യത")),
      can("run") ? el("button", { class: "btn small primary", on: { click: () => act(async () => { await api("/api/epidemic/risk/run", "POST"); await renderRisk(); }, "Ranking updated.") } }, "Run now") : null));
    box.appendChild(el("p", { class: "mut" }, d.week_start ? `Week starting ${d.week_start}` + (d.run ? ` · run ${short(d.run.at)} (${d.run.trigger}${d.run.by ? ", " + d.run.by : ""})` : "") : "No ranking yet.",
      d.counts === "suppressed" ? " · Counts under 5 are hidden for your role." : ""));
    if (!d.rows.length) return;
    const showReasons = d.counts !== "none";
    const rows = d.rows.filter((r) => r.level !== "low");
    const low = d.rows.length - rows.length;
    box.appendChild(el("table", { class: "ep" },
      el("thead", {}, el("tr", {}, el("th", {}, "Ward"), el("th", {}, "Disease"), el("th", {}, "Level"),
        showReasons ? el("th", {}, "Main reasons") : null, el("th", {}, "Advice"))),
      el("tbody", {}, rows.map((r) => el("tr", {},
        el("td", {}, r.unit_label), el("td", {}, r.disease_en, el("span", { class: "ml-t" }, r.disease_ml || "")),
        el("td", {}, lvl(r.level, r.level_ml), r.prev_level && r.prev_level !== r.level ? el("span", { class: "ml-t" }, `last week ${r.prev_level}`) : null),
        showReasons ? el("td", {}, el("ul", {}, (r.reasons || []).map((x) => el("li", {}, x)))) : null,
        el("td", { class: "small" }, S.lang === "ml" ? r.advice_ml : r.advice_en))))));
    box.appendChild(el("p", { class: "mut small" }, `${low} ward × disease combinations are LOW. ${d.note || ""}`));
  }

  // ------------------------------------------------------------ 2-3. responses
  async function renderResponses() {
    const box = clear($("#tab-responses"));
    const list = await api("/api/epidemic/responses");
    const left = el("div", { class: "card" }, el("h2", {}, "Responses"),
      can("run") ? el("button", { class: "btn small", on: { click: () => act(async () => { await api("/api/epidemic/responses/sync", "POST"); await renderResponses(); }, "Alerts checked.") } }, "Check IDSP alerts now") : null,
      list.length ? null : el("p", { class: "empty" }, "No responses yet."),
      list.map((r) => el("div", { class: "resp-item", "aria-current": String(S.resp === r.id), tabindex: "0",
        on: { click: () => { S.resp = r.id; S.sitrep = null; renderResponses(); } } },
        el("strong", {}, `#${r.id} ${r.title}`), el("br"),
        el("span", { class: r.status === "approved" || r.status === "closed" ? "ok-l" : "draft" }, r.status),
        " ", r.outbreak_declared ? el("span", { class: "pill red" }, "outbreak declared") : null,
        r.needs.length ? el("span", { class: "pill warn" }, "needs " + r.needs.join(", ").toUpperCase()) : null,
        el("span", { class: "ml-t" }, `${r.trigger_kind} · ${short(r.triggered_at)}${r.hours_to_approval !== null ? " · " + r.hours_to_approval + " h to approval" : ""}`))));
    const right = el("div", { class: "card", id: "resp-detail" });
    box.appendChild(el("div", { class: "grid2" }, left, right));
    if (!S.resp && list.length) S.resp = list[0].id;
    if (S.resp) await renderDetail(right);
  }

  function inputCell(obj, key, editable, type) {
    if (!editable) return el("span", {}, obj[key] === undefined || obj[key] === null ? "" : String(obj[key]));
    if (type === "check") return el("input", { type: "checkbox", checked: obj[key] !== false, on: { change: (e) => { obj[key] = e.target.checked; } } });
    if (type === "role") return el("select", { on: { change: (e) => { obj[key] = e.target.value; } } },
      ["asha", "jphn", "mo", "dso", "coordinator", "ward", "lab"].map((r) => el("option", { value: r, selected: obj[key] === r }, r)));
    if (type === "area") return el("textarea", { value: obj[key] || "", on: { input: (e) => { obj[key] = e.target.value; } } });
    if (type === "num") return el("input", { type: "number", value: obj[key], on: { input: (e) => { obj[key] = Number(e.target.value); } } });
    return el("input", { type: "text", value: obj[key] || "", on: { input: (e) => { obj[key] = e.target.value; } } });
  }

  async function renderDetail(box) {
    clear(box);
    const r = await api(`/api/epidemic/responses/${S.resp}`);
    const editable = can("edit_plan") && (r.status === "drafted" || r.status === "mo_approved");
    const approved = r.status === "approved" || r.status === "closed";
    box.appendChild(el("div", { class: "ep-bar" }, el("h2", {}, `#${r.id} ${r.title}`),
      el("span", { class: approved ? "ok-l" : "draft" }, r.label || r.status)));
    if (r.outbreak_declared) box.appendChild(el("p", {}, el("span", { class: "pill red" }, `Outbreak declared by DSO ${r.declared_by} at ${short(r.declared_at)}`)));
    if (r.playbook && !r.playbook.approved) box.appendChild(el("p", { class: "error" }, `Playbook ${r.playbook.key} v${r.playbook.version}: ${r.playbook.banner}`));
    if (r.dso_countersign_needed) box.appendChild(el("p", { class: "error" }, "A DSO-level alert joined after approval: DSO countersignature needed."));
    box.appendChild(el("p", {}, r.summary || ""));
    box.appendChild(el("p", { class: "mut small" }, `Trigger: ${r.trigger || "-"}. Status ${r.status}; MO ${r.mo_by || "-"} ${short(r.mo_at)}; DSO ${r.dso_level ? (r.dso_by || "required") : "not required"} ${short(r.dso_at)}.`));

    // actions
    box.appendChild(el("h3", {}, "Actions"));
    box.appendChild(el("table", { class: "ep ed" }, el("thead", {}, el("tr", {}, el("th", {}, "Use"), el("th", {}, "Action"), el("th", {}, "Owner"), el("th", {}, "Due"))),
      el("tbody", {}, r.actions.map((a) => el("tr", {},
        el("td", {}, inputCell(a, "include", editable, "check")),
        el("td", {}, a.clinical ? el("span", { class: "pill warn" }, "clinical: MO decides") : null, inputCell(a, "text_en", editable && !a.clinical, "area"),
          el("span", { class: "ml-t" }, a.text_ml || ""), a.kind === "magics" ? el("span", { class: "pill" }, "MAGICS → Project Hub") : null),
        el("td", {}, inputCell(a, "owner_role", editable, "role")), el("td", {}, inputCell(a, "due", editable)))))));
    // households
    box.appendChild(el("h3", {}, `Households to visit (${r.households.length})`));
    if (r.households.length) box.appendChild(el("table", { class: "ep ed" },
      el("thead", {}, el("tr", {}, el("th", {}, "Use"), el("th", {}, "Household"), el("th", {}, "Why"), el("th", {}, "Priority"))),
      el("tbody", {}, r.households.map((h) => el("tr", {},
        el("td", {}, inputCell(h, "include", editable, "check")),
        el("td", { class: "mono" }, h.hh_id, h.head_name ? el("span", { class: "ml-t" }, h.head_name) : null),
        el("td", { class: "small" }, h.reasons.join("; ")),
        el("td", { class: "small" }, h.vulnerable.length ? el("span", { class: "pill warn" }, h.vulnerable.join(", ")) : "-"))))));
    // sources and stock
    box.appendChild(el("h3", {}, "Water sources to test"));
    box.appendChild(r.sources.length ? el("table", { class: "ep ed" }, el("tbody", {}, r.sources.map((s) => el("tr", {},
      el("td", {}, inputCell(s, "include", editable, "check")), el("td", {}, s.label), el("td", { class: "small" }, s.reason),
      el("td", {}, (s.owner_role || "").toUpperCase()), el("td", {}, short(s.due)))))) : el("p", { class: "empty" }, "None in this playbook."));
    box.appendChild(el("h3", {}, "Stock estimate"));
    box.appendChild(el("table", { class: "ep ed" }, el("tbody", {}, r.stock.map((s) => el("tr", {},
      el("td", {}, s.item), el("td", {}, inputCell(s, "quantity", editable, "num")), el("td", {}, s.unit), el("td", { class: "small mut" }, s.basis))))));
    box.appendChild(el("p", { class: "mut small" }, r.stock_note || ""));
    // advisory and notes
    const adv = r.advisory || {};
    box.appendChild(el("details", {}, el("summary", {}, "Ward advisory (needs MO approval before any public use)"),
      el("div", { class: "ed" }, el("label", {}, "English"), inputCell(adv, "en", editable, "area"),
        el("label", {}, "മലയാളം (machine-assisted)"), inputCell(adv, "ml", editable, "area"))));
    const notes = { notes: r.notes || "" };
    box.appendChild(el("div", { class: "ed" }, el("label", {}, "Notes"), inputCell(notes, "notes", editable, "area")));

    const buttons = el("div", { class: "acts noprint" });
    if (editable) buttons.appendChild(el("button", { class: "btn small", on: { click: () => act(async () => {
      await api(`/api/epidemic/responses/${r.id}/plan`, "PUT", { actions: r.actions, households: r.households, sources: r.sources,
        stock: r.stock, advisory: adv, notes: notes.notes });
      await renderDetail(box); }, "Edits saved (logged).") } }, "Save edits"));
    if (r.needs.includes("mo") && can("approve_mo")) buttons.appendChild(el("button", { class: "btn small ok", on: { click: () => act(async () => { await api(`/api/epidemic/responses/${r.id}/approve`, "POST"); await renderResponses(); }, "Approved by MO.") } }, "Approve (MO)"));
    if (r.needs.includes("dso") && can("approve_dso")) buttons.appendChild(el("button", { class: "btn small ok", on: { click: () => act(async () => { await api(`/api/epidemic/responses/${r.id}/approve`, "POST"); await renderResponses(); }, "Approved by DSO.") } }, "Approve (DSO)"));
    if (can("declare") && !r.outbreak_declared && r.status !== "closed") buttons.appendChild(el("button", { class: "btn small", on: { click: () => {
      const note = window.prompt("Declare an outbreak for this response? Add a note (official declaration follows the IHIP / state process).");
      if (note === null) return;
      act(async () => { await api(`/api/epidemic/responses/${r.id}/declare`, "POST", { note }); await renderDetail(box); }, "Marked declared.");
    } } }, "Mark outbreak declared (DSO)"));
    if (can("close") && r.status !== "closed") buttons.appendChild(el("button", { class: "btn small", on: { click: () => {
      const note = window.prompt("What was done? (required to close)");
      if (!note) return;
      act(async () => { await api(`/api/epidemic/responses/${r.id}/close`, "POST", { note }); await renderResponses(); }, "Closed; closure report drafted.");
    } } }, "Close response"));
    if (approved && (S.meta.role === "coordinator" || can("approve_mo") || can("approve_dso") || S.meta.role === "admin"))
      buttons.appendChild(el("button", { class: "btn small", on: { click: () => act(async () => {
        const data = await api(`/api/epidemic/responses/${r.id}/project-hub.json`);
        const a = el("a", { href: URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })), download: `epidemic-response-${r.id}.json` });
        document.body.appendChild(a); a.click(); a.remove(); }) } }, "Project Hub checklist (JSON)"));
    box.appendChild(buttons);
    if (r.hub_export && r.hub_export.webhook) box.appendChild(el("p", { class: "mut small" }, `Project Hub webhook: ${r.hub_export.webhook.ok ? "sent" : "failed"} ${short(r.hub_export.webhook.at)}`));

    // evaluation
    if (r.evaluation && Object.keys(r.evaluation).length) {
      box.appendChild(el("h3", {}, "Before / after"));
      box.appendChild(el("table", { class: "ep" }, el("thead", {}, el("tr", {}, el("th", {}, ""), el("th", {}, "Cases / week"), el("th", {}, "Unsafe water share"), el("th", {}, "Workdays lost / week"))),
        el("tbody", {}, Object.entries(r.evaluation).flatMap(([k, ev]) => [
          el("tr", {}, el("td", {}, `${k}: before`), el("td", {}, ev.before.cases_per_week), el("td", {}, String(ev.before.unsafe_share)), el("td", {}, ev.before.workdays_per_week)),
          el("tr", {}, el("td", {}, `${k}: after`), el("td", {}, ev.after.cases_per_week), el("td", {}, String(ev.after.unsafe_share)), el("td", {}, ev.after.workdays_per_week))]))));
    }
    // sitreps
    box.appendChild(el("h3", {}, "Situation reports"));
    const srow = el("div", { class: "acts noprint" });
    if (can("sitrep_draft")) ["48h", "closure"].forEach((k) => srow.appendChild(el("button", { class: "btn small", on: { click: () => act(async () => {
      const s = await api(`/api/epidemic/responses/${r.id}/sitreps`, "POST", { kind: k }); S.sitrep = s.id; await renderDetail(box); }, "Draft ready.") } }, `Draft ${k} report`)));
    r.sitreps.forEach((s) => srow.appendChild(el("button", { class: "btn small" + (S.sitrep === s.id ? " primary" : ""), on: { click: () => { S.sitrep = s.id; renderDetail(box); } } }, `${s.kind} · ${s.status}`)));
    box.appendChild(srow);
    if (S.sitrep) await renderSitrep(box);
    box.appendChild(el("details", { class: "noprint" }, el("summary", {}, "Audit log"),
      el("pre", { class: "log" }, r.log.map((x) => `${short(x.at)}  ${x.username || "system"} (${x.role || "-"})  ${x.action}  ${JSON.stringify(x.detail)}`).join("\n"))));
  }

  async function renderSitrep(box) {
    const s = await api(`/api/epidemic/sitreps/${S.sitrep}`);
    const view = el("div", { class: "sitrep-html" });
    view.innerHTML = s.html.replace(/^[\s\S]*<body>/, "").replace(/<\/body>[\s\S]*$/, "");   // server-escaped Markdown
    box.appendChild(el("p", {}, s.status === "approved" ? el("span", { class: "ok-l" }, `Approved by DSO ${s.approved_by}`) : el("span", { class: "draft" }, "AI-drafted (rules/template), for DSO review")));
    box.appendChild(view);
    const acts = el("div", { class: "acts noprint" }, el("button", { class: "btn small", on: { click: () => window.print() } }, "Print"),
      el("button", { class: "btn small", on: { click: () => {
        const a = el("a", { href: URL.createObjectURL(new Blob([s.markdown], { type: "text/markdown" })), download: `sitrep-${s.id}-${s.kind}.md` });
        document.body.appendChild(a); a.click(); a.remove(); } } }, "Markdown"));
    if (s.status !== "approved" && can("sitrep_draft")) {
      const ta = el("textarea", { value: s.markdown, rows: 14, style: "width:100%;font-family:monospace;font-size:12px" });
      box.appendChild(el("details", { class: "noprint" }, el("summary", {}, "Edit text"), ta,
        el("button", { class: "btn small", on: { click: () => act(async () => { await api(`/api/epidemic/sitreps/${s.id}`, "PUT", { markdown: ta.value }); await renderDetail(box.closest("#resp-detail") || box); }, "Saved.") } }, "Save text")));
    }
    if (s.status !== "approved" && can("sitrep_approve")) acts.appendChild(el("button", { class: "btn small ok", on: { click: () => act(async () => { await api(`/api/epidemic/sitreps/${s.id}/approve`, "POST"); await renderDetail(box); }, "Report approved.") } }, "Approve report (DSO)"));
    box.appendChild(acts);
  }

  // ------------------------------------------------------------ 4-5. tasks and follow-ups
  async function renderTasks() {
    const box = clear($("#tab-tasks"));
    if (can("followups")) {
      const d = await api("/api/epidemic/followups/due");
      box.appendChild(el("h2", {}, t("followups"), el("span", { class: "ml-t" }, `${d.due_now} · ${d.today}`)));
      if (!d.rows.length) box.appendChild(el("p", { class: "empty" }, t("none")));
      const groups = batches(d.rows), shown = new Set();
      d.rows.forEach((r) => {
        const g = r.batch && groups[r.batch];
        if (g && !shown.has(r.batch)) { shown.add(r.batch); box.appendChild(batchCard(g)); }
        box.appendChild(followupCard(r));
      });
    }
    const tasks = await api("/api/epidemic/tasks?kind=action,visit,review");
    box.appendChild(el("h2", {}, t("tasks")));
    if (!tasks.length) box.appendChild(el("p", { class: "empty" }, t("none")));
    tasks.forEach((x) => {
      const notes = el("input", { type: "text", placeholder: t("notes"), value: x.notes || "" });
      const go = (status) => act(async () => { await api(`/api/epidemic/tasks/${x.id}`, "POST", { status, notes: notes.value }); await renderTasks(); }, "Saved.");
      box.appendChild(el("div", { class: "task resp-item" },
        el("strong", {}, S.lang === "ml" && x.title_ml ? x.title_ml : x.title_en),
        S.lang === "ml" ? el("span", { class: "ml-t" }, x.title_en) : (x.title_ml ? el("span", { class: "ml-t" }, x.title_ml) : null),
        el("div", { class: "small" }, x.hh_id ? `${t("house")}: ${x.hh_id}${x.head_name ? " · " + x.head_name : ""} · ` : "",
          `${t("due")}: ${x.due || "-"}`, x.overdue ? el("span", { class: "pill red" }, t("overdue")) : null, ` · ${x.owner_role.toUpperCase()}`,
          x.response_id ? ` · response #${x.response_id}` : ""),
        x.detail ? el("div", { class: "small mut" }, x.detail) : null,
        el("div", { class: "acts ed" }, notes, el("button", { class: "btn small ok", on: { click: () => go("done") } }, t("done")),
          el("button", { class: "btn small", on: { click: () => go("not_done") } }, t("not_done")))));
    });
  }

  // Who is ill and what was reported (structured QR report): names only for roles that see names.
  function reportBlock(x) {
    if (!x) return null;
    const ml = S.lang === "ml";
    const sexL = { m: ml ? "പുരുഷൻ" : "male", f: ml ? "സ്ത്രീ" : "female", o: ml ? "മറ്റുള്ളവർ" : "other" };
    const ageL = { u5: "<5", "5_14": "5-14", "15_59": "15-59", "60p": "60+" };
    const who = [x.name, x.age != null ? `${x.age} y` : (x.age_group ? ageL[x.age_group] + " y" : null), x.sex ? sexL[x.sex] : null,
      x.name ? null : (x.member ? (ml ? "അംഗം" : "household member") : (ml ? "പട്ടികയിലില്ലാത്തയാൾ" : "not a listed member"))].filter(Boolean).join(", ");
    const sym = (ml ? x.symptoms_ml : x.symptoms_en) || [];
    const dang = (ml ? x.danger_ml : x.danger_en) || [];
    return el("div", { class: "small rep-who" },
      x.danger ? el("div", { class: "danger-line" }, "⚠ " + (ml ? "അപകട ലക്ഷണം" : "DANGER SIGNS") + (dang.length ? ": " + dang.join(", ") : "")) : null,
      el("div", {}, el("b", {}, (ml ? "ആർക്ക്: " : "Who: ")), who || "-"),
      sym.length ? el("div", {}, el("b", {}, ml ? "ലക്ഷണങ്ങൾ: " : "Symptoms: "), sym.join(", ") + (x.other_text ? ` (${x.other_text})` : "")) : null,
      el("div", {}, x.onset ? `${ml ? "തുടങ്ങിയത്" : "Onset"}: ${x.onset}` : "", x.fever_days ? ` · ${ml ? "പനി ദിവസം" : "fever days"}: ${x.fever_days}` : "",
        x.care ? ` · ${ml ? "ചികിത്സ" : "care"}: ${x.care}` : "", x.ill_count > 1 ? ` · ${x.ill_count} ${ml ? "പേർക്ക് അസുഖം" : "ill in the house"}` : "",
        x.query_ref ? ` · ${x.query_ref}` : "", x.source === "public_qr" ? ` · ${ml ? "QR റിപ്പോർട്ട്" : "QR report"}` : ""));
  }

  // Several pending verifications of one household from the same report / visit (server `batch` key, 2 or more).
  function batches(rows) {
    const g = {};
    rows.forEach((r) => { if (r.kind === "verify" && r.batch) (g[r.batch] = g[r.batch] || []).push(r); });
    Object.keys(g).forEach((k) => { if (g[k].length < 2) delete g[k]; });
    return g;
  }

  function batchCard(rows) {
    const note = el("input", { type: "text", placeholder: t("notes") });
    const go = (outcome) => act(async () => {
      await api("/api/epidemic/verify-batch", "POST", { task_ids: rows.map((r) => r.id), outcome, note: note.value });
      await renderTasks(); }, t("verify_all_done"));
    const r0 = rows[0];
    return el("div", { class: "resp-item ed batch-card" + (rows.some((r) => r.danger) ? " danger-card" : "") },
      el("strong", {}, `${t("verify_all")} (${rows.length})`),
      el("div", { class: "small" }, `${t("house")}: `, el("span", { class: "mono" }, r0.hh_id || "-"),
        r0.head_name ? ` · ${r0.head_name}` : "", r0.report && r0.report.query_ref ? ` · ${r0.report.query_ref}` : ""),
      el("div", { class: "small mut" }, t("verify_all_help")),
      el("div", { class: "acts" }, note,
        el("button", { class: "btn small ok", on: { click: () => go("confirmed") } }, t("confirmed")),
        el("button", { class: "btn small", on: { click: () => go("not_case") } }, t("not_case")),
        el("button", { class: "btn small", on: { click: () => go("unreachable") } }, t("unreachable"))));
  }

  function followupCard(r) {
    const head = el("div", {}, el("strong", {}, S.lang === "ml" && r.title_ml ? r.title_ml : r.title_en),
      el("div", { class: "small" }, `${t("house")}: `, el("span", { class: "mono" }, r.hh_id || "-"),
        r.head_name ? ` · ${r.head_name}` : "", r.house_name ? ` (${r.house_name})` : "", ` · ${t("due")}: ${r.due || "-"}`,
        r.overdue ? el("span", { class: "pill red" }, t("overdue")) : null),
      r.detail ? el("div", { class: "small mut" }, r.detail) : null, reportBlock(r.report));
    const card = el("div", { class: "resp-item ed" + (r.danger ? " danger-card" : "") }, head);
    if (r.kind === "verify") {
      const note = el("input", { type: "text", placeholder: t("notes") });
      const go = (outcome) => act(async () => { await api(`/api/epidemic/verify/${r.id}`, "POST", { outcome, note: note.value }); await renderTasks(); }, "Saved.");
      card.appendChild(el("div", { class: "acts" }, note,
        el("button", { class: "btn small ok", on: { click: () => go("confirmed") } }, t("confirmed")),
        el("button", { class: "btn small", on: { click: () => go("not_case") } }, t("not_case")),
        el("button", { class: "btn small", on: { click: () => go("unreachable") } }, t("unreachable"))));
      return card;
    }
    const f = { outcome: el("select", {}, el("option", { value: "" }, "—"), S.meta.outcomes.map((o) => el("option", { value: o.code }, S.lang === "ml" ? o.ml : o.code.replace("_", " ")))),
      days_ill: el("input", { type: "number", min: 0, max: 200 }), work_days: el("input", { type: "number", min: 0, max: 200 }),
      school_days: el("input", { type: "number", min: 0, max: 200 }),
      care: el("select", {}, el("option", { value: "" }, "—"), S.meta.care.map((c) => el("option", { value: c }, S.lang === "ml" ? CARE_ML[c] : c))),
      notes: el("input", { type: "text" }) };
    const num = (n) => (n.value === "" ? null : Number(n.value));
    card.appendChild(el("div", { class: "fgrid" },
      el("label", {}, t("outcome"), f.outcome), el("label", {}, t("days_ill"), f.days_ill), el("label", {}, t("work_days"), f.work_days),
      el("label", {}, t("school_days"), f.school_days), el("label", {}, t("care"), f.care), el("label", {}, t("notes"), f.notes)));
    card.appendChild(el("button", { class: "btn small ok", on: { click: () => {
      if (!f.outcome.value) { flash(t("outcome") + "?", true); return; }
      act(async () => { await api(`/api/epidemic/followups/${r.id}`, "POST", { outcome: f.outcome.value, days_ill: num(f.days_ill),
        work_days: num(f.work_days), school_days: num(f.school_days), care: f.care.value || null, notes: f.notes.value || null }); await renderTasks(); }, "Saved.");
    } } }, t("save")));
    return card;
  }

  // ------------------------------------------------------------ 8. playbooks
  async function renderPlaybooks() {
    const box = clear($("#tab-playbooks"));
    const rows = await api("/api/epidemic/playbooks");
    box.appendChild(el("h2", {}, "Playbooks"));
    box.appendChild(el("p", { class: "mut small" }, "A changed playbook file becomes a new version and needs MO and DSO approval again. Clinical measures are always 'MO to decide per state protocol'."));
    rows.forEach((pb) => {
      const b = pb.body;
      box.appendChild(el("details", { class: "resp-item" },
        el("summary", {}, `${pb.title} · v${pb.version} `, el("span", { class: pb.approved ? "ok-l" : "draft" }, pb.status)),
        el("p", { class: "small" }, `MO: ${pb.mo_by ? pb.mo_by + " " + short(pb.mo_at) : "not yet"} · DSO: ${pb.dso_by ? pb.dso_by + " " + short(pb.dso_at) : "not yet"}`),
        el("p", { class: "small mut" }, b.references || ""),
        el("table", { class: "ep" }, el("thead", {}, el("tr", {}, el("th", {}, "Action"), el("th", {}, "Owner"), el("th", {}, "Within (hours)"))),
          el("tbody", {}, (b.actions || []).map((a) => el("tr", {}, el("td", {}, a.text_en, el("span", { class: "ml-t" }, a.text_ml || "")),
            el("td", {}, a.owner_role.toUpperCase()), el("td", {}, a.deadline_hours))))),
        el("p", { class: "small" }, "Stock per household / case / source: " + (b.stock || []).map((s) => s.item).join(", ")),
        pb.learning && pb.learning.length ? el("p", { class: "small" }, "Learning: " + pb.learning.map((l) => `#${l.response_id} ${l.horizon} cases/wk ${l.change.cases_per_week}`).join("; ")) : null,
        ((can("approve_mo") && !pb.mo_by) || (can("approve_dso") && !pb.dso_by)) ? el("button", { class: "btn small ok", on: { click: () => act(async () => {
          await api(`/api/epidemic/playbooks/${pb.id}/approve`, "POST"); await renderPlaybooks(); }, "Approval recorded.") } }, `Approve as ${S.meta.role.toUpperCase()}`) : null));
    });
  }

  // ------------------------------------------------------------ settings (DSO edits)
  async function renderSettings() {
    const box = clear($("#tab-settings"));
    const s = await api("/api/epidemic/settings");
    const dso = can("weights");
    box.appendChild(el("h2", {}, "Ranking weights"));
    const vals = {};
    box.appendChild(el("table", { class: "ep ed" }, el("tbody", {}, s.weights.map((w) => el("tr", {}, el("td", {}, w.label),
      el("td", {}, dso ? el("input", { type: "number", step: "0.1", value: w.value, on: { input: (e) => { vals[w.key] = Number(e.target.value); } } }) : String(w.value)),
      el("td", { class: "mut small" }, `default ${w.default}`))))));
    if (dso) box.appendChild(el("button", { class: "btn small ok", on: { click: () => act(async () => { await api("/api/epidemic/settings/weights", "PUT", { values: vals }); await renderSettings(); }, "Weights saved (logged).") } }, "Save weights"));
    box.appendChild(el("h2", {}, "Priority diseases"));
    const chosen = new Set(s.diseases.codes);
    box.appendChild(el("div", { class: "acts" }, s.diseases.all.map((d) => el("label", {}, el("input", { type: "checkbox", checked: chosen.has(d.code), disabled: !dso,
      on: { change: (e) => { if (e.target.checked) chosen.add(d.code); else chosen.delete(d.code); } } }), ` ${d.en}`))));
    box.appendChild(el("p", { class: "mut small" }, s.diseases.approved ? `Approved by ${s.diseases.approved}` : "Default list: not yet approved by the DSO."));
    if (dso) box.appendChild(el("button", { class: "btn small ok", on: { click: () => act(async () => { await api("/api/epidemic/settings/diseases", "PUT", { codes: [...chosen] }); await renderSettings(); }, "Disease list approved.") } }, "Approve disease list"));
    box.appendChild(el("details", {}, el("summary", {}, "Change history"),
      el("pre", { class: "log" }, s.history.map((h) => `${short(h.at)} ${h.by} ${h.action} ${JSON.stringify(h.detail)}`).join("\n"))));
  }

  // ------------------------------------------------------------ boot
  (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null).then(() => {
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { S.token = null; }
    if (S.token) start().catch(() => showLogin()); else showLogin();
  });
})();
