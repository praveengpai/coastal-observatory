/* Risk map component (contract: docs/RISK_MAP.md). Used by the dashboard's master view and the full-screen /map page.
   Needs /static/vendor/leaflet/leaflet.js (self-hosted, CSP script-src 'self'). No inline script.

   RiskMap.mount(hostElement, {
     fetch: function (path) -> Promise<json>,      // the page's signed-in fetch
     params: function () -> {include_test: "1", ...},   // extra query parameters (optional)
     sites: [{code, label, lat, lon, level, note}],  // optional: project sites coloured by the dashboard's layer
     full: true|false,                                // full-screen page layout
     basemap: {tiles, attribution, max_zoom}          // from the deployment profile (geography.basemap)
   }) */
(function () {
  "use strict";
  var COL = { normal: "#2E7D32", watch: "#D4A106", warning: "#E8590C", alert: "#C1121F", ink: "#0B2545",
    human: "#2F6FDE", animal: "#9B4D96", env: "#0E8A7E", grey: "#94A3B8", light: "#E2E8F0", none: "#CBD5E1" };
  var LEVEL = { normal: COL.normal, watch: COL.watch, warning: COL.warning, alert: COL.alert };
  var WATER = { not_sampled: COL.none, awaiting_lab: COL.human, none: COL.normal, low: COL.watch, intermediate: COL.warning,
    high: COL.alert, untested: COL.grey };
  var GI = { hot99: ["Hot spot, 99%", "#7f0000"], hot95: ["Hot spot, 95%", "#C1121F"], hot90: ["Hot spot, 90%", "#EF8A62"],
    cold90: ["Cold spot, 90%", "#92C5DE"], cold95: ["Cold spot, 95%", "#2166AC"], cold99: ["Cold spot, 99%", "#08306B"] };
  var ILL_KEYS = { ill_2wk: 1, fever: 1, diarrhoea: 1 };
  var STATE = { colour: "risk", cluster: "ill_2wk", demo: "", ward: "", show: { hh: true, wards: true, clusters: true, context: true, base: true },
    view: null, wardSel: null };
  try { var saved = JSON.parse(sessionStorage.getItem("obs_riskmap") || "null"); if (saved) Object.assign(STATE, saved, { wardSel: null }); } catch (e) { /* storage blocked */ }

  function save() { try { sessionStorage.setItem("obs_riskmap", JSON.stringify({ colour: STATE.colour, cluster: STATE.cluster, demo: STATE.demo, ward: STATE.ward, show: STATE.show, view: STATE.view })); } catch (e) { /* blocked */ } }
  function esc(v) { return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function pct(x) { return x == null ? "–" : Math.round(x) + "%"; }
  function cap(s) { s = String(s || ""); return s.charAt(0).toUpperCase() + s.slice(1); }
  function pill(level) { return level ? '<span class="rm-pill" style="background:' + LEVEL[level] + '">' + esc(cap(level)) + "</span>" : '<span class="rm-pill rm-pill-none">No data</span>'; }

  function pointColour(p, by) {
    if (by === "risk") return p.level ? LEVEL[p.level] : COL.grey;
    if (ILL_KEYS[by]) return p[by] == null ? null : (p[by] ? COL.alert : COL.normal);
    if (by === "water") return WATER[p.water] || COL.grey;
    if (by === "exposures") { var n = (p.exposures || []).length; return n === 0 ? COL.normal : n === 1 ? COL.watch : n === 2 ? COL.warning : COL.alert; }
    return (p.exposures || []).indexOf(by) >= 0 ? COL.warning : COL.none;
  }
  function legendFor(by, lg) {
    function row(c, t, hollow) { return '<li><i class="rm-sw' + (hollow ? " hollow" : "") + '" style="' + (hollow ? "border-color:" : "background:") + c + '"></i>' + esc(t) + "</li>"; }
    if (by === "risk") return Object.keys(lg.levels).map(function (k) { return row(LEVEL[k], lg.levels[k]); }).join("") + row(COL.grey, "Not enough answers");
    if (ILL_KEYS[by]) return row(COL.alert, "Yes") + row(COL.normal, "No") + row(COL.grey, "Not asked yet", true);
    if (by === "water") return Object.keys(lg.water).filter(function (k) { return WATER[k]; }).map(function (k) { return row(WATER[k], lg.water[k]); }).join("");
    if (by === "exposures") return row(COL.normal, "None") + row(COL.watch, "1") + row(COL.warning, "2") + row(COL.alert, "3 or more");
    return row(COL.warning, "Exposed") + row(COL.none, "Not exposed or not asked");
  }

  function qs(o) { var p = []; Object.keys(o).forEach(function (k) { if (o[k] !== "" && o[k] != null) p.push(encodeURIComponent(k) + "=" + encodeURIComponent(o[k])); }); return p.length ? "?" + p.join("&") : ""; }

  function mount(host, opt) {
    if (!window.L) { host.innerHTML = '<p class="rm-err">The map library did not load. Refresh the page.</p>'; return; }
    if (host._rm) { host._rm.map.remove(); }
    host.innerHTML =
      '<div class="rm' + (opt.full ? " rm-full" : "") + '">' +
      '<div class="rm-bar" role="group" aria-label="Map controls">' +
        '<label>Colour houses by<select data-rm="colour"></select></label>' +
        '<label>Clusters of<select data-rm="cluster"></select></label>' +
        '<label>Ward<select data-rm="ward"><option value="">All wards</option></select></label>' +
        '<span class="rm-toggles">' +
          [["hh", "Houses"], ["wards", "Ward areas"], ["clusters", "Clusters"], ["context", "Sites & camps"], ["base", "Background map"]].map(function (t) {
            return '<label class="rm-chk"><input type="checkbox" data-show="' + t[0] + '"' + (STATE.show[t[0]] ? " checked" : "") + "> " + t[1] + "</label>"; }).join("") +
        "</span>" +
        '<button type="button" class="rm-btn" data-rm="demo"></button>' +
        (opt.full ? "" : '<a class="rm-btn" href="/map" target="_blank" rel="noopener">Full screen</a>') +
      "</div>" +
      '<div class="rm-body"><div class="rm-map" role="region" aria-label="Risk map"></div>' +
      '<aside class="rm-side" aria-live="polite"><div class="rm-sel"></div><h3>What the map shows</h3><ul class="rm-ins"></ul>' +
      '<h3>Legend</h3><ul class="rm-legend"></ul><ul class="rm-legend rm-legend2"></ul><p class="rm-note rm-priv"></p>' +
      '<details class="rm-note"><summary>Method</summary><p class="rm-method"></p></details></aside></div>' +
      '<div class="rm-wards"></div><p class="rm-status rm-note" role="status"></p></div>';
    var $ = function (s) { return host.querySelector(s); };
    var map = L.map($(".rm-map"), { zoomControl: true, scrollWheelZoom: !!opt.full, preferCanvas: true, attributionControl: true });
    var bm = opt.basemap || {};
    var base = bm.tiles ? L.tileLayer(bm.tiles, { attribution: bm.attribution || "", maxZoom: bm.max_zoom || 19,
      referrerPolicy: "strict-origin-when-cross-origin", crossOrigin: false }) : null;
    var groups = { wards: L.layerGroup(), clusters: L.layerGroup(), hh: L.layerGroup(), context: L.layerGroup() };
    L.control.scale({ imperial: false }).addTo(map);
    var me = { map: map, data: null, first: !STATE.view };
    host._rm = me;
    map.on("moveend", function () { var c = map.getCenter(); STATE.view = [c.lat, c.lng, map.getZoom()]; save(); });
    if (STATE.view) map.setView([STATE.view[0], STATE.view[1]], STATE.view[2]);
    else map.setView([10.0, 76.3], 12);

    function applyShow() {
      Object.keys(groups).forEach(function (k) { if (STATE.show[k]) groups[k].addTo(map); else map.removeLayer(groups[k]); });
      if (base) { if (STATE.show.base) base.addTo(map); else map.removeLayer(base); }
      $(".rm-map").classList.toggle("rm-nobase", !(base && STATE.show.base));
    }

    function drawWards(d) {
      groups.wards.clearLayers();
      d.wards.forEach(function (w) {
        if (!w.polygon || w.polygon.length < 3) return;
        if (STATE.ward && String(w.ward_id) !== STATE.ward) return;
        var c = w.level ? LEVEL[w.level] : COL.grey;
        var poly = L.polygon(w.polygon, { color: c, weight: STATE.wardSel === w.ward_id ? 4 : 2, fillColor: c,
          fillOpacity: STATE.show.hh ? 0.12 : 0.35, dashArray: w.suppressed ? "4 4" : null });
        poly.bindTooltip(esc(w.ward) + (w.score != null ? " · score " + w.score : ""), { sticky: true });
        poly.on("click", function () { STATE.wardSel = w.ward_id; showWard(w); drawWards(d); });
        poly.addTo(groups.wards);
      });
    }
    function drawClusters(d) {
      groups.clusters.clearLayers();
      d.clusters.cells.forEach(function (c) {
        var g = GI[c.cls];
        var r = L.rectangle(c.bounds, g ? { color: g[1], weight: 1, fillColor: g[1], fillOpacity: 0.45 } :
          { color: COL.ink, weight: 0.5, opacity: 0.35, fill: false, dashArray: "2 3" });
        r.bindTooltip((g ? g[0] : "Not significant") + " · " + (c.rate == null ? c.n + " houses (too few to show a rate)" :
          c.k + " of " + c.n + " houses (" + c.rate + "%)") + (c.gi_z != null ? " · Gi* z = " + c.gi_z : ""), { sticky: true });
        r.addTo(groups.clusters);
      });
    }
    function hhPopup(p, tier) {
      var ex = (p.exposures || []).map(function (k) { return "<li>" + esc(me.data.legend.exposures[k] || k) + "</li>"; }).join("");
      var ill = ["fever", "diarrhoea", "vomiting", "jaundice"].filter(function (k) { return p[k]; }).join(", ");
      return '<div class="rm-pop"><b>' + (tier === "exact" ? esc(p.id) : "Household (position moved 100–300 m)") + "</b><br>" +
        esc(p.ward || "") + "<br>Risk: " + pill(p.level) + (p.score != null ? " " + p.score : "") +
        "<br>Illness, 2 weeks: " + (p.ill_2wk == null ? "not asked" : p.ill_2wk ? "yes" + (ill ? " (" + esc(ill) + ")" : "") : "no") +
        "<br>Water: " + esc(me.data.legend.water[p.water] || p.water) + (p.ecoli_cfu != null ? " · E. coli " + esc(p.ecoli_cfu) + " CFU/100 mL" : "") +
        (p.tds != null ? " · TDS " + esc(p.tds) + " mg/L" : "") +
        (ex ? "<br>Exposures:<ul>" + ex + "</ul>" : "<br>No exposures reported") +
        (tier === "exact" ? '<br><a href="/staff/hh/' + encodeURIComponent(p.id) + '">Open household</a>' : "") + "</div>";
    }
    function drawHouses(d) {
      groups.hh.clearLayers();
      d.households.forEach(function (p) {
        if (STATE.ward && String(p.ward_id) !== STATE.ward) return;
        var c = pointColour(p, STATE.colour);
        var m = L.circleMarker([p.lat, p.lon], c ? { radius: 6, color: "#fff", weight: 1.5, fillColor: c, fillOpacity: 0.95 } :
          { radius: 5, color: COL.grey, weight: 2, fill: false });
        m.bindPopup(function () { return hhPopup(p, d.tier); });
        m.addTo(groups.hh);
      });
    }
    function icon(cls, text, title) { return L.divIcon({ className: "rm-ic " + cls, html: "<span>" + esc(text) + "</span>", iconSize: null, iconAnchor: [10, 10] }); }
    function drawContext(d) {
      groups.context.clearLayers();
      var sites = opt.sites || d.context.sites;
      sites.forEach(function (s) {
        if (s.lat == null || s.lon == null) return;
        L.marker([s.lat, s.lon], { icon: icon("rm-site", s.code), keyboard: true, title: s.label || s.code })
          .bindPopup("<b>" + esc(s.label || s.code) + "</b><br>Project site " + esc(s.code) + (s.level ? "<br>" + pill(s.level === "high" ? "alert" : s.level === "low" ? "normal" : s.level) + " " + esc(s.note || "") : ""))
          .addTo(groups.context);
      });
      d.context.places.forEach(function (s) {
        L.marker([s.lat, s.lon], { icon: icon("rm-place" + (s.placeholder ? " rm-ph" : ""), "◆"), title: s.name })
          .bindPopup("<b>" + esc(s.name) + "</b><br>One Health place · " + esc(String(s.kind).replace(/_/g, " ")) + (s.placeholder ? "<br><i>Placeholder location: to be confirmed</i>" : ""))
          .addTo(groups.context);
      });
      d.context.sources.forEach(function (s) {
        L.marker([s.lat, s.lon], { icon: icon("rm-src", "💧"), title: s.label || s.id })
          .bindPopup("<b>" + esc(s.label || s.id) + "</b><br>Shared water source · " + esc(String(s.kind).replace(/_/g, " "))).addTo(groups.context);
      });
      d.context.camps.forEach(function (c) {
        L.marker([c.lat, c.lon], { icon: icon("rm-camp", "+"), title: c.name || c.id })
          .bindPopup("<b>" + esc(c.name || c.id) + "</b><br>Health camp" + (c.date ? " · " + esc(c.date) : "") + "<br><i>Shown at the centre of its ward</i>").addTo(groups.context);
      });
    }
    function showWard(w) {
      var ex = (w.top_exposures || []).map(function (e) { return "<li>" + esc(e.label) + ": " + e.n + " (" + pct(e.pct) + ")</li>"; }).join("");
      $(".rm-sel").innerHTML = '<div class="rm-card"><button type="button" class="rm-x" aria-label="Close">×</button><h3>' + esc(w.ward) + "</h3>" +
        (w.suppressed ? "<p>" + w.n + " households: too few to show rates in this view.</p>" :
        "<p>" + pill(w.level) + " score " + (w.score == null ? "–" : w.score) + " · " + w.n + " households</p>" +
        '<table class="rm-t"><tr><td>Illness, 2 weeks</td><td>' + pct(w.ill_pct) + "</td></tr><tr><td>Fever</td><td>" + pct(w.fever_pct) +
        "</td></tr><tr><td>Diarrhoea</td><td>" + pct(w.diarrhoea_pct) + "</td></tr><tr><td>E. coli detected</td><td>" + pct(w.ecoli_pos_pct) +
        " (" + w.tested + " tested)</td></tr><tr><td>Septic tank &lt; 10 m</td><td>" + pct(w.septic_lt10_pct) + "</td></tr><tr><td>Floods</td><td>" + pct(w.flooded_pct) +
        "</td></tr><tr><td>Samples awaiting lab</td><td>" + w.awaiting_lab + " of " + w.sampled + "</td></tr></table>" +
        (ex ? "<p>Most common exposures</p><ul>" + ex + "</ul>" : "")) + "</div>";
      $(".rm-x").addEventListener("click", function () { STATE.wardSel = null; $(".rm-sel").innerHTML = ""; drawWards(me.data); });
    }
    function wardTable(d) {
      var rows = d.wards.filter(function (w) { return !STATE.ward || String(w.ward_id) === STATE.ward; });
      if (!rows.length) { $(".rm-wards").innerHTML = ""; return; }
      $(".rm-wards").innerHTML = '<table class="rm-t rm-rank"><caption>Wards by risk score (click to zoom)</caption><thead><tr><th>Ward</th><th>Level</th><th>Score</th><th>Houses</th><th>Illness</th><th>Fever</th><th>E. coli</th><th>Septic &lt; 10 m</th><th>Awaiting lab</th></tr></thead><tbody>' +
        rows.map(function (w) {
          return '<tr tabindex="0" data-ward="' + esc(w.ward_id) + '"><td>' + esc(w.ward) + "</td><td>" + (w.suppressed ? "–" : pill(w.level)) + "</td><td>" + (w.score == null ? "–" : w.score) +
            "</td><td>" + w.n + "</td><td>" + pct(w.ill_pct) + "</td><td>" + pct(w.fever_pct) + "</td><td>" + pct(w.ecoli_pos_pct) + "</td><td>" + pct(w.septic_lt10_pct) + "</td><td>" + (w.awaiting_lab == null ? "–" : w.awaiting_lab) + "</td></tr>";
        }).join("") + "</tbody></table>";
    }
    function zoomWard(id) {
      var w = me.data.wards.filter(function (x) { return String(x.ward_id) === String(id); })[0];
      if (!w || !w.polygon || w.polygon.length < 3) return;
      STATE.wardSel = w.ward_id; map.fitBounds(L.latLngBounds(w.polygon), { padding: [20, 20], maxZoom: 17 }); showWard(w); drawWards(me.data);
    }
    function fillControls(d) {
      var col = $('[data-rm="colour"]'), cl = $('[data-rm="cluster"]'), wd = $('[data-rm="ward"]');
      col.innerHTML = Object.keys(d.legend.colour_by).map(function (k) { return '<option value="' + k + '"' + (k === STATE.colour ? " selected" : "") + ">" + esc(d.legend.colour_by[k]) + "</option>"; }).join("");
      cl.innerHTML = Object.keys(d.legend.cluster_outcomes).map(function (k) { return '<option value="' + k + '"' + (k === STATE.cluster ? " selected" : "") + ">" + esc(d.legend.cluster_outcomes[k]) + "</option>"; }).join("");
      wd.innerHTML = '<option value="">All wards</option>' + d.wards.slice().sort(function (a, b) { return String(a.ward).localeCompare(String(b.ward), undefined, { numeric: true }); })
        .map(function (w) { return '<option value="' + esc(w.ward_id) + '"' + (String(w.ward_id) === STATE.ward ? " selected" : "") + ">" + esc(w.ward) + "</option>"; }).join("");
      col.disabled = d.tier === "aggregate";
      $('[data-show="hh"]').disabled = d.tier === "aggregate";
      $('[data-rm="demo"]').textContent = d.demo ? "Use field data" : "Use sample data";
    }
    function side(d) {
      $(".rm-ins").innerHTML = d.insights.map(function (i) { return '<li class="rm-i-' + esc(i.level) + '">' + esc(i.text) + "</li>"; }).join("");
      $(".rm-legend").innerHTML = (d.tier === "aggregate" ? "" : "<li><b>Houses: " + esc(d.legend.colour_by[STATE.colour]) + "</b></li>" + legendFor(STATE.colour, d.legend)) +
        "<li><b>Ward areas: risk level</b></li>" + Object.keys(d.legend.levels).map(function (k) { return '<li><i class="rm-sw sq" style="background:' + LEVEL[k] + '"></i>' + esc(d.legend.levels[k]) + "</li>"; }).join("");
      $(".rm-legend2").innerHTML = "<li><b>Clusters: " + esc(d.clusters.label) + "</b></li>" + ["hot95", "hot90", "cold95"].map(function (k) { return '<li><i class="rm-sw sq" style="background:' + GI[k][1] + '"></i>' + GI[k][0] + "</li>"; }).join("") +
        '<li><i class="rm-ic rm-site rm-lg"><span>S</span></i>Project site</li><li><i class="rm-ic rm-place rm-lg"><span>◆</span></i>One Health place</li><li><i class="rm-ic rm-camp rm-lg"><span>+</span></i>Health camp</li>';
      $(".rm-priv").textContent = "Privacy: " + d.privacy + (d.demo ? " Sample data: invented households, not field results." : "");
      $(".rm-method").textContent = d.method;
    }
    function draw() {
      var d = me.data; if (!d) return;
      drawWards(d); drawClusters(d); drawHouses(d); drawContext(d); side(d); wardTable(d); applyShow();
    }
    function load() {
      $(".rm-status").textContent = "Loading map…";
      var p = Object.assign({}, opt.params ? opt.params() : {}, { cluster: STATE.cluster });
      if (STATE.demo) p.demo = STATE.demo;
      return opt.fetch("/api/geo/map" + qs(p)).then(function (d) {
        me.data = d; fillControls(d); draw();
        $(".rm-status").textContent = d.n + " households in view, " + d.located + " with a GPS point" + (d.demo ? " (sample data)" : "") + ".";
        if (me.first && d.bounds) { map.invalidateSize(); map.fitBounds(d.bounds, { padding: [24, 24], maxZoom: 16 }); me.first = false; }
      }).catch(function (e) {
        $(".rm-status").textContent = "";
        $(".rm-ins").innerHTML = '<li class="rm-err">' + esc(e && e.status === 403 ? "Your role cannot open the risk map." : "Could not load the map: " + (e && e.message ? e.message : e)) + "</li>";
      });
    }

    host.addEventListener("change", function (e) {
      var t = e.target;
      if (t.dataset.show) { STATE.show[t.dataset.show] = t.checked; save(); applyShow(); if (t.dataset.show === "hh" && me.data) drawWards(me.data); return; }
      if (t.dataset.rm === "colour") { STATE.colour = t.value; save(); draw(); }
      if (t.dataset.rm === "ward") { STATE.ward = t.value; save(); draw(); if (t.value) zoomWard(t.value); else if (me.data && me.data.bounds) map.fitBounds(me.data.bounds, { padding: [24, 24] }); }
      if (t.dataset.rm === "cluster") { STATE.cluster = t.value; save(); load(); }
    });
    host.addEventListener("click", function (e) {
      if (e.target.closest('[data-rm="demo"]')) { STATE.demo = me.data && me.data.demo ? "" : "1"; me.first = true; save(); load(); return; }
      var tr = e.target.closest("tr[data-ward]"); if (tr) zoomWard(tr.dataset.ward);
    });
    host.addEventListener("keydown", function (e) { var tr = e.target.closest && e.target.closest("tr[data-ward]"); if (tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); zoomWard(tr.dataset.ward); } });
    me.reload = load;
    applyShow();
    setTimeout(function () { map.invalidateSize(); }, 0);
    return load();
  }

  window.RiskMap = { mount: mount, _pointColour: pointColour };
})();
