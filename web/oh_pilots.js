/* E7 canal, E8 bathing, E9 seafood pilots page. Uses the shared kit in /static/oh/oh.js. No inline handlers. */
(function () {
  "use strict";
  var ROLES_UPLOAD = ["admin", "coordinator", "scientist", "lab"];
  var NAMES = {
    E7: ["E7 Canal and drain water", "കനാൽ / ഓട ജലം"],
    E8: ["E8 Bathing wells and ponds", "കുളിക്കുന്ന കുളങ്ങൾ, കിണറുകൾ"],
    E9: ["E9 Vibrio in fish and shellfish", "മത്സ്യം, കക്ക: വിബ്രിയോ"]
  };

  function load(me) {
    var days = OH.filters().range || "90";
    OH.api("/api/oh/pilots/summary?days=" + encodeURIComponent(days)).then(function (s) {
      OH.headline(document.getElementById("oh-headline"), s.headline, "environment");
      OH.cards(document.getElementById("oh-cards"), ["E7", "E8", "E9"].map(function (m) {
        var x = s.modules[m];
        return { label: NAMES[m][0], label_ml: NAMES[m][1], value: x.samples,
                 sub: x.results + " results, " + x.flagged_sites + " site(s) at warning or alert" };
      }));
      OH.map(document.getElementById("oh-map"), s.sites.map(function (p) {
        return { lat: p.lat, lon: p.lon, level: p.level, label: p.module + " " + p.name + ": " + p.level };
      }));
      document.getElementById("oh-tbc").innerHTML = s.placeholder
        ? OH.badge("tbc") + ' <span class="oh-src">Pilot site names and positions are placeholders until confirmed.</span>' : "";
    }).catch(fail);
    OH.api("/api/oh/pilots/samples?days=" + encodeURIComponent(days)).then(function (d) {
      var rows = d.samples.map(function (s) {
        return { sample_code: s.sample_code, site: s.oh_site_code || "", matrix: s.matrix + (s.species ? " (" + s.species + ")" : ""),
                 collected: s.collected_at, status: s.status, qc: s.qc_status,
                 results: (s.results || []).map(function (r) { return r.test_code + "=" + (r.result || r.value); }).join("; ") };
      });
      OH.table(document.getElementById("oh-table"), [
        { key: "sample_code", label: "Sample" }, { key: "site", label: "Site" }, { key: "matrix", label: "Matrix" },
        { key: "collected", label: "Collected" }, { key: "status", label: "Status" }, { key: "qc", label: "QC" },
        { key: "results", label: "Results" }], rows, { csv: "oh_pilots_samples.csv", empty: "No samples in this period." });
    }).catch(fail);
  }

  function fail(e) { document.getElementById("oh-headline").textContent = "Could not load: " + e.message; }

  function upload(path, file) {
    var fd = new FormData(); fd.append("file", file);
    return OH.api(path, { method: "POST", body: fd });
  }

  OH.boot({ title: "Pilots: canal, bathing, seafood", title_ml: "പൈലറ്റ് പഠനങ്ങൾ", pillar: "environment", onReady: function (me) {
    var form = document.getElementById("up-form");
    if (ROLES_UPLOAD.indexOf(me.role) < 0) form.style.display = "none";
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var msg = document.getElementById("up-msg"), f1 = document.getElementById("up-samples").files[0], f2 = document.getElementById("up-file").files[0];
      if (!f1 && !f2) { msg.textContent = "Choose a file first."; return; }
      var p = Promise.resolve([]);
      if (f1) p = upload("/api/oh/pilots/samples/csv", f1).then(function (r) { return ["Samples saved: " + r.saved + (r.errors.length ? ", rows with errors: " + r.errors.length : "")]; });
      p.then(function (out) {
        if (!f2) return out;
        return upload("/api/oh/pilots/results/csv", f2).then(function (r) {
          return out.concat(["Results saved: " + r.saved + ", signals raised: " + r.signals + (r.errors.length ? ", errors: " + r.errors.map(function (e) { return "row " + e.row + " " + e.error; }).join("; ") : "")]);
        });
      }).then(function (out) { msg.textContent = out.join(" | "); load(me); }).catch(function (e) { msg.className = "oh-err"; msg.textContent = e.message; });
    });
    load(me);
  }, onFilter: function () { load(); } });
})();
