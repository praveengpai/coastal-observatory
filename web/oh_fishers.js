/* H9 fishers' Vibrio-type illness: report form and landing-centre / ward counts (1-4 hidden for roles without names). */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var REPORTERS = ["admin", "coordinator", "asha", "mo", "doctor", "jphn"];
  var ROWS = ["admin", "coordinator", "doctor", "asha", "jphn", "mo", "medcol"];
  function cnt(v) { return v === null || v === undefined ? "<5" : v; }

  function load(me) {
    var days = OH.filters().range || "28";
    OH.api("/api/oh/fishers/summary?days=" + encodeURIComponent(days)).then(function (s) {
      OH.headline($("oh-headline"), s.headline, "human");
      OH.cards($("oh-cards"), [
        { label: "Illness reports", label_ml: "രോഗ റിപ്പോർട്ടുകൾ", value: s.total },
        { label: "Work days lost", label_ml: "നഷ്ടപ്പെട്ട പണിദിനങ്ങൾ", value: s.days_lost === null ? null : s.days_lost }]);
      var sel = $("r-site"); if (!sel.options.length) sel.innerHTML = s.landing_centres.map(function (c) { return '<option value="' + OH.esc(c.code) + '">' + OH.esc(c.code + " " + c.name) + "</option>"; }).join("");
      OH.map($("oh-map"), s.landing_centres.map(function (c) { return { lat: c.lat, lon: c.lon, level: c.index_level || "normal", label: c.name + ": index " + (c.index_level || "not available") }; }));
      OH.table($("oh-lc"), [
        { key: "name", label: "Landing centre" }, { key: "cases", label: "Reports", fmt: function (v) { return OH.esc(cnt(v)); } },
        { key: "index_level", label: "Today's Vibrio index", fmt: function (v) { return v ? OH.risk(v) : '<span class="oh-ml">' + (s.index_available ? "no value today" : "index not available") + "</span>"; } }],
        s.landing_centres, { csv: "oh_fishers_landing_centres.csv" });
      OH.table($("oh-wards"), [{ key: "ward_id", label: "Ward" }, { key: "cases", label: "Reports", fmt: function (v) { return OH.esc(cnt(v)); } }], s.wards, { empty: "No ward given on reports." });
    }).catch(function (e) { $("oh-headline").textContent = "Could not load: " + e.message; });
    if (ROWS.indexOf(me.role) >= 0) {
      $("rows-panel").hidden = false;
      OH.api("/api/oh/fishers/reports?days=" + encodeURIComponent(days)).then(function (d) {
        OH.table($("oh-table"), [{ key: "reported_on", label: "Date" }, { key: "oh_site_code", label: "Landing centre" }, { key: "illness", label: "Illness" },
          { key: "days_lost", label: "Days lost" }, { key: "person_id", label: "Sticker" }, { key: "index_level", label: "Index that day", fmt: function (v) { return v ? OH.risk(v) : ""; } }],
          d.reports, { csv: "oh_fishers_reports.csv" });
      });
    }
  }

  OH.boot({ title: "Fishers' health", title_ml: "മത്സ്യത്തൊഴിലാളി ആരോഗ്യം", pillar: "human", onReady: function (me) {
    var form = $("rep-form");
    if (REPORTERS.indexOf(me.role) < 0) $("rep-panel").hidden = true;
    $("r-on").value = new Date().toISOString().slice(0, 10);
    if (!form.dataset.bound) {
      form.dataset.bound = "1";
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        OH.api("/api/oh/fishers/reports", { method: "POST", body: { oh_site_code: $("r-site").value, illness: $("r-ill").value, reported_on: $("r-on").value, days_lost: $("r-lost").value, person_id: $("r-pid").value } })
          .then(function (r) { $("rep-msg").className = ""; $("rep-msg").textContent = "Saved. Vibrio index that day: " + (r.index_level || (r.index_available ? "no value" : "index not available")) + (r.signals ? ". Alert sent to the Event Desk." : "."); $("r-pid").value = ""; load(me); })
          .catch(function (e) { $("rep-msg").className = "oh-err"; $("rep-msg").textContent = e.message; });
      });
    }
    load(me);
  }, onFilter: function () { OH.api("/api/me").then(function (me) { load(me); }); } });
})();
