/* Clinic and lab sentinel network page (H10). Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var REPORTERS = ["doctor", "lab", "mo", "jphn", "admin", "coordinator"];
  var AGE = { "0_4": "0-4", "5_14": "5-14", "15_59": "15-59", "60_plus": "60+" };
  var STATUS = { on_time: "On time", late: "Late", missing: "Missing", pending: "Pending" };
  var STATUS_RISK = { on_time: "normal", late: "watch", missing: "warning", pending: "" };
  var opts = null;

  function msg(id, r) {
    document.getElementById(id).textContent = r.ok + " accepted, " + r.rejected + " rejected" +
      (r.errors && r.errors.length ? ": " + r.errors.slice(0, 3).map(function (x) { return "row " + x.row + " " + x.reason; }).join("; ") : "");
  }
  function fail(id, e) { document.getElementById(id).textContent = "Not saved: " + e.message; }
  function sel(id, items, blank) {
    document.getElementById(id).innerHTML = (blank || "") + items.map(function (x) {
      return '<option value="' + OH.esc(x.code) + '">' + OH.esc(x.label) + "</option>"; }).join("");
  }

  function loadTrend() {
    var s = document.getElementById("syn").value;
    OH.api("/api/w2/sentinel/trends?weeks=8" + (s ? "&syndrome=" + encodeURIComponent(s) : "")).then(function (r) {
      OH.trend(document.getElementById("trend"), r.series.map(function (x) { return { x: x.week_start, y: x.n }; }));
    }).catch(function () { document.getElementById("trend").textContent = "Not available."; });
  }

  function loadLab() {
    OH.api("/api/w2/sentinel/lab?days=28").then(function (r) {
      OH.table(document.getElementById("lab"), [
        { key: "week_start", label: "Week" }, { key: "disease", label: "Disease" },
        { key: "ward_id", label: "Ward", fmt: function (v) { return OH.esc(v == null ? "unknown" : v); } },
        { key: "n", label: "Positive", fmt: function (v) { return v === null ? "&lt;5" : OH.esc(v); } }
      ], r.summary, { csv: "sentinel_lab_confirmed.csv", empty: "No lab-confirmed cases in 4 weeks." });
    }).catch(function () { document.getElementById("lab").textContent = "Not available."; });
  }

  function load() {
    OH.api("/api/w2/sentinel/summary").then(function (s) {
      OH.headline(document.getElementById("headline"), OH.t(s.headline, s.headline_ml), "human");
      document.getElementById("tbc").hidden = !s.placeholder;
      var c = s.cards;
      OH.cards(document.getElementById("cards"), [
        { label: "Sentinel facilities", label_ml: "സെന്റിനൽ സ്ഥാപനങ്ങൾ", value: c.facilities },
        { label: "Reporting, last full week", label_ml: "കഴിഞ്ഞ ആഴ്ച റിപ്പോർട്ട് ചെയ്തത്", value: c.reporting_pct == null ? "n/a" : c.reporting_pct + "%", sub: c.reported + " of " + c.expected },
        { label: "Syndromes rising", label_ml: "വർധിക്കുന്ന വിഭാഗങ്ങൾ", value: c.rising_syndromes },
        { label: "Lab-confirmed, 4 weeks", label_ml: "ലാബ് സ്ഥിരീകരണം, 4 ആഴ്ച", value: c.lab_confirmed_4wk }
      ]);
      OH.table(document.getElementById("rising"), [
        { key: "facility_code", label: "Facility" }, { key: "label", label: "Syndrome" },
        { key: "n", label: "This week", fmt: function (v) { return v === null ? "&lt;5" : OH.esc(v); } },
        { key: "mean", label: "4-week mean" }, { key: "ratio", label: "Ratio" },
        { key: "severity", label: "Level", fmt: function (v) { return OH.risk(v); } },
        { key: "reason", label: "Why" }
      ], s.rising, { csv: "sentinel_rising.csv", empty: "Nothing rising for the last full week." });
    }).catch(function (e) { document.getElementById("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
    OH.api("/api/w2/sentinel/compliance?weeks=8").then(function (r) {
      var cols = [{ key: "code", label: "Facility" }, { key: "name", label: "Name" }, { key: "kind", label: "Kind" },
        { key: "completeness_pct", label: "Complete %" }, { key: "on_time_pct", label: "On time %" }];
      r.weeks.forEach(function (w) {
        cols.push({ key: "w" + w, label: w.slice(5), fmt: function (v, row) {
          var st = row.weeks[w]; return st ? OH.risk(STATUS_RISK[st] || "normal").replace(/>[^<]*</, ">" + OH.esc(STATUS[st]) + "<") : ""; } });
      });
      OH.table(document.getElementById("compliance"), cols, r.rows, { csv: "sentinel_compliance.csv", empty: "No facilities yet." });
    }).catch(function () { document.getElementById("compliance").textContent = "Not available."; });
    loadTrend(); loadLab();
  }

  function grid() {
    var h = '<table class="oh-t"><thead><tr><th>Syndrome</th>' + opts.age_bands.map(function (b) { return "<th>" + OH.esc(AGE[b] || b) + "</th>"; }).join("") + "</tr></thead><tbody>";
    h += opts.syndromes.map(function (s) {
      return "<tr><td>" + OH.esc(s.label) + "</td>" + opts.age_bands.map(function (b) {
        return '<td><input type="number" min="0" max="100000" class="oh-n" data-syn="' + OH.esc(s.code) + '" data-band="' + OH.esc(b) + '" style="width:5em"></td>'; }).join("") + "</tr>";
    }).join("") + "</tbody></table>";
    document.getElementById("r-grid").innerHTML = h;
  }

  function wireForms() {
    document.getElementById("f-report").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var counts = {};
      document.querySelectorAll("#r-grid input").forEach(function (i) {
        if (i.value === "") return;
        (counts[i.dataset.syn] = counts[i.dataset.syn] || {})[i.dataset.band] = parseInt(i.value, 10);
      });
      var nil = document.getElementById("r-nil").checked;
      OH.api("/api/w2/sentinel/reports", { method: "POST", body: {
        facility_code: document.getElementById("r-fac").value, week_start: document.getElementById("r-week").value,
        counts: nil ? {} : counts, nil: nil, unusual_text: document.getElementById("r-unusual").value } })
        .then(function (r) { msg("r-msg", r); load(); }).catch(function (e) { fail("r-msg", e); });
    });
    document.getElementById("f-lab").addEventListener("submit", function (ev) {
      ev.preventDefault();
      OH.api("/api/w2/sentinel/lab", { method: "POST", body: {
        facility_code: document.getElementById("l-fac").value, disease: document.getElementById("l-disease").value,
        test: document.getElementById("l-test").value, result: document.getElementById("l-result").value,
        sample_date: document.getElementById("l-date").value, ward_id: document.getElementById("l-ward").value,
        age_band: document.getElementById("l-age").value, ref: document.getElementById("l-ref").value } })
        .then(function (r) { msg("l-msg", r); load(); }).catch(function (e) { fail("l-msg", e); });
    });
    [["u-rep", "/api/w2/sentinel/reports/csv"], ["u-lab", "/api/w2/sentinel/lab/csv"]].forEach(function (p) {
      document.getElementById(p[0]).addEventListener("submit", function (ev) {
        ev.preventDefault();
        OH.api(p[1], { method: "POST", body: new FormData(ev.target) }).then(function (r) { msg("u-msg", r); load(); })
          .catch(function (e) { fail("u-msg", e); });
      });
    });
  }

  OH.boot({ title: "Clinic and lab sentinel network", title_ml: "ക്ലിനിക്, ലാബ് സെന്റിനൽ ശൃംഖല", pillar: "human", filters: false,
    onReady: function (me) {
      load();
      document.getElementById("syn").addEventListener("change", loadTrend);
      OH.api("/api/w2/sentinel/options").then(function (o) {
        opts = o;
        sel("syn", o.syndromes, '<option value="">All syndromes</option>');
        loadTrend();
        if (REPORTERS.indexOf(me.role) < 0) return;
        OH.api("/api/w2/sentinel/facilities").then(function (fs) {
          var items = fs.filter(function (f) { return f.active; }).map(function (f) { return { code: f.code, label: f.code + " " + f.name }; });
          sel("r-fac", items); sel("l-fac", items);
        });
        sel("l-disease", o.diseases); sel("l-test", o.tests.map(function (t) { return { code: t, label: t }; }));
        sel("l-result", o.results.map(function (t) { return { code: t, label: t }; }));
        sel("l-age", o.age_bands.map(function (b) { return { code: b, label: AGE[b] || b }; }), '<option value="">unknown</option>');
        grid(); wireForms();
        ["entry-panel", "lab-panel", "upload-panel"].forEach(function (id) { document.getElementById(id).hidden = false; });
      }).catch(function () {});
    } });
})();
