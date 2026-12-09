/* One Health animal-side page: tabs Rabies, Bird flu, Leptospirosis, Fish health, NADRES. */
(function () {
  "use strict";
  var A = "/api/oh/zoo/", tab = "rabies", $ = function (id) { return document.getElementById(id); };
  var body, esc = OH.esc;

  function field(id, label, type, extra) {
    return '<label>' + esc(label) + '<input id="' + id + '" type="' + (type || "text") + '" ' + (extra || "") + '></label>';
  }
  function sel(id, label, opts) {
    return '<label>' + esc(label) + '<select id="' + id + '">' + opts.map(function (o) { return '<option>' + esc(o) + "</option>"; }).join("") + "</select></label>";
  }
  function v(id) { var e = $(id); return e ? e.value : ""; }
  function num(id) { var x = v(id); return x === "" ? null : Number(x); }
  function msg(t) { var m = $("zoo-msg"); if (m) m.textContent = t; }
  function post(path, data, done) {
    OH.api(A + path, { method: "POST", body: data }).then(function (r) { msg("Saved."); if (done) done(r); show(); })
      .catch(function (e) { msg("Not saved: " + e.message); });
  }
  function upload(path, inputId) {
    var f = $(inputId).files[0]; if (!f) { msg("Choose a CSV file first."); return; }
    var fd = new FormData(); fd.append("file", f);
    OH.api(A + path, { method: "POST", body: fd }).then(function (r) { msg("Saved " + (r.added || r.saved || 0) + " rows; " + (r.errors || []).length + " errors."); show(); })
      .catch(function (e) { msg("Upload failed: " + e.message); });
  }
  function wire(id, fn) { var b = $(id); if (b) b.addEventListener("click", fn); }

  function rabies() {
    Promise.all([OH.api(A + "rabies/summary"), OH.api(A + "animals")]).then(function (r) {
      var s = r[0];
      OH.headline($("zoo-headline"), (s.total_exposures === null ? "Fewer than 5" : s.total_exposures) + " bite exposures in the last " + s.days + " days; " + s.animals_died + " biting animal(s) died.", "animal");
      OH.cards($("zoo-cards"), [{ label: "Exposures", label_ml: "എക്സ്പോഷർ", value: s.total_exposures }, { label: "Biting animals died", value: s.animals_died }]);
      body.innerHTML = '<div class="oh-panel"><h2>Wards</h2><div id="z1"></div></div><div class="oh-panel"><h2>Biting animals (vet view)</h2><div id="z2"></div></div>' +
        '<div class="oh-panel" id="z3"></div><div class="oh-panel"><h2>Record a bite exposure</h2><div class="oh-filters">' +
        field("b-ward", "Ward", "number") + field("b-person", "Person sticker code") + field("b-hh", "Household code") +
        sel("b-sp", "Species", ["dog", "cat", "other"]) + sel("b-st", "Animal", ["unknown", "owned", "stray", "wild"]) +
        sel("b-vac", "Animal vaccinated", ["unknown", "yes", "no"]) + sel("b-cat", "WHO category", ["II", "III", "I"]) +
        field("b-site", "Body site") + field("b-animal", "Biting animal id (if already recorded)", "number") +
        sel("b-rig", "RIG given", ["no", "yes"]) + '<button type="button" class="oh-btn primary" id="b-save">Save</button></div><p id="zoo-msg"></p></div>';
      OH.table($("z1"), [{ key: "ward_id", label: "Ward" }, { key: "cat_I", label: "Cat I" }, { key: "cat_II", label: "Cat II" }, { key: "cat_III", label: "Cat III" },
        { key: "pep_completion_pct", label: "PEP complete %" }, { key: "overdue_patients", label: "Overdue" }, { key: "dog_vaccination_pct", label: "Dog vaccinated %" }], s.wards, { csv: "rabies_wards.csv" });
      OH.table($("z2"), [{ key: "animal_event_id", label: "Animal" }, { key: "species", label: "Species" }, { key: "animal_status", label: "Status" },
        { key: "animal_vaccinated", label: "Vaccinated" }, { key: "n_exposed", label: "Exposed" }, { key: "outcome", label: "10-day outcome" }], r[1].animals);
      OH.api(A + "rabies/followup").then(function (f) {
        $("z3").innerHTML = '<h2>PEP follow-up: overdue doses</h2><div id="z3t"></div>';
        OH.table($("z3t"), [{ key: "person_id", label: "Person" }, { key: "hh_id", label: "Household" }, { key: "ward_id", label: "Ward" },
          { key: "day", label: "Dose day" }, { key: "days_overdue", label: "Days overdue" }], f.overdue, { csv: "pep_followup.csv", empty: "No overdue doses." });
      }).catch(function () { $("z3").innerHTML = "<h2>PEP follow-up</h2><p class='oh-ml'>Person-level lists are for health staff only.</p>"; });
      wire("b-save", function () {
        post("bites", { ward_id: num("b-ward"), person_id: v("b-person") || null, hh_id: v("b-hh") || null, species: v("b-sp"), animal_status: v("b-st"),
          animal_vaccinated: v("b-vac"), who_category: v("b-cat"), body_site: v("b-site") || null, animal_event_id: num("b-animal"), rig_given: v("b-rig") === "yes" });
      });
    }).catch(function (e) { OH.headline($("zoo-headline"), "Could not load: " + e.message, "animal"); });
  }

  function ai() {
    Promise.all([OH.api(A + "ai/mortality"), OH.api(A + "ai/zones")]).then(function (r) {
      var hot = r[0].wards.filter(function (w) { return w.triggered; });
      OH.headline($("zoo-headline"), hot.length ? hot.length + " ward(s) meet the bird flu alert rule this week." : "No ward meets the bird flu alert rule this week.", "animal");
      OH.cards($("zoo-cards"), [{ label: "Wards on alert", value: hot.length }, { label: "Active zones", value: r[1].zones.length }]);
      body.innerHTML = '<div class="oh-panel"><h2>Poultry and duck deaths, last 7 days</h2><div id="z1"></div><p class="oh-src">' + esc(r[0].rule) + '</p></div>' +
        '<div class="oh-panel"><h2>Zones (1 km infected, 10 km surveillance)</h2><div id="z2"></div></div>' +
        '<div class="oh-panel"><h2>New zone from epicentre</h2><div class="oh-filters">' + field("a-name", "Name") + field("a-lat", "Latitude", "number", 'step="any"') +
        field("a-lon", "Longitude", "number", 'step="any"') + '<button type="button" class="oh-btn primary" id="a-save">Create zone</button></div></div>' +
        '<div class="oh-panel"><h2>Human contacts, 10-day fever watch</h2><div id="z3"></div><div class="oh-filters">' + field("c-person", "Person sticker code") + field("c-hh", "Household code") +
        field("c-ward", "Ward", "number") + sel("c-fever", "Fever", ["no", "yes"]) + sel("c-swab", "Swab sent", ["no", "yes"]) +
        '<button type="button" class="oh-btn primary" id="c-save">Add contact</button></div><p id="zoo-msg"></p></div>';
      OH.table($("z1"), [{ key: "ward_id", label: "Ward" }, { key: "dead", label: "Dead" }, { key: "at_risk", label: "At risk" }, { key: "pct_dead", label: "% dead" },
        { key: "triggered", label: "Alert", fmt: function (x) { return x ? OH.risk("alert") : OH.risk("normal"); } }], r[0].wards);
      OH.table($("z2"), [{ key: "name", label: "Zone" }, { key: "id", label: "Id" },
        { key: "summary", label: "Households in 1 km / 10 km", fmt: function (s) { return esc(s.infected.households + " / " + s.surveillance.households); } }], r[1].zones);
      OH.api(A + "ai/contacts").then(function (c) {
        OH.table($("z3"), [{ key: "person_id", label: "Person" }, { key: "hh_id", label: "Household" }, { key: "exposure_date", label: "Exposed" },
          { key: "fever", label: "Fever" }, { key: "swab_sent", label: "Swab" }, { key: "days_left", label: "Watch days left" }], c.contacts);
      }).catch(function () { $("z3").innerHTML = "<p class='oh-ml'>Contact lists are for health staff only.</p>"; });
      wire("a-save", function () { post("ai/zones", { name: v("a-name"), lat: num("a-lat"), lon: num("a-lon") }); });
      wire("c-save", function () { post("ai/contacts", { person_id: v("c-person") || null, hh_id: v("c-hh") || null, ward_id: num("c-ward"), fever: v("c-fever") === "yes", swab_sent: v("c-swab") === "yes" }); });
    }).catch(function (e) { OH.headline($("zoo-headline"), "Could not load: " + e.message, "animal"); });
  }

  function lepto() {
    Promise.all([OH.api(A + "lepto/scores"), OH.api(A + "rodent")]).then(function (r) {
      var hi = r[0].wards.filter(function (w) { return w.level !== "normal"; });
      OH.headline($("zoo-headline"), hi.length + " ward(s) have a raised leptospirosis reservoir score.", "animal");
      OH.cards($("zoo-cards"), [{ label: "Wards scored", value: r[0].wards.length }, { label: "Raised", value: hi.length }]);
      body.innerHTML = '<div class="oh-panel"><h2>Ward reservoir score (max 14)</h2><div id="z1"></div></div><div class="oh-panel"><h2>Rodent surveys</h2><div id="z2"></div></div>' +
        '<div class="oh-panel"><h2>Record a rodent survey</h2><div class="oh-filters">' + field("r-ward", "Ward", "number") + sel("r-m", "Method", ["trap", "sighting", "burrow"]) +
        field("r-traps", "Traps set", "number") + field("r-n", "Rodents caught / counted", "number") + field("r-t", "Leptospira tested", "number") + field("r-p", "Positive", "number") +
        '<button type="button" class="oh-btn primary" id="r-save">Save</button></div><p>Or upload a CSV: <input type="file" id="r-file" accept=".csv"> <button type="button" class="oh-btn small" id="r-up">Upload</button></p><p id="zoo-msg"></p></div>';
      OH.table($("z1"), [{ key: "ward_id", label: "Ward" }, { key: "total", label: "Score" }, { key: "level", label: "Level", fmt: OH.risk },
        { key: "trap_success_pct", label: "Trap success %" }, { key: "rain_3d_mm", label: "Rain 3 d (mm)" }], r[0].wards, { csv: "lepto_scores.csv" });
      OH.table($("z2"), [{ key: "survey_date", label: "Date" }, { key: "ward_id", label: "Ward" }, { key: "method", label: "Method" }, { key: "traps_set", label: "Traps" },
        { key: "rodents_caught", label: "Caught" }, { key: "trap_success_pct", label: "Success %" }], r[1].surveys);
      wire("r-save", function () { post("rodent", { ward_id: num("r-ward"), method: v("r-m"), traps_set: num("r-traps"), rodents_caught: num("r-n") || 0, lepto_tested: num("r-t"), lepto_positive: num("r-p") }); });
      wire("r-up", function () { upload("rodent/upload", "r-file"); });
    }).catch(function (e) { OH.headline($("zoo-headline"), "Could not load: " + e.message, "animal"); });
  }

  function fish() {
    Promise.all([OH.api(A + "fish-kills"), OH.api(A + "farms/reports")]).then(function (r) {
      OH.headline($("zoo-headline"), r[0].fish_kills.length + " fish kill(s) reported in the last 6 months; " + r[1].antibiotic_use.used + " farm report(s) mention antibiotics.", "environment");
      OH.cards($("zoo-cards"), [{ label: "Fish kills", value: r[0].fish_kills.length }, { label: "Farm reports", value: r[1].reports.length }]);
      body.innerHTML = '<div class="oh-panel"><h2>Fish kills</h2><div id="z1"></div></div><div class="oh-panel"><h2>Map</h2><div id="z1m"></div></div><div class="oh-panel"><h2>Farm disease reports</h2><div id="z2"></div></div>' +
        '<div class="oh-panel"><h2>Report a fish kill</h2><div class="oh-filters">' + field("f-site", "Site code (or lat/lon)") + field("f-lat", "Latitude", "number", 'step="any"') + field("f-lon", "Longitude", "number", 'step="any"') +
        field("f-n", "Estimated numbers", "number") + field("f-sp", "Species") + field("f-col", "Water colour") + field("f-odour", "Odour") + field("f-do", "Dissolved oxygen mg/L", "number", 'step="any"') +
        '<button type="button" class="oh-btn primary" id="f-save">Save</button></div></div>' +
        '<div class="oh-panel"><h2>Report farm disease</h2><div class="oh-filters">' + field("g-farm", "Farm code") + sel("g-sp", "Species", ["shrimp", "fish"]) + field("g-dis", "Disease suspected (WSSV, EHP, AHPND)") +
        field("g-mort", "Mortality %", "number", 'step="any"') + sel("g-ab", "Antibiotic used", ["no", "yes"]) + field("g-abn", "Antibiotic name") +
        '<button type="button" class="oh-btn primary" id="g-save">Save</button></div><p id="zoo-msg"></p></div>';
      OH.table($("z1"), [{ key: "onset", label: "Date" }, { key: "oh_site_code", label: "Site" }, { key: "est_numbers", label: "Fish" }, { key: "water_colour", label: "Colour" },
        { key: "do_mgl", label: "DO mg/L" }, { key: "vibrio_index_level", label: "Vibrio index" }], r[0].fish_kills, { csv: "fish_kills.csv" });
      OH.map($("z1m"), r[0].fish_kills.map(function (k) { return { lat: k.lat, lon: k.lon, label: "Fish kill " + k.onset, level: "warning" }; }));
      OH.table($("z2"), [{ key: "report_date", label: "Date" }, { key: "farm_code", label: "Farm" }, { key: "species", label: "Species" }, { key: "disease_suspected", label: "Disease" },
        { key: "mortality_pct", label: "Mortality %" }, { key: "antibiotic_name", label: "Antibiotic" }], r[1].reports, { csv: "farm_reports.csv" });
      wire("f-save", function () { post("fish-kills", { oh_site_code: v("f-site") || null, lat: num("f-lat"), lon: num("f-lon"), est_numbers: num("f-n"), fish_species: v("f-sp") || null, water_colour: v("f-col") || null, odour: v("f-odour") || null, do_mgl: num("f-do") }); });
      wire("g-save", function () { post("farms/reports", { farm_code: v("g-farm"), species: v("g-sp"), disease_suspected: v("g-dis") || null, mortality_pct: num("g-mort"), antibiotic_used: v("g-ab") === "yes", antibiotic_name: v("g-abn") || null }); });
    }).catch(function (e) { OH.headline($("zoo-headline"), "Could not load: " + e.message, "environment"); });
  }

  function nadres() {
    OH.api(A + "nadres").then(function (r) {
      var hi = r.forecasts.filter(function (f) { return f.risk_level === "high" || f.risk_level === "very_high"; });
      OH.headline($("zoo-headline"), hi.length + " high or very high NADRES forecast(s) for " + (r.districts.join(", ") || "all districts") + ".", "animal");
      OH.cards($("zoo-cards"), [{ label: "Forecast rows", value: r.forecasts.length }, { label: "High / very high", value: hi.length }]);
      body.innerHTML = (r.placeholder ? '<p>' + OH.badge("tbc") + " Districts and connector are placeholders until confirmed.</p>" : "") +
        '<div class="oh-panel"><h2>ICAR-NIVEDI NADRES forecasts</h2><div id="z1"></div><p class="oh-src">' + esc(r.source_note) + '</p></div>' +
        '<div class="oh-panel"><h2>Load forecasts</h2><p>CSV columns: district, month (YYYY-MM), disease, risk_level (very_high, high, moderate, low, no_risk).</p>' +
        '<p><input type="file" id="n-file" accept=".csv"> <button type="button" class="oh-btn small" id="n-up">Upload</button> <button type="button" class="oh-btn small" id="n-fetch">Fetch (disabled by default)</button></p><p id="zoo-msg"></p></div>';
      OH.table($("z1"), [{ key: "district", label: "District" }, { key: "month", label: "Month" }, { key: "disease", label: "Disease" },
        { key: "risk_level", label: "Risk", fmt: function (x) { return OH.risk(x === "very_high" ? "alert" : x === "high" ? "warning" : x === "moderate" ? "watch" : "normal") + " " + esc(x); } }], r.forecasts, { csv: "nadres.csv" });
      wire("n-up", function () { upload("nadres/upload", "n-file"); });
      wire("n-fetch", function () { OH.api(A + "nadres/fetch", { method: "POST", body: {} }).then(function (x) { msg(x.note || ("Fetched " + x.fetched)); }).catch(function (e) { msg(e.message); }); });
    }).catch(function (e) { OH.headline($("zoo-headline"), "Could not load: " + e.message, "animal"); });
  }

  var TABS = { rabies: rabies, ai: ai, lepto: lepto, fish: fish, nadres: nadres };
  function show() { TABS[tab](); }

  OH.boot({ title: "Animal health", title_ml: "മൃഗാരോഗ്യം", pillar: "animal", filters: false, onReady: function () {
    body = $("zoo-body");
    var h = location.hash.replace("#", ""); if (TABS[h]) tab = h;
    $("zoo-tabs").addEventListener("click", function (e) {
      var t = e.target.getAttribute && e.target.getAttribute("data-tab");
      if (t) { tab = t; location.hash = t; show(); }
    });
    show();
  } });
})();
