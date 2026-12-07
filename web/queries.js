/* Queries inbox: household questions, incident reports and symptom reports from the QR pages.
   Filter, assign, reply (the reply shows on the household's private page when the item came from a logged-in home),
   change status, see the audit trail. No external libraries. Malayalam is machine-assisted; English is the reference. */
(function () {
  "use strict";
  const T = {
    en: { title: "Queries inbox", username: "Username", password: "Password", signin: "Sign in", signout: "Sign out",
      dashboard: "Dashboard", intro: "Questions, incident reports and symptom reports sent from household QR pages.",
      status: "Status", kind: "Type", category: "Category", ward: "Ward", age: "Age", assigned: "Assigned",
      items: "Items", detail: "Details", pick: "Pick an item.", all: "All", any_age: "Any age", d1: "Last 24 hours",
      d7: "Last 7 days", d30: "Last 30 days", me: "Assigned to me", none_asg: "Not assigned",
      new: "New", in_progress: "In progress", answered: "Answered", closed: "Closed",
      question: "Question", incident: "Incident", symptom: "Symptom report",
      anon: "anonymous (QR page, not logged in)", home: "from the logged-in household", phone: "Call-back phone",
      household: "Household", reply: "Reply", reply_ph: "Plain words. Shown to the household on its private page.",
      send: "Send reply", assign_to: "Assign to", save: "Save", set_status: "Change status", note: "Note",
      trail: "Audit trail", nothing: "Nothing here.", saved: "Saved.", readonly: "Your role can read the inbox but not act on it.",
      epi: "Also in the epidemic verification path (ASHA verification task)", reply_old: "Reply sent",
      sess_end: "Session ended. Sign in again.", login_fail: "Sign-in failed.", days: "days", unassigned: "(nobody)",
      danger: "DANGER SIGNS", danger_open: "open reports with danger signs", who: "Who is ill", member: "member",
      visitor: "not a listed member", ill: "ill in the house", onset: "Started", fever_days: "Fever days", care: "Seen a doctor",
      symptoms: "Symptoms", reply_pref: "Wants the reply", consent: "Agreed to be called", where: "Where", seen_on: "Seen on",
      yes: "yes", no: "no", yrs: "y", other_text: "Other" },
    ml: { title: "ചോദ്യങ്ങളുടെ ഇൻബോക്സ്", username: "ഉപയോക്തൃനാമം", password: "പാസ്‌വേഡ്", signin: "പ്രവേശിക്കുക",
      signout: "പുറത്തുകടക്കുക", dashboard: "ഡാഷ്ബോർഡ്", intro: "വീടുകളിലെ QR പേജിൽ നിന്ന് വന്ന ചോദ്യങ്ങളും റിപ്പോർട്ടുകളും.",
      status: "നില", kind: "തരം", category: "വിഭാഗം", ward: "വാർഡ്", age: "പഴക്കം", assigned: "ചുമതല",
      items: "ഇനങ്ങൾ", detail: "വിശദാംശങ്ങൾ", pick: "ഒരു ഇനം തിരഞ്ഞെടുക്കുക.", all: "എല്ലാം", any_age: "ഏതും",
      d1: "24 മണിക്കൂർ", d7: "7 ദിവസം", d30: "30 ദിവസം", me: "എനിക്ക്", none_asg: "ആർക്കുമില്ല",
      new: "പുതിയത്", in_progress: "നടപടിയിൽ", answered: "മറുപടി നൽകി", closed: "അവസാനിച്ചു",
      question: "ചോദ്യം", incident: "സംഭവം", symptom: "ലക്ഷണ റിപ്പോർട്ട്",
      anon: "അജ്ഞാതം (ലോഗിൻ ഇല്ല)", home: "ലോഗിൻ ചെയ്ത വീട്ടിൽ നിന്ന്", phone: "തിരികെ വിളിക്കാനുള്ള ഫോൺ",
      household: "വീട്", reply: "മറുപടി", reply_ph: "ലളിതമായ ഭാഷ. വീടിന്റെ സ്വകാര്യ പേജിൽ കാണിക്കും.",
      send: "മറുപടി അയയ്ക്കുക", assign_to: "ചുമതലപ്പെടുത്തുക", save: "സേവ്", set_status: "നില മാറ്റുക", note: "കുറിപ്പ്",
      trail: "ഓഡിറ്റ് രേഖ", nothing: "ഒന്നുമില്ല.", saved: "സേവ് ചെയ്തു.", readonly: "നിങ്ങൾക്ക് കാണാം, മാറ്റം വരുത്താനാവില്ല.",
      epi: "പകർച്ചവ്യാധി സ്ഥിരീകരണ പാതയിലും ഉണ്ട്", reply_old: "അയച്ച മറുപടി",
      sess_end: "സെഷൻ അവസാനിച്ചു. വീണ്ടും പ്രവേശിക്കുക.", login_fail: "പ്രവേശിക്കാനായില്ല.", days: "ദിവസം", unassigned: "(ആരുമില്ല)",
      danger: "അപകട ലക്ഷണങ്ങൾ", danger_open: "അപകട ലക്ഷണമുള്ള തുറന്ന റിപ്പോർട്ടുകൾ", who: "ആർക്കാണ് അസുഖം", member: "അംഗം",
      visitor: "പട്ടികയിലില്ലാത്തയാൾ", ill: "പേർക്ക് അസുഖം", onset: "തുടങ്ങിയത്", fever_days: "പനി ദിവസം", care: "ഡോക്ടറെ കാണിച്ചോ",
      symptoms: "ലക്ഷണങ്ങൾ", reply_pref: "മറുപടി വേണ്ടത്", consent: "വിളിക്കാൻ സമ്മതം", where: "എവിടെ", seen_on: "കണ്ട ദിവസം",
      yes: "ഉണ്ട്", no: "ഇല്ല", yrs: "വ", other_text: "മറ്റുള്ളവ" },
  };
  const S = { token: null, lang: "en", meta: null, items: [], sel: null };
  const $ = (s) => document.querySelector(s);
  const t = (k) => (T[S.lang][k] || T.en[k] || k);
  const lbl = (o) => (o ? (S.lang === "ml" ? o.ml || o.en : o.en) : "");

  function el(tag, props, ...kids) {
    const e = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => {
      if (v == null || v === false) return;
      if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v);
    });
    kids.flat().forEach((k) => { if (k != null && k !== false) e.append(k instanceof Node ? k : document.createTextNode(String(k))); });
    return e;
  }
  function flash(msg, kind) { const f = $("#flash"); f.textContent = msg || ""; f.className = "q-flash " + (kind || ""); }
  async function api(path, opts) {
    opts = opts || {};
    const headers = { Authorization: "Bearer " + S.token };
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
    const r = await fetch(path, { method: opts.method || "GET", headers, body: opts.body });
    if (r.status === 401) { logout(); throw new Error(t("sess_end")); }
    const body = await r.json().catch(() => null);
    if (!r.ok) { let d = body && body.detail; if (Array.isArray(d)) d = d.map((x) => x.msg).join("; "); throw new Error(d || "Request failed (" + r.status + ")"); }
    return body;
  }
  function applyLang() {
    document.documentElement.lang = S.lang;
    document.querySelectorAll("[data-i]").forEach((n) => { n.textContent = t(n.getAttribute("data-i")); });
    $("#lang-btn").textContent = S.lang === "en" ? "മലയാളം" : "English";
    if (S.meta) { fillFilters(); renderList(); renderDetail(); }
  }
  function showLogin() { $("#login").hidden = false; $("#app").hidden = true; applyLang(); }
  function logout() { S.token = null; try { sessionStorage.removeItem("obs_token"); } catch (e) { /* blocked */ } showLogin(); }
  $("#logout").addEventListener("click", logout);
  $("#lang-btn").addEventListener("click", () => { S.lang = S.lang === "en" ? "ml" : "en"; applyLang(); });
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

  function opt(value, text, cur) { const o = el("option", { value }, text); if (String(cur) === String(value)) o.selected = true; return o; }
  function fillFilters() {
    const m = S.meta;
    const keep = (id) => ($(id).value || "");
    const st = keep("#f-status") || "new,in_progress", kd = keep("#f-kind"), ct = keep("#f-cat"), wd = keep("#f-ward"),
      ag = keep("#f-age"), as = keep("#f-asg");
    $("#f-status").replaceChildren(opt("new,in_progress", t("new") + " + " + t("in_progress"), st), opt("all", t("all"), st),
      ...m.statuses.map((s) => opt(s, t(s), st)));
    $("#f-kind").replaceChildren(opt("", t("all"), kd), ...m.kinds.map((k) => opt(k, t(k), kd)));
    $("#f-cat").replaceChildren(opt("", t("all"), ct), ...Object.keys(m.categories).map((k) => opt(k, lbl(m.categories[k]), ct)));
    $("#f-ward").replaceChildren(opt("", t("all"), wd), ...m.wards.map((w) => opt(w.id, w.label, wd)));
    $("#f-age").replaceChildren(opt("", t("any_age"), ag), opt("1", t("d1"), ag), opt("7", t("d7"), ag), opt("30", t("d30"), ag));
    $("#f-asg").replaceChildren(opt("", t("all"), as), opt("me", t("me"), as), opt("none", t("none_asg"), as));
  }
  ["#f-status", "#f-kind", "#f-cat", "#f-ward", "#f-age", "#f-asg"].forEach((id) => $(id).addEventListener("change", load));

  async function load() {
    const p = new URLSearchParams();
    const st = $("#f-status").value;
    if (st && st !== "all") p.set("status", st);
    [["kind", "#f-kind"], ["category", "#f-cat"], ["ward_id", "#f-ward"], ["max_age_days", "#f-age"], ["assigned", "#f-asg"]]
      .forEach(([k, id]) => { if ($(id).value) p.set(k, $(id).value); });
    try {
      const r = await api("/api/helpdesk/items?" + p.toString());
      S.items = r.items;
      $("#counts").replaceChildren(...(r.danger_open ? [el("span", { class: "q-chip q-danger" }, "⚠ " + r.danger_open + " " + t("danger_open"))] : []),
        ...S.meta.statuses.map((s) => el("span", { class: "q-chip" }, t(s) + ": " + (r.counts[s] || 0))));
      renderList();
    } catch (e) { flash(e.message, "bad"); }
  }
  function what(x) {
    const m = S.meta;
    if (x.kind === "incident") return t("incident") + ": " + lbl(m.incidents[x.incident_type]);
    if (x.kind === "symptom") return t("symptom") + (x.symptoms.length ? ": " + x.symptoms.map((c) => lbl(m.symptoms[c]) || c).join(", ") : "");
    return t("question") + ": " + lbl(m.categories[x.category]);
  }
  function personText(p, anon) {
    const m = S.meta;
    const age = p.age != null ? p.age + " " + t("yrs") : lbl(m.age_groups[p.age_group]);
    return [p.name, age, p.sex ? lbl(m.sex[p.sex]) : null, p.name || anon ? null : (p.member ? t("member") : t("visitor"))].filter(Boolean).join(", ");
  }
  function whoText(d, anon) { return (d.persons || []).map((p) => personText(p, anon)).join(" · ") || "—"; }
  function detailBlock(x) {
    const d = x.detail, m = S.meta;
    if (!d) return [];
    const out = [];
    const row = (k, v) => (v == null || v === "" ? null : el("tr", null, el("th", null, t(k)), el("td", null, v)));
    if (x.kind === "symptom") {
      if (d.danger && d.danger.length) out.push(el("div", { class: "q-dbox", role: "alert" }, el("b", null, "⚠ " + t("danger") + ": "),
        d.danger.map((c) => lbl(m.danger[c]) || c).join(", ")));
      else if (x.danger) out.push(el("div", { class: "q-dbox", role: "alert" }, el("b", null, "⚠ " + t("danger"))));
      out.push(el("table", { class: "q-tab" },
        el("tr", null, el("th", null, t("who")), el("td", null, el("ul", { class: "q-ppl" }, (d.persons || []).map((p) => el("li", null, personText(p, x.via === "public")))),
          d.ill_count && d.ill_count > (d.persons || []).length ? el("div", null, d.ill_count + " " + t("ill")) : null)),
        row("symptoms", (d.symptoms || []).map((c) => lbl(m.symptoms[c]) || c).join(", ")),
        row("other_text", d.other_text),
        row("onset", (d.onset_date || "") + (d.onset ? " (" + lbl(m.onset[d.onset]) + ")" : "")),
        row("fever_days", d.fever_days),
        row("care", d.care ? lbl(m.care[d.care]) + (d.care_where ? " · " + d.care_where : "") : null)));
    } else if (x.kind === "question") {
      out.push(el("table", { class: "q-tab" }, row("reply_pref", d.reply_pref ? lbl(m.reply_prefs[d.reply_pref]) : null),
        row("consent", d.consent == null ? null : d.consent ? t("yes") : t("no"))));
    } else if (x.kind === "incident") {
      out.push(el("table", { class: "q-tab" }, row("where", [d.where ? lbl(m.where[d.where]) : null, d.place].filter(Boolean).join(" · ")),
        row("seen_on", d.seen_on)));
    }
    return out;
  }
  function renderList() {
    const list = $("#list");
    if (!S.items.length) { list.replaceChildren(el("p", { class: "mut" }, t("nothing"))); return; }
    list.replaceChildren(...S.items.map((x) => el("div", { class: "q-item" + (S.sel && S.sel.id === x.id ? " sel" : ""), tabindex: "0",
      onclick: () => openItem(x.id), onkeydown: (e) => { if (e.key === "Enter") openItem(x.id); } },
      el("div", { class: "q-top" }, x.danger ? el("span", { class: "q-dpill" }, "⚠ " + t("danger")) : null,
        el("b", null, x.ref), el("span", { class: "q-st " + x.status }, t(x.status)), el("span", null, what(x)),
        el("span", { class: "mut" }, x.ward || ""), el("span", { class: "mut" }, (x.age_days || 0) + " " + t("days")),
        x.assigned_to ? el("span", { class: "mut" }, "→ " + x.assigned_to) : null),
      x.detail && x.detail.persons ? el("div", { class: "q-who" }, t("who") + ": " + whoText(x.detail, x.via === "public")) : null,
      el("div", { class: "q-text" }, (x.text || "").slice(0, 160)))));
  }
  async function openItem(id) {
    try { S.sel = await api("/api/helpdesk/items/" + id); renderList(); renderDetail(); }
    catch (e) { flash(e.message, "bad"); }
  }
  function renderDetail() {
    const box = $("#detail");
    const x = S.sel;
    if (!x) { box.replaceChildren(el("h2", null, t("detail")), el("p", { class: "mut" }, t("pick"))); return; }
    const kids = [el("h2", null, x.ref + " · " + what(x)),
      el("div", { class: "q-top" }, el("span", { class: "q-st " + x.status }, t(x.status)), el("span", null, x.ward || ""),
        el("span", { class: "mut" }, x.via === "household" ? t("home") : t("anon")), el("span", { class: "mut" }, (x.created_at || "").slice(0, 16).replace("T", " "))),
      ...detailBlock(x),
      el("p", { class: "q-text" }, x.text || "")];
    if (x.household) kids.push(el("p", null, t("household") + ": ", el("a", { href: "/staff/hh/" + encodeURIComponent(x.hh_id) }, x.household)));
    if (x.phone) kids.push(el("p", null, t("phone") + ": ", el("a", { href: "tel:" + x.phone }, x.phone)));
    if (x.in_epidemic_path) kids.push(el("p", { class: "mut" }, t("epi")));
    if (x.reply) kids.push(el("p", null, el("b", null, t("reply_old") + " (" + (x.replied_by || "") + ")")), el("div", { class: "q-reply" }, x.reply));
    if (S.meta.can_act) {
      const ta = el("textarea", { placeholder: t("reply_ph"), "aria-label": t("reply") });
      const rs = el("select", null, opt("answered", t("answered"), "answered"), opt("in_progress", t("in_progress")), opt("closed", t("closed")));
      kids.push(el("h3", null, t("reply")), ta, el("div", { class: "q-row" }, rs,
        el("button", { class: "btn primary small", type: "button", onclick: () => act("reply", { text: ta.value, status: rs.value }) }, t("send"))));
      const us = el("select", null, opt("", t("unassigned"), x.assigned_to || ""), ...S.meta.users.map((u) => opt(u.username, u.username + " · " + u.name + " (" + u.role + ")", x.assigned_to || "")));
      kids.push(el("div", { class: "q-row" }, el("label", null, t("assign_to"), us),
        el("button", { class: "btn small", type: "button", onclick: () => act("assign", { username: us.value || null }) }, t("save"))));
      const ss = el("select", null, ...S.meta.statuses.map((s) => opt(s, t(s), x.status)));
      const note = el("input", { type: "text", placeholder: t("note"), maxlength: "500" });
      kids.push(el("div", { class: "q-row" }, el("label", null, t("set_status"), ss), note,
        el("button", { class: "btn small", type: "button", onclick: () => act("status", { status: ss.value, note: note.value || null }) }, t("save"))));
    } else kids.push(el("p", { class: "mut" }, t("readonly")));
    kids.push(el("h3", null, t("trail")), el("ul", { class: "q-ev" }, (x.events || []).map((e) =>
      el("li", null, e.at.slice(0, 16).replace("T", " ") + " · " + (e.by || "") + " · " + e.action +
        (e.detail ? " " + JSON.stringify(e.detail) : "")))));
    box.replaceChildren(...kids);
  }
  async function act(kind, json) {
    try {
      await api("/api/helpdesk/items/" + S.sel.id + "/" + kind, { method: "POST", json });
      flash(t("saved"), "good");
      await openItem(S.sel.id); await load();
    } catch (e) { flash(e.message, "bad"); }
  }

  async function start() {
    try { S.meta = await api("/api/helpdesk/meta"); }
    catch (e) { $("#login-error").textContent = e.message; showLogin(); return; }
    $("#login").hidden = true; $("#app").hidden = false;
    fillFilters(); applyLang(); await load();
  }
  (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null).then(() => {
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { S.token = null; }
    if (S.token) start(); else showLogin();
  });
})();
