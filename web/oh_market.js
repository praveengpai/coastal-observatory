/* A8 Market and slaughter interface page. Shared kit: /static/oh/oh.js. No inline handlers. */
(function () {
  "use strict";
  var cfg = null, facs = [];
  var SUB = { poultry_shop: "Poultry shop", meat_stall: "Meat stall", slaughter_point: "Slaughter point", fish_market: "Fish market" };

  function el(id) { return document.getElementById(id); }
  function fail(e) { el("oh-headline").textContent = "Could not load: " + e.message; }
  function fill(sel, list, fn) { sel.innerHTML = list.map(function (x) { var p = fn(x); return '<option value="' + OH.esc(p[0]) + '">' + OH.esc(p[1]) + "</option>"; }).join(""); }
  function body(form) { var o = {}; new FormData(form).forEach(function (v, k) { if (v !== "") o[k] = v; }); return o; }

  function items() {
    var f = facs.filter(function (x) { return x.code === el("i-fac").value; })[0], sub = f ? f.subtype : null;
    el("i-items").innerHTML = cfg.checklist.filter(function (i) { return !i.applies_to || i.applies_to.indexOf(sub) >= 0; }).map(function (i) {
      return '<label>' + OH.bi(i.label, i.label_ml) + '<select data-item="' + OH.esc(i.key) + '"><option value="">not checked</option>' +
        Object.keys(i.options).map(function (o) { return '<option value="' + OH.esc(o) + '">' + OH.esc(o.replace(/_/g, " ")) + "</option>"; }).join("") +
        '<option value="na">not applicable</option></select></label>';
    }).join("");
  }

  function trend() {
    var f = facs.filter(function (x) { return x.code === el("sel-fac").value; })[0];
    OH.trend(el("oh-trend"), f ? f.history.map(function (h) { return { x: h.on, y: h.score }; }) : []);
  }

  function load() {
    var days = OH.filters().range || "90";
    OH.api("/api/w2/market/summary?days=" + encodeURIComponent(days)).then(function (s) {
      OH.headline(el("oh-headline"), s.headline, "animal");
      el("oh-tbc").innerHTML = s.placeholder ? OH.badge("tbc") + ' <span class="oh-src">Checklist weights, score cut-offs and die-off thresholds are proposals until confirmed.</span>' : "";
      OH.cards(el("oh-cards"), Object.keys(s.by_subtype).map(function (k) {
        var x = s.by_subtype[k];
        return { label: SUB[k] || k, value: x.facilities, sub: x.inspected + " inspected, " + x.poor + " poor score" };
      }).concat([{ label: "Licence not valid", label_ml: "ലൈസൻസ് സാധുവല്ല", value: s.licence_issues }]));
    }).catch(fail);
    OH.api("/api/w2/market/facilities").then(function (d) {
      facs = d.facilities;
      OH.map(el("oh-map"), facs.map(function (f) { return { lat: f.lat, lon: f.lon, level: f.level || "normal", label: f.name + ": " + (f.score == null ? "not inspected" : f.score) }; }));
      OH.table(el("oh-table"), [
        { key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "subtype", label: "Kind", fmt: function (v) { return OH.esc(SUB[v] || v); } },
        { key: "area", label: "Area" }, { key: "licence", label: "Licence" }, { key: "last_inspected", label: "Last inspected" },
        { key: "score", label: "Score" }, { key: "level", label: "Level", fmt: function (v) { return v ? OH.risk(v) : ""; } },
        { key: "change", label: "Change" }], facs, { csv: "w2_market_registry.csv", empty: "No facilities registered yet." });
      ["sel-fac", "i-fac", "r-fac", "l-fac"].forEach(function (id) {
        var cur = el(id).value; fill(el(id), facs, function (f) { return [f.code, f.code + " " + f.name]; }); if (cur) el(id).value = cur;
      });
      items(); trend();
    }).catch(fail);
    OH.api("/api/w2/market/reports?days=" + encodeURIComponent(days)).then(function (d) {
      OH.table(el("oh-reports"), [
        { key: "reported_on", label: "Date" }, { key: "facility_code", label: "Facility" }, { key: "kind", label: "Kind" },
        { key: "species", label: "Species" }, { key: "n_sick", label: "Sick" }, { key: "n_dead", label: "Dead" },
        { key: "severity", label: "Level", fmt: function (v) { return OH.risk(v); } }], d.reports, { csv: "w2_market_reports.csv", empty: "No reports in this period." });
    }).catch(fail);
  }

  function send(form, path, msg, make) {
    form.addEventListener("submit", function (ev) {
      ev.preventDefault(); var m = el(msg);
      OH.api(path, { method: "POST", body: make(form) }).then(function (r) { m.className = "oh-src"; m.textContent = "Saved. " + JSON.stringify(r); load(); })
        .catch(function (e) { m.className = "oh-err"; m.textContent = e.message; });
    });
  }

  OH.boot({ title: "Market and slaughter interface (A8)", title_ml: "ചന്തയും അറവുശാലയും", pillar: "animal", onReady: function (me) {
    OH.api("/api/w2/market/config").then(function (c) {
      cfg = c;
      fill(el("g-sub"), c.subtypes, function (s) { return [s, SUB[s] || s]; });
      fill(el("g-area"), c.areas, function (a) { return [a.code, a.name]; });
      fill(el("r-kind"), c.report_kinds, function (k) { return [k, k.replace(/_/g, " ")]; });
      fill(el("r-sp"), c.species, function (k) { return [k, k.replace(/_/g, " ")]; });
      ["p-ins", "p-rep", "p-reg", "p-lnk"].forEach(function (id) { el(id).hidden = !c.can_inspect; });
      load();
    }).catch(fail);
    el("sel-fac").addEventListener("change", trend);
    el("i-fac").addEventListener("change", items);
    send(el("f-ins"), "/api/w2/market/inspections", "m-ins", function (f) {
      var b = body(f), ans = {}; delete b["undefined"];
      Array.prototype.forEach.call(f.querySelectorAll("[data-item]"), function (s) { if (s.value) ans[s.getAttribute("data-item")] = s.value; });
      return { facility_code: b.facility_code, inspected_on: b.inspected_on, note: b.note, answers: ans };
    });
    send(el("f-rep"), "/api/w2/market/reports", "m-rep", body);
    send(el("f-reg"), "/api/w2/market/facilities", "m-reg", body);
    send(el("f-lnk"), "/api/w2/market/links", "m-lnk", body);
  }, onFilter: function () { load(); } });
})();
