/* Onboarding page, "Geography changes" tab and ASHA roster edits. Loaded before onboarding.js, which exposes
   window.OBS_ONB (api, esc, flash, S, lang). No external libraries. Malayalam is machine-assisted; English is the
   reference. */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const O = () => window.OBS_ONB;
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const T = {
    en: {
      lsgi: "LSGI", wards_h: "Wards (active and retired)", ward: "Ward", name_en: "Name (English)", name_ml: "Name (Malayalam)",
      site: "Site", hh: "Households", issued: "Issued here", status: "Status", active: "Active", inactive: "Inactive", edit: "Edit",
      save: "Save", cancel: "Cancel", deactivate: "Deactivate", reactivate: "Reactivate",
      edit_note: "The ward number can be changed only while no household was issued in the ward (codes carry the ward at issue). New wards: Geography tab, \"Add or update one ward\".",
      sets_h: "Delimitation / re-numbering (ward sets)",
      sets_note: "1. Create a ward set (a new version of the ward list). 2. Add its wards and the old-to-new mapping. 3. Preview (nothing changes). 4. Apply: old wards are kept as inactive history, households move to their new ward, ASHAs follow. Where one old ward splits into several new wards, its households go to the ward review list. Household codes never change.",
      set_label: "Label (e.g. 2025)", set_year: "Year", set_create: "Create ward set", set_pick: "Ward set", no_sets: "No ward sets yet.",
      set_status: "draft / applied / cancelled", wards_n: "wards", maps_n: "mappings",
      set_wards: "Wards of this set", set_wards_csv: "Wards CSV (ward_no, ward_name_en, ward_name_ml, site_code)",
      map_csv: "Mapping CSV (lsgd_code, old_ward_no, new_ward_no)", dl_map: "Mapping template", dl_wards: "Wards template",
      upload: "Upload", choose_file: "Choose a CSV file first.", preview: "Preview (dry run)", apply: "Apply",
      confirm_apply: "I have checked the preview and want to apply it", cancel_set: "Cancel this draft",
      old_ward: "Old ward", new_wards: "New ward(s)", outcome: "What happens", asha_n: "ASHA assignments",
      o_move: "households move", o_review: "households go to ward review", o_retire: "retired (no mapping)",
      blocking: "Cannot apply yet", warnings: "Notes", moved: "Households moving", to_review: "Households to review",
      applied: "Applied", saved: "Saved", row: "Row", field: "Field", message: "Problem",
      review_h: "Ward review (households of a split ward)", review_none: "Nothing waiting.", hh_code: "Household", from_ward: "Old ward",
      choose: "Choose ward", assign: "Assign",
      history_h: "Ward history", history_load: "Show history", when: "When", by: "By", action: "Action", detail: "Detail",
      versions: "Versions", all_wards: "All wards ever", log: "Change log", asha_hist: "Ended ASHA assignments",
      ended: "Ended", reason: "Reason", role: "Role", name: "Name", phone: "Phone", username: "Username",
      add_asha: "Add one ASHA", asha_name: "ASHA name", asha_phone: "ASHA phone", primary: "primary", backup: "backup",
      asha_added: "ASHA added", pw_once: "Initial password (shown only now)", move_to: "Move to ward", set_role: "Role",
      deact_asha: "Deactivate ASHA", react_asha: "Reactivate", accounts_h: "ASHA accounts", edit_asha_h: "Change an assignment",
      confirm_deact: "Disable this account and end all her ward assignments?", ash_active: "Account", none: "–",
      ward_edit: "Ward edited", ward_added: "Ward added", ward_deactivate: "Ward deactivated", ward_reactivate: "Ward reactivated",
      ward_retired: "Ward retired", ward_created: "Ward created", set_created: "Ward set created", set_applied: "Ward set applied",
      set_cancelled: "Ward set cancelled", asha_assigned: "ASHA assigned", asha_change: "ASHA assignment changed",
      asha_removed: "ASHA assignment removed", asha_person_changed: "New person on ASHA username", asha_phone_moved: "ASHA phone moved to another account", asha_deactivated: "ASHA deactivated", asha_reactivated: "ASHA reactivated",
      ward_review_resolved: "Ward review settled",
    },
    ml: {
      lsgi: "തദ്ദേശ സ്ഥാപനം", wards_h: "വാർഡുകൾ (സജീവം, നിർത്തിയത്)", ward: "വാർഡ്", name_en: "പേര് (ഇംഗ്ലീഷ്)", name_ml: "പേര് (മലയാളം)",
      site: "സൈറ്റ്", hh: "വീടുകൾ", issued: "ഇവിടെ നൽകിയത്", status: "നില", active: "സജീവം", inactive: "നിർത്തിയത്", edit: "മാറ്റുക",
      save: "സേവ്", cancel: "റദ്ദാക്കുക", deactivate: "നിർത്തുക", reactivate: "വീണ്ടും തുടങ്ങുക",
      edit_note: "വാർഡിൽ വീടുകൾ നൽകിയിട്ടില്ലെങ്കിൽ മാത്രമേ വാർഡ് നമ്പർ മാറ്റാനാകൂ (കോഡിൽ നൽകിയ സമയത്തെ വാർഡ് ഉണ്ട്). പുതിയ വാർഡ്: ഭൂമിശാസ്ത്രം ടാബ്.",
      sets_h: "വാർഡ് പുനർനിർണയം / പുനർനമ്പറിങ് (വാർഡ് സെറ്റ്)",
      sets_note: "1. വാർഡ് സെറ്റ് ഉണ്ടാക്കുക. 2. വാർഡുകളും പഴയ-പുതിയ മാപ്പിങ്ങും ചേർക്കുക. 3. പ്രിവ്യൂ (ഒന്നും മാറില്ല). 4. നടപ്പാക്കുക: പഴയ വാർഡുകൾ ചരിത്രമായി നിലനിൽക്കും, വീടുകൾ പുതിയ വാർഡിലേക്കും ആശമാർ അവരോടൊപ്പവും മാറും. ഒരു വാർഡ് പലതായി പിരിഞ്ഞാൽ വീടുകൾ വാർഡ് പരിശോധനാ പട്ടികയിൽ വരും. വീട് കോഡുകൾ മാറില്ല.",
      set_label: "ലേബൽ (ഉദാ. 2025)", set_year: "വർഷം", set_create: "വാർഡ് സെറ്റ് ഉണ്ടാക്കുക", set_pick: "വാർഡ് സെറ്റ്", no_sets: "വാർഡ് സെറ്റുകൾ ഇല്ല.",
      set_status: "ഡ്രാഫ്റ്റ് / നടപ്പാക്കി / റദ്ദാക്കി", wards_n: "വാർഡുകൾ", maps_n: "മാപ്പിങ്",
      set_wards: "ഈ സെറ്റിലെ വാർഡുകൾ", set_wards_csv: "വാർഡ് CSV (ward_no, ward_name_en, ward_name_ml, site_code)",
      map_csv: "മാപ്പിങ് CSV (lsgd_code, old_ward_no, new_ward_no)", dl_map: "മാപ്പിങ് ടെംപ്ലേറ്റ്", dl_wards: "വാർഡ് ടെംപ്ലേറ്റ്",
      upload: "അപ്‌ലോഡ്", choose_file: "ആദ്യം ഒരു CSV ഫയൽ തിരഞ്ഞെടുക്കുക.", preview: "പ്രിവ്യൂ (ഡ്രൈ റൺ)", apply: "നടപ്പാക്കുക",
      confirm_apply: "പ്രിവ്യൂ പരിശോധിച്ചു, നടപ്പാക്കണം", cancel_set: "ഈ ഡ്രാഫ്റ്റ് റദ്ദാക്കുക",
      old_ward: "പഴയ വാർഡ്", new_wards: "പുതിയ വാർഡ്", outcome: "സംഭവിക്കുന്നത്", asha_n: "ആശ ചുമതലകൾ",
      o_move: "വീടുകൾ മാറും", o_review: "വീടുകൾ വാർഡ് പരിശോധനയിലേക്ക്", o_retire: "നിർത്തും (മാപ്പിങ് ഇല്ല)",
      blocking: "ഇപ്പോൾ നടപ്പാക്കാനാവില്ല", warnings: "കുറിപ്പുകൾ", moved: "മാറുന്ന വീടുകൾ", to_review: "പരിശോധിക്കേണ്ട വീടുകൾ",
      applied: "നടപ്പാക്കി", saved: "സേവ് ചെയ്തു", row: "വരി", field: "ഫീൽഡ്", message: "പ്രശ്നം",
      review_h: "വാർഡ് പരിശോധന (പിരിഞ്ഞ വാർഡിലെ വീടുകൾ)", review_none: "ഒന്നും ബാക്കിയില്ല.", hh_code: "വീട്", from_ward: "പഴയ വാർഡ്",
      choose: "വാർഡ് തിരഞ്ഞെടുക്കുക", assign: "നൽകുക",
      history_h: "വാർഡ് ചരിത്രം", history_load: "ചരിത്രം കാണിക്കുക", when: "സമയം", by: "ചെയ്തത്", action: "പ്രവൃത്തി", detail: "വിവരം",
      versions: "പതിപ്പുകൾ", all_wards: "ഇതുവരെയുള്ള എല്ലാ വാർഡുകൾ", log: "മാറ്റങ്ങളുടെ രേഖ", asha_hist: "അവസാനിച്ച ആശ ചുമതലകൾ",
      ended: "അവസാനിച്ചത്", reason: "കാരണം", role: "ചുമതല", name: "പേര്", phone: "ഫോൺ", username: "യൂസർനെയിം",
      add_asha: "ഒരു ആശയെ ചേർക്കുക", asha_name: "ആശയുടെ പേര്", asha_phone: "ആശയുടെ ഫോൺ", primary: "പ്രാഥമിക", backup: "ബാക്കപ്പ്",
      asha_added: "ആശയെ ചേർത്തു", pw_once: "ആദ്യ പാസ്‌വേഡ് (ഇപ്പോൾ മാത്രം)", move_to: "വാർഡിലേക്ക് മാറ്റുക", set_role: "ചുമതല",
      deact_asha: "ആശയെ നിർത്തുക", react_asha: "വീണ്ടും തുടങ്ങുക", accounts_h: "ആശ അക്കൗണ്ടുകൾ", edit_asha_h: "ചുമതല മാറ്റുക",
      confirm_deact: "ഈ അക്കൗണ്ട് നിർത്തി എല്ലാ വാർഡ് ചുമതലകളും അവസാനിപ്പിക്കണോ?", ash_active: "അക്കൗണ്ട്", none: "–",
      ward_edit: "വാർഡ് മാറ്റി", ward_added: "വാർഡ് ചേർത്തു", ward_deactivate: "വാർഡ് നിർത്തി", ward_reactivate: "വാർഡ് വീണ്ടും തുടങ്ങി",
      ward_retired: "വാർഡ് നിർത്തലാക്കി", ward_created: "വാർഡ് ഉണ്ടാക്കി", set_created: "വാർഡ് സെറ്റ് ഉണ്ടാക്കി", set_applied: "വാർഡ് സെറ്റ് നടപ്പാക്കി",
      set_cancelled: "വാർഡ് സെറ്റ് റദ്ദാക്കി", asha_assigned: "ആശയെ നിയോഗിച്ചു", asha_change: "ആശ ചുമതല മാറ്റി",
      asha_removed: "ആശ ചുമതല നീക്കി", asha_person_changed: "ആശ യൂസർനെയിമിൽ പുതിയ ആൾ", asha_phone_moved: "ആശയുടെ ഫോൺ മറ്റൊരു അക്കൗണ്ടിലേക്ക് മാറ്റി", asha_deactivated: "ആശയെ നിർത്തി", asha_reactivated: "ആശയെ വീണ്ടും തുടങ്ങി",
      ward_review_resolved: "വാർഡ് പരിശോധന പൂർത്തിയായി",
    },
  };
  const t = (k) => { const l = O() ? O().lang() : "en"; return (T[l] && T[l][k]) || T.en[k] || k; };

  const G = { lsgiId: null, wards: [], sets: [], setId: null, preview: null, review: [], accounts: [], history: null, ashas: [], roster: [] };
  const BASE = "/api/onboarding";
  const lsgiOptions = () => O().S.lsgis.map((l) => `<option value="${l.id}"${String(l.id) === String(G.lsgiId) ? " selected" : ""}>${esc(l.lsgd_code || l.district + "-" + l.lsgi_no)} · ${esc(l.name_en)}</option>`).join("");
  const wardLabel = (w) => `${Number(w.ward_no)} ${w.name_en || ""}`.trim();
  const fmtDetail = (d) => Object.entries(d || {}).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.map((x) => (x && typeof x === "object" ? JSON.stringify(x) : x)).join(" → ") : (v && typeof v === "object" ? JSON.stringify(v) : v)}`).join("; ");
  const errTable = (errs) => !errs || !errs.length ? "" :
    `<table><thead><tr><th>${t("row")}</th><th>${t("field")}</th><th>${t("message")}</th></tr></thead><tbody>${errs.map((e) => `<tr><td>${esc(e.row)}</td><td class="mono">${esc(e.field)}</td><td>${esc(e.message)}</td></tr>`).join("")}</tbody></table>`;

  async function download(name) {
    const r = await fetch(`${BASE}/templates/${name}.csv`, { headers: { Authorization: "Bearer " + O().S.token } });
    if (!r.ok) throw new Error("Download failed (" + r.status + ")");
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url; a.download = name + ".csv"; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  async function upload(sel, url) {
    const f = $(sel) && $(sel).files[0];
    if (!f) { O().flash(t("choose_file"), true); return null; }
    const fd = new FormData(); fd.append("file", f);
    return O().api(url, { method: "POST", body: fd });
  }

  // ------------------------------------------------------------ loading
  async function loadLsgi() {
    if (!O().S.lsgis.length) return;
    if (!G.lsgiId || !O().S.lsgis.some((l) => String(l.id) === String(G.lsgiId))) G.lsgiId = O().S.lsgis[0].id;
    const l = O().S.lsgis.find((x) => String(x.id) === String(G.lsgiId));
    G.wards = l.wards || [];
    G.sets = await O().api(`${BASE}/lsgi/${G.lsgiId}/ward-sets`);
    if (G.setId && !G.sets.some((s) => s.id === G.setId)) { G.setId = null; G.preview = null; }
    if (!G.setId) { const d = G.sets.filter((s) => s.status === "draft"); G.setId = d.length ? d[d.length - 1].id : null; G.preview = null; }
    G.review = await O().api(`${BASE}/ward-review`);
  }
  async function loadAsha() {
    G.accounts = await O().api(`${BASE}/asha-accounts`);
  }
  async function refresh() {
    if (!O() || !O().S.user || !["admin", "coordinator"].includes(O().S.user.role)) return;
    try { await Promise.all([loadLsgi(), loadAsha()]); } catch (e) { O().flash(e.message, true); }
    render();
  }

  // ------------------------------------------------------------ rendering
  function renderWards() {
    const rows = G.wards.map((w) => `<tr${w.active === false ? ' style="opacity:.6"' : ""}><td>${Number(w.ward_no)}</td><td>${esc(w.name_en)}</td><td>${esc(w.name_ml || "")}</td>` +
      `<td>${esc(w.site_code || "")}</td><td>${w.households}</td><td>${w.issued}</td><td>${esc(t(w.active === false ? "inactive" : "active"))}${w.delimitation_year ? " · " + esc(w.delimitation_year) : ""}</td><td>` +
      (w.active === false
        ? `<button class="btn small" type="button" data-act="ward-react" data-id="${w.id}">${esc(t("reactivate"))}</button>`
        : `<button class="btn small" type="button" data-act="ward-edit" data-id="${w.id}">${esc(t("edit"))}</button> <button class="btn small" type="button" data-act="ward-deact" data-id="${w.id}">${esc(t("deactivate"))}</button>`) + "</td></tr>").join("");
    return `<h3>${esc(t("wards_h"))}</h3><p class="onb-note">${esc(t("edit_note"))}</p>
      <div id="gc-edit"></div>
      <div class="scroll"><table><thead><tr><th>${t("ward")}</th><th>${t("name_en")}</th><th>${t("name_ml")}</th><th>${t("site")}</th><th>${t("hh")}</th><th>${t("issued")}</th><th>${t("status")}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function renderSets() {
    const opts = G.sets.map((s) => `<option value="${s.id}"${s.id === G.setId ? " selected" : ""}>${esc(s.label)} · ${esc(s.status)} · ${s.wards} ${esc(t("wards_n"))}, ${s.mappings} ${esc(t("maps_n"))}</option>`).join("");
    const cur = G.sets.find((s) => s.id === G.setId);
    const draft = cur && cur.status === "draft";
    let html = `<h3>${esc(t("sets_h"))}</h3><p class="onb-note">${esc(t("sets_note"))}</p>
      <form id="gc-newset" class="onb-grid"><label><span class="req">${esc(t("set_label"))}</span><input name="label" required maxlength="40"></label>
        <label><span>${esc(t("set_year"))}</span><input name="year" type="number" min="1990" max="2100"></label>
        <div class="onb-acts"><button class="btn primary" type="submit">${esc(t("set_create"))}</button></div></form>`;
    if (!G.sets.length) return html + `<p class="onb-note">${esc(t("no_sets"))}</p>`;
    html += `<div class="onb-grid"><label><span>${esc(t("set_pick"))}</span><select id="gc-set">${opts}</select></label></div>`;
    if (draft) {
      html += `<div class="onb-acts"><button class="btn small" type="button" data-act="tpl" data-name="wards">${esc(t("dl_wards"))}</button>
          <label>${esc(t("set_wards_csv"))} <input type="file" id="gc-wfile" accept=".csv,text/csv"></label>
          <button class="btn" type="button" data-act="set-wards-up">${esc(t("upload"))}</button></div>
        <div class="onb-acts"><button class="btn small" type="button" data-act="tpl" data-name="ward_map">${esc(t("dl_map"))}</button>
          <label>${esc(t("map_csv"))} <input type="file" id="gc-mfile" accept=".csv,text/csv"></label>
          <button class="btn" type="button" data-act="set-map-up">${esc(t("upload"))}</button></div>
        <div id="gc-up-errors"></div>
        <div class="onb-acts"><button class="btn primary" type="button" data-act="set-preview">${esc(t("preview"))}</button>
          <button class="btn small" type="button" data-act="set-cancel">${esc(t("cancel_set"))}</button></div>`;
    }
    html += `<div id="gc-preview">${renderPreview()}</div>`;
    return html;
  }

  function renderPreview() {
    const p = G.preview;
    if (!p) return "";
    const oc = { move: "o_move", review: "o_review", retire: "o_retire" };
    let h = "";
    if (p.errors.length) h += `<div class="onb-creds"><strong>${esc(t("blocking"))}</strong><ul>${p.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>`;
    if (p.warnings.length) h += `<p class="onb-note"><strong>${esc(t("warnings"))}:</strong> ${p.warnings.map(esc).join(" ")}</p>`;
    h += `<p>${esc(t("moved"))}: <strong>${p.households_moved}</strong> · ${esc(t("to_review"))}: <strong>${p.households_to_review}</strong></p>
      <div class="scroll"><table><thead><tr><th>${t("old_ward")}</th><th>${t("new_wards")}</th><th>${t("hh")}</th><th>${t("asha_n")}</th><th>${t("outcome")}</th></tr></thead><tbody>` +
      p.old_wards.map((r) => `<tr><td>${Number(r.old_ward_no)} ${esc(r.old_name)}</td><td>${r.new_ward_nos.map((n) => Number(n)).join(", ") || esc(t("none"))}</td><td>${r.households}</td><td>${r.asha_assignments}</td><td>${esc(t(oc[r.outcome]))}</td></tr>`).join("") + "</tbody></table></div>";
    if (p.can_apply && p.set.status === "draft") {
      h += `<div class="onb-acts"><label class="onb-check"><input type="checkbox" id="gc-confirm"> ${esc(t("confirm_apply"))}</label>
        <button class="btn primary" type="button" data-act="set-apply">${esc(t("apply"))}</button></div>`;
    }
    return h;
  }

  function renderReview() {
    const rows = G.review.map((r) => `<tr><td class="mono">${esc(r.hh_id)}</td><td>${esc((r.from_ward.ward_no ? Number(r.from_ward.ward_no) : "") + " " + (r.from_ward.ward_name || ""))}</td><td>` +
      `<select data-review-sel="${r.id}"><option value="">${esc(t("choose"))}</option>${r.candidates.map((c) => `<option value="${c.ward_id}">${Number(c.ward_no)} ${esc(c.ward_name || "")}</option>`).join("")}</select> ` +
      `<button class="btn small" type="button" data-act="review" data-id="${r.id}">${esc(t("assign"))}</button></td></tr>`).join("");
    return `<h3>${esc(t("review_h"))}</h3>` + (G.review.length ? `<div class="scroll"><table><thead><tr><th>${t("hh_code")}</th><th>${t("from_ward")}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` : `<p class="onb-note">${esc(t("review_none"))}</p>`);
  }

  function renderHistory() {
    const h = G.history;
    let html = `<h3>${esc(t("history_h"))}</h3><div class="onb-acts"><button class="btn small" type="button" data-act="history">${esc(t("history_load"))}</button></div>`;
    if (!h) return html;
    html += `<h4>${esc(t("versions"))}</h4><table><tbody>${h.sets.map((s) => `<tr><td>${esc(s.label)}${s.year ? " (" + esc(s.year) + ")" : ""}</td><td>${esc(s.status)}</td><td>${esc(s.applied_at || s.created_at || "")}</td><td>${esc(s.applied_by || s.created_by || "")}</td><td>${esc(fmtDetail(s.summary))}</td></tr>`).join("")}</tbody></table>`;
    html += `<h4>${esc(t("all_wards"))}</h4><div class="scroll"><table><tbody>${h.wards.map((w) => `<tr${w.active ? "" : ' style="opacity:.6"'}><td>${Number(w.ward_no)}</td><td>${esc(w.name_en)}</td><td>${esc(w.name_ml || "")}</td><td>${esc(t(w.active ? "active" : "inactive"))}</td><td>${esc(w.delimitation_year || "")}</td><td>${esc(w.retired_at || "")}</td></tr>`).join("")}</tbody></table></div>`;
    html += `<h4>${esc(t("log"))}</h4><div class="scroll"><table><thead><tr><th>${t("when")}</th><th>${t("by")}</th><th>${t("action")}</th><th>${t("ward")}</th><th>${t("detail")}</th></tr></thead><tbody>${h.log.map((x) => `<tr><td>${esc(x.at.replace("T", " ").slice(0, 16))}</td><td>${esc(x.by || "")}</td><td>${esc(t(x.action))}</td><td>${esc(x.ward || "")}</td><td>${esc(fmtDetail(x.detail))}</td></tr>`).join("")}</tbody></table></div>`;
    html += `<h4>${esc(t("asha_hist"))}</h4><div class="scroll"><table><thead><tr><th>${t("name")}</th><th>${t("ward")}</th><th>${t("role")}</th><th>${t("ended")}</th><th>${t("reason")}</th></tr></thead><tbody>${h.asha_history.map((x) => `<tr><td>${esc(x.name || x.username)}</td><td>${esc(x.ward || "")}</td><td>${esc(x.role)}</td><td>${esc(x.end_date)}</td><td>${esc(x.reason)}</td></tr>`).join("")}</tbody></table></div>`;
    return html;
  }

  function renderAshaEdit() {
    const el = $("#asha-edit");
    if (!el) return;
    const wardOpts = (cur) => G.wards.filter((w) => w.active !== false).map((w) => `<option value="${w.id}"${w.id === cur ? " selected" : ""}>${esc(wardLabel(w))}</option>`).join("");
    const roster = O().S.roster || [];
    const rows = roster.map((a) => `<tr><td>${esc(a.name)}</td><td class="mono">${esc(a.username)}</td><td><select data-asha-ward="${a.id}">${wardOpts(a.ward_id)}</select></td>` +
      `<td><select data-asha-role="${a.id}"><option value="primary"${a.role === "primary" ? " selected" : ""}>${esc(t("primary"))}</option><option value="backup"${a.role === "backup" ? " selected" : ""}>${esc(t("backup"))}</option></select></td>` +
      `<td><button class="btn small" type="button" data-act="asha-save" data-id="${a.id}">${esc(t("save"))}</button></td></tr>`).join("");
    const accts = G.accounts.map((a) => `<tr><td>${esc(a.name)}</td><td class="mono">${esc(a.username)}</td><td>${esc(t(a.active ? "active" : "inactive"))}</td><td>${a.assignments}</td><td>` +
      (a.active ? `<button class="btn small" type="button" data-act="asha-deact" data-user="${esc(a.username)}">${esc(t("deact_asha"))}</button>` : `<button class="btn small" type="button" data-act="asha-react" data-user="${esc(a.username)}">${esc(t("react_asha"))}</button>`) + "</td></tr>").join("");
    el.innerHTML = `<h3>${esc(t("add_asha"))}</h3>
      <form id="asha-one" class="onb-grid"><label><span>${esc(t("lsgi"))}</span><select name="lsgd_code">${O().S.lsgis.filter((l) => l.lsgd_code).map((l) => `<option value="${esc(l.lsgd_code)}">${esc(l.lsgd_code)} · ${esc(l.name_en)}</option>`).join("")}</select></label>
        <label><span class="req">${esc(t("ward"))}</span><input name="ward_no" type="number" min="1" required></label>
        <label><span class="req">${esc(t("asha_name"))}</span><input name="asha_name" required></label>
        <label><span class="req">${esc(t("asha_phone"))}</span><input name="asha_phone" inputmode="numeric" required></label>
        <label><span>${esc(t("role"))}</span><select name="role"><option value="primary">${esc(t("primary"))}</option><option value="backup">${esc(t("backup"))}</option></select></label>
        <div class="onb-acts"><button class="btn primary" type="submit">${esc(t("add_asha"))}</button></div></form>
      <div id="asha-one-out"></div>
      <h3>${esc(t("edit_asha_h"))}</h3><div class="scroll"><table><thead><tr><th>${t("name")}</th><th>${t("username")}</th><th>${t("move_to")}</th><th>${t("set_role")}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
      <h3>${esc(t("accounts_h"))}</h3><div class="scroll"><table><thead><tr><th>${t("name")}</th><th>${t("username")}</th><th>${t("ash_active")}</th><th>${t("asha_n")}</th><th></th></tr></thead><tbody>${accts}</tbody></table></div>`;
  }

  function render() {
    const root = $("#gchg-root");
    if (!root || !O()) return;
    root.innerHTML = `<h2>${esc(O().T[O().lang()].tab_gchg)}</h2>
      <div class="onb-grid"><label><span>${esc(t("lsgi"))}</span><select id="gc-lsgi">${lsgiOptions()}</select></label></div>
      ${renderWards()}${renderSets()}${renderReview()}${renderHistory()}`;
    renderAshaEdit();
  }

  // ------------------------------------------------------------ actions
  async function reloadAll() { await O().reloadAll(); }

  function editForm(w) {
    $("#gc-edit").innerHTML = `<form id="gc-ward-form" class="onb-grid" data-id="${w.id}"><label><span>${esc(t("ward"))}</span><input name="ward_no" type="number" min="1" value="${Number(w.ward_no)}"${w.issued ? " disabled" : ""}></label>
      <label><span>${esc(t("name_en"))}</span><input name="name_en" value="${esc(w.name_en)}"></label>
      <label><span>${esc(t("name_ml"))}</span><input name="name_ml" value="${esc(w.name_ml || "")}"></label>
      <label><span>${esc(t("site"))}</span><select name="site_code"><option value="">–</option>${O().S.sites.map((s) => `<option value="${esc(s.code)}"${s.code === w.site_code ? " selected" : ""}>${esc(s.code)} · ${esc(s.label)}</option>`).join("")}</select></label>
      <div class="onb-acts"><button class="btn primary" type="submit">${esc(t("save"))}</button> <button class="btn small" type="button" data-act="ward-edit-x">${esc(t("cancel"))}</button></div></form>`;
  }

  async function onClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const act = b.dataset.act, id = b.dataset.id;
    try {
      if (act === "ward-edit") editForm(G.wards.find((w) => String(w.id) === id));
      else if (act === "ward-edit-x") $("#gc-edit").innerHTML = "";
      else if (act === "ward-deact" || act === "ward-react") {
        await O().api(`${BASE}/wards/${id}/${act === "ward-deact" ? "deactivate" : "reactivate"}`, { method: "POST" });
        O().flash(t("saved")); await reloadAll();
      } else if (act === "tpl") await download(b.dataset.name);
      else if (act === "set-wards-up") {
        const r = await upload("#gc-wfile", `${BASE}/ward-sets/${G.setId}/wards/upload`);
        if (r) { O().flash(`${t("saved")}: ${r.wards_saved}`); await refresh(); $("#gc-up-errors").innerHTML = errTable(r.errors); }
      } else if (act === "set-map-up") {
        const r = await upload("#gc-mfile", `${BASE}/ward-sets/${G.setId}/map/upload`);
        if (r) { O().flash(r.errors.length ? r.errors.length + " ✗" : `${t("saved")}: ${r.saved}`, r.errors.length > 0); await refresh(); $("#gc-up-errors").innerHTML = errTable(r.errors); }
      } else if (act === "set-preview") {
        G.preview = await O().api(`${BASE}/ward-sets/${G.setId}/preview`);
        $("#gc-preview").innerHTML = renderPreview();
      } else if (act === "set-apply") {
        if (!$("#gc-confirm").checked) { O().flash(t("confirm_apply"), true); return; }
        const r = await O().api(`${BASE}/ward-sets/${G.setId}/apply`, { method: "POST", json: { confirm: true } });
        O().flash(`${t("applied")}: ` + fmtDetail(r.summary)); G.preview = null; await reloadAll();
      } else if (act === "set-cancel") {
        await O().api(`${BASE}/ward-sets/${G.setId}/cancel`, { method: "POST" }); G.setId = null; G.preview = null; await refresh();
      } else if (act === "review") {
        const sel = document.querySelector(`[data-review-sel="${id}"]`);
        if (!sel.value) return;
        await O().api(`${BASE}/ward-review/${id}`, { method: "POST", json: { ward_id: Number(sel.value) } });
        O().flash(t("saved")); await refresh();
      } else if (act === "history") {
        G.history = await O().api(`${BASE}/lsgi/${G.lsgiId}/history`); render();
      } else if (act === "asha-save") {
        const w = document.querySelector(`[data-asha-ward="${id}"]`), r = document.querySelector(`[data-asha-role="${id}"]`);
        await O().api(`${BASE}/asha-ward/${id}`, { method: "PATCH", json: { ward_id: Number(w.value), role: r.value } });
        O().flash(t("saved")); await reloadAll();
      } else if (act === "asha-deact") {
        if (!window.confirm(t("confirm_deact"))) return;
        await O().api(`${BASE}/asha/${encodeURIComponent(b.dataset.user)}/deactivate`, { method: "POST" });
        O().flash(t("saved")); await reloadAll();
      } else if (act === "asha-react") {
        await O().api(`${BASE}/asha/${encodeURIComponent(b.dataset.user)}/reactivate`, { method: "POST" });
        O().flash(t("saved")); await reloadAll();
      }
    } catch (err) { O().flash(err.message, true); }
  }

  async function onSubmit(e) {
    const f = e.target;
    if (f.id === "gc-newset") {
      e.preventDefault();
      try {
        const r = await O().api(`${BASE}/lsgi/${G.lsgiId}/ward-sets`, { method: "POST", json: { label: f.elements.label.value.trim(), year: f.elements.year.value ? Number(f.elements.year.value) : null, wards: [] } });
        G.setId = r.id; G.preview = null; O().flash(t("saved")); await refresh();
      } catch (err) { O().flash(err.message, true); }
    } else if (f.id === "gc-ward-form") {
      e.preventDefault();
      const body = { name_en: f.elements.name_en.value, name_ml: f.elements.name_ml.value, site_code: f.elements.site_code.value };
      if (!f.elements.ward_no.disabled) body.ward_no = f.elements.ward_no.value;
      try { await O().api(`${BASE}/wards/${f.dataset.id}`, { method: "PATCH", json: body }); O().flash(t("saved")); await reloadAll(); }
      catch (err) { O().flash(err.message, true); }
    } else if (f.id === "asha-one") {
      e.preventDefault();
      const v = Object.fromEntries(new FormData(f).entries());
      try {
        const r = await O().api(`${BASE}/asha`, { method: "POST", json: { lsgd_code: v.lsgd_code, ward_no: String(v.ward_no), asha_name: v.asha_name, asha_phone: v.asha_phone, role: v.role } });
        $("#asha-one-out").innerHTML = r.credentials.length ? `<div class="onb-creds"><strong>${esc(t("pw_once"))}</strong><p class="mono">${esc(r.credentials[0].username)} · ${esc(r.credentials[0].initial_password)}</p></div>` : "";
        O().flash(t("asha_added")); f.reset(); await reloadAll();
      } catch (err) { O().flash(err.message, true); }
    }
  }

  function onChange(e) {
    if (e.target.id === "gc-lsgi") { G.lsgiId = e.target.value; G.setId = null; G.preview = null; G.history = null; refresh(); }
    else if (e.target.id === "gc-set") { G.setId = Number(e.target.value); G.preview = null; render(); }
  }

  document.addEventListener("click", onClick);
  document.addEventListener("submit", onSubmit);
  document.addEventListener("change", onChange);
  window.OBS_GEO = { refresh, render };
})();
