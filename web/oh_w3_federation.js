/* X14 Federation, replication and evaluation. Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var DEMO = new URLSearchParams(location.search).get("demo") === "1";
  var D = DEMO ? "demo=1" : "";
  var BASE = "/api/oh/federation/";
  var me = null, can = false, evalData = null;
  function $(id) { return document.getElementById(id); }
  function url(path, q) { var s = [q || "", D].filter(Boolean).join("&"); return BASE + path + (s ? "?" + s : ""); }
  function fail(el, e) { el.textContent = e.status === 403 ? "Your role cannot see this section." : "Could not load: " + e.message; }
  function tbc(d) { return d && d.placeholder ? " " + OH.badge("tbc") : ""; }

  function download(path, q, name, msgEl) {
    var t = ""; try { t = sessionStorage.getItem("obs_token") || ""; } catch (e) {}
    fetch(url(path, q), { headers: { Authorization: "Bearer " + t } }).then(function (r) {
      if (!r.ok) return r.json().then(function (b) { throw new Error(b.detail || r.status); });
      return r.blob();
    }).then(function (b) {
      var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = name; a.click();
      msgEl.textContent = "Downloaded " + name + (DEMO ? " (sample data, not logged)." : ". Logged in the sharing ledger.");
      if (!DEMO) loadLedger();
    }).catch(function (e) { msgEl.textContent = "Export failed: " + e.message; });
  }

  function actions(el, dest, items) {
    var h = '<p class="oh-noprint">';
    items.forEach(function (it, i) { h += '<button type="button" class="oh-btn small" data-i="' + i + '"' + (can ? "" : " disabled") + ">" + OH.esc(it.label) + "</button> "; });
    h += '<button type="button" class="oh-btn small" data-push disabled aria-disabled="true">Push to ' + OH.esc(dest.name) + " (connector off)</button></p>" +
      '<p class="oh-src">' + OH.esc(dest.note || "") + tbc(dest) + (can ? "" : " Downloads are for admin, coordinator and DSO roles.") + '</p><p class="oh-src" role="status" data-msg></p>';
    el.innerHTML = h;
    var msg = el.querySelector("[data-msg]");
    items.forEach(function (it, i) { var b = el.querySelector('[data-i="' + i + '"]'); b.addEventListener("click", function () { download(it.path, it.q(), it.name(), msg); }); });
  }

  // ---- overview
  function loadOverview() {
    OH.api(url("overview")).then(function (o) {
      can = !!o.can_export;
      var d = o.done_when;
      OH.headline($("headline"), d.all_met ? "Wave 3 done-when conditions are all met." : "Wave 3: " + d.lsgis.n + " of " + d.lsgis.target + " LSGIs onboarded; federation in progress.", "onehealth");
      OH.cards($("cards"), [
        { label: "LSGIs onboarded", label_ml: "ഓൺബോർഡ് ചെയ്ത LSGI", value: d.lsgis.n, sub: "target " + d.lsgis.target },
        { label: "Last IHIP export", label_ml: "അവസാന IHIP കയറ്റുമതി", value: d.ihip.last_export || "none" },
        { label: "Last NOHM export", label_ml: "അവസാന NOHM കയറ്റുമതി", value: d.nohm.last_export || "none" },
        { label: "External evaluation published", label_ml: "ബാഹ്യ വിലയിരുത്തൽ", value: d.evaluation.published ? "yes" : "no" }]);
      var rows = [
        ["At least 10 coastal LSGIs onboarded", d.lsgis.n + " of " + d.lsgis.target, d.lsgis.met],
        ["Data flowing to IHIP (last export)", d.ihip.last_export || "no export yet", d.ihip.met],
        ["Data flowing to NOHM (last export)", d.nohm.last_export || "no export yet", d.nohm.met],
        ["External OH-EpiCap evaluation published", d.evaluation.published ? "yes" : "no", d.evaluation.met]];
      $("done").innerHTML = '<table class="oh-t"><thead><tr><th>Condition</th><th>Status</th><th>Met</th></tr></thead><tbody>' +
        rows.map(function (r) { return "<tr><td>" + OH.esc(r[0]) + "</td><td>" + OH.esc(r[1]) + "</td><td>" + (r[2] ? "Yes" : "Not yet") + "</td></tr>"; }).join("") +
        '</tbody></table><p class="oh-src">State One Health feed last export: ' + OH.esc(d.state.last_export || "none") + ". Exports are downloads recorded in the sharing ledger; connectors to outside systems are off.</p>";
      ["ihip", "nohm", "state"].forEach(function () {});
      loadIhip(); loadNohm(); loadState();
    }).catch(function (e) { OH.headline($("headline"), e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message, "onehealth"); });
  }

  // ---- IHIP
  function loadIhip() {
    var w = $("ihip-week").value, q = w ? "week=" + w : "";
    OH.api(url("ihip/preview", q)).then(function (d) {
      $("ihip-meta").innerHTML = OH.esc("Week " + d.label + " (" + d.week_start + " to " + d.week_end + "). Pending verification, not included: " + d.pending_verification + ". ") +
        OH.esc(d.agreement && d.agreement.ref ? "Agreement: " + d.agreement.ref : "No signed agreement found in the governance register.");
      var cols = [{ key: "form", label: "Form" }, { key: "site", label: "Site" }, { key: "lgd_lsgi_codes", label: "LGD (LSGI)" }, { key: "ihip_case_definition", label: "IHIP case definition" },
        { key: "male_le5", label: "M ≤5" }, { key: "male_gt5", label: "M >5" }, { key: "female_le5", label: "F ≤5" }, { key: "female_gt5", label: "F >5" }, { key: "age_or_sex_unknown", label: "Unk." }, { key: "total", label: "Total" }];
      OH.table($("ihip"), cols, d.form_sp, { csv: "ihip_preview.csv", empty: "No verified cases this week. Cases appear here once IDSP staff verify them; a nil week still exports." });
      OH.table($("ihip-lab"), [{ key: "site", label: "Site" }, { key: "test", label: "Form L test" }, { key: "result", label: "Result" }, { key: "sample_on", label: "Sample date" }, { key: "provisional", label: "Provisional diagnosis" }], d.form_l, { empty: "No laboratory results this week." });
      actions($("ihip-act"), d.destination, [
        { label: "Download CSV", path: "ihip/download", q: function () { return "fmt=csv" + (w ? "&week=" + w : ""); }, name: function () { return "ihip-forms-" + d.week_start + ".csv"; } },
        { label: "Download JSON", path: "ihip/download", q: function () { return "fmt=json" + (w ? "&week=" + w : ""); }, name: function () { return "ihip-forms-" + d.week_start + ".json"; } }]);
    }).catch(function (e) { fail($("ihip"), e); });
  }

  // ---- NOHM
  function loadNohm() {
    OH.api(BASE + "nohm/catalogue").then(function (c) {
      OH.table($("catalogue"), [{ key: "title", label: "Dataset" }, { key: "pillar", label: "Pillar" }, { key: "level", label: "Share level" }, { key: "spatial", label: "Spatial" },
        { key: "temporal", label: "Temporal" }, { key: "licence", label: "Licence" }, { key: "steward", label: "Steward" }, { key: "frequency", label: "Update" }, { key: "standard", label: "Standard" },
        { key: "channels", label: "To", fmt: function (v) { return OH.esc((v || []).join(", ")); } }], c.datasets, { csv: "dataset_catalogue.csv", empty: "No datasets listed." });
      $("catalogue").insertAdjacentHTML("beforeend", '<p class="oh-src">' + OH.esc(c.never_shared) + "</p>");
    }).catch(function (e) { fail($("catalogue"), e); });
    OH.api(BASE + "nohm/schema").then(function (s) { $("nohm-schema").textContent = JSON.stringify(s, null, 2); }).catch(function () {});
    var weeks = $("nohm-weeks").value;
    OH.api(url("nohm/preview", "weeks=" + weeks)).then(function (d) {
      OH.table($("nohm"), [{ key: "week_start", label: "Week" }, { key: "pillar", label: "Pillar" }, { key: "place_type", label: "Place" }, { key: "lgd_lsgi_code", label: "LGD (LSGI)" },
        { key: "ward_no", label: "Ward" }, { key: "cell_code", label: "Cell" }, { key: "signals", label: "Signals", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } }], d.rows,
        { csv: "nohm_signals_preview.csv", empty: "No signals in this period. Signals appear as modules raise them to the Event Desk." });
      actions($("nohm-act"), d.destination, [{ label: "Download JSON", path: "nohm/download", q: function () { return "weeks=" + weeks; }, name: function () { return "nohm-signals.json"; } }]);
    }).catch(function (e) { fail($("nohm"), e); });
  }

  // ---- state
  function loadState() {
    OH.api(url("state/preview")).then(function (d) {
      OH.table($("state"), [{ key: "raised_at", label: "Raised", fmt: function (v) { return OH.esc(String(v).slice(0, 16).replace("T", " ")); } }, { key: "title", label: "Event" },
        { key: "severity", label: "Level", fmt: function (v) { return OH.risk(v); } }, { key: "pillars", label: "Pillars", fmt: function (v) { return OH.esc((v || []).join(" + ")); } },
        { key: "lgd_lsgi_code", label: "LGD (LSGI)" }, { key: "ward_no", label: "Ward" }], d.events,
        { csv: "state_event_feed.csv", empty: "No verified cross-pillar signals in the last 30 days. They appear after the joint review verifies an X4 signal." });
      actions($("state-act"), d.destination, [{ label: "Download JSON", path: "state/download", q: function () { return "days=30"; }, name: function () { return "state-events.json"; } }]);
    }).catch(function (e) { fail($("state"), e); });
  }

  // ---- ledger
  function loadLedger() {
    OH.api(url("ledger")).then(function (d) {
      OH.table($("ledger"), [{ key: "at", label: "When", fmt: function (v) { return OH.esc(String(v).slice(0, 16).replace("T", " ")); } }, { key: "who", label: "Who" }, { key: "channel", label: "To" },
        { key: "dataset", label: "Dataset" }, { key: "period", label: "Period" }, { key: "format", label: "Format" }, { key: "rows", label: "Rows" }, { key: "destination", label: "Destination" },
        { key: "delivery", label: "Delivery" }, { key: "agreement_ref", label: "Agreement (X7)" }], d.rows, { csv: "sharing_ledger.csv", empty: "No exports yet. Every download or push attempt will be listed here with who, when, rows and agreement." });
    }).catch(function (e) { fail($("ledger"), e); });
  }

  // ---- LSGI
  function loadLsgi() {
    OH.api(url("replication")).then(function (d) {
      var pct = Math.min(100, Math.round(100 * d.onboarded / d.target));
      $("lsgi-bar").innerHTML = '<p><strong>' + d.onboarded + " of " + d.target + '</strong> LSGIs onboarded</p><svg viewBox="0 0 400 14" role="img" aria-label="' + pct + ' percent of target"><rect width="400" height="14" fill="#DCE4EF"/><rect width="' + 4 * pct + '" height="14" fill="#0E8A7E"/></svg><p class="oh-src">' + OH.esc(d.definition) + "</p>";
      var h = '<table class="oh-t"><thead><tr><th>LSGI</th><th>District</th><th>LGD</th>' + d.stages.map(function (s) { return "<th>" + OH.esc(s.label) + "</th>"; }).join("") + "<th>Progress</th></tr></thead><tbody>";
      d.lsgis.forEach(function (l) {
        h += "<tr><td>" + OH.esc(l.name) + (l.live ? " " + OH.badge("live") : " " + OH.badge("tbc")) + "</td><td>" + OH.esc(l.district) + "</td><td>" + (l.lgd_known ? OH.esc(l.lgd_code) : "not known") + "</td>";
        l.stages.forEach(function (s) {
          var manual = d.stages.filter(function (x) { return x.stage === s.stage; })[0].manual || !l.live;
          h += "<td>" + (s.done ? "Done" + (s.count != null ? " (" + OH.esc(s.count) + ")" : "") : "Open");
          if (manual && me && ["admin", "coordinator"].indexOf(me.role) >= 0 && !DEMO && !(s.auto)) h += ' <button type="button" class="oh-btn small" data-k="' + OH.esc(l.key) + '" data-s="' + s.stage + '" data-d="' + (s.done ? 0 : 1) + '">' + (s.done ? "Undo" : "Mark done") + "</button>";
          h += "</td>";
        });
        h += "<td>" + l.progress + "%</td></tr>";
      });
      $("lsgi").innerHTML = h + "</tbody></table>";
      $("lsgi").querySelectorAll("button[data-k]").forEach(function (b) {
        b.addEventListener("click", function () {
          OH.api(BASE + "replication/stage", { method: "POST", body: { lsgi_key: b.dataset.k, stage: b.dataset.s, done: b.dataset.d === "1" } })
            .then(function () { $("lsgi-msg").textContent = "Saved."; loadLsgi(); loadOverview(); }).catch(function (e) { $("lsgi-msg").textContent = "Not saved: " + e.message; });
        });
      });
    }).catch(function (e) { fail($("lsgi"), e); });
  }

  // ---- evaluation
  var COL = { baseline: "#475569", followup: "#2F6FDE", external: "#0E8A7E" };
  var DASH = { baseline: "", followup: "6 3", external: "2 3" };
  function radar(ev) {
    var ind = ev.indicators, n = ind.length, cx = 190, cy = 175, R = 120, s = '<svg viewBox="0 0 380 350" class="oh-map" role="img" aria-label="OH-EpiCap scores by target, baseline, follow-up and external">';
    function pt(i, v) { var a = -Math.PI / 2 + 2 * Math.PI * i / n; return [cx + R * v / 4 * Math.cos(a), cy + R * v / 4 * Math.sin(a)]; }
    [1, 2, 3, 4].forEach(function (lv) { s += '<polygon fill="none" stroke="#CBD5E1" points="' + ind.map(function (x, i) { return pt(i, lv).map(function (z) { return z.toFixed(1); }).join(","); }).join(" ") + '"/>'; });
    ind.forEach(function (x, i) { var p = pt(i, 4.55); s += '<line x1="' + cx + '" y1="' + cy + '" x2="' + pt(i, 4)[0].toFixed(1) + '" y2="' + pt(i, 4)[1].toFixed(1) + '" stroke="#CBD5E1"/><text x="' + p[0].toFixed(1) + '" y="' + p[1].toFixed(1) + '" font-size="10" text-anchor="middle">' + OH.esc(x.code) + "</text>"; });
    Object.keys(ev.rounds).forEach(function (r) {
      var sc = ev.rounds[r].scores; if (!Object.keys(sc).length) return;
      s += '<polygon fill="none" stroke="' + COL[r] + '" stroke-width="2" stroke-dasharray="' + DASH[r] + '" points="' + ind.map(function (x, i) { return pt(i, sc[x.code] || 0).map(function (z) { return z.toFixed(1); }).join(","); }).join(" ") + '"><title>' + r + "</title></polygon>";
    });
    var y = 12; ["baseline", "followup", "external"].forEach(function (r) { s += '<line x1="6" x2="30" y1="' + y + '" y2="' + y + '" stroke="' + COL[r] + '" stroke-width="2" stroke-dasharray="' + DASH[r] + '"/><text x="34" y="' + (y + 3) + '" font-size="10">' + r + "</text>"; y += 13; });
    return s + "</svg>";
  }
  function loadEval() {
    OH.api(url("evaluation")).then(function (ev) {
      evalData = ev;
      $("eval-note").innerHTML = OH.esc(ev.note) + (DEMO ? "" : "") ;
      var any = Object.keys(ev.rounds).length;
      $("radar").innerHTML = any ? radar(ev) : '<p class="oh-ml">No assessment entered yet. Enter a baseline below; a follow-up and the external evaluator\'s scores will appear on the same chart.</p>';
      var rows = ev.indicators.map(function (x) {
        var r = { code: x.code, target: x.target, text: x.text };
        ["baseline", "followup", "external"].forEach(function (k) { r[k] = ev.rounds[k] ? ev.rounds[k].scores[x.code] : null; });
        return r;
      });
      OH.table($("eval-sum"), [{ key: "code", label: "Code" }, { key: "target", label: "Target" }, { key: "text", label: "Indicator" }, { key: "baseline", label: "Baseline" }, { key: "followup", label: "Follow-up" }, { key: "external", label: "External" }], rows, { csv: "oh_epicap_scores.csv", empty: "" });
      var sm = ["baseline", "followup", "external"].filter(function (k) { return ev.rounds[k]; }).map(function (k) { return k + ": overall " + (ev.rounds[k].summary.overall || "-") + " (" + ev.rounds[k].summary.dimensions.map(function (d) { return d.name + " " + (d.mean || "-"); }).join(", ") + ")"; });
      $("eval-sum").insertAdjacentHTML("beforeend", '<p class="oh-src">' + OH.esc(sm.join(" | ")) + "</p>");
      var x = ev.external_evaluator, e = ev.rounds.external;
      $("eval-ext").innerHTML = '<p><strong>External evaluator:</strong> ' + OH.esc(x.name) + tbc(x) + ". Report published: <strong>" + (ev.external_published ? "yes" : "no") + "</strong>" + (e && e.report_ref ? " (" + OH.esc(e.report_ref) + ")" : "") + "</p>" +
        (e && !e.published && ev.can_publish ? '<p><input id="pub-ref" placeholder="Link or reference of the published report" size="40" aria-label="Report reference"> <button type="button" class="oh-btn small" id="pub-btn">Mark published</button></p>' : "");
      var pb = $("pub-btn"); if (pb) pb.addEventListener("click", function () {
        OH.api(BASE + "evaluation/" + e.id + "/publish", { method: "POST", body: { report_ref: $("pub-ref").value } }).then(function () { loadEval(); loadOverview(); }).catch(function (er) { $("eval-ext").insertAdjacentHTML("beforeend", "<p class='oh-src'>" + OH.esc(er.message) + "</p>"); });
      });
      var f = $("f-eval"); f.hidden = !(ev.can_enter && !DEMO);
      if (!f.hidden && !$("eval-inputs").children.length) {
        $("eval-inputs").className = "oh-form";
        $("eval-inputs").innerHTML = ev.indicators.map(function (i) { return '<label>' + OH.esc(i.code + " " + i.target) + '<select name="s_' + i.code + '" title="' + OH.esc(i.text) + '"><option value="">not scored</option><option>1</option><option>2</option><option>3</option><option>4</option></select></label>'; }).join("");
      }
    }).catch(function (e) { fail($("eval-sum"), e); });
  }
  function wireEval() {
    $("f-eval").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var fd = new FormData(ev.target), scores = {};
      evalData.indicators.forEach(function (i) { var v = fd.get("s_" + i.code); if (v) scores[i.code] = Number(v); });
      OH.api(BASE + "evaluation", { method: "POST", body: { round: fd.get("round"), assessor: fd.get("assessor"), assessed_on: fd.get("assessed_on") || null, notes: fd.get("notes"), scores: scores } })
        .then(function () { $("eval-msg").textContent = "Saved."; loadEval(); }).catch(function (e) { $("eval-msg").textContent = "Not saved: " + e.message; });
    });
  }

  function tab(name) {
    document.querySelectorAll("[data-pane]").forEach(function (p) { p.hidden = p.dataset.pane !== name; });
    document.querySelectorAll("#tabs button").forEach(function (b) { b.setAttribute("aria-selected", b.dataset.tab === name ? "true" : "false"); });
    try { history.replaceState(null, "", location.pathname + location.search + "#" + name); } catch (e) {}
  }

  OH.boot({ title: "Federation, replication and evaluation", title_ml: "ഫെഡറേഷൻ, വ്യാപനം, വിലയിരുത്തൽ", pillar: "onehealth", filters: false,
    onReady: function (user) {
      me = user;
      $("demo-banner").hidden = !DEMO; $("demo-on").hidden = DEMO;
      document.querySelectorAll("#tabs button").forEach(function (b) { b.addEventListener("click", function () { tab(b.dataset.tab); }); });
      $("ihip-week").addEventListener("change", loadIhip);
      $("nohm-weeks").addEventListener("change", loadNohm);
      if (DEMO) { document.querySelectorAll("a[href='/onboarding']").forEach(function (a) { a.href = "/onboarding"; }); }
      wireEval(); loadOverview(); loadLedger(); loadLsgi(); loadEval();
      tab((location.hash || "#done").slice(1) || "done");
    } });
})();
