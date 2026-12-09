(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var meta, dx = [];

  function monday(d) { d = new Date(d); var k = (d.getDay() + 6) % 7; d.setDate(d.getDate() - k); return d.toISOString().slice(0, 10); }
  function lastWeek() { var d = new Date(); d.setDate(d.getDate() - 7); return monday(d); }

  function init(me) {
    OH.api("/api/oh/animal/meta").then(function (m) {
      meta = m;
      var vp = m.vet_partner;
      $("partner").innerHTML = OH.esc(vp.name || vp.code) + (vp.placeholder ? " " + OH.badge("tbc") : "") + (vp.name_ml ? '<span class="oh-ml">' + OH.esc(vp.name_ml) + "</span>" : "");
      var sp = m.vet_species;
      $("dx-d").innerHTML = m.diseases.map(function (x) { return '<option value="' + x.code + '">' + OH.esc(x.en) + "</option>"; }).join("");
      $("dx-s").innerHTML = '<option value="">-</option>' + sp.map(function (s) { return '<option value="' + s + '">' + OH.esc(s) + "</option>"; }).join("");
      var h = '<div style="overflow:auto"><table class="oh-t"><thead><tr><th>Syndrome</th>' + sp.map(function (s) { return "<th>" + OH.esc(s) + "</th>"; }).join("") + "</tr></thead><tbody>";
      m.syndromes.forEach(function (y) {
        h += "<tr><td>" + OH.bi(y.en, y.ml) + "</td>" + sp.map(function (s) {
          return '<td><input type="number" min="0" inputmode="numeric" style="width:56px;min-height:var(--oh-touch)" data-sp="' + s + '" data-sy="' + y.code + '" aria-label="' + OH.esc(y.en + " " + s) + '"></td>'; }).join("") + "</tr>";
      });
      $("grid").innerHTML = h + "</tbody></table></div>";
      $("week").value = lastWeek();
      $("week").addEventListener("change", function () { $("week").value = monday($("week").value); loadWeek(); });
      $("dx-add").onclick = function () { dx.push({ disease: $("dx-d").value, species: $("dx-s").value || null, n: parseInt($("dx-n").value, 10) || 1, note: $("dx-note").value || null }); $("dx-note").value = ""; drawDx(); };
      $("dx-list").addEventListener("click", function (e) { var b = e.target.closest("button[data-i]"); if (b) { dx.splice(+b.dataset.i, 1); drawDx(); } });
      $("submit").onclick = function () { send(false); };
      $("nil").onclick = function () { if (confirm("Send a nil report for this week?")) send(true); };
      loadWeek(); past();
    });
  }

  function drawDx() {
    $("dx-list").innerHTML = dx.length ? "<ul>" + dx.map(function (x, i) { return "<li>" + OH.esc(x.disease) + (x.species ? " (" + OH.esc(x.species) + ")" : "") + " x " + x.n + " " +
      '<button type="button" class="oh-btn small" data-i="' + i + '">Remove</button></li>'; }).join("") + "</ul>" : "";
  }

  function loadWeek() {
    var inputs = $("grid").querySelectorAll("input"); Array.prototype.forEach.call(inputs, function (i) { i.value = ""; });
    dx = []; drawDx();
    OH.api("/api/oh/animal/vet/weeks/" + $("week").value).then(function (w) {
      (w.counts || []).forEach(function (c) { var el = $("grid").querySelector('input[data-sp="' + c.species + '"][data-sy="' + c.syndrome + '"]'); if (el) el.value = c.n; });
      dx = (w.diagnoses || []).slice(); drawDx();
      OH.headline($("headline"), w.submitted === false ? "Week of " + $("week").value + " has not been reported yet." :
        "Week of " + w.week_start + (w.nil ? ": nil report sent." : ": report sent, you can correct and send again."), "animal");
    });
  }

  function send(nil) {
    var counts = [];
    if (!nil) Array.prototype.forEach.call($("grid").querySelectorAll("input"), function (i) { var n = parseInt(i.value, 10); if (n > 0) counts.push({ species: i.dataset.sp, syndrome: i.dataset.sy, n: n }); });
    OH.api("/api/oh/animal/vet/weeks", { method: "POST", body: { week_start: $("week").value, nil: nil, counts: counts, diagnoses: nil ? [] : dx } })
      .then(function () { $("msg").textContent = "Saved. Thank you."; loadWeek(); past(); })
      .catch(function (e) { $("msg").textContent = e.message; $("msg").className = "oh-src oh-err"; });
  }

  function past() {
    OH.api("/api/oh/animal/vet/weeks?weeks=8").then(function (r) {
      var c = r.completeness;
      OH.table($("past"), [{ key: "week_start", label: "Week starting" },
        { key: "submitted", label: "Received", fmt: function (v, x) { return v ? (x.nil ? "Nil report" : "Yes") : "Missing"; } },
        { key: "on_time", label: "On time", fmt: function (v) { return v == null ? "" : v ? "Yes" : "Late"; } }], c.weeks,
        { empty: "No weeks yet." });
      $("past").insertAdjacentHTML("afterbegin", "<p>Completeness " + (c.completeness_pct == null ? "-" : c.completeness_pct + "%") + ", on time " + (c.timeliness_pct == null ? "-" : c.timeliness_pct + "%") + " (last 8 weeks).</p>");
    });
  }

  OH.boot({ title: "Vet weekly report", title_ml: "വെറ്റ് പ്രതിവാര റിപ്പോർട്ട്", pillar: "animal", filters: false, onReady: init });
})();
