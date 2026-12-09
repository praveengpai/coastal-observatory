/* Coastal environment and Vibrio index page (E1, E3, E4). Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var UPLOADERS = ["admin", "coordinator", "scientist", "lab"];
  var cellsData = [];

  function loadTrend(cell) {
    OH.api("/api/oh/env/index?days=30&cell=" + encodeURIComponent(cell)).then(function (rows) {
      OH.trend(document.getElementById("trend"), rows.map(function (r) { return { x: r.day + " " + r.level, y: r.score }; }));
    }).catch(function () { document.getElementById("trend").textContent = "Not available."; });
  }

  function load(me) {
    OH.api("/api/oh/env/summary").then(function (s) {
      OH.headline(document.getElementById("headline"), OH.t(s.headline, s.headline_ml), "environment");
      document.getElementById("tbc").hidden = !s.placeholder;
      var c = s.cards;
      OH.cards(document.getElementById("cards"), [
        { label: "Cells at warning or above", label_ml: "മുന്നറിയിപ്പ് നിലയിലുള്ള സെല്ലുകൾ", value: c.cells_warning_plus, sub: "of " + c.cells_total },
        { label: "Samples received this week", label_ml: "ഈ ആഴ്ച ലഭിച്ച സാമ്പിളുകൾ", value: c.samples_week },
        { label: "Positives this week", label_ml: "പോസിറ്റീവ്", value: c.positives_week },
        { label: "Last NIO intake", label_ml: "അവസാന NIO ഫലം", value: c.last_intake ? c.last_intake.slice(0, 16).replace("T", " ") : "none", sub: c.last_intake_channel || "" }
      ]);
      cellsData = s.cells;
      OH.map(document.getElementById("map"), s.cells.map(function (x) { return { lat: x.lat, lon: x.lon, level: x.level, label: x.name + ": " + x.level + " (" + x.score + ")" }; }));
      var sel = document.getElementById("cell");
      sel.innerHTML = s.cells.map(function (x) { return '<option value="' + OH.esc(x.cell_code) + '">' + OH.esc(x.name) + "</option>"; }).join("");
      if (s.cells.length) loadTrend(sel.value); else document.getElementById("trend").textContent = "No data yet.";
      OH.table(document.getElementById("today"), [
        { key: "name", label: "Cell" }, { key: "score", label: "Score" },
        { key: "level", label: "Vibrio", fmt: function (v) { return OH.risk(v); } },
        { key: "hab_level", label: "Algal bloom", fmt: function (v) { return OH.risk(v); } },
        { key: "confidence", label: "Confidence", fmt: function (v) { return v == null ? "" : Math.round(v * 100) + "%"; } },
        { key: "drivers", label: "Drivers", fmt: function (d) { return OH.esc((d || []).filter(function (x) { return x.factor !== "confidence"; }).map(function (x) { return x.factor + " " + x.value + " (+" + x.points + ")"; }).join("; ")); } }
      ], s.cells, { csv: "vibrio_index_today.csv", empty: "No index computed today." });
    }).catch(function (e) { document.getElementById("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
    OH.api("/api/oh/env/intake").then(function (rows) {
      OH.table(document.getElementById("intake"), [
        { key: "at", label: "When", fmt: function (v) { return OH.esc(String(v).slice(0, 16).replace("T", " ")); } },
        { key: "channel", label: "Channel" }, { key: "kind", label: "Kind" }, { key: "rows_ok", label: "Rows ok" },
        { key: "rows_rejected", label: "Rejected" },
        { key: "errors", label: "Errors", fmt: function (e) { return OH.esc((e || []).slice(0, 3).map(function (x) { return "row " + x.row + ": " + x.reason; }).join("; ")); } }
      ], rows, { csv: "nio_intake_log.csv", empty: "No intake yet." });
    }).catch(function () { document.getElementById("intake-panel").hidden = true; });
    if (UPLOADERS.indexOf(me.role) >= 0) document.getElementById("upload-panel").hidden = false;
  }

  function wire(id, url) {
    document.getElementById(id).addEventListener("submit", function (ev) {
      ev.preventDefault();
      var fd = new FormData(ev.target), m = document.getElementById("upmsg");
      OH.api(url, { method: "POST", body: fd }).then(function (r) {
        m.textContent = r.ok + " rows accepted, " + r.rejected + " rejected" + (r.errors && r.errors.length ? ": " + r.errors.slice(0, 3).map(function (x) { return "row " + x.row + " " + x.reason; }).join("; ") : "");
        load({ role: "x" });
      }).catch(function (e) { m.textContent = "Upload failed: " + e.message; });
    });
  }

  OH.boot({ title: "Coastal environment and Vibrio index", title_ml: "തീരദേശ പരിസ്ഥിതിയും വിബ്രിയോ സൂചികയും", pillar: "environment", filters: false,
    onReady: function (me) {
      load(me);
      wire("f-obs", "/api/oh/env/obs/csv"); wire("f-sat", "/api/oh/env/obs/satellite/csv"); wire("f-res", "/api/oh/env/nio/results/csv");
      document.getElementById("cell").addEventListener("change", function (e) { loadTrend(e.target.value); });
    } });
})();
