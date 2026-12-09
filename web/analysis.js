/* Survey and water analysis page (contract: docs/ANALYSIS_ENGINE.md). Shared OH kit, hand-written SVG charts, no inline script. */
(function () {
  "use strict";
  var esc = OH.esc;
  var COL = { normal: "#2E7D32", watch: "#D4A106", warning: "#E8590C", alert: "#C1121F", ink: "#0B2545", human: "#2F6FDE", env: "#0E8A7E", grey: "#64748B", light: "#CBD5E1" };
  var CSV_ROLES = ["admin", "coordinator", "scientist", "medcol"];
  var TABS = [["overview", "Overview", "അവലോകനം"], ["wards", "Wards", "വാർഡുകൾ"], ["water", "Water quality", "ജലഗുണം"],
    ["risk", "Risk factors", "അപകട ഘടകങ്ങൾ"], ["models", "Models", "മാതൃകകൾ"], ["hotspots", "Hotspots", "ഹോട്ട്സ്പോട്ടുകൾ"],
    ["trends", "Trends", "പ്രവണതകൾ"], ["crosstab", "Cross-tab", "ക്രോസ്-ടാബ്"], ["quality", "Data quality", "ഡാറ്റ ഗുണനിലവാരം"]];
  var MULTI = [["ward", "Ward", "വാർഡ്"], ["collector", "Team / collector", "ടീം"], ["source", "Main water source", "പ്രധാന ജലസ്രോതസ്സ്"],
    ["ecoli_risk", "E. coli risk", "ഇ. കോളി അപകടം"], ["tds_band", "TDS band", "TDS"]];
  var YN = [["sampled", "Sampled"], ["tested", "Tested"], ["flooded", "Flooded"], ["toilet", "Toilet"], ["septic_lt10", "Septic < 10 m"],
    ["ill", "Ill in last 2 weeks"], ["treat", "Treats water"]];
  var QKEYS = ["ward", "from", "to", "collector", "source", "sampled", "tested", "ecoli_risk", "tds_band", "flooded", "toilet", "septic_lt10", "ill", "treat"];
  var COUNT_OUTCOMES = ["ill_count", "workdays_lost", "schooldays_lost"];
  var RISK_COL = { none: COL.normal, low: COL.watch, intermediate: COL.warning, high: COL.alert, untested: COL.grey };
  var TDS_COL = { acceptable: COL.normal, permissible: COL.watch, unacceptable: COL.alert, untested: COL.grey };
  var GI = { hot99: ["Hot spot (99%)", "#7f0000", "#fff"], hot95: ["Hot spot (95%)", "#c1121f", "#fff"], hot90: ["Hot spot (90%)", "#ef8a62", "#0B2545"],
    ns: ["Not significant", "#cbd5e1", "#0B2545"], cold90: ["Cold spot (90%)", "#92c5de", "#0B2545"], cold95: ["Cold spot (95%)", "#2166ac", "#fff"],
    cold99: ["Cold spot (99%)", "#08306b", "#fff"] };
  var F = {}, DEMO = "", META = null, ME = null, OV = null, TAB = "overview", seq = 0, cache = {}, timer = null, VARS = {};

  /* ---------- small helpers ---------- */
  function $(id) { return document.getElementById(id); }
  function num(x, d) { return x == null || isNaN(x) ? "–" : Number(x).toFixed(d == null ? 1 : d); }
  function pct(x, d) { return x == null || isNaN(x) ? "–" : Number(x).toFixed(d == null ? 0 : d) + "%"; }
  function ci(c, d) { return c && c.length === 2 && c[0] != null && c[1] != null ? "(" + num(c[0], d) + "–" + num(c[1], d) + ")" : ""; }
  function pf(p) { return p == null || isNaN(p) ? "–" : (p < 0.001 ? "<0.001" : Number(p).toFixed(3)); }
  function nice(s) { return String(s == null ? "" : s).replace(/_/g, " "); }
  function varLabel(k) { return VARS[k] ? VARS[k].label : nice(k); }
  function short(s, n) { s = String(s == null ? "" : s); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  function h2(en, ml) { return "<h2>" + OH.bi(en, ml) + "</h2>"; }
  function el(parent, tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; parent.appendChild(e); return e; }
  function section(parent, en, ml, cls) { var s = el(parent, "section", "oh-panel " + (cls || ""), h2(en, ml)); return el(s, "div", "an-body"); }
  function note(parent, text, cls) { return el(parent, "p", cls || "oh-src", esc(text)); }
  function sel(id, label, opts, val) {
    return '<label>' + esc(label) + '<select id="' + id + '">' + opts.map(function (o) {
      return '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(val) ? " selected" : "") + ">" + esc(o[1]) + "</option>"; }).join("") + "</select></label>";
  }
  function listOf(a) { return (a || []).map(function (o) { return typeof o === "object" && o ? { v: String(o.id != null ? o.id : o.key), l: o.label || nice(o.key) } : { v: String(o), l: nice(o) }; }); }
  function fail(el0, e) {
    if (e && e.status === 403) { forbidden(); return; }
    el0.innerHTML = '<p class="oh-err" role="alert">Could not load: ' + esc(e && e.message ? e.message : e) + "</p>";
  }
  function forbidden() { $("an-main").hidden = true; $("an-filters").hidden = true; $("an-chips").hidden = true; $("an-forbidden").hidden = false; $("headline").textContent = "Your role cannot open the analysis page."; }

  /* ---------- filters and query string ---------- */
  function readUrl() {
    var q = new URLSearchParams(location.search);
    QKEYS.forEach(function (k) { var v = q.get(k) || ""; F[k] = MULTI.some(function (m) { return m[0] === k; }) ? (v ? v.split(",") : []) : v; });
    DEMO = q.get("demo") || "";
    TAB = q.get("tab") || "overview";
    if (!TABS.some(function (t) { return t[0] === TAB; })) TAB = "overview";
  }
  function fobj() {
    var o = {};
    QKEYS.forEach(function (k) { var v = F[k]; if (Array.isArray(v)) v = v.join(","); if (v) o[k] = v; });
    if (DEMO === "1") o.demo = "1";
    return o;
  }
  function fq(extra) {
    var o = fobj(), p = [];
    Object.keys(extra || {}).forEach(function (k) { if (extra[k] !== "" && extra[k] != null) o[k] = extra[k]; });
    Object.keys(o).forEach(function (k) { p.push(encodeURIComponent(k) + "=" + encodeURIComponent(o[k])); });
    return p.join("&");
  }
  function get(path, extra) { var q = fq(extra); return OH.api(path + (q ? "?" + q : "")); }
  function syncUrl() {
    var o = fobj(), p = [];
    if (DEMO === "0") o.demo = "0";
    if (TAB !== "overview") o.tab = TAB;
    Object.keys(o).forEach(function (k) { p.push(encodeURIComponent(k) + "=" + encodeURIComponent(o[k]).replace(/%2C/g, ",")); });
    history.replaceState(null, "", location.pathname + (p.length ? "?" + p.join("&") : ""));
  }
  function activeCount() { return QKEYS.filter(function (k) { return Array.isArray(F[k]) ? F[k].length : F[k]; }).length; }

  function optLabel(k, v) {
    var list = k === "ward" ? listOf(META.filters.wards) : listOf((META.filters || {})[{ collector: "collectors", source: "sources", ecoli_risk: "ecoli_risk", tds_band: "tds_band" }[k]]);
    for (var i = 0; i < list.length; i++) if (list[i].v === String(v)) return list[i].l;
    return nice(v);
  }
  function buildFilters() {
    var f = $("an-filters"), h = "";
    MULTI.forEach(function (m) {
      var k = m[0], list = k === "ward" ? listOf(META.filters.wards) : listOf((META.filters || {})[{ collector: "collectors", source: "sources", ecoli_risk: "ecoli_risk", tds_band: "tds_band" }[k]]);
      h += '<details class="an-mf" data-k="' + k + '"><summary><span>' + OH.bi(m[1], m[2]) + ' <span class="an-cnt"></span></span></summary><div class="an-opts" role="group" aria-label="' + esc(m[1]) + '">' +
        (list.length ? list.map(function (o) { return '<label><input type="checkbox" data-k="' + k + '" value="' + esc(o.v) + '">' + esc(o.l) + "</label>"; }).join("") : '<p class="oh-src">No options</p>') + "</div></details>";
    });
    h += '<label>From<input type="date" data-k="from"></label><label>To<input type="date" data-k="to"></label>';
    YN.forEach(function (y) { h += '<label>' + esc(y[1]) + '<select data-k="' + y[0] + '"><option value="">Any</option><option value="yes">Yes</option><option value="no">No</option></select></label>'; });
    f.innerHTML = h;
    syncControls();
  }
  function syncControls() {
    var f = $("an-filters");
    Array.prototype.forEach.call(f.querySelectorAll("input[type=checkbox]"), function (c) { c.checked = (F[c.getAttribute("data-k")] || []).indexOf(c.value) >= 0; });
    Array.prototype.forEach.call(f.querySelectorAll("select,input[type=date]"), function (c) { c.value = F[c.getAttribute("data-k")] || ""; });
    Array.prototype.forEach.call(f.querySelectorAll("details.an-mf"), function (d) {
      var n = (F[d.getAttribute("data-k")] || []).length; d.querySelector(".an-cnt").textContent = n ? "(" + n + ")" : "";
    });
  }
  function readControls() {
    var f = $("an-filters");
    MULTI.forEach(function (m) { F[m[0]] = []; });
    Array.prototype.forEach.call(f.querySelectorAll("input[type=checkbox]:checked"), function (c) { F[c.getAttribute("data-k")].push(c.value); });
    Array.prototype.forEach.call(f.querySelectorAll("select,input[type=date]"), function (c) { F[c.getAttribute("data-k")] = c.value; });
  }
  function chips() {
    var box = $("an-chips"), h = "";
    QKEYS.forEach(function (k) {
      var v = F[k]; if (!v || (Array.isArray(v) && !v.length)) return;
      var name = (MULTI.filter(function (m) { return m[0] === k; })[0] || YN.filter(function (y) { return y[0] === k; })[0] || [k, k === "from" ? "From" : "To"])[1];
      var txt = Array.isArray(v) ? v.map(function (x) { return optLabel(k, x); }).join(", ") : (v === "yes" ? "Yes" : v === "no" ? "No" : v);
      h += '<button type="button" class="an-chip" data-k="' + k + '" aria-label="Remove filter ' + esc(name + ": " + txt) + '">' + esc(name + ": " + short(txt, 40)) + "</button>";
    });
    if (h) h += '<button type="button" class="an-chip clear" data-clear="1">Clear all</button>';
    box.innerHTML = h;
  }
  function changed(immediate) {
    syncControls(); chips(); syncUrl();
    clearTimeout(timer);
    timer = setTimeout(function () { cache = {}; loadOverview(); }, immediate ? 0 : 300);
  }

  /* ---------- reusable SVG helpers ---------- */
  function tt(s) { return "<title>" + esc(s) + "</title>"; }
  function svgOpen(w, h, aria) { return '<svg class="an-svg" viewBox="0 0 ' + w + " " + h + '" role="img" aria-label="' + esc(aria) + '">'; }

  /* items: [{label, value, text, color, lo, hi, tip}] */
  function barsSvg(items, o) {
    o = o || {};
    if (!items.length) return '<p class="oh-ml">No data.</p>';
    var W = 680, lw = o.lw || 210, rw = o.rw || 150, rh = 30, H = items.length * rh + 10, pw = W - lw - rw, mx = o.max || 0;
    items.forEach(function (v) { mx = Math.max(mx, v.value || 0, v.hi || 0); });
    mx = mx || 1;
    var X = function (v) { return lw + pw * Math.max(0, v) / mx; };
    var s = svgOpen(W, H, o.aria || "Bar chart");
    items.forEach(function (v, i) {
      var y = 6 + i * rh, w = Math.max(0, X(v.value || 0) - lw);
      s += "<g>" + tt(v.tip || (v.label + ": " + (v.text || num(v.value))));
      s += '<text x="' + (lw - 8) + '" y="' + (y + 17) + '" text-anchor="end">' + esc(short(v.label, 30)) + "</text>";
      s += '<rect x="' + lw + '" y="' + (y + 3) + '" width="' + w.toFixed(1) + '" height="18" rx="2" fill="' + (v.color || COL.env) + '"/>';
      if (v.lo != null && v.hi != null) {
        var a = X(v.lo), b = X(v.hi), m = y + 12;
        s += '<path d="M' + a.toFixed(1) + " " + m + "H" + b.toFixed(1) + "M" + a.toFixed(1) + " " + (m - 5) + "V" + (m + 5) + "M" + b.toFixed(1) + " " + (m - 5) + "V" + (m + 5) + '" stroke="' + COL.ink + '" stroke-width="1.5" fill="none"/>';
      }
      var tx = Math.max(X(v.value || 0), v.hi != null ? X(v.hi) : 0) + 6;
      s += '<text x="' + tx.toFixed(1) + '" y="' + (y + 17) + '">' + esc(v.text || num(v.value)) + "</text></g>";
    });
    return s + "</svg>";
  }

  /* rows: [{label, est, lo, hi, n, small}] log scale, reference at 1 */
  function forestSvg(rows, o) {
    o = o || {};
    if (!rows.length) return '<p class="oh-ml">No data.</p>';
    var W = 700, lw = 230, rw = 150, rh = 28, top = 8, H = rows.length * rh + top + 40, pw = W - lw - rw, vals = [1];
    rows.forEach(function (r) { [r.est, r.lo, r.hi].forEach(function (v) { if (v != null && isFinite(v) && v > 0) vals.push(v); }); });
    var dmin = Math.max(Math.min.apply(0, vals) / 1.3, 1e-3), dmax = Math.min(Math.max.apply(0, vals) * 1.3, 1e4);
    var l0 = Math.log(dmin), l1 = Math.log(dmax);
    var X = function (v) { v = Math.min(Math.max(v, dmin), dmax); return lw + pw * (Math.log(v) - l0) / (l1 - l0); };
    var s = svgOpen(W, H, o.aria || "Forest plot");
    var ticks = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 1000].filter(function (t) { return t >= dmin && t <= dmax; });
    ticks.forEach(function (t) {
      s += '<line class="grid" x1="' + X(t).toFixed(1) + '" x2="' + X(t).toFixed(1) + '" y1="' + top + '" y2="' + (H - 30) + '"/><text class="mut" x="' + X(t).toFixed(1) + '" y="' + (H - 16) + '" text-anchor="middle">' + t + "</text>";
    });
    s += '<line class="refl" x1="' + X(1).toFixed(1) + '" x2="' + X(1).toFixed(1) + '" y1="' + top + '" y2="' + (H - 30) + '"/>';
    s += '<text class="mut" x="' + (lw + pw / 2) + '" y="' + (H - 2) + '" text-anchor="middle">' + esc(o.xlabel || "Odds ratio (log scale); 1 = no difference") + "</text>";
    rows.forEach(function (r, i) {
      var y = top + i * rh + rh / 2, has = r.est != null && isFinite(r.est) && r.est > 0;
      var txt = has ? num(r.est, 2) + (r.lo != null && r.hi != null ? " (" + num(r.lo, 2) + "–" + num(r.hi, 2) + ")" : "") : "not estimable";
      s += "<g>" + tt(r.label + ": " + txt + (r.n != null ? ", n=" + r.n : "") + (r.small ? " (small numbers)" : ""));
      s += '<text x="' + (lw - 8) + '" y="' + (y + 4) + '" text-anchor="end">' + esc(short(r.label, 32)) + (r.small ? " ⚠" : "") + "</text>";
      if (has) {
        if (r.lo != null && r.hi != null && r.lo > 0) s += '<line x1="' + X(r.lo).toFixed(1) + '" x2="' + X(r.hi).toFixed(1) + '" y1="' + y + '" y2="' + y + '" stroke="' + COL.ink + '" stroke-width="1.5"/>';
        var rad = Math.max(3, Math.min(9, 2 + Math.sqrt(r.n || 4) * 0.5));
        s += '<circle cx="' + X(r.est).toFixed(1) + '" cy="' + y + '" r="' + rad.toFixed(1) + '" fill="' + (r.small ? "#fff" : COL.human) + '" stroke="' + (r.small ? COL.ink : COL.human) + '" stroke-width="2"/>';
      }
      s += '<text x="' + (lw + pw + 10) + '" y="' + (y + 4) + '">' + esc(txt) + "</text>" + (r.small ? '<text class="mut" x="' + (lw + pw + 10) + '" y="' + (y + 15) + '" style="font-size:10px">small numbers</text>' : "") + "</g>";
    });
    return s + "</svg>";
  }

  /* pts: [{label, y, lo, hi, n}] */
  function lineSvg(pts, o) {
    o = o || {};
    if (!pts.length) return '<p class="oh-ml">No data.</p>';
    var W = 700, H = 280, l = 48, r = 16, t = 14, b = 64, pw = W - l - r, ph = H - t - b, mx = 0;
    pts.forEach(function (p) { mx = Math.max(mx, p.y || 0, p.hi || 0); });
    mx = mx || 1;
    var X = function (i) { return l + (pts.length === 1 ? pw / 2 : pw * i / (pts.length - 1)); }, Y = function (v) { return t + ph * (1 - v / mx); };
    var s = svgOpen(W, H, o.aria || "Line chart");
    [0, 0.25, 0.5, 0.75, 1].forEach(function (f) {
      s += '<line class="grid" x1="' + l + '" x2="' + (W - r) + '" y1="' + Y(mx * f).toFixed(1) + '" y2="' + Y(mx * f).toFixed(1) + '"/><text class="mut" x="' + (l - 6) + '" y="' + (Y(mx * f) + 4).toFixed(1) + '" text-anchor="end">' + num(mx * f, mx < 5 ? 1 : 0) + "</text>";
    });
    var band = pts.map(function (p, i) { return p.lo != null && p.hi != null ? [i, p] : null; }).filter(Boolean);
    if (band.length > 1) {
      s += '<polygon points="' + band.map(function (b2) { return X(b2[0]).toFixed(1) + "," + Y(b2[1].hi).toFixed(1); }).concat(band.slice().reverse().map(function (b2) { return X(b2[0]).toFixed(1) + "," + Y(b2[1].lo).toFixed(1); })).join(" ") + '" fill="' + COL.human + '" fill-opacity="0.18"/>';
    }
    var line = pts.map(function (p, i) { return p.y == null ? null : X(i).toFixed(1) + "," + Y(p.y).toFixed(1); }).filter(Boolean);
    if (line.length > 1) s += '<polyline points="' + line.join(" ") + '" fill="none" stroke="' + COL.human + '" stroke-width="2"/>';
    var step = Math.ceil(pts.length / 14);
    pts.forEach(function (p, i) {
      s += "<g>" + tt(p.label + ": " + num(p.y) + (o.unit || "") + (p.lo != null ? " " + ci([p.lo, p.hi]) : "") + ", n=" + (p.n == null ? "?" : p.n));
      if (p.y != null) s += '<circle cx="' + X(i).toFixed(1) + '" cy="' + Y(p.y).toFixed(1) + '" r="4" fill="' + COL.human + '" stroke="#fff"/>';
      if (i % step === 0) s += '<text class="mut" x="' + X(i).toFixed(1) + '" y="' + (H - 38) + '" text-anchor="middle">' + esc(String(p.label).replace(/^\d{4}-/, "")) + '</text><text x="' + X(i).toFixed(1) + '" y="' + (H - 22) + '" text-anchor="middle" style="font-size:10px">n=' + (p.n == null ? "?" : p.n) + "</text>";
      s += "</g>";
    });
    return s + '<text class="mut" x="' + (l + pw / 2) + '" y="' + (H - 4) + '" text-anchor="middle">' + esc(o.xlabel || "Week") + "</text></svg>";
  }

  /* bins: [{label, n}] */
  function histSvg(bins, o) {
    o = o || {};
    if (!bins.length) return '<p class="oh-ml">No data.</p>';
    var W = 680, H = 250, l = 40, b = 56, t = 18, pw = W - l - 10, ph = H - t - b, mx = 0;
    bins.forEach(function (x) { mx = Math.max(mx, x.n || 0); }); mx = mx || 1;
    var bw = pw / bins.length, s = svgOpen(W, H, o.aria || "Histogram");
    s += '<line class="grid" x1="' + l + '" x2="' + (W - 10) + '" y1="' + (t + ph) + '" y2="' + (t + ph) + '"/>';
    bins.forEach(function (x, i) {
      var h = ph * (x.n || 0) / mx, bx = l + i * bw;
      s += "<g>" + tt(x.label + ": n=" + x.n) + '<rect x="' + (bx + 2).toFixed(1) + '" y="' + (t + ph - h).toFixed(1) + '" width="' + Math.max(1, bw - 4).toFixed(1) + '" height="' + h.toFixed(1) + '" fill="' + (o.color || COL.env) + '"/>' +
        '<text x="' + (bx + bw / 2).toFixed(1) + '" y="' + (t + ph - h - 4).toFixed(1) + '" text-anchor="middle">' + x.n + "</text>" +
        '<text class="mut" transform="rotate(-30 ' + (bx + bw / 2).toFixed(1) + " " + (t + ph + 14) + ')" x="' + (bx + bw / 2).toFixed(1) + '" y="' + (t + ph + 14) + '" text-anchor="end" style="font-size:11px">' + esc(short(x.label, 14)) + "</text></g>";
    });
    return s + '<text class="mut" x="' + (l + pw / 2) + '" y="' + (H - 4) + '" text-anchor="middle">' + esc(o.xlabel || "") + "</text></svg>";
  }

  /* areas: [{lat,lon,r,fill,tc,text,tip,ward}] points: [{lat,lon,fill,tip}] */
  function mapSvg(areas, points, o) {
    o = o || {};
    var all = (areas || []).concat(points || []).filter(function (p) { return p.lat != null && p.lon != null; });
    if (!all.length) return '<p class="oh-ml">No mapped points.</p>';
    var la = all.map(function (p) { return p.lat; }), lo = all.map(function (p) { return p.lon; });
    var minLa = Math.min.apply(0, la), maxLa = Math.max.apply(0, la), minLo = Math.min.apply(0, lo), maxLo = Math.max.apply(0, lo);
    var k = Math.cos((minLa + maxLa) / 2 * Math.PI / 180), dx = Math.max((maxLo - minLo) * k, 1e-3), dy = Math.max(maxLa - minLa, 1e-3);
    var W = 560, H = 400, pad = 40, sc = Math.min((W - 2 * pad) / dx, (H - 2 * pad) / dy), ox = (W - dx * sc) / 2, oy = (H - dy * sc) / 2;
    var X = function (v) { return ox + (v - minLo) * k * sc; }, Y = function (v) { return oy + (maxLa - v) * sc; };
    var s = svgOpen(W, H, o.aria || "Map") + '<rect width="' + W + '" height="' + H + '" fill="#EEF3F7" rx="8"/>';
    (areas || []).forEach(function (a) {
      if (a.lat == null || a.lon == null) return;
      var cx = X(a.lon).toFixed(1), cy = Y(a.lat).toFixed(1);
      s += '<g' + (a.ward != null ? ' data-ward="' + esc(a.ward) + '" tabindex="0" role="button" aria-label="' + esc(a.tip) + '"' : "") + ">" + tt(a.tip) +
        '<circle cx="' + cx + '" cy="' + cy + '" r="' + a.r.toFixed(1) + '" fill="' + a.fill + '" fill-opacity="0.9" stroke="#fff" stroke-width="2"/>' +
        (a.text ? '<text x="' + cx + '" y="' + (Number(cy) + 4) + '" text-anchor="middle" style="fill:' + (a.tc || "#fff") + ';font-weight:700;font-size:11px">' + esc(a.text) + "</text>" : "") + "</g>";
    });
    (points || []).forEach(function (p) {
      if (p.lat == null || p.lon == null) return;
      s += "<g>" + tt(p.tip) + '<circle cx="' + X(p.lon).toFixed(1) + '" cy="' + Y(p.lat).toFixed(1) + '" r="3.5" fill="' + p.fill + '" stroke="#fff" stroke-width="1"/></g>';
    });
    return s + '<text class="mut" x="10" y="' + (H - 10) + '" style="font-size:10px">No basemap; north is up; positions approximate</text></svg>';
  }
  function rad(n) { return Math.max(9, Math.min(26, 5 + Math.sqrt(n || 1) * 2.4)); }
  function wardNo(label) { return String(label || "").split(/\s*·\s*/)[0]; }
  function legend(items) { return '<ul class="an-legend">' + items.map(function (i) { return '<li><i style="background:' + i[1] + '"></i>' + esc(i[0]) + "</li>"; }).join("") + "</ul>"; }

  /* Chart + Table toggle. o: {title, ml, chart (html), cols, rows, csv, empty, after} */
  function block(parent, o) {
    var box = el(parent, "div", "an-chart");
    box.innerHTML = '<div class="an-chart-h"><h3>' + OH.bi(o.title, o.ml) + '</h3><span class="an-tog oh-noprint" role="group" aria-label="View"><button type="button" data-v="chart" aria-pressed="true">Chart</button><button type="button" data-v="table" aria-pressed="false">Table</button></span></div>' +
      '<div class="an-cv">' + o.chart + '</div><div class="an-tv" hidden></div>' + (o.after || "");
    var cv = box.querySelector(".an-cv"), tv = box.querySelector(".an-tv"), done = false;
    box.querySelector(".an-tog").addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      var t = b.getAttribute("data-v") === "table";
      Array.prototype.forEach.call(box.querySelectorAll(".an-tog button"), function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      if (t && !done) { OH.table(tv, o.cols, o.rows, { csv: o.csv, empty: o.empty || "No data." }); done = true; }
      cv.hidden = t; tv.hidden = !t;
    });
    return box;
  }
  function download(name, blob) { var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove(); }

  /* ---------- load flow ---------- */
  function setBanner() {
    var on = !!(OV ? OV.demo : META && META.demo) || DEMO === "1";
    $("an-banner").hidden = !on;
    $("an-demo-toggle").textContent = on ? "Use field data" : "Use sample data";
  }
  function loadMeta() {
    return OH.api("/api/analysis/meta" + (DEMO === "1" ? "?demo=1" : "")).then(function (m) {
      META = m; VARS = {};
      (m.variables || []).forEach(function (v) { VARS[v.key] = v; });
      META.filters = META.filters || {};
      buildFilters(); chips(); setBanner();
      var s = $("an-suggest");
      s.hidden = !(m.suggest_demo && !DEMO);
      if (!s.hidden) $("an-suggest-text").textContent = "Only " + (m.real_n != null ? m.real_n : m.n_total) + " households surveyed so far. Explore with sample data?";
    });
  }
  function setDemo(v) {
    DEMO = v; seq++; cache = {}; OV = null;
    $("an-suggest").hidden = true;
    syncUrl();
    loadMeta().then(loadOverview).catch(function (e) { fail($("headline"), e); });
  }
  function loadOverview() {
    var t = ++seq;
    $("headline").className = "oh-headline environment"; $("headline").textContent = "Loading...";
    get("/api/analysis/overview").then(function (d) {
      if (t !== seq) return;
      OV = d; cache.overview = d; setBanner();
      OH.headline($("headline"), d.n === 0 ? "No households match these filters." : OH.t(d.headline || "", d.headline_ml), "environment");
      var c = d.coverage || {};
      $("an-coverage").textContent = d.n === 0 ? "" : "Coverage: " + (c.surveyed != null ? c.surveyed : d.n) + " households surveyed, " + (c.sampled != null ? c.sampled : "–") + " sampled, " + (c.tested != null ? c.tested : "–") +
        " tested, across " + (c.wards != null ? c.wards : "–") + " wards; survey dates " + (c.from || "–") + " to " + (c.to || "–") + ".";
      $("an-empty").hidden = d.n !== 0; $("an-main").hidden = d.n === 0;
      if (d.n !== 0) loadTab();
    }).catch(function (e) { if (t === seq) fail($("headline"), e); });
  }
  function panelEl(id) { return $("panel-" + id); }
  function loadTab() {
    var id = TAB, p = panelEl(id), t = ++seq;
    TABS.forEach(function (x) { var b = $("tab-" + x[0]), on = x[0] === id; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; panelEl(x[0]).hidden = !on; });
    syncUrl();
    p.innerHTML = '<p class="oh-src">Loading...</p>';
    var fn = RENDER[id];
    try { fn(p, function () { return t === seq; }); } catch (e) { fail(p, e); }
  }
  function buildTabs() {
    var tl = $("an-tabs"), pn = $("an-panels");
    TABS.forEach(function (x) {
      var b = el(tl, "button", "", OH.bi(x[1], x[2]));
      b.type = "button"; b.id = "tab-" + x[0]; b.setAttribute("role", "tab"); b.setAttribute("aria-controls", "panel-" + x[0]);
      var p = el(pn, "div", "an-panel"); p.id = "panel-" + x[0]; p.setAttribute("role", "tabpanel"); p.setAttribute("aria-labelledby", "tab-" + x[0]); p.tabIndex = 0; p.hidden = true;
    });
    tl.addEventListener("click", function (e) { var b = e.target.closest("button"); if (b) { TAB = b.id.slice(4); loadTab(); } });
    tl.addEventListener("keydown", function (e) {
      var i = TABS.map(function (x) { return x[0]; }).indexOf(TAB), n = TABS.length, j = -1;
      if (e.key === "ArrowRight") j = (i + 1) % n; else if (e.key === "ArrowLeft") j = (i + n - 1) % n; else if (e.key === "Home") j = 0; else if (e.key === "End") j = n - 1;
      if (j >= 0) { e.preventDefault(); TAB = TABS[j][0]; loadTab(); $("tab-" + TAB).focus(); }
    });
  }

  /* ---------- tab renderers ---------- */
  var RENDER = {};

  RENDER.overview = function (p, ok) {
    var d = OV; p.innerHTML = "";
    var cs = el(p, "div", "");
    OH.cards(cs, (d.cards || []).map(function (c) {
      var v = c.value == null ? null : (typeof c.value === "number" ? num(c.value, c.value % 1 ? 1 : 0) : c.value) + (c.unit ? (c.unit === "%" ? "%" : " " + c.unit) : "");
      var sub = []; if (c.ci && c.ci[0] != null) sub.push("95% CI " + num(c.ci[0]) + "–" + num(c.ci[1]));
      if (c.n != null) sub.push("n=" + c.n); if (c.sub) sub.push(c.sub);
      return { label: c.label, label_ml: c.label_ml, value: v, sub: sub.join(" · ") };
    }));
    if ((d.warnings || []).length) { var w = section(p, "Warnings", "മുന്നറിയിപ്പുകൾ"); w.innerHTML = '<ul class="an-warn">' + d.warnings.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>"; }
    var g = el(p, "div", "oh-grid2"), a = section(g, "Charts", "ചാർട്ടുകൾ"), b = section(g, "Charts", "ചാർട്ടുകൾ");
    a.parentNode.querySelector("h2").remove(); b.parentNode.querySelector("h2").remove();
    function dist(parent, title, ml, rows, colmap, csv, extra) {
      rows = rows || [];
      var items = rows.map(function (r) { return { label: r.label || nice(r.key), value: r.pct, text: r.n + " (" + pct(r.pct, 1) + ")" + (extra && r.ecoli_pos_pct != null ? " · E. coli+ " + pct(r.ecoli_pos_pct, 0) : ""), color: (colmap || {})[r.key] || COL.env }; });
      block(parent, { title: title, ml: ml, chart: barsSvg(items, { max: 100, aria: title, rw: extra ? 200 : 120 }) + (colmap ? legendNote() : ""),
        cols: [{ key: "label", label: "Category" }, { key: "n", label: "n" }, { key: "pct", label: "%" }].concat(extra ? [{ key: "ecoli_pos_pct", label: "E. coli positive %" }] : []),
        rows: rows.map(function (r) { return { label: r.label || nice(r.key), n: r.n, pct: num(r.pct), ecoli_pos_pct: r.ecoli_pos_pct == null ? "" : num(r.ecoli_pos_pct) }; }), csv: csv });
    }
    function legendNote() { return ""; }
    dist(a, "E. coli sanitary risk class", "ഇ. കോളി അപകട വിഭാഗം", d.ecoli_risk, RISK_COL, "ecoli_risk.csv");
    dist(b, "TDS band (BIS IS 10500)", "TDS വിഭാഗം", d.tds_band, TDS_COL, "tds_band.csv");
    var g2 = el(p, "div", "oh-grid2"), c = section(g2, "Charts", ""), e = section(g2, "Charts", "");
    c.parentNode.querySelector("h2").remove(); e.parentNode.querySelector("h2").remove();
    dist(c, "Main water source (with E. coli positive %)", "പ്രധാന ജലസ്രോതസ്സ്", d.sources, null, "sources.csv", true);
    dist(e, "Symptoms in past 2 weeks", "ലക്ഷണങ്ങൾ", d.symptoms, null, "symptoms.csv");
    note(p, "Bars show share of households surveyed in the filtered set (n shown beside each bar). Risk classes use WHO sanitary-risk bands; each is also named in text.");
  };

  RENDER.wards = function (p, ok) {
    get("/api/analysis/wards").then(function (d) {
      if (!ok()) return;
      var rows = (d.rows || []).slice().sort(function (a, b) { return (b.score || 0) - (a.score || 0); });
      p.innerHTML = "";
      var g = el(p, "div", "oh-grid2"), left = section(g, "Ward scorecard", "വാർഡ് സ്കോർകാർഡ്"), right = section(g, "Ward map", "വാർഡ് ഭൂപടം");
      OH.table(left, [
        { key: "ward", label: "Ward", fmt: function (v, r) { return '<button type="button" class="an-link" data-ward="' + esc(r.ward_id) + '" title="Filter to this ward">' + esc(v) + "</button>"; } },
        { key: "n", label: "n" }, { key: "sampled", label: "Sampled" }, { key: "tested", label: "Tested" },
        { key: "ecoli_pos_pct", label: "E. coli+ %", fmt: function (v) { return num(v, 0); } }, { key: "ecoli_high_pct", label: "High E. coli %", fmt: function (v) { return num(v, 0); } },
        { key: "ill_pct", label: "Ill %", fmt: function (v) { return num(v, 0); } }, { key: "diarrhoea_pct", label: "Diarrhoea %", fmt: function (v) { return num(v, 0); } },
        { key: "workdays_lost", label: "Work days lost" }, { key: "septic_lt10_pct", label: "Septic <10 m %", fmt: function (v) { return num(v, 0); } },
        { key: "flooded_pct", label: "Flooded %", fmt: function (v) { return num(v, 0); } }, { key: "tds_high_pct", label: "TDS high %", fmt: function (v) { return num(v, 0); } },
        { key: "score", label: "Score", fmt: function (v) { return num(v, 1); } }, { key: "level", label: "Level", fmt: function (v) { return OH.risk(v); } }
      ], rows, { csv: "ward_scorecard.csv", empty: "No wards." });
      note(left, "Click a ward name to filter the whole page to it. Score and level combine E. coli, illness, septic proximity, flooding and TDS; each ward's n is shown.");
      var areas = rows.map(function (r) {
        return { lat: r.lat, lon: r.lon, r: rad(r.n), fill: COL[r.level] || COL.grey, tc: r.level === "watch" ? COL.ink : "#fff", text: wardNo(r.ward), ward: r.ward_id,
          tip: r.ward + ": " + (r.level || "n/a") + " (score " + num(r.score, 1) + "), n=" + r.n + ". Click to filter." };
      });
      block(right, { title: "Ward centroids (size = households n, colour = level)", ml: "", chart: mapSvg(areas, [], { aria: "Ward bubble map" }) +
        legend([["Normal", COL.normal], ["Watch", COL.watch], ["Warning", COL.warning], ["Alert", COL.alert]]),
        cols: [{ key: "ward", label: "Ward" }, { key: "n", label: "n" }, { key: "level", label: "Level", fmt: function (v) { return OH.risk(v); } }, { key: "score", label: "Score" }],
        rows: rows.map(function (r) { return { ward: r.ward, n: r.n, level: r.level, score: num(r.score, 1) }; }), csv: "ward_map.csv" });
    }).catch(function (e) { fail(p, e); });
  };

  RENDER.water = function (p, ok) {
    get("/api/analysis/water").then(function (d) {
      if (!ok()) return;
      p.innerHTML = "";
      function groupBlock(title, ml, rows, csv) {
        rows = rows || [];
        var sec = section(p, title, ml);
        block(sec, { title: "E. coli positive % (bar) with 95% CI (whisker); n tested at right", ml: "", chart: barsSvg(rows.map(function (r) {
          return { label: r.label || nice(r.key), value: r.ecoli_pos_pct, lo: r.ci ? r.ci[0] : null, hi: r.ci ? r.ci[1] : null, color: COL.env, rw: 190,
            text: pct(r.ecoli_pos_pct, 0) + " (n=" + (r.tested != null ? r.tested : "?") + ")", tip: (r.label || r.key) + ": " + pct(r.ecoli_pos_pct, 1) + " " + ci(r.ci, 0) + ", tested n=" + r.tested }; }), { max: 100, aria: title, rw: 190 }),
          cols: [{ key: "label", label: "Group" }, { key: "n", label: "Households" }, { key: "tested", label: "Tested" }, { key: "pos", label: "E. coli+ % (95% CI)" },
            { key: "median_ecoli", label: "Median E. coli CFU/100 mL" }, { key: "high_pct", label: "High risk %" }, { key: "tds_median", label: "Median TDS mg/L" }],
          rows: rows.map(function (r) { return { label: r.label || nice(r.key), n: r.n, tested: r.tested, pos: pct(r.ecoli_pos_pct, 1) + " " + ci(r.ci, 0), median_ecoli: num(r.median_ecoli, 0), high_pct: num(r.high_pct, 0), tds_median: num(r.tds_median, 0) }; }), csv: csv });
      }
      groupBlock("By drinking-water source", "ജലസ്രോതസ്സ് പ്രകാരം", d.by_source, "water_by_source.csv");
      groupBlock("By household treatment", "ചികിത്സ/ശുദ്ധീകരണം പ്രകാരം", d.by_treatment, "water_by_treatment.csv");
      var g = el(p, "div", "oh-grid2"), a = section(g, "E. coli (CFU/100 mL, log bins)", "ഇ. കോളി"), b = section(g, "TDS (mg/L)", "TDS");
      block(a, { title: "Households by E. coli bin", ml: "", chart: histSvg(d.ecoli_hist || [], { aria: "E. coli histogram", xlabel: "CFU/100 mL (log bins)" }), cols: [{ key: "label", label: "Bin" }, { key: "n", label: "n" }], rows: d.ecoli_hist || [], csv: "ecoli_hist.csv" });
      block(b, { title: "Households by TDS bin", ml: "", chart: histSvg(d.tds_hist || [], { aria: "TDS histogram", color: COL.human, xlabel: "mg/L" }), cols: [{ key: "label", label: "Bin" }, { key: "n", label: "n" }], rows: d.tds_hist || [], csv: "tds_hist.csv" });
      var g2 = el(p, "div", "oh-grid2"), v = section(g2, "Vibrio species", "വിബ്രിയോ ഇനങ്ങൾ"), pr = section(g2, "Parameter summary", "പാരാമീറ്റർ സംഗ്രഹം");
      OH.table(v, [{ key: "species", label: "Species" }, { key: "n", label: "Samples (n)" }], d.vibrio || [], { csv: "vibrio_species.csv", empty: "No Vibrio detected in the filtered set." });
      OH.table(pr, [{ key: "label", label: "Parameter" }, { key: "unit", label: "Unit" }, { key: "n", label: "n" }, { key: "mean", label: "Mean", fmt: function (x) { return num(x, 1); } },
        { key: "median", label: "Median", fmt: function (x) { return num(x, 1); } }, { key: "p90", label: "P90", fmt: function (x) { return num(x, 1); } },
        { key: "min", label: "Min", fmt: function (x) { return num(x, 1); } }, { key: "max", label: "Max", fmt: function (x) { return num(x, 1); } }], d.params || [], { csv: "parameters.csv", empty: "No results yet." });
    }).catch(function (e) { fail(p, e); });
  };

  function outcomeOpts(binaryOnly) {
    var out = (META.outcomes || []).slice();
    if (binaryOnly) {
      ["ecoli_pos", "contaminated", "vibrio_pos"].forEach(function (k) { if (VARS[k] && out.indexOf(k) < 0) out.push(k); });
      out = out.filter(function (k) { return !VARS[k] || VARS[k].type === "binary"; });
    }
    return out.map(function (k) { return [k, varLabel(k)]; });
  }
  var riskOutcome = "ill_2wk";
  RENDER.risk = function (p, ok) {
    p.innerHTML = "";
    var opts = outcomeOpts(false); if (!opts.some(function (o) { return o[0] === riskOutcome; })) riskOutcome = opts.length ? opts[0][0] : "ill_2wk";
    var sec = section(p, "Risk factors for an outcome", "അപകട ഘടകങ്ങൾ");
    var cbox = el(sec, "div", "an-ctl oh-noprint", sel("an-risk-out", "Outcome", opts, riskOutcome)), res = el(sec, "div", "");
    cbox.addEventListener("change", function (e) { riskOutcome = e.target.value; loadRisk(); });
    function loadRisk() {
      var t = ++seq; res.innerHTML = '<p class="oh-src">Loading...</p>';
      get("/api/analysis/associations", { outcome: riskOutcome }).then(function (d) {
        if (t !== seq) return;
        var rows = d.rows || []; res.innerHTML = "";
        block(res, { title: "Odds ratio (95% CI) for " + (d.outcome_label || varLabel(riskOutcome)), ml: "", chart: forestSvg(rows.map(function (r) {
          return { label: r.label || nice(r.exposure), est: r.or, lo: r.or_ci ? r.or_ci[0] : null, hi: r.or_ci ? r.or_ci[1] : null, n: (r.a || 0) + (r.b || 0) + (r.c || 0) + (r.d || 0), small: !!r.small }; }), { aria: "Forest plot of odds ratios" }),
          cols: [{ key: "label", label: "Exposure", fmt: function (v, r) { return esc(v) + (r.small ? ' <span class="an-small">small numbers</span>' : ""); } },
            { key: "a", label: "a (exp, case)" }, { key: "b", label: "b (exp, no case)" }, { key: "c", label: "c (unexp, case)" }, { key: "d", label: "d (unexp, no case)" },
            { key: "risk_exposed", label: "Risk exposed" }, { key: "risk_unexposed", label: "Risk unexposed" }, { key: "rr", label: "RR (95% CI)" }, { key: "or", label: "OR (95% CI)" },
            { key: "p", label: "p" }, { key: "p_adj", label: "FDR-adj p" }, { key: "paf", label: "PAF %" }],
          rows: rows.map(function (r) { return { label: r.label || nice(r.exposure), small: r.small, a: r.a, b: r.b, c: r.c, d: r.d, risk_exposed: pct(r.risk_exposed != null && r.risk_exposed <= 1 ? r.risk_exposed * 100 : r.risk_exposed, 0), risk_unexposed: pct(r.risk_unexposed != null && r.risk_unexposed <= 1 ? r.risk_unexposed * 100 : r.risk_unexposed, 0),
            rr: num(r.rr, 2) + " " + ci(r.rr_ci, 2), or: num(r.or, 2) + " " + ci(r.or_ci, 2), p: pf(r.p), p_adj: pf(r.p_adj), paf: r.paf == null ? "–" : num(r.paf, 0) }; }), csv: "risk_factors_" + riskOutcome + ".csv" });
        note(res, "Each row compares households with and without the exposure. p is Fisher's exact test; FDR-adjusted p is Benjamini-Hochberg across all rows. Hollow points (small numbers) rest on cells under 5: do not over-read them. Associations are not proof of cause.");
      }).catch(function (e) { fail(res, e); });
    }
    loadRisk();
  };

  var modelState = { outcome: "ill_2wk", family: "logistic", preds: null };
  function defaultFamily(o) {
    if (COUNT_OUTCOMES.indexOf(o) >= 0) return "poisson";
    var v = VARS[o]; if (!v || v.type === "binary") return "logistic"; return v.type === "numeric" ? "linear" : "logistic";
  }
  RENDER.models = function (p, ok) {
    p.innerHTML = "";
    var opts = outcomeOpts(false); if (!opts.some(function (o) { return o[0] === modelState.outcome; })) modelState.outcome = opts.length ? opts[0][0] : "ill_2wk";
    modelState.family = defaultFamily(modelState.outcome);
    var sec = section(p, "Multivariable model", "മൾട്ടിവേരിയബിൾ മാതൃക");
    var form = el(sec, "div", "oh-noprint"), res = el(sec, "div", "");
    var small = (OV && OV.n != null ? OV.n : 0) < 200;
    function drawForm() {
      var groups = {}, order = [];
      (META.variables || []).forEach(function (v) {
        if ((v.type !== "binary" && v.type !== "numeric") || v.key === modelState.outcome) return;
        var g = v.group || "Other"; if (!groups[g]) { groups[g] = []; order.push(g); } groups[g].push(v);
      });
      var h = '<div class="an-ctl">' + sel("an-m-out", "Outcome", opts, modelState.outcome) +
        sel("an-m-fam", "Model family", [["logistic", "Logistic (odds ratios)"], ["poisson", "Poisson (rate ratios)"], ["linear", "Linear (differences)"]], modelState.family) +
        '<label style="flex-direction:row;align-items:center;gap:8px;min-height:44px"><input type="checkbox" id="an-m-firth" style="width:20px;height:20px"' + (small ? " checked" : "") + '> Firth penalised (small or sparse data)</label>' +
        '<button type="button" class="oh-btn primary" id="an-m-run">Run model</button></div><p class="oh-src">Predictors (choose a few; at least 10 events per predictor is safer)</p><div class="an-preds">';
      order.forEach(function (g) {
        h += '<fieldset class="an-pred"><legend>' + esc(g) + "</legend>" + groups[g].map(function (v) {
          return '<label><input type="checkbox" class="an-m-pred" value="' + esc(v.key) + '"' + (modelState.preds && modelState.preds.indexOf(v.key) >= 0 ? " checked" : "") + ">" + OH.bi(v.label, v.label_ml) + "</label>"; }).join("") + "</fieldset>";
      });
      form.innerHTML = h + "</div>";
    }
    function chosen() { return Array.prototype.map.call(form.querySelectorAll(".an-m-pred:checked"), function (c) { return c.value; }); }
    drawForm();
    form.addEventListener("change", function (e) {
      if (e.target.id === "an-m-out") { modelState.preds = chosen(); modelState.outcome = e.target.value; modelState.family = defaultFamily(modelState.outcome); drawForm(); }
      else if (e.target.id === "an-m-fam") modelState.family = e.target.value;
      else if (e.target.className === "an-m-pred") modelState.preds = chosen();
    });
    form.addEventListener("click", function (e) {
      if (e.target.id !== "an-m-run") return;
      var preds = chosen(); modelState.preds = preds;
      if (!preds.length) { res.innerHTML = '<p class="oh-err" role="alert">Choose at least one predictor.</p>'; return; }
      var t = ++seq; res.innerHTML = '<p class="oh-src" role="status">Fitting...</p>';
      OH.api("/api/analysis/model", { method: "POST", body: { outcome: modelState.outcome, predictors: preds, family: modelState.family, firth: $("an-m-firth").checked, filters: fobj() } }).then(function (d) {
        if (t !== seq) return; drawModel(res, d);
      }).catch(function (e2) { fail(res, e2); });
    });
  };
  function drawModel(res, d) {
    res.innerHTML = "";
    var warns = (d.warnings || []).length ? '<ul class="an-warn">' + d.warnings.map(function (w) { return "<li>" + esc(w) + "</li>"; }).join("") + "</ul>" : "";
    if (!d.fitted) { res.innerHTML = '<p class="oh-err" role="alert">The model could not be fitted. ' + esc(d.reason || "") + "</p>" + warns; return; }
    var terms = (d.terms || []).filter(function (t) { return !/^(intercept|const|\(intercept\))$/i.test(t.term || ""); });
    var en = (d.terms && d.terms[0] && d.terms[0].effect_name) || (d.family === "poisson" ? "IRR" : d.family === "linear" ? "beta" : "OR");
    var fit = d.fit || {}, fs = ["n=" + d.n]; if (d.events != null) fs.push("events=" + d.events);
    ["aic", "deviance", "pseudo_r2", "r2", "auc"].forEach(function (k) { if (fit[k] != null) fs.push(k.toUpperCase().replace("_", " ") + "=" + num(fit[k], 3)); });
    res.innerHTML = '<p class="oh-src">Fit: ' + esc(fs.join(" · ")) + "</p>" + warns;
    var lin = en === "beta";
    block(res, { title: en + " (95% CI) by predictor", ml: "", chart: forestSvg(terms.map(function (t) {
        return { label: t.label || nice(t.term), est: lin ? null : t.effect, lo: t.ci ? t.ci[0] : null, hi: t.ci ? t.ci[1] : null, n: d.n }; }), { xlabel: en + (lin ? "" : " (log scale); 1 = no effect"), aria: "Model forest plot" }) +
        (lin ? '<p class="oh-src">Linear coefficients are listed in the table view.</p>' : ""),
      cols: [{ key: "label", label: "Predictor" }, { key: "effect", label: en }, { key: "ci", label: "95% CI" }, { key: "coef", label: "Coef" }, { key: "se", label: "SE" }, { key: "p", label: "p" }],
      rows: terms.map(function (t) { return { label: t.label || nice(t.term), effect: num(t.effect, 2), ci: ci(t.ci, 2), coef: num(t.coef, 3), se: num(t.se, 3), p: pf(t.p) }; }), csv: "model_terms.csv" });
    var out = varLabel(modelState.outcome), sents = [];
    terms.forEach(function (t) {
      if (t.p == null || t.p >= 0.05 || t.effect == null) return;
      var v = VARS[t.term], lab = t.label || (v && v.label) || nice(t.term), who = v && v.type === "numeric" ? "Each extra unit of " + lab : "Households with " + lab, c = t.ci ? " (95% CI " + num(t.ci[0], 2) + " to " + num(t.ci[1], 2) + ")" : "";
      if (en === "OR") sents.push(who + " had " + num(t.effect, 1) + " times the odds of " + out + c + ", p=" + pf(t.p) + ".");
      else if (en === "IRR") sents.push(who + " had " + num(t.effect, 1) + " times the rate of " + out + c + ", p=" + pf(t.p) + ".");
      else sents.push(who + " changed " + out + " by " + num(t.effect, 2) + " on average" + c + ", p=" + pf(t.p) + ".");
    });
    el(res, "div", "an-sentence", sents.length ? "<strong>In plain words.</strong><br>" + sents.map(esc).join("<br>") + "<br><span class=\"oh-src\">Adjusted for the other predictors chosen. Association, not proof of cause.</span>" : "No predictor reached p&lt;0.05 in this model. With few households that does not mean there is no effect.");
  }

  var hotState = { outcome: "ecoli_pos", unit: "ward" };
  RENDER.hotspots = function (p, ok) {
    p.innerHTML = "";
    var opts = outcomeOpts(true); if (!opts.some(function (o) { return o[0] === hotState.outcome; })) hotState.outcome = opts.length ? opts[0][0] : "ecoli_pos";
    var sec = section(p, "Spatial hotspots (Getis-Ord Gi*)", "സ്ഥല ഹോട്ട്സ്പോട്ടുകൾ");
    var cbox = el(sec, "div", ""), res = el(sec, "div", "");
    cbox.innerHTML = '<div class="an-ctl oh-noprint">' + sel("an-h-out", "Outcome", opts, hotState.outcome) + sel("an-h-unit", "Area unit", [["ward", "Ward"], ["grid", "Grid cell"]], hotState.unit) + "</div>";
    cbox.addEventListener("change", function (e) { if (e.target.id === "an-h-out") hotState.outcome = e.target.value; else hotState.unit = e.target.value; loadHot(); });
    function loadHot() {
      var t = ++seq; res.innerHTML = '<p class="oh-src">Loading...</p>';
      get("/api/analysis/hotspots", { outcome: hotState.outcome, unit: hotState.unit }).then(function (d) {
        if (t !== seq) return; res.innerHTML = "";
        var m = d.morans_i || {}, areas = d.areas || [], clustered = m.p != null && m.p < 0.05 && m.I != null && m.I > 0;
        el(res, "p", "an-sentence", esc(m.I == null ? "Clustering could not be tested (too few areas or cases)." : clustered ? "Cases are clustered (Moran's I = " + num(m.I, 2) + ", p = " + pf(m.p) + ")." : "No evidence of clustering (Moran's I = " + num(m.I, 2) + ", p = " + pf(m.p) + ")."));
        var ar = areas.map(function (a) {
          var g = GI[a["class"]] || GI.ns; return { lat: a.lat, lon: a.lon, r: rad(a.n), fill: g[1], tc: g[2], text: wardNo(a.label), tip: a.label + ": " + g[0] + ", rate " + num(a.rate, 2) + ", n=" + a.n + ", Gi* z=" + num(a.gi_z, 2) };
        });
        var pts = (d.points || []).map(function (q) { return { lat: q.lat, lon: q.lon, fill: q.value ? COL.alert : "#94a3b8", tip: "Household " + (q.value ? "positive (1)" : "negative (0)") }; });
        block(res, { title: "Gi* hotspot class by " + (d.unit || hotState.unit) + " for " + varLabel(hotState.outcome), ml: "", chart: mapSvg(ar, pts, { aria: "Hotspot map" }) +
          legend(Object.keys(GI).map(function (k) { return [GI[k][0], GI[k][1]]; }).concat([["Household with outcome (red dot)", COL.alert], ["Household without (grey dot)", "#94a3b8"]])),
          cols: [{ key: "label", label: "Area" }, { key: "n", label: "n" }, { key: "rate", label: "Rate" }, { key: "gi_z", label: "Gi* z" }, { key: "gi_p", label: "p" }, { key: "cls", label: "Class" }],
          rows: areas.map(function (a) { return { label: a.label, n: a.n, rate: num(a.rate, 2), gi_z: num(a.gi_z, 2), gi_p: pf(a.gi_p), cls: (GI[a["class"]] || GI.ns)[0] }; }), csv: "hotspots_" + hotState.outcome + ".csv" });
        note(res, "Hot = more cases than neighbours would suggest; cold = fewer. Small areas (low n) are unstable. Dots are households (position rounded to about 100 m).");
      }).catch(function (e) { fail(res, e); });
    }
    loadHot();
  };

  var trendOutcome = "ecoli_pos";
  RENDER.trends = function (p, ok) {
    p.innerHTML = "";
    var opts = outcomeOpts(true); if (!opts.some(function (o) { return o[0] === trendOutcome; })) trendOutcome = opts.length ? opts[0][0] : "ecoli_pos";
    var sec = section(p, "Weekly trend", "പ്രതിവാര പ്രവണത");
    var cbox = el(sec, "div", "an-ctl oh-noprint", sel("an-t-out", "Outcome", opts, trendOutcome)), res = el(sec, "div", "");
    cbox.addEventListener("change", function (e) { trendOutcome = e.target.value; loadTrend(); });
    function loadTrend() {
      var t = ++seq; res.innerHTML = '<p class="oh-src">Loading...</p>';
      get("/api/analysis/trend", { outcome: trendOutcome }).then(function (d) {
        if (t !== seq) return; res.innerHTML = "";
        var wk = d.weeks || [], mk = d.mann_kendall || {};
        var sent;
        if (mk.p == null) sent = "Too few weeks to test for a trend.";
        else if (mk.p < 0.05 && mk.direction && mk.direction !== "no trend") sent = "The share is " + mk.direction + " over time (Mann-Kendall tau = " + num(mk.tau, 2) + ", p = " + pf(mk.p) + "); Sen's slope " + (mk.sen_slope > 0 ? "+" : "") + num(mk.sen_slope, 2) + " percentage points per week.";
        else sent = "No clear trend (Mann-Kendall p = " + pf(mk.p) + "; Sen's slope " + num(mk.sen_slope, 2) + " percentage points per week).";
        el(res, "p", "an-sentence", esc(sent));
        block(res, { title: "% of households with " + varLabel(trendOutcome) + " by survey week (shaded = 95% CI)", ml: "", chart: lineSvg(wk.map(function (w) { return { label: w.week, y: w.pct, lo: w.ci ? w.ci[0] : null, hi: w.ci ? w.ci[1] : null, n: w.n }; }), { unit: "%", aria: "Weekly trend line chart" }),
          cols: [{ key: "week", label: "Week" }, { key: "n", label: "n" }, { key: "k", label: "Cases" }, { key: "pct", label: "%" }, { key: "ci", label: "95% CI" }],
          rows: wk.map(function (w) { return { week: w.week, n: w.n, k: w.k, pct: num(w.pct), ci: ci(w.ci) }; }), csv: "trend_" + trendOutcome + ".csv" });
        note(res, "Each point is one ISO week of survey visits; n under the point is the number of households. Early weeks with few households have wide bands.");
      }).catch(function (e) { fail(res, e); });
    }
    loadTrend();
  };

  var xt = { row: "src_primary", col: "ecoli_risk" };
  RENDER.crosstab = function (p, ok) {
    p.innerHTML = "";
    var vs = (META.variables || []).filter(function (v) { return v.type === "category" || v.type === "binary"; }).map(function (v) { return [v.key, v.label]; });
    ["src_primary", "ecoli_risk", "tds_band"].forEach(function (k) { if (!vs.some(function (v) { return v[0] === k; })) vs.push([k, varLabel(k)]); });
    var sec = section(p, "Cross-tabulation", "ക്രോസ്-ടാബുലേഷൻ");
    var cbox = el(sec, "div", "an-ctl oh-noprint", sel("an-x-row", "Rows", vs, xt.row) + sel("an-x-col", "Columns", vs, xt.col)), res = el(sec, "div", "");
    cbox.addEventListener("change", function (e) { xt[e.target.id === "an-x-row" ? "row" : "col"] = e.target.value; load(); });
    function load() {
      var t = ++seq; res.innerHTML = '<p class="oh-src">Loading...</p>';
      get("/api/analysis/crosstab", { row: xt.row, col: xt.col }).then(function (d) {
        if (t !== seq) return; res.innerHTML = "";
        var rl = d.row_levels || [], cl = d.col_levels || [], cn = d.counts || [], h = '<div style="overflow:auto"><table class="oh-t an-heat"><caption class="oh-src">Count (row %). Darker cell = larger share of that row.</caption><thead><tr><th scope="col">' + esc(varLabel(d.row || xt.row)) + " \\ " + esc(varLabel(d.col || xt.col)) + "</th>" +
          cl.map(function (c) { return '<th scope="col">' + esc(nice(c)) + "</th>"; }).join("") + '<th scope="col">Total</th></tr></thead><tbody>', flat = [];
        rl.forEach(function (r, i) {
          var tot = (cn[i] || []).reduce(function (a, b) { return a + (b || 0); }, 0), row = { row: nice(r), total: tot };
          h += '<tr><th scope="row">' + esc(nice(r)) + "</th>";
          cl.forEach(function (c, j) {
            var n = (cn[i] || [])[j] || 0, f = tot ? n / tot : 0, a = 0.06 + 0.8 * f;
            h += '<td style="background:rgba(11,37,69,' + a.toFixed(2) + ";color:" + (a > 0.5 ? "#fff" : "#0B2545") + '">' + n + " (" + Math.round(f * 100) + "%)</td>"; row["c" + j] = n + " (" + Math.round(f * 100) + "%)";
          });
          h += "<td>" + tot + "</td></tr>"; flat.push(row);
        });
        h += "</tbody></table></div>";
        var cols = [{ key: "row", label: "Row" }].concat(cl.map(function (c, j) { return { key: "c" + j, label: nice(c) }; })).concat([{ key: "total", label: "Total n" }]);
        block(res, { title: varLabel(xt.row) + " by " + varLabel(xt.col), ml: "", chart: h, cols: cols, rows: flat, csv: "crosstab_" + xt.row + "_" + xt.col + ".csv", empty: "No counts." });
        el(res, "p", "an-sentence", esc(d.chi2 == null ? "Chi-square could not be computed (too few households or a single level)." : "Chi-square = " + num(d.chi2, 2) + " (df " + (d.dof == null ? "–" : d.dof) + "), p = " + pf(d.p) + ", Cramér's V = " + num(d.cramers_v, 2) + (d.p != null && d.p < 0.05 ? ": the two are associated." : ": no clear association.")));
        note(res, "Expected counts under 5 make the chi-square unreliable; read patterns cautiously when n is small.");
      }).catch(function (e) { fail(res, e); });
    }
    load();
  };

  RENDER.quality = function (p, ok) {
    get("/api/analysis/quality").then(function (d) {
      if (!ok()) return; p.innerHTML = "";
      var c = section(p, "Completeness of answers", "ഉത്തരങ്ങളുടെ പൂർണത"), comp = d.completeness || [];
      block(c, { title: "Share of households with an answer", ml: "", chart: barsSvg(comp.map(function (r) { return { label: r.label, value: r.pct, text: r.answered + " (" + pct(r.pct, 0) + ")", color: r.pct >= 90 ? COL.normal : r.pct >= 60 ? COL.watch : COL.warning }; }), { max: 100, aria: "Completeness", rw: 120 }),
        cols: [{ key: "label", label: "Question" }, { key: "answered", label: "Answered (n)" }, { key: "pct", label: "%" }], rows: comp.map(function (r) { return { label: r.label, answered: r.answered, pct: num(r.pct, 0) }; }), csv: "completeness.csv" });
      var g = el(p, "div", "oh-grid2"), a = section(g, "Collectors", "ശേഖരിക്കുന്നവർ"), b = section(g, "Linkage: surveyed to sampled to tested", "ബന്ധിപ്പിക്കൽ");
      OH.table(a, [{ key: "collector", label: "Collector" }, { key: "surveys", label: "Surveys" }, { key: "sampled", label: "Sampled" }, { key: "last", label: "Last visit" }], d.collectors || [], { csv: "collectors.csv", empty: "No collectors." });
      var l = d.linkage || {}, top = l.surveyed || 0;
      var items = [["Surveyed", l.surveyed, COL.human], ["Sampled", l.sampled, COL.env], ["Tested", l.tested, COL.normal]].map(function (x) {
        return { label: x[0], value: x[1] || 0, text: (x[1] || 0) + (top ? " (" + Math.round(100 * (x[1] || 0) / top) + "%)" : ""), color: x[2] };
      });
      block(b, { title: "Households at each step", ml: "", chart: barsSvg(items, { max: top || 1, aria: "Linkage funnel", lw: 100 }) + '<p class="oh-src">Sampled but not tested: ' + (l.sampled_not_tested != null ? l.sampled_not_tested : "–") + " · Without GPS: " + (l.no_gps != null ? l.no_gps : "–") + "</p>",
        cols: [{ key: "step", label: "Step" }, { key: "n", label: "Households" }], rows: [{ step: "Surveyed", n: l.surveyed }, { step: "Sampled", n: l.sampled }, { step: "Tested", n: l.tested }, { step: "Sampled, not tested", n: l.sampled_not_tested }, { step: "No GPS", n: l.no_gps }], csv: "linkage.csv" });
    }).catch(function (e) { fail(p, e); });
  };

  /* ---------- wiring ---------- */
  function wire() {
    var f = $("an-filters");
    f.addEventListener("change", function () { readControls(); changed(false); });
    document.addEventListener("click", function (e) {
      Array.prototype.forEach.call(f.querySelectorAll("details[open]"), function (d) { if (!d.contains(e.target)) d.open = false; });
    });
    f.addEventListener("keydown", function (e) { if (e.key === "Escape") Array.prototype.forEach.call(f.querySelectorAll("details[open]"), function (d) { d.open = false; d.querySelector("summary").focus(); }); });
    $("an-chips").addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      if (b.getAttribute("data-clear")) QKEYS.forEach(function (k) { F[k] = MULTI.some(function (m) { return m[0] === k; }) ? [] : ""; });
      else { var k = b.getAttribute("data-k"); F[k] = Array.isArray(F[k]) ? [] : ""; }
      changed(true);
    });
    $("an-panels").addEventListener("click", function (e) {
      var t = e.target.closest("[data-ward]"); if (!t) return;
      F.ward = [t.getAttribute("data-ward")]; changed(true);
    });
    $("an-panels").addEventListener("keydown", function (e) {
      if (e.key !== "Enter" && e.key !== " ") return;
      var t = e.target.closest && e.target.closest("g[data-ward]"); if (!t) return;
      e.preventDefault(); F.ward = [t.getAttribute("data-ward")]; changed(true);
    });
    $("an-demo-toggle").addEventListener("click", function () { setDemo(DEMO === "1" || (OV && OV.demo && DEMO !== "0") ? "0" : "1"); });
    $("an-suggest-yes").addEventListener("click", function () { setDemo("1"); });
    $("an-suggest-no").addEventListener("click", function () { DEMO = "0"; $("an-suggest").hidden = true; syncUrl(); });
    $("an-print").addEventListener("click", function () { window.print(); });
    $("an-csv").addEventListener("click", function () {
      var m = $("an-msg"); m.textContent = "Preparing CSV...";
      OH.api("/api/analysis/records.csv?" + fq()).then(function (txt) {
        download("analysis_records.csv", new Blob([txt], { type: "text/csv" })); m.textContent = "Downloaded.";
      }).catch(function (e) { m.textContent = e.status === 403 ? "Your role cannot download the CSV." : "Download failed: " + e.message; });
    });
  }

  OH.boot({ title: "Survey and water analysis", title_ml: "സർവേയും ജല വിശകലനവും", pillar: "environment", filters: false,
    onReady: function (me) {
      ME = me; readUrl(); buildTabs(); wire();
      $("an-csv").hidden = CSV_ROLES.indexOf(me.role) < 0;
      loadMeta().then(function () { TABS.forEach(function (x) { $("tab-" + x[0]).setAttribute("aria-selected", String(x[0] === TAB)); }); loadOverview(); })
        .catch(function (e) { if (e && e.status === 403) forbidden(); else fail($("headline"), e); });
    } });
})();
