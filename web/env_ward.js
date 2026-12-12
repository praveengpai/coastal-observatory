/* Ward air quality and environment dashboard (/environment; docs/ENV_WARD_DASHBOARD.md).
   Data: GET /api/env/ward-dashboard (ward totals only) and GET /api/env/sources. No external libraries except the
   self-hosted Leaflet (CSP script-src 'self'). Every chart is plain SVG with a hover tooltip and a table view. */
(function () {
  "use strict";
  var esc = OH.esc;
  var SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];   // sequential blue, light -> dark
  var PART = { air: ["Air", "#257de0"], water: ["Drinking water", "#00b894"], sanitation: ["Drains and waste", "#f47230"],
    heat_flood: ["Heat and flooding", "#f2a600"] };
  var LEVEL = { normal: "#2E7D32", watch: "#D4A106", warning: "#E8590C", alert: "#C1121F" };
  var NONE = "#E2E8F0", INK = "#0B2545", MUT = "#5B6B7C";
  var POL = { pm25: ["PM2.5", "ug/m3"], pm10: ["PM10", "ug/m3"], no2: ["NO2", "ug/m3"], so2: ["SO2", "ug/m3"], o3: ["O3", "ug/m3"], co: ["CO", "mg/m3"], aqi: ["AQI", ""] };
  var S = { days: "90", ward: "", demo: "", ind: "score", pol: "pm25", sel: null, data: null, map: null, layer: null, wardsLoaded: false };
  var IND = [
    ["score", "Environment score (0-100)", function (w) { return w.score.total; }],
    ["aqi", "Mean AQI over the period", function (w) { return w.air.mean_aqi; }],
    ["latest_aqi", "Latest daily AQI", function (w) { return w.air.latest ? w.air.latest.aqi : null; }],
    ["pm25", "Mean PM2.5 (ug/m3)", function (w) { return w.air.pm25_mean; }],
    ["pm25_over", "Days PM2.5 above national limit", function (w) { return w.air.days_with_data ? (w.air.days_over.pm25 || 0) : null; }],
    ["aod", "Satellite aerosol (AOD)", function (w) { return w.remote.aod; }],
    ["no2_col", "Satellite NO2 column", function (w) { return w.remote.no2_col; }],
    ["lst_c", "Land surface temperature (C)", function (w) { return w.remote.lst_c; }],
    ["ndvi", "Green cover (NDVI, higher is greener)", function (w) { return w.remote.ndvi; }],
    ["garbage", "Houses with unsafe garbage disposal (%)", function (w) { return w.household.garbage_unsafe_pct; }],
    ["stagnant", "Houses with stagnant water nearby (%)", function (w) { return w.household.stagnant_pct; }],
    ["ecoli", "Water samples with E. coli (%)", function (w) { return w.household.ecoli_pos_pct; }],
    ["flooded", "Houses ever flooded (%)", function (w) { return w.household.flooded_pct; }],
    ["hot", "Days at or above the hot-day mark", function (w) { return w.weather ? w.weather.hot_days : null; }]
  ];
  function indDef(k) { return IND.filter(function (i) { return i[0] === k; })[0] || IND[0]; }
  function fmt(v, d) { return v == null ? "–" : (typeof v === "number" ? (d == null ? Math.round(v * 10) / 10 : v.toFixed(d)) : esc(v)); }
  function $(id) { return document.getElementById(id); }
  function catCol(c) { return (S.data && S.data.aqi.colours[c]) || NONE; }

  /* ---------- tooltip ---------- */
  var tip;
  function showTip(e, html) { tip.innerHTML = html; tip.hidden = false; var x = e.clientX + 14, y = e.clientY + 14;
    if (x + 270 > innerWidth) x = e.clientX - 270; if (y + 120 > innerHeight) y = e.clientY - 120; tip.style.left = x + "px"; tip.style.top = y + "px"; }
  function hideTip() { tip.hidden = true; }
  function bindTips(root) {
    root.querySelectorAll("[data-tip]").forEach(function (n) {
      n.addEventListener("mousemove", function (e) { showTip(e, n.getAttribute("data-tip")); });
      n.addEventListener("mouseleave", hideTip);
    });
  }

  /* ---------- load ---------- */
  function params() {
    var q = new URLSearchParams(); q.set("days", S.days); if (S.ward) q.set("ward", S.ward); if (S.demo) q.set("demo", "1"); return q.toString();
  }
  function syncUrl() {
    var q = new URLSearchParams(); if (S.days !== "90") q.set("days", S.days); if (S.ward) q.set("ward", S.ward); if (S.demo) q.set("demo", "1");
    if (S.ind !== "score") q.set("ind", S.ind); history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : ""));
  }
  function load() {
    syncUrl();
    $("headline").textContent = "Loading...";
    return OH.api("/api/env/ward-dashboard?" + params()).then(function (d) {
      S.data = d;
      $("demo-note").hidden = !d.demo;
      if (!S.wardsLoaded || S.ward === "") fillWardSelect(d.wards);
      if (S.sel != null && !d.wards.some(function (w) { return w.ward_id === S.sel; })) S.sel = null;
      if (S.sel == null && d.wards.length) S.sel = (S.ward ? d.wards[0].ward_id : null);
      render();
    }).catch(function (e) { $("headline").textContent = "Could not load the dashboard: " + e.message; });
  }
  function fillWardSelect(wards) {
    var sel = $("f-ward"), keep = S.ward;
    sel.innerHTML = '<option value="">All wards</option>' + wards.slice().sort(function (a, b) { return a.ward_id - b.ward_id; })
      .map(function (w) { return '<option value="' + w.ward_id + '">' + esc(w.ward) + "</option>"; }).join("");
    sel.value = keep; S.wardsLoaded = true;
  }
  function ward(id) { return (S.data.wards.filter(function (w) { return w.ward_id === id; })[0]) || null; }

  function render() {
    var d = S.data;
    var first = d.insights[0];
    OH.headline($("headline"), first ? first.text : (d.wards.length ? "No findings yet for this period." : "No wards with data yet."), "environment");
    if (d.offer_demo) $("headline").textContent += " No air readings are stored yet: tick 'Show sample data' to see how the dashboard works.";
    OH.cards($("cards"), d.kpis.map(function (k) { return { label: k.label, value: k.value == null ? "–" : k.value, sub: k.sub }; })
      .concat([{ label: "Wards with an air sensor", value: d.coverage.air + " / " + d.coverage.wards, sub: "satellite values for " + d.coverage.remote + " wards" }]));
    drawMap(); drawDetail(); drawSeries(); drawCalendar(); drawCompare(); drawCats(); drawMulti(); drawScatter(); drawRemoteTable(); drawTable();
  }

  /* ---------- map (choropleth) ---------- */
  function scaleFor(vals) {
    var v = vals.filter(function (x) { return x != null; });
    if (!v.length) return null;
    var lo = Math.min.apply(0, v), hi = Math.max.apply(0, v);
    if (hi === lo) hi = lo + 1;
    return { lo: lo, hi: hi, col: function (x) { if (x == null) return NONE; var i = Math.min(SEQ.length - 1, Math.floor((x - lo) / (hi - lo) * SEQ.length)); return SEQ[i]; } };
  }
  function wardFill(w) {
    if (S.ind === "score") return LEVEL[w.score.level];
    if (S.ind === "aqi") return w.air.category ? catCol(w.air.category) : NONE;
    if (S.ind === "latest_aqi") return w.air.latest && w.air.latest.category ? catCol(w.air.latest.category) : NONE;
    return S.scale ? S.scale.col(indDef(S.ind)[2](w)) : NONE;
  }
  function drawMap() {
    var d = S.data, f = indDef(S.ind)[2];
    S.scale = (S.ind === "score" || S.ind === "aqi" || S.ind === "latest_aqi") ? null : scaleFor(d.wards.map(f));
    if (!S.map) {
      S.map = L.map("map", { scrollWheelZoom: false, attributionControl: true, zoomSnap: 0.25 });
      var bm = ((OH.profile() || {}).geography || {}).basemap || {};
      if (bm.tiles) L.tileLayer(bm.tiles, { attribution: bm.attribution || "", maxZoom: bm.max_zoom || 19 }).addTo(S.map);
    }
    if (S.layer) S.map.removeLayer(S.layer);
    S.layer = L.layerGroup().addTo(S.map);
    var bounds = [];
    d.wards.forEach(function (w) {
      if (!w.polygon || w.polygon.length < 3) return;
      var v = f(w), sel = w.ward_id === S.sel;
      var poly = L.polygon(w.polygon, { color: sel ? INK : "#fff", weight: sel ? 3 : 1.5, fillColor: wardFill(w), fillOpacity: 0.82 });
      poly.bindTooltip("<b>" + esc(w.ward) + "</b><br>" + esc(indDef(S.ind)[1]) + ": " + fmt(v) +
        (S.ind === "score" ? " (" + esc(w.score.level) + ")" : "") + (w.air.category ? "<br>Mean AQI " + fmt(w.air.mean_aqi) + ", " + esc(w.air.category) : "<br>No air sensor"), { sticky: true });
      poly.on("click", function () { S.sel = w.ward_id; drawMap(); drawDetail(); drawSeries(); drawMulti(); drawTable(); });
      poly.addTo(S.layer);
      var c = poly.getBounds().getCenter();
      L.marker(c, { interactive: false, icon: L.divIcon({ className: "ew-ward-label", html: String(w.ward_id), iconSize: [20, 14] }) }).addTo(S.layer);
      w.polygon.forEach(function (p) { bounds.push(p); });
    });
    S.map.invalidateSize();
    if (bounds.length && !S.fitted) { S.map.fitBounds(bounds, { padding: [10, 10] }); S.fitted = true; }
    setTimeout(function () { S.map.invalidateSize(); if (bounds.length && S.fitted === true) { S.map.fitBounds(bounds, { padding: [10, 10] }); S.fitted = 2; } }, 80);
    var lg = $("map-legend");
    if (S.ind === "score") lg.innerHTML = ["normal", "watch", "warning", "alert"].map(function (k) { return '<span><i style="background:' + LEVEL[k] + '"></i>' + k.charAt(0).toUpperCase() + k.slice(1) + "</span>"; }).join("") + '<span><i style="background:' + NONE + '"></i>No data</span>';
    else if (!S.scale) lg.innerHTML = d.aqi.categories.map(function (c) { return '<span><i style="background:' + catCol(c) + '"></i>' + esc(c) + "</span>"; }).join("") + '<span><i style="background:' + NONE + '"></i>No sensor</span>';
    else lg.innerHTML = '<span>' + fmt(S.scale.lo) + "</span>" + SEQ.map(function (c) { return '<i style="background:' + c + ';margin:0"></i>'; }).join("") + "<span>" + fmt(S.scale.hi) + '</span><span><i style="background:' + NONE + '"></i>No data</span>';
  }

  /* ---------- ward detail: AQI dial + pollutant bars vs limits + score parts ---------- */
  function dial(aqi, cat) {
    var W = 150, H = 92, cx = 75, cy = 80, r = 62, s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="AQI ' + (aqi == null ? "no data" : aqi) + '">';
    var edges = S.data.aqi.edges, cats = S.data.aqi.categories;
    function pt(v, rr) { var a = Math.PI * (1 - v / 500); return [cx + rr * Math.cos(a), cy - rr * Math.sin(a)]; }
    for (var i = 0; i < 6; i++) {
      var a = pt(edges[i] + 2, r), b = pt(edges[i + 1] - 2, r);
      s += '<path d="M' + a[0].toFixed(1) + " " + a[1].toFixed(1) + " A" + r + " " + r + " 0 0 1 " + b[0].toFixed(1) + " " + b[1].toFixed(1) + '" stroke="' + catCol(cats[i]) + '" stroke-width="12" fill="none"/>';
    }
    if (aqi != null) { var n = pt(Math.min(500, aqi), r - 16); s += '<line x1="' + cx + '" y1="' + cy + '" x2="' + n[0].toFixed(1) + '" y2="' + n[1].toFixed(1) + '" stroke="' + INK + '" stroke-width="3" stroke-linecap="round"/><circle cx="' + cx + '" cy="' + cy + '" r="4" fill="' + INK + '"/>'; }
    s += '<text x="' + cx + '" y="' + (cy - 22) + '" text-anchor="middle" style="font-size:20px;font-weight:700;fill:' + INK + '">' + (aqi == null ? "–" : Math.round(aqi)) + "</text>";
    return s + "</svg>";
  }
  function drawDetail() {
    var d = S.data, w = S.sel != null ? ward(S.sel) : null;
    var nat = d.standards.national, gl = d.standards.guideline;
    if (!w) {
      $("d-title").textContent = "Ward detail";
      $("d-gauge").innerHTML = '<p class="oh-src">Click a ward on the map, a bar in the comparison or a small chart to see its latest air quality, how each pollutant compares with the limits, and what makes up its score.</p>';
      $("d-bars").innerHTML = ""; $("d-score").innerHTML = ""; return;
    }
    $("d-title").textContent = w.ward;
    var L0 = w.air.latest;
    $("d-gauge").innerHTML = '<div class="ew-gauges"><div>' + dial(L0 && L0.aqi, L0 && L0.category) + '</div><div><b>' +
      (L0 ? esc(L0.category || "No AQI") + "</b> on " + esc(L0.day) + (L0.main ? "<br>Driven by " + esc(POL[L0.main][0]) : "") : "No air sensor in this ward</b>") +
      "<br><span class='oh-src'>Mean over the period: " + fmt(w.air.mean_aqi) + (w.air.category ? " (" + esc(w.air.category) + ")" : "") + "</span>" +
      (w.air.stations && w.air.stations.length ? "<br><span class='oh-src'>" + esc(w.air.stations.join(", ")) + "</span>" : "") + "</div></div>";
    var bars = "";
    if (L0) {
      bars = "<h3 class='ew-sub'>Latest day against the limits (bar = share of the national 24-hour limit)</h3>";
      ["pm25", "pm10", "no2", "so2", "o3", "co"].forEach(function (p) {
        var v = L0[p], lim = nat[p]; if (v == null || !lim) return;
        var share = v / lim, w2 = Math.min(100, share * 50), g = gl[p] ? Math.min(100, gl[p] / lim * 50) : null;
        var col = share > 1 ? LEVEL.alert : share > 0.8 ? LEVEL.warning : "#257de0";
        bars += '<div class="ew-pbar" data-tip="' + esc(POL[p][0] + ": " + v + " " + POL[p][1] + "<br>" + nat.name + ": " + lim + (gl[p] ? "<br>" + gl.name + ": " + gl[p] : "")) + '"><span>' + POL[p][0] + '</span><span class="track"><span class="fill" style="width:' + w2 + "%;background:" + col + '"></span>' +
          '<span class="tick" style="left:50%;background:' + INK + '" title="national limit"></span>' + (g != null ? '<span class="tick" style="left:' + g + "%;background:" + MUT + '" title="WHO guideline"></span>' : "") +
          "</span><span>" + fmt(v) + " " + POL[p][1] + "</span></div>";
      });
      bars += '<div class="ew-legend"><span><i style="background:' + INK + ';width:2px"></i>National limit (' + esc(nat.name) + ')</span><span><i style="background:' + MUT + ';width:2px"></i>WHO guideline</span></div>';
    }
    $("d-bars").innerHTML = bars; bindTips($("d-bars"));
    var sc = w.score, wt = d.weights;
    $("d-score").innerHTML = "<h3 class='ew-sub'>Environment score " + fmt(sc.total) + " / 100 " + OH.risk(sc.level) + "</h3><ul class='ew-parts'>" +
      Object.keys(PART).map(function (k) { var v = sc.parts[k]; return "<li><span><i style='display:inline-block;width:10px;height:10px;border-radius:2px;background:" + PART[k][1] + ";margin-right:6px'></i>" + PART[k][0] + "</span><span>" + (v == null ? "no data" : fmt(v) + " of " + wt[k]) + "</span></li>"; }).join("") + "</ul>" +
      (w.suppressed ? "<p class='oh-src'>Fewer than 5 houses surveyed: household rates are not shown.</p>" : "") +
      "<p class='oh-src'>Houses surveyed " + w.households + " · E. coli " + fmt(w.household.ecoli_pos_pct) + "% · unsafe garbage " + fmt(w.household.garbage_unsafe_pct) + "% · stagnant water " + fmt(w.household.stagnant_pct) + "% · flooded " + fmt(w.household.flooded_pct) + "%" +
      (w.waste ? " · open dumps " + w.waste.open : "") + (w.weather ? " · hot days " + w.weather.hot_days + " · rain " + fmt(w.weather.rain_total) + " mm" : "") + "</p>";
  }

  /* ---------- time series (one y-axis; rain is its own chart below) ---------- */
  function xScale(days, l, pw) { var n = Math.max(1, days.length - 1); return function (i) { return l + pw * i / n; }; }
  function drawSeries() {
    var d = S.data, p = S.pol, w = S.sel != null ? ward(S.sel) : null;
    var ser = w ? (d.series[w.ward_id] || []) : d.overall.map(function (o) { return { day: o.day, aqi: o.aqi, pm25: o.pm25 }; });
    var med = d.overall;
    $("ts-title").textContent = "Daily " + POL[p][0] + (w ? " in " + w.ward + " against the all-ward median" : " (median of all wards)");
    var days = ser.map(function (r) { return r.day; });
    var vals = ser.map(function (r) { return r[p]; });
    if (!vals.some(function (v) { return v != null; })) { $("ts").innerHTML = '<p class="oh-src">No ' + POL[p][0] + " readings for this " + (w ? "ward" : "period") + ".</p>"; $("rain").innerHTML = ""; return; }
    var nat = p === "aqi" ? 100 : d.standards.national[p], gl = p === "aqi" ? null : d.standards.guideline[p];
    var medMap = {}; med.forEach(function (m) { medMap[m.day] = m[p]; });
    var W = 900, H = 240, l = 44, r = 12, t = 12, b = 26, pw = W - l - r, ph = H - t - b;
    var max = Math.max.apply(0, vals.filter(function (v) { return v != null; }).concat([nat || 0, (w && p !== "no2") ? 0 : 0])) * 1.1;
    var x = xScale(days, l, pw), y = function (v) { return t + ph - ph * v / max; };
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Daily ' + POL[p][0] + '">';
    for (var g = 0; g <= 4; g++) { var gv = max * g / 4; s += '<line class="ew-grid" x1="' + l + '" x2="' + (W - r) + '" y1="' + y(gv) + '" y2="' + y(gv) + '"/><text x="' + (l - 6) + '" y="' + (y(gv) + 4) + '" text-anchor="end">' + Math.round(gv) + "</text>"; }
    days.forEach(function (dd, i) { if (dd.slice(8) === "01" || i === 0) s += '<text x="' + x(i) + '" y="' + (H - 8) + '" text-anchor="middle">' + dd.slice(5) + "</text>"; });
    if (nat) s += '<line x1="' + l + '" x2="' + (W - r) + '" y1="' + y(nat) + '" y2="' + y(nat) + '" stroke="' + LEVEL.alert + '" stroke-width="1.5" stroke-dasharray="6 4"/>';
    if (gl && gl < max) s += '<line x1="' + l + '" x2="' + (W - r) + '" y1="' + y(gl) + '" y2="' + y(gl) + '" stroke="' + MUT + '" stroke-width="1.5" stroke-dasharray="2 4"/>';
    function path(arr) { var out = "", pen = false; arr.forEach(function (v, i) { if (v == null) { pen = false; return; } out += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1); pen = true; }); return out; }
    if (w) s += '<path d="' + path(days.map(function (dd) { return medMap[dd]; })) + '" fill="none" stroke="#9CA3AF" stroke-width="2"/>';
    s += '<path d="' + path(vals) + '" fill="none" stroke="#257de0" stroke-width="2"/>';
    var step = pw / Math.max(1, days.length);
    days.forEach(function (dd, i) {
      var tt = esc(dd) + "<br>" + POL[p][0] + ": " + fmt(vals[i]) + (w ? "<br>All-ward median: " + fmt(medMap[dd]) : "") + (ser[i].category ? "<br>AQI category: " + esc(ser[i].category) : "");
      s += '<rect x="' + (x(i) - step / 2).toFixed(1) + '" y="' + t + '" width="' + step.toFixed(1) + '" height="' + ph + '" fill="transparent" data-tip="' + esc(tt) + '"/>';
    });
    s += "</svg>";
    s += '<div class="ew-legend"><span><i class="solid" style="border-color:#257de0"></i>' + (w ? esc(w.ward) : "All-ward median") + "</span>" + (w ? '<span><i class="solid" style="border-color:#9CA3AF"></i>All-ward median</span>' : "") +
      (nat ? '<span><i class="line" style="border-color:' + LEVEL.alert + '"></i>' + (p === "aqi" ? "AQI 100 (Satisfactory/Moderate edge)" : esc(d.standards.national.name) + " 24-h: " + nat) + "</span>" : "") +
      (gl ? '<span><i class="line" style="border-color:' + MUT + '"></i>WHO guideline: ' + gl + "</span>" : "") + "</div>";
    $("ts").innerHTML = s; bindTips($("ts"));
    // rain bars, same x positions
    var rain = w ? ser.map(function (r0) { return r0.rain; }) : [];
    if (!w) { var acc = {}; Object.keys(d.series).forEach(function (k) { d.series[k].forEach(function (r0) { if (r0.rain != null) (acc[r0.day] = acc[r0.day] || []).push(r0.rain); }); });
      rain = days.map(function (dd) { var a = acc[dd]; return a ? a.reduce(function (s1, v) { return s1 + v; }, 0) / a.length : null; }); }
    if (!rain.some(function (v) { return v; })) { $("rain").innerHTML = '<p class="oh-src">No rain records for these days.</p>'; return; }
    var RH = 80, rmax = Math.max.apply(0, rain.filter(function (v) { return v != null; })) || 1, rs = '<svg viewBox="0 0 ' + W + " " + RH + '" role="img" aria-label="Daily rain">';
    rs += '<line class="ew-axis" x1="' + l + '" x2="' + (W - r) + '" y1="' + (RH - 14) + '" y2="' + (RH - 14) + '"/><text x="' + (l - 6) + '" y="14" text-anchor="end">' + Math.round(rmax) + "</text>";
    rain.forEach(function (v, i) { if (!v) return; var h = (RH - 24) * v / rmax; rs += '<rect x="' + (x(i) - Math.max(1, step / 2 - 1)).toFixed(1) + '" y="' + (RH - 14 - h).toFixed(1) + '" width="' + Math.max(1, step - 2).toFixed(1) + '" height="' + h.toFixed(1) + '" rx="1" fill="#6aabf1" data-tip="' + esc(days[i] + ": " + fmt(v) + " mm") + '"/>'; });
    $("rain").innerHTML = rs + "</svg>"; bindTips($("rain"));
  }

  /* ---------- heat calendar: wards x days, CPCB category colours ---------- */
  function drawCalendar() {
    var d = S.data, wards = d.wards.slice().sort(function (a, b) { return a.ward_id - b.ward_id; });
    var days = d.overall.map(function (o) { return o.day; });
    if (!days.length) { $("cal").innerHTML = '<p class="oh-src">No air readings in this period.</p>'; $("cal-legend").innerHTML = ""; return; }
    var lw = 150, cw = Math.max(4, Math.min(14, 740 / days.length)), ch = 16, W = lw + cw * days.length + 4, H = 20 + ch * wards.length;
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Daily AQI category by ward">';
    days.forEach(function (dd, i) { if (dd.slice(8) === "01" || i === 0) s += '<text x="' + (lw + i * cw) + '" y="12">' + dd.slice(5) + "</text>"; });
    wards.forEach(function (w, j) {
      var y = 18 + j * ch, map = {}; (d.series[w.ward_id] || []).forEach(function (r) { map[r.day] = r; });
      s += '<text x="' + (lw - 6) + '" y="' + (y + 11) + '" text-anchor="end" style="cursor:pointer' + (w.ward_id === S.sel ? ";font-weight:700;fill:" + INK : "") + '" data-ward="' + w.ward_id + '">' + esc(w.ward.length > 22 ? w.ward.slice(0, 21) + "…" : w.ward) + "</text>";
      days.forEach(function (dd, i) {
        var r = map[dd], c = r && r.category ? catCol(r.category) : "#F1F5F9";
        s += '<rect x="' + (lw + i * cw + 1).toFixed(1) + '" y="' + (y + 1) + '" width="' + (cw - 2).toFixed(1) + '" height="' + (ch - 2) + '" rx="2" fill="' + c + '" data-tip="' + esc(w.ward + "<br>" + dd + "<br>" + (r && r.aqi != null ? "AQI " + r.aqi + " (" + r.category + ")" + (r.main ? ", driven by " + POL[r.main][0] : "") : "No reading")) + '"/>';
      });
    });
    $("cal").innerHTML = s + "</svg>"; bindTips($("cal"));
    $("cal").querySelectorAll("[data-ward]").forEach(function (n) { n.addEventListener("click", function () { select(+n.getAttribute("data-ward")); }); });
    $("cal-legend").innerHTML = d.aqi.categories.map(function (c, i) { return '<span><i style="background:' + catCol(c) + '"></i>' + esc(c) + " (" + (d.aqi.edges[i] + (i ? 1 : 0)) + "-" + d.aqi.edges[i + 1] + ")</span>"; }).join("") + '<span><i style="background:#F1F5F9;border:1px solid #CBD5E1"></i>No reading</span><span class="oh-src">' + esc(d.aqi.scale) + "</span>";
  }

  /* ---------- ward comparison: stacked score parts ---------- */
  function drawCompare() {
    var d = S.data, wards = d.wards, lw = 150, W = 520, bh = 16, gap = 6, H = 10 + wards.length * (bh + gap) + 20, pw = W - lw - 40;
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Environment score by ward">';
    [0, 25, 50, 75, 100].forEach(function (v) { var x = lw + pw * v / 100; s += '<line class="ew-grid" x1="' + x + '" x2="' + x + '" y1="4" y2="' + (H - 16) + '"/><text x="' + x + '" y="' + (H - 4) + '" text-anchor="middle">' + v + "</text>"; });
    wards.forEach(function (w, j) {
      var y = 6 + j * (bh + gap), x = lw;
      s += '<text x="' + (lw - 6) + '" y="' + (y + 12) + '" text-anchor="end" style="cursor:pointer' + (w.ward_id === S.sel ? ";font-weight:700;fill:" + INK : "") + '" data-ward="' + w.ward_id + '">' + esc(w.ward.length > 22 ? w.ward.slice(0, 21) + "…" : w.ward) + "</text>";
      Object.keys(PART).forEach(function (k) {
        var v = w.score.parts[k]; if (!v) return; var wd = pw * v / 100;
        s += '<rect x="' + x.toFixed(1) + '" y="' + y + '" width="' + Math.max(0.5, wd - 2).toFixed(1) + '" height="' + bh + '" rx="2" fill="' + PART[k][1] + '" data-ward="' + w.ward_id + '" style="cursor:pointer" data-tip="' + esc(w.ward + "<br>" + PART[k][0] + ": " + v + " of " + d.weights[k] + "<br>Total " + w.score.total + " (" + w.score.level + ")" + (w.score.missing.length ? "<br>No data: " + w.score.missing.join(", ") : "")) + '"/>';
        x += wd;
      });
      s += '<text x="' + (x + 4).toFixed(1) + '" y="' + (y + 12) + '" style="fill:' + INK + '">' + w.score.total + (w.score.missing.length ? "*" : "") + "</text>";
    });
    $("cmp").innerHTML = s + "</svg>"; bindTips($("cmp"));
    $("cmp").querySelectorAll("[data-ward]").forEach(function (n) { n.addEventListener("click", function () { select(+n.getAttribute("data-ward")); }); });
    $("cmp-legend").innerHTML = Object.keys(PART).map(function (k) { return '<span><i style="background:' + PART[k][1] + '"></i>' + PART[k][0] + " (max " + d.weights[k] + ")</span>"; }).join("") + '<span class="oh-src">* a part has no data and counts 0</span>';
  }

  /* ---------- 100% bars: days by AQI category ---------- */
  function drawCats() {
    var d = S.data, wards = d.wards.filter(function (w) { return w.air.days_with_data; }).sort(function (a, b) { return (b.air.mean_aqi || 0) - (a.air.mean_aqi || 0); });
    if (!wards.length) { $("cats").innerHTML = '<p class="oh-src">No air readings in this period.</p>'; return; }
    var lw = 150, W = 520, bh = 16, gap = 6, H = 10 + wards.length * (bh + gap) + 20, pw = W - lw - 10;
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Days by AQI category">';
    [0, 50, 100].forEach(function (v) { var x = lw + pw * v / 100; s += '<text x="' + x + '" y="' + (H - 4) + '" text-anchor="middle">' + v + "%</text>"; });
    wards.forEach(function (w, j) {
      var y = 6 + j * (bh + gap), x = lw, n = w.air.days_with_data;
      s += '<text x="' + (lw - 6) + '" y="' + (y + 12) + '" text-anchor="end">' + esc(w.ward.length > 22 ? w.ward.slice(0, 21) + "…" : w.ward) + "</text>";
      d.aqi.categories.forEach(function (c) {
        var k = (w.air.categories || {})[c] || 0; if (!k) return; var wd = pw * k / n;
        s += '<rect x="' + x.toFixed(1) + '" y="' + y + '" width="' + Math.max(0.5, wd - 2).toFixed(1) + '" height="' + bh + '" rx="2" fill="' + catCol(c) + '" data-tip="' + esc(w.ward + "<br>" + c + ": " + k + " of " + n + " days") + '"/>';
        x += wd;
      });
    });
    $("cats").innerHTML = s + "</svg>" + '<div class="ew-legend">' + d.aqi.categories.map(function (c) { return '<span><i style="background:' + catCol(c) + '"></i>' + esc(c) + "</span>"; }).join("") + "</div>";
    bindTips($("cats"));
  }

  /* ---------- small multiples ---------- */
  function drawMulti() {
    var d = S.data, all = [], nat = d.standards.national.pm25;
    Object.keys(d.series).forEach(function (k) { d.series[k].forEach(function (r) { if (r.pm25 != null) all.push(r.pm25); }); });
    if (!all.length) { $("multi").innerHTML = '<p class="oh-src">No PM2.5 readings in this period.</p>'; return; }
    var max = Math.max(Math.max.apply(0, all), nat) * 1.05, days = d.overall.map(function (o) { return o.day; }), W = 170, H = 46;
    $("multi").innerHTML = d.wards.slice().sort(function (a, b) { return a.ward_id - b.ward_id; }).map(function (w) {
      var map = {}; (d.series[w.ward_id] || []).forEach(function (r) { map[r.day] = r.pm25; });
      var pts = "", pen = false;
      days.forEach(function (dd, i) { var v = map[dd]; if (v == null) { pen = false; return; } pts += (pen ? "L" : "M") + (W * i / Math.max(1, days.length - 1)).toFixed(1) + " " + (H - 2 - (H - 4) * v / max).toFixed(1); pen = true; });
      var yN = (H - 2 - (H - 4) * nat / max).toFixed(1);
      return '<figure data-ward="' + w.ward_id + '"' + (w.ward_id === S.sel ? ' class="sel"' : "") + '><figcaption><span>' + esc(w.ward) + "</span><span>" + (w.air.pm25_mean == null ? "no sensor" : fmt(w.air.pm25_mean)) + "</span></figcaption>" +
        '<svg viewBox="0 0 ' + W + " " + H + '" preserveAspectRatio="none" role="img" aria-label="PM2.5 in ' + esc(w.ward) + '"><line x1="0" x2="' + W + '" y1="' + yN + '" y2="' + yN + '" stroke="' + LEVEL.alert + '" stroke-dasharray="4 3" stroke-width="1"/>' +
        (pts ? '<path d="' + pts + '" fill="none" stroke="#257de0" stroke-width="1.5"/>' : "") + "</svg></figure>";
    }).join("");
    $("multi").querySelectorAll("figure").forEach(function (n) { n.addEventListener("click", function () { select(+n.getAttribute("data-ward")); }); });
  }

  /* ---------- scatter: AOD vs PM2.5 ---------- */
  function drawScatter() {
    var d = S.data, pts = d.scatter;
    if (!pts.length) { $("scatter").innerHTML = '<p class="oh-src">Needs satellite AOD values and ground PM2.5 for the same ward and week. Upload AOD on the Data sources tab.</p>'; $("scatter-note").textContent = ""; return; }
    var W = 460, H = 260, l = 44, b = 34, t = 10, r = 10, pw = W - l - r, ph = H - t - b;
    var xa = Math.max.apply(0, pts.map(function (p) { return p.aod; })) * 1.1, ya = Math.max.apply(0, pts.map(function (p) { return p.pm25; })) * 1.1;
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="AOD against PM2.5">';
    for (var g = 0; g <= 4; g++) { var yy = t + ph - ph * g / 4; s += '<line class="ew-grid" x1="' + l + '" x2="' + (W - r) + '" y1="' + yy + '" y2="' + yy + '"/><text x="' + (l - 6) + '" y="' + (yy + 4) + '" text-anchor="end">' + Math.round(ya * g / 4) + "</text>";
      var xx = l + pw * g / 4; s += '<text x="' + xx + '" y="' + (H - 18) + '" text-anchor="middle">' + (xa * g / 4).toFixed(2) + "</text>"; }
    s += '<text x="' + (l + pw / 2) + '" y="' + (H - 3) + '" text-anchor="middle">Satellite AOD (weekly ward mean)</text>';
    pts.forEach(function (p) {
      var cx = l + pw * p.aod / xa, cy = t + ph - ph * p.pm25 / ya, sel = p.ward_id === S.sel;
      s += '<circle cx="' + cx.toFixed(1) + '" cy="' + cy.toFixed(1) + '" r="' + (sel ? 5 : 4) + '" fill="' + (sel ? INK : "#257de0") + '" fill-opacity="' + (sel ? 1 : .55) + '" stroke="#fff" stroke-width="1" data-tip="' + esc("Ward " + p.ward_id + ", " + p.week + "<br>AOD " + p.aod + "<br>PM2.5 " + p.pm25 + " ug/m3") + '"/>';
    });
    $("scatter").innerHTML = s + "</svg>"; bindTips($("scatter"));
    $("scatter-note").textContent = "Each dot is one ward-week; y axis is ground PM2.5 (ug/m3). Pearson r = " + (d.scatter_r == null ? "–" : d.scatter_r) +
      ". A strong r means the 1 km satellite layer can estimate PM2.5 for wards and days without a sensor, after calibration with the sensors.";
  }

  function drawRemoteTable() {
    var d = S.data, keys = ["aod", "no2_col", "lst_c", "ndvi", "water_frac", "fires"];
    var cols = [{ key: "ward", label: "Ward" }].concat(keys.map(function (k) { return { key: k, label: d.indicator_labels[k] || k, fmt: function (v) { return fmt(v, (k === "aod" || k === "ndvi" || k === "water_frac") ? 2 : null); } }; }));
    var rows = d.wards.slice().sort(function (a, b) { return a.ward_id - b.ward_id; }).map(function (w) { var o = { ward: w.ward }; keys.forEach(function (k) { o[k] = w.remote[k]; }); return o; });
    OH.table($("rs-table"), cols, rows, { csv: "ward_satellite_values.csv", empty: "No satellite values yet." });
  }

  function drawTable() {
    var d = S.data;
    var cols = [
      { key: "ward", label: "Ward" }, { key: "score", label: "Env. score", fmt: function (v, r) { return fmt(v) + " " + OH.risk(r.level); } },
      { key: "aqi", label: "Mean AQI" }, { key: "cat", label: "Category" }, { key: "pm25", label: "PM2.5 mean" }, { key: "over", label: "Days PM2.5 > national" },
      { key: "ecoli", label: "E. coli %" }, { key: "garbage", label: "Unsafe garbage %" }, { key: "stagnant", label: "Stagnant water %" },
      { key: "flooded", label: "Flooded %" }, { key: "hot", label: "Hot days" }, { key: "hh", label: "Houses" }];
    var rows = d.wards.map(function (w) { return { id: w.ward_id, ward: w.ward, score: w.score.total, level: w.score.level, aqi: w.air.mean_aqi, cat: w.air.category || "no sensor",
      pm25: w.air.pm25_mean, over: w.air.days_with_data ? (w.air.days_over.pm25 || 0) : null, ecoli: w.household.ecoli_pos_pct, garbage: w.household.garbage_unsafe_pct,
      stagnant: w.household.stagnant_pct, flooded: w.household.flooded_pct, hot: w.weather ? w.weather.hot_days : null, hh: w.households }; });
    OH.table($("tbl"), cols, rows, { csv: "ward_environment.csv" });
    $("tbl").querySelectorAll("tbody tr").forEach(function (tr, i) { if (rows[i] && rows[i].id === S.sel) tr.className = "sel"; tr.style.cursor = "pointer"; tr.addEventListener("click", function () { if (rows[i]) select(rows[i].id); }); });
  }

  function select(id) { S.sel = id; drawMap(); drawDetail(); drawSeries(); drawCalendar(); drawCompare(); drawMulti(); drawScatter(); drawTable(); }

  /* ---------- sources + method ---------- */
  function scalePill(v) { v = String(v); var k = v === "yes" ? "yes" : v === "partial" ? "partial" : "no"; return '<span class="ew-scale ' + k + '">' + (k === "yes" ? "Ward level" : k === "partial" ? "Partly (1 km)" : "Panchayat / district only") + "</span>"; }
  function loadSources(me) {
    OH.api("/api/env/sources").then(function (s) {
      $("src-note").innerHTML = "<p>" + esc(s.note) + "</p><p class='oh-src'>Green = fine enough to compare wards; amber = 1 km pixels, so a ward is one or two pixels; red = covers the whole panchayat or more, useful as background only.</p>";
      OH.table($("src-remote"), [{ key: "domain", label: "Topic" }, { key: "indicator", label: "What it measures" }, { key: "provider", label: "Satellite / system" },
        { key: "resolution", label: "Pixel size" }, { key: "frequency", label: "How often" }, { key: "ward_scale", label: "Good for wards?", fmt: scalePill }, { key: "note", label: "Note" }], s.remote, { csv: "satellite_sources.csv" });
      OH.table($("src-ground"), [{ key: "system", label: "System" }, { key: "what", label: "What it gives" }, { key: "nearest", label: "Nearest to us" }, { key: "use", label: "How we use it" }], s.public_ground, { csv: "public_monitoring.csv" });
      OH.table($("src-field"), [{ key: "item", label: "What" }, { key: "how", label: "How" }, { key: "who", label: "Who" }, { key: "frequency", label: "How often" }], s.field, { csv: "field_collection.csv" });
      $("ind-list").textContent = Object.keys(s.indicators).join(", ");
      if (["admin", "coordinator", "scientist", "lab"].indexOf(me.role) >= 0) $("upload-box").hidden = false;
    }).catch(function (e) { $("src-note").textContent = "Could not load sources: " + e.message; });
  }
  function method() {
    var d = S.data || { standards: { national: {}, guideline: {} }, weights: {} };
    $("method").innerHTML = "<h2>How the dashboard is calculated</h2><ul>" +
      "<li><b>Air quality index</b>: India National AQI (CPCB). Each pollutant's day mean gets a sub-index by linear interpolation inside its CPCB band; the AQI is the highest sub-index. A ward's day value is the mean of its sensors.</li>" +
      "<li><b>Limits</b>: national 24-hour limits from the deployment profile (" + esc(d.standards.national.name || "") + ") and the " + esc(d.standards.guideline.name || "WHO guideline") + ". O3 and CO limits are 8-hour values, compared with the day mean as a screen only.</li>" +
      "<li><b>Environment score (0-100)</b>: Air " + (d.weights.air || 30) + " (by the mean AQI category) + Drinking water " + (d.weights.water || 25) + " (E. coli positive share, high TDS share) + Drains and waste " + (d.weights.sanitation || 25) + " (unsafe garbage, stagnant water, open dump hotspot level) + Heat and flooding " + (d.weights.heat_flood || 20) + " (houses ever flooded, days at or above the hot-day mark). Normal under 25, Watch 25-49, Warning 50-74, Alert 75 and above. A part with no data counts 0 and is marked, so a low score can mean little data.</li>" +
      "<li><b>Privacy</b>: only ward totals leave the server. A ward with fewer than 5 surveyed houses shows no household rates. Ward areas are outlines around surveyed houses (rounded to about 110 m), not official boundaries.</li>" +
      "<li><b>Data</b>: air readings from the Pollution module (CAAQMS feed or ward sensor CSV), weather from the Ward climate module, household answers from the QR survey and lab results, satellite values uploaded on the Data sources tab. 'Show sample data' uses invented values and saves nothing.</li></ul>";
  }

  function upload() {
    var f = $("up-file").files[0]; if (!f) { $("up-out").textContent = "Choose a CSV file first."; return; }
    var fd = new FormData(); fd.append("file", f);
    OH.api("/api/env/remote/csv", { method: "POST", body: fd }).then(function (r) {
      $("up-out").textContent = "Added " + r.added + ", updated " + r.updated + (r.error_count ? ", " + r.error_count + " rows skipped (first: line " + r.errors[0].line + ": " + r.errors[0].error + ")" : "") + ".";
      if (!S.demo) load();
    }).catch(function (e) { $("up-out").textContent = "Upload failed: " + e.message; });
  }

  function tabs() {
    $("tabs").addEventListener("click", function (e) {
      var b = e.target.closest("[data-tab]"); if (!b) return;
      $("tabs").querySelectorAll("[data-tab]").forEach(function (x) { x.setAttribute("aria-selected", x === b ? "true" : "false"); $("p-" + x.getAttribute("data-tab")).hidden = x !== b; });
      if (b.getAttribute("data-tab") === "dash" && S.map) setTimeout(function () { S.map.invalidateSize(); }, 50);
      if (b.getAttribute("data-tab") === "method") method();
    });
  }

  OH.boot({ title: "Ward air quality and environment", title_ml: "വാർഡ് വായു ഗുണനിലവാരവും പരിസ്ഥിതിയും", pillar: "environment", filters: false,
    onReady: function (me) {
      tip = $("tip");
      var q = new URLSearchParams(location.search);
      S.days = q.get("days") || "90"; S.ward = q.get("ward") || ""; S.demo = q.get("demo") === "1" ? "1" : ""; S.ind = q.get("ind") || "score";
      $("f-days").value = S.days; $("f-demo").checked = !!S.demo;
      $("f-ind").innerHTML = IND.map(function (i) { return '<option value="' + i[0] + '">' + esc(i[1]) + "</option>"; }).join(""); $("f-ind").value = S.ind;
      $("f-days").addEventListener("change", function (e) { S.days = e.target.value; load(); });
      $("f-ward").addEventListener("change", function (e) { S.ward = e.target.value; S.sel = S.ward ? +S.ward : null; S.fitted = false; load(); });
      $("f-demo").addEventListener("change", function (e) { S.demo = e.target.checked ? "1" : ""; S.ward = ""; S.sel = null; S.fitted = false; S.wardsLoaded = false; load(); });
      $("f-ind").addEventListener("change", function (e) { S.ind = e.target.value; syncUrl(); drawMap(); });
      $("f-pol").addEventListener("change", function (e) { S.pol = e.target.value; drawSeries(); });
      $("up-go").addEventListener("click", upload);
      tabs(); loadSources(me); load();
    } });
})();
