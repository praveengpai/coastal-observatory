/* Ward climate (E6) and climate-sensitive illness (H8) page. Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var CATS = ["heat_stroke", "heat_exhaustion", "heat_cramps", "heat_death", "flood_injury", "drowning", "snake_bite", "skin_infection", "wound_infection"];
  var CASE_ROLES = ["admin", "coordinator", "doctor", "mo", "jphn", "asha"];
  var WL_ROLES = CASE_ROLES.concat(["ward"]);
  var UP_ROLES = ["admin", "coordinator", "scientist"];
  var EXPORT_ROLES = ["admin", "coordinator", "mo", "dso", "doctor"];
  var DRAFT_ROLES = ["admin", "coordinator", "mo", "dso", "scientist"];
  var UPLOADS = [["f-obs", "Ward climate", "/api/oh/climate/obs/csv", UP_ROLES],
    ["f-sal", "Salinity", "/api/oh/climate/salinity/csv", ["admin", "coordinator", "scientist", "lab", "surveyor", "mo", "jphn", "asha"]],
    ["f-wl2", "Waterlogging", "/api/oh/climate/waterlogging/csv", WL_ROLES], ["f-cs", "H8 cases", "/api/oh/climate/h8/cases/csv", CASE_ROLES]];
  var me = null;

  function show(id, on) { document.getElementById(id).hidden = !on; }
  function drivers(d) { return OH.esc((d || []).map(function (x) { return x.factor + ": " + x.value; }).join("; ")); }

  function loadTrend() {
    var w = document.getElementById("trend-ward").value.trim();
    OH.api("/api/oh/climate/trend?days=30" + (w ? "&ward_id=" + encodeURIComponent(w) : "")).then(function (rows) {
      OH.trend(document.getElementById("trend"), rows.filter(function (r) { return r.heat_index_c != null; })
        .map(function (r) { return { x: r.day + " " + r.level, y: r.heat_index_c }; }));
    }).catch(function () { document.getElementById("trend").textContent = "Not available."; });
  }

  function loadSummary() {
    OH.api("/api/oh/climate/summary").then(function (s) {
      OH.headline(document.getElementById("headline"), OH.t(s.headline, s.headline_ml), "environment");
      show("tbc", s.placeholder);
      var c = s.cards;
      OH.cards(document.getElementById("cards"), [
        { label: "Wards at warning or alert", label_ml: "മുന്നറിയിപ്പ്/അലേർട്ട് വാർഡുകൾ", value: c.warning_plus, sub: "of " + c.wards },
        { label: "Highest heat index (C)", label_ml: "ഉയർന്ന ചൂട് സൂചിക", value: c.max_heat_index_c == null ? "n/a" : c.max_heat_index_c },
        { label: "Heat illness cases, 7 days", label_ml: "ചൂട് രോഗ കേസുകൾ", value: c.heat_cases_7d },
        { label: "Waterlogging reports, 7 days", label_ml: "വെള്ളക്കെട്ട് റിപ്പോർട്ടുകൾ", value: c.waterlog_reports_7d }
      ]);
      OH.table(document.getElementById("wards"), [
        { key: "ward_no", label: "Ward" }, { key: "ward", label: "Name" },
        { key: "level", label: "Hazard", fmt: function (v) { return OH.risk(v); } },
        { key: "heat_index_c", label: "Heat index C" }, { key: "tmax_c", label: "Tmax C" }, { key: "rain_mm", label: "Rain mm" },
        { key: "drivers", label: "Drivers", fmt: drivers }
      ], s.wards, { csv: "ward_climate_hazard_today.csv", empty: "No hazard computed today." });
    }).catch(function (e) { document.getElementById("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
  }

  function loadH8() {
    OH.api("/api/oh/climate/h8/cases").then(function (r) {
      document.getElementById("h8-note").textContent = r.pii ? "Line list with names (restricted roles only)." : "Counts only; ward counts below 5 are hidden.";
      var cols = r.pii ? [
        { key: "onset_on", label: "Onset" }, { key: "ward_no", label: "Ward" }, { key: "patient_name", label: "Name" },
        { key: "age_years", label: "Age" }, { key: "sex", label: "Sex" }, { key: "category", label: "Category" },
        { key: "certainty", label: "Certainty" }, { key: "facility", label: "Facility" }, { key: "outcome", label: "Outcome" },
        { key: "hi_onset_c", label: "Heat index C (day)" }, { key: "hi_prev3_max_c", label: "Heat index C (prev 3 days max)" }
      ] : [{ key: "ward_no", label: "Ward" }, { key: "category", label: "Category" },
        { key: "count", label: "Cases", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } }];
      OH.table(document.getElementById("h8"), cols, r.rows, { csv: "h8_cases.csv", empty: "No cases in the last 4 weeks." });
    }).catch(function () { show("h8-panel", false); });
    OH.api("/api/oh/climate/h8/weekly").then(function (rows) {
      OH.table(document.getElementById("weekly"), [
        { key: "iso_year", label: "Year" }, { key: "iso_week", label: "Week" }, { key: "ward_no", label: "Ward" }, { key: "total", label: "Total" }
      ].concat(CATS.map(function (k) { return { key: k, label: k.replace(/_/g, " ") }; })), rows, { csv: "h8_weekly.csv", empty: "No weekly data." });
    }).catch(function () {});
  }

  function post(formId, url, msgId, clean, after) {
    document.getElementById(formId).addEventListener("submit", function (ev) {
      ev.preventDefault();
      var body = {}, m = document.getElementById(msgId);
      new FormData(ev.target).forEach(function (v, k) { if (v !== "") body[k] = v; });
      OH.api(url, { method: "POST", body: clean ? clean(body) : body }).then(function () {
        m.textContent = "Saved."; ev.target.reset(); after();
      }).catch(function (e) { m.textContent = "Not saved: " + e.message; });
    });
  }

  function uploads() {
    var host = document.getElementById("uploads");
    UPLOADS.forEach(function (u) {
      if (u[3].indexOf(me.role) < 0) return;
      var f = document.createElement("form"); f.id = u[0];
      f.innerHTML = '<label>' + OH.esc(u[1]) + ' CSV<input type="file" name="file" accept=".csv" required></label><button class="oh-btn primary" type="submit">Upload</button>';
      f.addEventListener("submit", function (ev) {
        ev.preventDefault();
        OH.api(u[2], { method: "POST", body: new FormData(ev.target) }).then(function (r) {
          document.getElementById("upmsg").textContent = r.ok + " rows accepted, " + r.rejected + " rejected" +
            (r.errors && r.errors.length ? ": " + r.errors.slice(0, 3).map(function (x) { return "row " + x.row + " " + x.reason; }).join("; ") : "");
          loadSummary(); loadH8();
        }).catch(function (e) { document.getElementById("upmsg").textContent = "Upload failed: " + e.message; });
      });
      host.appendChild(f);
    });
    show("upload-panel", host.children.length > 0);
    document.querySelectorAll("[data-tpl]").forEach(function (a) {
      a.addEventListener("click", function (ev) {
        ev.preventDefault();
        OH.api("/api/oh/climate/template/" + a.getAttribute("data-tpl") + ".csv").then(function (t) {
          var l = document.createElement("a"); l.href = URL.createObjectURL(new Blob([t], { type: "text/csv" })); l.download = a.getAttribute("data-tpl") + ".csv"; l.click();
        });
      });
    });
  }

  OH.boot({ title: "Ward climate and climate-sensitive illness", title_ml: "വാർഡ് കാലാവസ്ഥയും കാലാവസ്ഥാ ബന്ധിത രോഗങ്ങളും", pillar: "environment", filters: false,
    onReady: function (user) {
      me = user;
      loadSummary(); loadTrend(); loadH8(); uploads();
      document.getElementById("cat").innerHTML = CATS.map(function (k) { return '<option value="' + k + '">' + k.replace(/_/g, " ") + "</option>"; }).join("");
      show("wl-panel", WL_ROLES.indexOf(me.role) >= 0);
      show("case-panel", CASE_ROLES.indexOf(me.role) >= 0);
      if (EXPORT_ROLES.indexOf(me.role) >= 0) {
        show("export-row", true);
        document.getElementById("export-link").addEventListener("click", function (ev) {
          ev.preventDefault();
          OH.api("/api/oh/climate/h8/export.csv").then(function (t) {
            var l = document.createElement("a"); l.href = URL.createObjectURL(new Blob([t], { type: "text/csv" })); l.download = "npcch_heat_daily_PLACEHOLDER_FORMAT.csv"; l.click();
          });
        });
      }
      if (DRAFT_ROLES.indexOf(me.role) >= 0) {
        OH.api("/api/oh/climate/drafts").then(function (rows) {
          show("drafts-panel", true);
          OH.table(document.getElementById("drafts"), [{ key: "day", label: "Day" }, { key: "ward_no", label: "Ward" },
            { key: "level", label: "Level", fmt: function (v) { return OH.risk(v); } }, { key: "text_en", label: "English" }, { key: "text_ml", label: "Malayalam" },
            { key: "status", label: "Status" }], rows, { empty: "No heat alert drafts." });
        }).catch(function () {});
      }
      document.getElementById("trend-ward").addEventListener("change", loadTrend);
      post("f-wl", "/api/oh/climate/waterlogging", "wl-msg", null, loadSummary);
      post("f-case", "/api/oh/climate/h8/cases", "case-msg", null, function () { loadH8(); loadSummary(); });
    } });
})();
