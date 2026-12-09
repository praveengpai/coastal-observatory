/* Vector surveillance (E5) and vector-borne disease (H7) page. Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var geo = null;
  function $(id) { return document.getElementById(id); }
  function say(t) { $("msg").textContent = t; }
  function pct(v) { return v == null ? "" : String(v); }

  function loadTrend(ward) {
    if (!ward) { $("trend").textContent = "No survey data yet."; $("months").innerHTML = ""; return; }
    OH.api("/api/oh/vector/indices?months=12&ward=" + encodeURIComponent(ward)).then(function (rows) {
      var asc = rows.slice().reverse();
      OH.trend($("trend"), asc.map(function (r) { return { x: r.month + " BI", y: r.bi }; }));
      OH.table($("months"), [
        { key: "month", label: "Month" }, { key: "surveys", label: "Surveys" }, { key: "houses_inspected", label: "Houses" },
        { key: "hi", label: "HI" }, { key: "ci", label: "CI" }, { key: "bi", label: "BI" },
        { key: "level", label: "Larval level", fmt: function (v) { return OH.risk(v); } }
      ], rows, { csv: "vector_indices_monthly.csv", empty: "No surveys." });
    });
  }

  function load(me) {
    OH.api("/api/oh/vector/summary").then(function (s) {
      OH.headline($("headline"), OH.t(s.headline, s.headline_ml), "environment");
      $("tbc").hidden = !s.placeholder;
      var c = s.cards;
      OH.cards($("cards"), [
        { label: "Wards surveyed", label_ml: "സർവേ ചെയ്ത വാർഡുകൾ", value: c.wards_surveyed },
        { label: "Breteau Index, median", label_ml: "ബ്രെട്ടോ സൂചിക (മധ്യമം)", value: c.bi_median == null ? "none" : c.bi_median },
        { label: "Wards at warning or above", label_ml: "മുന്നറിയിപ്പ് നിലയിലുള്ള വാർഡുകൾ", value: c.wards_warning_plus },
        { label: "Verified cases, 4 weeks", label_ml: "4 ആഴ്ചയിലെ സ്ഥിരീകരിച്ച കേസുകൾ", value: c.cases_4w }
      ]);
      OH.table($("wards"), [
        { key: "ward_name", label: "Ward" }, { key: "month", label: "Latest survey" },
        { key: "hi", label: "HI", fmt: pct }, { key: "ci", label: "CI", fmt: pct }, { key: "bi", label: "BI", fmt: pct },
        { key: "level", label: "Risk", fmt: function (v) { return OH.risk(v); } },
        { key: "cases_4w", label: "Cases 4 wk", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } },
        { key: "drivers", label: "Drivers", fmt: function (d) { return OH.esc((d || []).map(function (x) { return x.factor + " " + (x.value == null ? "<5" : x.value); }).join("; ")); } }
      ], s.wards, { csv: "vector_wards.csv", empty: "No wards surveyed yet." });
      var sel = $("ward");
      sel.innerHTML = s.wards.map(function (w) { return '<option value="' + OH.esc(w.ward_id) + '">' + OH.esc(w.ward_name) + "</option>"; }).join("");
      loadTrend(sel.value);
      if (s.config.can_record) {
        $("form-panel").hidden = false;
        var opts = s.wards_all.map(function (w) { return '<option value="' + OH.esc(w.id) + '">' + OH.esc(w.name) + "</option>"; }).join("");
        document.querySelectorAll("#form-panel select[name=ward_id]").forEach(function (e) { e.innerHTML = opts; });
        $("ctype").innerHTML = s.config.container_types.map(function (t) { return '<option value="' + OH.esc(t) + '">' + OH.esc(t.replace(/_/g, " ")) + "</option>"; }).join("");
      }
    }).catch(function (e) { $("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
    OH.api("/api/oh/vector/cases?weeks=4").then(function (rows) {
      OH.table($("cases"), [
        { key: "ward_name", label: "Ward" }, { key: "week", label: "Week" }, { key: "disease", label: "Disease" },
        { key: "cases", label: "Cases", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } },
        { key: "lab_confirmed", label: "Lab confirmed", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } }
      ], rows, { csv: "vector_cases.csv", empty: "No verified cases in the last 4 weeks." });
    }).catch(function () { $("cases").textContent = "Not available."; });
  }

  function readPhoto(file) {
    return new Promise(function (ok) {
      if (!file) return ok(null);
      var r = new FileReader(); r.onload = function () { ok(r.result); }; r.readAsDataURL(file);
    });
  }
  function cid(p) { return p + "-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

  OH.boot({ title: "Vector surveillance", title_ml: "വെക്ടർ നിരീക്ഷണം", pillar: "environment", filters: false,
    onReady: function (me) {
      load(me);
      $("ward").addEventListener("change", function (e) { loadTrend(e.target.value); });
      $("geo").addEventListener("click", function () {
        if (!navigator.geolocation) { say("Location is not available on this device."); return; }
        navigator.geolocation.getCurrentPosition(function (p) { geo = { lat: p.coords.latitude, lon: p.coords.longitude }; say("Location added."); },
          function () { say("Could not get the location."); });
      });
      $("f-survey").addEventListener("submit", function (ev) {
        ev.preventDefault();
        var f = new FormData(ev.target), b = { client_id: cid("SRV") };
        f.forEach(function (v, k) { b[k] = v; });
        OH.api("/api/oh/vector/survey", { method: "POST", body: b }).then(function (r) {
          say(r.ok ? "Survey saved." : "Not saved: " + (r.errors[0] ? r.errors[0].reason : "duplicate")); ev.target.reset(); load(me);
        }).catch(function (e) { say("Failed: " + e.message); });
      });
      $("f-report").addEventListener("submit", function (ev) {
        ev.preventDefault();
        var f = new FormData(ev.target), b = { client_id: cid("RPT") };
        ["ward_id", "container_type", "note"].forEach(function (k) { b[k] = f.get(k); });
        if (geo) { b.lat = geo.lat; b.lon = geo.lon; }
        readPhoto(f.get("photo")).then(function (data) {
          if (data) b.photo_b64 = data;
          return OH.api("/api/oh/vector/report", { method: "POST", body: b });
        }).then(function () { say("Report sent."); ev.target.reset(); geo = null; })
          .catch(function (e) { say("Failed: " + e.message); });
      });
      $("f-csv").addEventListener("submit", function (ev) {
        ev.preventDefault();
        OH.api("/api/oh/vector/survey/csv", { method: "POST", body: new FormData(ev.target) }).then(function (r) {
          say(r.ok + " rows accepted, " + r.duplicates + " repeated, " + r.rejected + " rejected" +
            (r.errors.length ? ": " + r.errors.slice(0, 3).map(function (x) { return "row " + x.row + " " + x.reason; }).join("; ") : "")); load(me);
        }).catch(function (e) { say("Upload failed: " + e.message); });
      });
      $("tpl").addEventListener("click", function (ev) {
        ev.preventDefault();
        fetch("/api/oh/vector/template.csv", { headers: { Authorization: "Bearer " + (sessionStorage.getItem("obs_token") || "") } })
          .then(function (r) { return r.blob(); }).then(function (b) {
            var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "w2_vector_larval.csv"; a.click(); });
      });
    } });
})();
