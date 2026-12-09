(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var meta = {}, bound = false;
  var KIND = { sick_animal: "Sick animals", dead_animal: "Dead animals", poultry_dieoff: "Poultry die-off", duck_dieoff: "Duck die-off",
    dog_bite: "Dog bite", animal_bite_other: "Other animal bite", rabid_suspect: "Suspected rabid animal", rodent_sighting: "Rats",
    fish_kill: "Fish kill", shrimp_disease: "Shrimp disease", stranding: "Stranding", other: "Other" };

  function load(me) {
    OH.api("/api/oh/animal/meta").then(function (m) { meta = m; return OH.api("/api/oh/animal/overview?" + OH.query()); }).then(draw)
      .catch(function (e) { $("headline").textContent = "Could not load animal health data: " + e.message; $("headline").className = "oh-headline oh-err"; });
  }

  function draw(d) {
    var c = d.headline_counts;
    OH.headline($("headline"), c.events_this_week + " animal event" + (c.events_this_week === 1 ? "" : "s") + " reported this week (" + c.dead_this_week +
      " animals dead). " + c.rabies_followup + " bite or rabies report" + (c.rabies_followup === 1 ? "" : "s") + " to follow up, " +
      c.poultry_dieoffs + " poultry die-off" + (c.poultry_dieoffs === 1 ? "" : "s") + " in the period.", "animal");
    OH.cards($("cards"), [
      { label: "Events this week", label_ml: "ഈ ആഴ്ചയിലെ സംഭവങ്ങൾ", value: c.events_this_week },
      { label: "Rabies exposures to follow up", label_ml: "പേവിഷ സമ്പർക്ക തുടർനടപടി", value: c.rabies_followup, sub: "bites and suspect animals, 30 days" },
      { label: "Poultry die-offs", label_ml: "കോഴി കൂട്ടമരണം", value: c.poultry_dieoffs, sub: c.poultry_dead + " birds dead" },
      { label: "Waiting for verification", label_ml: "സ്ഥിരീകരണം കാത്തിരിക്കുന്നു", value: c.unverified }
    ]);
    OH.map($("map"), d.map);
    OH.trend($("trend"), d.trend);
    var canReview = meta.can_review;
    var cols = [
      { key: "reported_on", label: "Reported" },
      { key: "kind", label: "What", fmt: function (v) { return OH.esc(KIND[v] || v); } },
      { key: "species", label: "Species" }, { key: "n_sick", label: "Sick" }, { key: "n_dead", label: "Dead" },
      { key: "ward_id", label: "Ward" }, { key: "hh_id", label: "Household" },
      { key: "status", label: "Status", fmt: function (v) { return OH.esc(v); } }
    ];
    if (canReview) cols.push({ key: "id", label: "Review", fmt: function (v, r) {
      return r.status === "verified" ? "" : '<button type="button" class="oh-btn small" data-act="verify" data-id="' + v + '">Verify</button> ' +
        '<button type="button" class="oh-btn small" data-act="discard" data-id="' + v + '">Discard</button>'; } });
    OH.table($("events"), cols, d.events, { csv: "animal_events.csv", empty: "No animal events in this period." });
    if (!bound) {
      bound = true;
      $("events").addEventListener("click", function (e) {
        var b = e.target.closest("button[data-act]"); if (!b) return;
        OH.api("/api/oh/animal/events/" + b.dataset.id + "/review", { method: "POST", body: { action: b.dataset.act } }).then(function () { load(); })
          .catch(function (x) { alert(x.message); });
      });
    }
    OH.table($("census"), [
      { key: "ward_id", label: "Ward" }, { key: "species", label: "Species" },
      { key: "households", label: "Households", fmt: sup }, { key: "animals", label: "Animals", fmt: sup },
      { key: "rabies_vaccination_pct", label: "Rabies vaccinated %", fmt: function (v, r) { return r.species === "dog" || r.species === "cat" ? sup(v) : ""; } },
      { key: "poultry_near_water", label: "Poultry near water (households)", fmt: function (v, r) { return /chicken|duck|poultry/.test(r.species) ? sup(v) : ""; } }
    ], d.census, { csv: "animal_census_summary.csv", empty: "No census recorded yet." });
    var v = d.vet;
    $("vet").innerHTML = "<p>" + OH.esc(v.name || v.facility_code) + (v.placeholder ? " " + OH.badge("tbc") : "") + "</p><p>Reports received in the last 8 weeks: " +
      (v.completeness_pct == null ? "-" : v.completeness_pct + "%") + ", on time: " + (v.timeliness_pct == null ? "-" : v.timeliness_pct + "%") + "</p>";
    if (meta.can_record) {
      $("upload-panel").hidden = false;
      $("tpl").onclick = function (e) { e.preventDefault(); OH.api("/api/oh/animal/census/template.csv").then(function (t) {
        var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([t], { type: "text/csv" })); a.download = "oh_animal_census.csv"; a.click(); }); };
      $("send").onclick = function () {
        var f = $("csv").files[0]; if (!f) { $("upmsg").textContent = "Choose a CSV file first."; return; }
        var fd = new FormData(); fd.append("file", f);
        OH.api("/api/oh/animal/census/upload", { method: "POST", body: fd }).then(function (r) {
          $("upmsg").textContent = r.households + " households, " + r.rows + " rows saved. " + (r.errors.length ? r.errors.length + " rows had problems: " + r.errors.slice(0, 3).map(function (x) { return "line " + x.line + " " + x.error; }).join("; ") : "");
          load();
        }).catch(function (x) { $("upmsg").textContent = x.message; });
      };
    }
  }
  function sup(v) { return v === null || v === undefined ? "&lt;5" : OH.esc(v); }

  OH.boot({ title: "Animal health", title_ml: "മൃഗാരോഗ്യം", pillar: "animal", onReady: load });
})();
