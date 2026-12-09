/* Wave 2 networks page (E7, E8, E9 at scale). Shared kit: /static/oh/oh.js. No inline handlers. */
(function () {
  "use strict";
  var STATUS = { ok: "normal", due: "watch", overdue: "warning", not_started: "normal" };
  var cfg = null;

  function el(id) { return document.getElementById(id); }
  function fail(e) { el("oh-headline").textContent = "Could not load: " + e.message; }
  function opts(sel, list, fn) { sel.innerHTML = list.map(function (x) { var p = fn(x); return '<option value="' + OH.esc(p[0]) + '">' + OH.esc(p[1]) + "</option>"; }).join(""); }
  function formBody(form) {
    var o = {}; new FormData(form).forEach(function (v, k) { if (v !== "") o[k] = v; }); return o;
  }

  function load() {
    var f = OH.filters(), q = "days=" + encodeURIComponent(f.range === "28" ? 90 : f.range);
    OH.api("/api/w2/networks/summary?" + q).then(function (s) {
      OH.headline(el("oh-headline"), s.headline, "environment");
      el("oh-tbc").innerHTML = s.placeholder ? OH.badge("tbc") + ' <span class="oh-src">Districts, sites, teams, schedules and seafood limits are proposals until confirmed.</span>' : "";
      OH.cards(el("oh-cards"), Object.keys(s.streams).map(function (k) {
        var m = s.streams[k], pct = m.expected ? Math.round(100 * m.done / m.expected) + "% on schedule" : "no periods due yet";
        return { label: m.module + " " + (cfg.streams[k] ? cfg.streams[k].label : k), value: m.sites, sub: pct + ", " + m.overdue + " overdue" };
      }));
      OH.map(el("oh-map"), s.rows.map(function (r) {
        return { lat: r.lat, lon: r.lon, level: STATUS[r.status] || "normal", label: r.module + " " + r.name + ": " + r.status };
      }));
      OH.table(el("oh-coverage"), [
        { key: "area_name", label: "District / area" }, { key: "module", label: "Module" }, { key: "stream", label: "Stream" },
        { key: "sites", label: "Sites" }, { key: "target", label: "Target" },
        { key: "coverage_pct", label: "Coverage %" }, { key: "sampled", label: "Sampled" }, { key: "compliance_pct", label: "On schedule %" }],
        s.coverage, { csv: "w2_network_coverage.csv", empty: "No sites registered yet." });
      OH.table(el("oh-overdue"), [
        { key: "module", label: "Module" }, { key: "code", label: "Site" }, { key: "name", label: "Name" }, { key: "area", label: "Area" },
        { key: "frequency", label: "Frequency" }, { key: "team", label: "Team" }, { key: "last_sample", label: "Last sample" },
        { key: "next_due", label: "Was due" }, { key: "overdue_days", label: "Days late" }], s.overdue, { csv: "w2_network_overdue.csv", empty: "Nothing overdue." });
      OH.table(el("oh-compliance"), [
        { key: "module", label: "Module" }, { key: "code", label: "Site" }, { key: "name", label: "Name" }, { key: "frequency", label: "Frequency" },
        { key: "expected", label: "Expected" }, { key: "done", label: "Done" }, { key: "pct", label: "%" },
        { key: "status", label: "Status", fmt: function (v) { return OH.risk(STATUS[v] || "normal") + " " + OH.esc(v); } }],
        s.rows, { csv: "w2_network_compliance.csv", empty: "No sites." });
      OH.table(el("oh-exceed"), [
        { key: "sampled_on", label: "Sampled" }, { key: "lot_code", label: "Lot" }, { key: "test_code", label: "Test" },
        { key: "value", label: "Value" }, { key: "result", label: "Result" }, { key: "limit", label: "Limit (proposed)" },
        { key: "matrix", label: "Matrix" }, { key: "site", label: "Landing" }, { key: "facility", label: "Market" }, { key: "clam_bed", label: "Clam bed" }],
        s.exceedances, { csv: "w2_seafood_exceedances.csv", empty: "No exceedances in this period." });
    }).catch(fail);
  }

  function post(path, body, msgEl) {
    return OH.api(path, { method: "POST", body: body }).then(function (r) { msgEl.className = "oh-src"; return r; })
      .catch(function (e) { msgEl.className = "oh-err"; msgEl.textContent = e.message; throw e; });
  }

  OH.boot({ title: "Sampling networks (E7 E8 E9)", title_ml: "സാമ്പിൾ ശൃംഖലകൾ", pillar: "environment", onReady: function (me) {
    OH.api("/api/w2/networks/config").then(function (c) {
      cfg = c;
      opts(el("s-stream"), Object.keys(c.streams), function (k) { return [k, c.streams[k].module + " " + c.streams[k].label]; });
      opts(el("s-area"), c.areas, function (a) { return [a.code, a.name]; });
      opts(el("sf-test"), c.seafood_tests, function (t) { return [t.code, t.label]; });
      el("p-site").hidden = !c.can_edit; el("p-sf").hidden = !c.can_record;
      load();
    }).catch(fail);
    el("f-site").addEventListener("submit", function (ev) {
      ev.preventDefault(); var m = el("m-site");
      post("/api/w2/networks/sites", formBody(ev.target), m).then(function (r) { m.textContent = "Added " + r.code + "."; load(); }).catch(function () {});
    });
    el("f-sf").addEventListener("submit", function (ev) {
      ev.preventDefault(); var m = el("m-sf");
      post("/api/w2/networks/seafood/results", formBody(ev.target), m).then(function (r) {
        m.textContent = "Saved " + r.saved + ", exceedances " + r.exceedances + ", signals " + r.signals + "."; load();
      }).catch(function () {});
    });
    el("f-sfcsv").addEventListener("submit", function (ev) {
      ev.preventDefault(); var m = el("m-sf"), f = el("sf-file").files[0];
      if (!f) { m.textContent = "Choose a CSV file first."; return; }
      var fd = new FormData(); fd.append("file", f);
      OH.api("/api/w2/networks/seafood/results/csv", { method: "POST", body: fd }).then(function (r) {
        m.textContent = "Saved " + r.saved + ", exceedances " + r.exceedances + (r.errors.length ? ", rows with errors: " + r.errors.length : "") + "."; load();
      }).catch(function (e) { m.className = "oh-err"; m.textContent = e.message; });
    });
  }, onFilter: function () { load(); } });
})();
