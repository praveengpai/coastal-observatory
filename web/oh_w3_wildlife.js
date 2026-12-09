/* A9 wildlife and biodiversity page: six tabs, sample-data toggle (?demo=1), empty states for every tab. */
(function () {
  "use strict";
  var A = "/api/oh/w3/wildlife/", $ = function (id) { return document.getElementById(id); };
  var esc = OH.esc, tab = "reports", demo = new URLSearchParams(location.search).get("demo") === "1", meta = null, body;
  var Q = function () { return demo ? "?demo=1" : ""; };

  function opts(list, val, lab) { return list.map(function (o) { return '<option value="' + esc(val ? o[val] : o) + '">' + esc(lab ? o[lab] : o) + "</option>"; }).join(""); }
  function f(id, label, type, extra) { return "<label>" + esc(label) + '<input id="' + id + '" type="' + (type || "text") + '" ' + (extra || "") + "></label>"; }
  function s(id, label, html) { return "<label>" + esc(label) + '<select id="' + id + '">' + html + "</select></label>"; }
  function v(id) { var e = $(id); return e ? e.value : ""; }
  function n(id) { var x = v(id); return x === "" ? null : Number(x); }
  function msg(t) { var m = $("wl-msg"); if (m) m.textContent = t; }
  function empty(what, how) { return what + " Nothing recorded yet. " + how; }
  function form(title, inner, id) {
    return '<div class="oh-panel"><h2>' + esc(title) + "</h2>" + (demo ? "<p class='oh-ml'>Saving is switched off while sample data is shown.</p>" : "") +
      '<div class="oh-form">' + inner + '</div><p><button type="button" class="oh-btn primary" id="' + id + '"' + (demo ? " disabled" : "") + '>Save</button></p><p id="wl-msg" role="status"></p></div>';
  }
  function save(btn, path, fn) {
    var b = $(btn); if (!b) return;
    b.addEventListener("click", function () {
      OH.api(A + path, { method: "POST", body: fn() }).then(function (r) { msg("Saved." + (r.signals && r.signals.length ? " A signal was sent to the Event Desk." : "")); show(); })
        .catch(function (e) { msg("Not saved: " + e.message); });
    });
  }
  function head(t, cards) { OH.headline($("wl-headline"), t, "animal"); OH.cards($("wl-cards"), cards || []); }
  function fail(e) { head("Could not load: " + e.message); body.innerHTML = ""; }
  function sites(list) { return list.map(function (x) { return { code: x.code, name: x.name }; }); }
  function tbc() { return meta.placeholder ? "<p>" + OH.badge("tbc") + " Site, roost and agency names are placeholders.</p>" : ""; }

  function reports() {
    Promise.all([OH.api(A + "summary" + Q()), OH.api(A + "reports" + Q())]).then(function (r) {
      var sm = r[0], rows = r[1].rows;
      head(sm.headline, [{ label: "Dead wild birds, 7 days", label_ml: "ചത്ത പക്ഷികൾ", value: sm.dead_birds_7d }, { label: "Bat events", label_ml: "വവ്വാൽ സംഭവങ്ങൾ", value: sm.bat_events }, { label: "Reports", value: sm.reports }]);
      body.innerHTML = '<div class="oh-grid2"><div class="oh-panel"><h2>Reports</h2><div id="t1"></div><p class="oh-src">' + esc(sm.rule) + '</p></div><div class="oh-panel"><h2>Map</h2><div id="m1"></div></div></div>' +
        form("Report dead or sick animals", s("r-g", "Group", opts(meta.groups)) + f("r-sp", "Species (common name)") + f("r-sci", "Scientific name (optional)") + f("r-d", "Date", "date") +
          f("r-dead", "Dead", "number", 'min="0" value="0"') + f("r-sick", "Sick", "number", 'min="0" value="0"') + s("r-bat", "Person touched or bitten by a bat", "<option value='no'>No</option><option value='yes'>Yes</option>") +
          f("r-lat", "Latitude", "number", 'step="any"') + f("r-lon", "Longitude", "number", 'step="any"') + f("r-ward", "Ward", "number") + f("r-site", "Site") + f("r-notes", "Notes (no names or phones)"), "r-save");
      OH.table($("t1"), [{ key: "event_date", label: "Date" }, { key: "species_group", label: "Group" }, { key: "species_name", label: "Species" }, { key: "count_dead", label: "Dead" },
        { key: "count_sick", label: "Sick" }, { key: "bat_contact", label: "Bat contact", fmt: function (x) { return x ? "yes" : ""; } }, { key: "ward_id", label: "Ward" }, { key: "site_name", label: "Site" }],
        rows, { csv: "wildlife_reports.csv", empty: empty("This lists dead and sick wild birds, bats, marine mammals, turtles and fish.", "Use the form below; five or more dead waterbirds within 2 km in 7 days, or any bat die-off or human-bat contact, alerts the Event Desk.") });
      OH.map($("m1"), sm.map);
      save("r-save", "reports", function () {
        return { species_group: v("r-g"), species_name: v("r-sp") || null, scientific_name: v("r-sci") || null, event_date: v("r-d") || null, count_dead: n("r-dead") || 0, count_sick: n("r-sick") || 0,
          bat_contact: v("r-bat") === "yes", lat: n("r-lat"), lon: n("r-lon"), ward_id: n("r-ward"), site_name: v("r-site") || null, notes: v("r-notes") || null };
      });
    }).catch(fail);
  }

  function strandings() {
    OH.api(A + "strandings" + Q()).then(function (r) {
      var rows = r.rows, dead = rows.filter(function (x) { return x.condition_code > 1; }).length;
      head(rows.length ? rows.length + " stranding(s) recorded; " + dead + " found dead." : "No strandings recorded yet.", [{ label: "Strandings", value: rows.length }, { label: "Samples taken", value: rows.filter(function (x) { return x.samples_taken; }).length }]);
      var cond = Object.keys(meta.conditions).map(function (k) { return "<option value='" + k + "'>" + k + " " + esc(meta.conditions[k]) + "</option>"; }).join("");
      body.innerHTML = tbc() + '<div class="oh-panel"><h2>Marine stranding register</h2><div id="t1"></div><p class="oh-src">Condition code: 1 alive, 2 fresh dead, 3 moderate decomposition, 4 advanced decomposition, 5 mummified or skeletal.</p></div>' +
        form("Record a stranding", s("s-g", "Group", opts(meta.strand_groups)) + f("s-sp", "Species") + f("s-d", "Date", "date") + s("s-c", "Condition code", cond) + f("s-n", "Individuals", "number", 'min="1" value="1"') +
          f("s-lat", "Latitude", "number", 'step="any"') + f("s-lon", "Longitude", "number", 'step="any"') + f("s-ward", "Ward", "number") + f("s-site", "Beach or site") +
          s("s-smp", "Samples taken", "<option value='no'>No</option><option value='yes'>Yes</option>") + f("s-st", "Sample types") +
          s("s-p", "Partner agency (placeholder)", "<option value=''>None</option>" + opts(meta.agencies, "code", "name")), "s-save");
      OH.table($("t1"), [{ key: "event_date", label: "Date" }, { key: "taxon_group", label: "Group" }, { key: "species_name", label: "Species" }, { key: "condition_code", label: "Condition" },
        { key: "individuals", label: "Number" }, { key: "samples_taken", label: "Samples", fmt: function (x) { return x ? "yes" : "no"; } }, { key: "partner_code", label: "Partner" }, { key: "site_name", label: "Site" }],
        rows, { csv: "strandings.csv", empty: empty("This register holds whales, dolphins, dugongs and turtles found stranded, with a condition code and samples taken.", "Use the form below.") });
      save("s-save", "strandings", function () {
        return { taxon_group: v("s-g"), species_name: v("s-sp") || null, event_date: v("s-d") || null, condition_code: n("s-c"), individuals: n("s-n") || 1, lat: n("s-lat"), lon: n("s-lon"),
          ward_id: n("s-ward"), site_name: v("s-site") || null, samples_taken: v("s-smp") === "yes", sample_types: v("s-st") || null, partner_code: v("s-p") || null };
      });
    }).catch(fail);
  }

  function birds() {
    Promise.all([OH.api(A + "birds" + Q()), OH.api(A + "birds/trend" + Q())]).then(function (r) {
      var rows = r[0].rows, t = r[1];
      head(rows.length ? t.top_species.length + " species counted across " + t.months.length + " month(s); the most numerous is " + t.top_species[0].species_name + "." : "No bird counts recorded yet.",
        [{ label: "Species", value: t.top_species.length }, { label: "Count records", value: rows.length }]);
      body.innerHTML = tbc() + '<div class="oh-grid2"><div class="oh-panel"><h2>Total birds counted per month</h2><div id="tr"></div><p class="oh-src">Migratory season is October to March.</p></div><div class="oh-panel"><h2>Top species</h2><div id="t2"></div></div></div>' +
        '<div class="oh-panel"><h2>Counts</h2><div id="t1"></div></div>' +
        form("Record a count (Asian Waterbird Census style)", s("b-site", "Wetland site (placeholder)", opts(sites(meta.wetland_sites), "code", "name")) + f("b-d", "Date", "date") + f("b-sp", "Species") + f("b-sci", "Scientific name (optional)") + f("b-n", "Number counted", "number", 'min="0"'), "b-save");
      OH.trend($("tr"), t.months.map(function (m) { return { x: m.month, y: m.total }; }));
      OH.table($("t2"), [{ key: "species_name", label: "Species" }, { key: "total", label: "Total counted" }], t.top_species, { empty: "Species totals appear after the first count." });
      OH.table($("t1"), [{ key: "count_date", label: "Date" }, { key: "site_code", label: "Site" }, { key: "species_name", label: "Species" }, { key: "count", label: "Count" }, { key: "season", label: "Season" }],
        rows, { csv: "bird_counts.csv", empty: empty("Counts of migratory waterbirds at Vembanad wetland sites, with a seasonal trend.", "Use the form below or a census sheet.") });
      save("b-save", "birds", function () { return { site_code: v("b-site"), count_date: v("b-d") || null, species_name: v("b-sp"), scientific_name: v("b-sci") || null, count: n("b-n") || 0 }; });
    }).catch(fail);
  }

  function roosts() {
    OH.api(A + "roosts" + Q()).then(function (r) {
      var rows = r.rows, contact = rows.reduce(function (a, x) { return a + x.human_contacts; }, 0);
      head(rows.length ? rows.length + " roost visit(s); " + contact + " human-bat contact(s). Do not handle bats; report contacts to the vet or health officer." : "No roost visits recorded yet.",
        [{ label: "Visits", value: rows.length }, { label: "Human contacts", value: contact }]);
      body.innerHTML = tbc() + '<div class="oh-panel"><h2>Bat roost watch</h2><div id="t1"></div></div>' +
        form("Record a roost visit", s("o-r", "Roost (placeholder)", opts(sites(meta.bat_roosts), "code", "name")) + f("o-d", "Date", "date") + f("o-sp", "Species") + f("o-n", "Approximate count", "number", 'min="0"') +
          f("o-dead", "Dead bats", "number", 'min="0" value="0"') + s("o-dist", "Disturbance", "<option>none</option><option>low</option><option>high</option>") + f("o-hc", "Human contact events", "number", 'min="0" value="0"') + f("o-ward", "Ward", "number"), "o-save");
      OH.table($("t1"), [{ key: "visit_date", label: "Date" }, { key: "roost_code", label: "Roost" }, { key: "species_name", label: "Species" }, { key: "approx_count", label: "Approx. count" },
        { key: "dead_count", label: "Dead" }, { key: "disturbance", label: "Disturbance" }, { key: "human_contacts", label: "Human contacts" }],
        rows, { csv: "bat_roosts.csv", empty: empty("This tab tracks roost sites, approximate counts, disturbance and human contact events.", "Use the form below.") });
      save("o-save", "roosts", function () {
        return { roost_code: v("o-r"), visit_date: v("o-d") || null, species_name: v("o-sp") || null, approx_count: n("o-n"), dead_count: n("o-dead") || 0, disturbance: v("o-dist"), human_contacts: n("o-hc") || 0, ward_id: n("o-ward") };
      });
    }).catch(fail);
  }

  function habitats() {
    OH.api(A + "habitats" + Q()).then(function (r) {
      var rows = r.rows, ha = rows.reduce(function (a, x) { return a + (x.area_ha || 0); }, 0);
      head(rows.length ? rows.length + " habitat site(s), " + ha.toFixed(1) + " ha in total." : "No habitat sites registered yet.", [{ label: "Sites", value: rows.length }, { label: "Area (ha)", value: ha.toFixed(1) }]);
      body.innerHTML = tbc() + '<div class="oh-panel"><h2>Mangrove and habitat sites</h2><div id="t1"></div><p class="oh-src">Light register only; land-use change is handled in the pollution and land use module (E10).</p></div>' +
        (meta.can_record_habitat ? form("Register or update a site", f("h-code", "Code") + f("h-name", "Name") + s("h-kind", "Kind", "<option>mangrove</option><option>wetland</option><option>mudflat</option><option>other</option>") +
          f("h-ha", "Area (ha)", "number", 'step="any" min="0"') + s("h-c", "Condition", "<option>good</option><option selected>fair</option><option>poor</option><option>degraded</option>") + f("h-lat", "Latitude", "number", 'step="any"') + f("h-lon", "Longitude", "number", 'step="any"'), "h-save") : "");
      OH.table($("t1"), [{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "kind", label: "Kind" }, { key: "area_ha", label: "Area (ha)" }, { key: "condition", label: "Condition" }, { key: "assessed_on", label: "Assessed" }],
        rows, { csv: "habitats.csv", empty: empty("This register lists mangrove and other habitat patches with area and condition.", "Staff can add a site with the form below.") });
      save("h-save", "habitats", function () { return { code: v("h-code"), name: v("h-name"), kind: v("h-kind"), area_ha: n("h-ha"), condition: v("h-c"), lat: n("h-lat"), lon: n("h-lon") }; });
    }).catch(fail);
  }

  function dwc() {
    head("Darwin Core occurrence export", []);
    body.innerHTML = '<div class="oh-panel"><h2>Darwin Core CSV</h2><p>One row per occurrence from reports, strandings, bird counts and roost visits (basisOfRecord HumanObservation, WGS84 coordinates). ' +
      'Roost coordinates are rounded to 0.01 degree. ' + (demo ? "The sample-data file is invented." : "") + '</p>' +
      (meta.can_export ? '<p><button type="button" class="oh-btn primary" id="dwc-go">Download CSV</button></p><p id="wl-msg" role="status"></p>' : "<p class='oh-ml'>Export is for staff roles.</p>") +
      '<p class="oh-src">Publishing to GBIF is a disabled-by-default connector stub ' + OH.badge("tbc") + "</p></div>";
    var b = $("dwc-go"); if (!b) return;
    b.addEventListener("click", function () {
      fetch(A + "darwincore.csv" + Q(), { headers: { Authorization: "Bearer " + sessionStorage.getItem("obs_token") } }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status); return r.blob();
      }).then(function (blob) { var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "wildlife_darwincore.csv"; a.click(); })
        .catch(function (e) { msg("Download failed: " + e.message); });
    });
  }

  var TABS = { reports: reports, strandings: strandings, birds: birds, roosts: roosts, habitats: habitats, dwc: dwc };
  function show() {
    $("wl-banner").hidden = !demo;
    Array.prototype.forEach.call(document.querySelectorAll("#wl-tabs button"), function (b) { b.setAttribute("aria-selected", b.getAttribute("data-tab") === tab ? "true" : "false"); });
    TABS[tab]();
  }

  OH.boot({ title: "Wildlife and biodiversity", title_ml: "വന്യജീവി, ജൈവവൈവിധ്യം", pillar: "animal", filters: false, onReady: function () {
    body = $("wl-body");
    $("wl-demo").checked = demo;
    var h = location.hash.replace("#", ""); if (TABS[h]) tab = h;
    OH.api(A + "meta").then(function (m) {
      meta = m;
      $("wl-demo").addEventListener("change", function (e) {
        demo = e.target.checked; var q = new URLSearchParams(location.search); if (demo) q.set("demo", "1"); else q.delete("demo");
        history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash); show();
      });
      $("wl-tabs").addEventListener("click", function (e) { var t = e.target.getAttribute && e.target.getAttribute("data-tab"); if (t) { tab = t; location.hash = t; show(); } });
      show();
    }).catch(fail);
  } });
})();
