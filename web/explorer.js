/* Brain explorer: a reusable view over POST /api/brain/query and GET /api/brain/catalog (docs/PORTALS.md).
   No libraries. Charts are inline SVG. Filters, dropdowns and sliders are built from the catalog: no observation code
   is hard-coded here. Exposes window.ObsExplorer. */
(function () {
  "use strict";

  const OX = {};
  let TOKEN = null;
  let onUnauth = null;
  let catalogPromise = null;

  // ------------------------------------------------------------------ small helpers
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const k in attrs || {}) {
      const v = attrs[k];
      if (v === false || v == null) continue;
      if (k === "class") el.className = v;
      else if (k === "html") el.innerHTML = v;
      else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
      else if (k === "value") el.value = v;
      else if (k === "checked" || k === "selected" || k === "disabled") el[k] = !!v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(3)) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return el;
  }
  OX.h = h;
  OX.esc = esc;
  let uid = 0;
  const nextId = (p) => (p || "ox") + "-" + (++uid);

  OX.init = function (opts) { TOKEN = opts.token; onUnauth = opts.onUnauthorized || null; catalogPromise = null; };

  async function api(path, opts) {
    opts = opts || {};
    const headers = Object.assign({ Authorization: "Bearer " + TOKEN }, opts.headers || {});
    let body = opts.body;
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.json); }
    const r = await fetch(path, { method: opts.method || "GET", headers, body });
    if (r.status === 401) { if (onUnauth) onUnauth(); const e = new Error("Please sign in again."); e.status = 401; throw e; }
    const ct = r.headers.get("content-type") || "";
    const data = ct.includes("json") ? await r.json() : await r.text();
    if (!r.ok) {
      const d = data && data.detail;
      const e = new Error(typeof d === "string" ? d : d ? JSON.stringify(d) : r.statusText || "Request failed");
      e.status = r.status; throw e;
    }
    return data;
  }
  OX.api = api;

  OX.catalog = function () {
    if (!catalogPromise) catalogPromise = api("/api/brain/catalog").catch((e) => { catalogPromise = null; throw e; });
    return catalogPromise;
  };

  // ------------------------------------------------------------------ catalog lookups
  const TIME_DIMS = ["month", "week", "year"];
  const DIM_LABELS = { area: "Area (ward, else project site)", ward: "Ward", lsgi: "LSGI (panchayat / municipality)", site: "Project site",
    month: "Month", week: "Week", year: "Year", age_band: "Age band", sex: "Sex", value: "The measure's own value",
    module: "Module", entity_type: "Entity type", code: "Code" };
  const GROUP_DIMS = ["area", "ward", "lsgi", "site", "month", "week", "year", "age_band", "sex", "value"];
  const FILTER_DIMS = ["ward", "lsgi", "site", "age_band", "sex", "month", "week"];
  const AGG_LABELS = { count: "Count of records", count_entities: "Number of people / households", sum: "Sum", mean: "Mean",
    median: "Median", min: "Minimum", max: "Maximum", share_true: "Share (yes / meeting condition)", rate: "Rate per 1,000" };
  const OP_LABELS = { eq: "=", ne: "≠", gt: ">", ge: "≥", lt: "<", le: "≤", in: "is one of", nin: "is not one of", between: "between",
    true: "is yes", false: "is no", exists: "has a value" };
  const SEX = { m: "Male", f: "Female", o: "Other" };

  OX.codeDef = (cat, code) => (cat && cat.codes || []).find((c) => c.code === code) || null;
  OX.hasData = (cat, code) => { const d = OX.codeDef(cat, code); return !!(d && d.stats && d.stats.rows); };
  /** Best default aggregation for a code (suggested by its type). */
  OX.suggestAgg = function (d) {
    if (!d) return "count";
    if (d.type === "bool") return "share_true";
    if (d.type === "num") return d.count_value ? "sum" : "mean";
    return "count_entities";
  };
  function siteLabel(cat, code) {
    const s = ((cat && cat.dimensions && cat.dimensions.site) || []).find((x) => x.code === code);
    return s ? s.label : code;
  }

  /** Codes a spec needs: measures, code filters, cohort conditions, code group-bys. */
  OX.specCodes = function (spec) {
    const need = new Set();
    (spec.measures || []).forEach((m) => need.add(m.code));
    (spec.filters || []).forEach((f) => { if (f.code) need.add(f.code); });
    (spec.group_by || []).forEach((g) => { if (g && typeof g === "object" && g.code) need.add(g.code); });
    const c = spec.cohort;
    if (c) ["all", "any", "none"].forEach((k) => (c[k] || []).forEach((x) => need.add(x.code)));
    (spec.measures || []).forEach((m) => { if (m.denominator) need.add(m.denominator); });
    return need;
  };
  /** Graceful degradation for preset views: drop measures marked optional whose code the role cannot see; anything
      else missing makes the view unavailable. Returns {ok, spec, missing, empty}. */
  OX.adapt = function (cat, spec) {
    const known = new Set((cat.codes || []).map((c) => c.code));
    const missing = [...OX.specCodes(spec)].filter((c) => !known.has(c));
    const measures = (spec.measures || []).filter((m) => known.has(m.code) && (!m.denominator || known.has(m.denominator)) && !(m.optional && !OX.hasData(cat, m.code)));
    const required = [...OX.specCodes(Object.assign({}, spec, { measures: [] }))].filter((c) => !known.has(c));
    const reqMeasures = (spec.measures || []).filter((m) => !m.optional && !known.has(m.code));
    const ok = measures.length > 0 && required.length === 0 && reqMeasures.length === 0;
    const clean = Object.assign({}, spec, { measures: measures.map((m) => { const x = Object.assign({}, m); delete x.optional; return x; }) });
    const empty = ok && clean.measures.every((m) => !OX.hasData(cat, m.code));
    return { ok, spec: clean, missing, empty };
  };

  // ------------------------------------------------------------------ query with the virtual "area" group-by
  /** Runs a query. "area" is a portal-side group-by: ward where the record has one, otherwise its project site.
      It is sent as ward + site and merged back into one column. */
  OX.query = async function (spec, cat) {
    cat = cat || await OX.catalog();
    const gb = spec.group_by || [];
    const ai = gb.indexOf("area");
    const send = Object.assign({}, spec);
    ["date_from", "date_to"].forEach((k) => { if (!send[k]) delete send[k]; });
    if (send.cohort && !["all", "any", "none"].some((k) => (send.cohort[k] || []).length)) delete send.cohort;
    if (ai < 0) {
      const res = await api("/api/brain/query", { method: "POST", json: send });
      res.meta.spec = spec;
      return res;
    }
    // area = ward for records that have one (query 1), else project site (query 2: records without a ward)
    const rest = gb.filter((g) => g !== "area" && g !== "ward" && g !== "site");
    const f = send.filters || [];
    const q1 = Object.assign({}, send, { group_by: ["ward"].concat(rest), filters: f.concat([{ dimension: "ward", op: "exists" }]) });
    const q2 = Object.assign({}, send, { group_by: ["site"].concat(rest), filters: f.concat([{ dimension: "ward", op: "eq", value: null }]) });
    const [r1, r2] = await Promise.all([api("/api/brain/query", { method: "POST", json: q1 }), api("/api/brain/query", { method: "POST", json: q2 })]);
    const rows = [];
    r1.rows.forEach((r) => { const row = Object.assign({}, r, { area: "W:" + r.ward, area_label: r.ward_label || "Ward " + r.ward }); delete row.ward; delete row.ward_label; rows.push(row); });
    r2.rows.forEach((r) => { const row = Object.assign({}, r, { area: r.site == null ? null : "S:" + r.site, area_label: r.site == null ? null : siteLabel(cat, r.site) }); delete row.site; rows.push(row); });
    const keyOf = (g) => (typeof g === "string" ? g : (g.as || (g.bins ? g.code + ":bins" : g.code)));
    const meta = Object.assign({}, r1.meta, { group_by: gb.map(keyOf), notes: [...new Set((r1.meta.notes || []).concat(r2.meta.notes || []))],
      row_count: rows.length, truncated: r1.meta.truncated || r2.meta.truncated, spec });
    meta.suppression = Object.assign({}, r1.meta.suppression, { any_suppressed: r1.meta.suppression.any_suppressed || r2.meta.suppression.any_suppressed });
    return { rows, meta };
  };

  // ------------------------------------------------------------------ formatting
  function fmtNum(v, d) {
    if (v == null || Number.isNaN(v)) return "–";
    return Number(v).toLocaleString("en-IN", { maximumFractionDigits: d == null ? 1 : d, minimumFractionDigits: 0 });
  }
  OX.fmtNum = fmtNum;
  OX.fmtValue = function (m, v, suppressed) {
    if (suppressed) return "<5";
    if (v == null) return "–";
    if (m.agg === "share_true") return Math.round(v * 1000) / 10 + "%";
    if (m.agg === "rate") return fmtNum(v, 1);
    if (m.agg === "count" || m.agg === "count_entities") return fmtNum(v, 0);
    if (m.agg === "mean" || m.agg === "median") return fmtNum(v, 1) + (m.unit ? " " + m.unit : "");
    return fmtNum(v, 2) + (m.unit ? " " + m.unit : "");
  };
  OX.measureTitle = function (m) {
    const agg = m.agg === "share_true" ? "share" : m.agg === "count_entities" ? "number" : m.agg === "rate" ? "per " + fmtNum(m.per || 1000, 0) : m.agg;
    return m.label_en + " (" + agg + (m.op && !["true"].includes(m.op) ? " " + (OP_LABELS[m.op] || m.op) + " " + (m.value == null ? "" : m.value) : "") + ")";
  };
  OX.groupLabel = function (dim, row, cat) {
    const v = row[dim];
    if (v == null) return dim === "area" || dim === "ward" ? "No ward or site" : "Not recorded";
    if (dim === "ward") return row.ward_label || "Ward " + v;
    if (dim === "lsgi") return row.lsgi_label || "LSGI " + v;
    if (dim === "area") return row.area_label || String(v);
    if (dim === "site") return siteLabel(cat, v);
    if (dim === "sex") return SEX[v] || v;
    if (v === true) return "yes";
    if (v === false) return "no";
    return String(v);
  };
  OX.dimTitle = function (d, cat) {
    if (DIM_LABELS[d]) return DIM_LABELS[d];
    const code = String(d).replace(/:bins$/, ""), def = OX.codeDef(cat, code);
    return (def ? def.label_en : code) + (String(d).endsWith(":bins") ? " (band" + (def && def.unit ? ", " + def.unit : "") + ")" : " (latest)");
  };
  OX.isSup = (row, key) => (row.suppressed || []).includes(key);
  /** A total may be shown next to its parts only when no part of that measure is hidden (roles without names), so
      the hidden part cannot be worked out by subtraction. */
  OX.safeTotal = function (applies, rows, key, total) {
    if (total == null) return null;
    if (applies && rows.some((r) => OX.isSup(r, key))) return null;
    return total;
  };
  function sortRows(rows, dims) {
    const binLo = (s) => { const m = /^(<|>=)?(-?[\d.]+)/.exec(String(s)); if (!m) return NaN; return m[1] === "<" ? Number(m[2]) - 1e-9 : Number(m[2]); };
    return rows.slice().sort((a, b) => {
      for (const d of dims) {
        const x = a[d], y = b[d];
        if (x === y) continue;
        if (x == null) return 1;
        if (y == null) return -1;
        if (String(d).endsWith(":bins")) { const bx = binLo(x), by = binLo(y); if (bx !== by) return bx - by; }
        if (typeof x === "number" && typeof y === "number") return x - y;
        const ax = String(x), ay = String(y);
        const nx = /^[A-Z]:(\d+)$/.exec(ax), ny = /^[A-Z]:(\d+)$/.exec(ay);
        if (nx && ny && ax[0] === ay[0]) return Number(nx[1]) - Number(ny[1]);
        return ax < ay ? -1 : 1;
      }
      return 0;
    });
  }
  OX.sortRows = sortRows;

  // ------------------------------------------------------------------ CSV
  OX.toCSV = function (res, cat) {
    const dims = res.meta.group_by || [];
    const ms = res.meta.measures || [];
    const cell = (v) => { const s = v == null ? "" : String(v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    const head = [];
    dims.forEach((d) => { head.push(d); if (["ward", "lsgi", "area"].includes(d)) head.push(d + "_label"); });
    ms.forEach((m) => { head.push(m.key); head.push(m.key + ":n"); });
    const lines = [head.map(cell).join(",")];
    sortRows(res.rows, dims).forEach((r) => {
      const out = [];
      dims.forEach((d) => { out.push(r[d]); if (["ward", "lsgi", "area"].includes(d)) out.push(OX.groupLabel(d, r, cat)); });
      ms.forEach((m) => { const s = OX.isSup(r, m.key); out.push(s ? "<5" : r[m.key]); out.push(s ? "" : (r.n || {})[m.key]); });
      lines.push(out.map(cell).join(","));
    });
    lines.push("");
    lines.push(cell("# role: " + res.meta.role + "; generated " + res.meta.generated_at + "; " +
      (res.meta.suppression && res.meta.suppression.applies ? "cells describing 1-4 people/households shown as <5" : "no suppression for this role")));
    if (ms.some((m) => m.experimental)) lines.push(cell("# includes experimental model outputs: decision support only"));
    return lines.join("\n");
  };
  OX.download = function (name, text, type) {
    const url = URL.createObjectURL(new Blob([text], { type: type || "text/csv;charset=utf-8" }));
    const a = h("a", { href: url, download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };

  // ------------------------------------------------------------------ charts (inline SVG, no libraries)
  // Series slots: the first three categorical slots (validated all-pairs for light and dark); more series fold into
  // small multiples. Colours live in explorer.css (.ox-s0..s2), so dark mode swaps them in one place.
  let W = 640;           // set to the container's pixel width before each draw, so text is never scaled
  function niceMax(v) {
    if (!(v > 0)) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    const f = v / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  }
  const isShare = (m) => m.agg === "share_true";
  const axisFmt = (m, v) => (isShare(m) ? Math.round(v * 100) + "%" : fmtNum(v, Number.isInteger(v) ? 0 : 1));
  function truncate(s, n) { s = String(s); return s.length > n ? s.slice(0, n - 1) + "…" : s; }

  /** Horizontal bars: one bar per group, suppressed cells drawn as an outlined stub labelled "<5". */
  OX.barChart = function (items, m, opts) {
    opts = opts || {};
    if (!items.length) return `<p class="empty">No data for this selection.</p>`;
    const rowH = 26, L = Math.min(240, W * 0.42, 40 + Math.max(...items.map((i) => String(i.label).length)) * 6.4), R = 86, T = 8;
    const maxChars = Math.max(8, Math.floor((L - 12) / 6.6));
    const Hh = T + items.length * rowH + 24;
    const max = isShare(m) ? 1 : niceMax(Math.max(0, ...items.map((i) => (i.sup ? 0 : i.value || 0))));
    const X = (v) => L + (v / max) * (W - L - R);
    const ticks = [0, 0.5, 1].map((f) => f * max);
    let s = `<svg class="ox-chart" viewBox="0 0 ${W} ${Hh}" width="${W}" height="${Hh}" role="img" aria-label="${esc(opts.aria || OX.measureTitle(m))}">`;
    s += ticks.map((t) => `<line class="ox-grid" x1="${X(t)}" x2="${X(t)}" y1="${T}" y2="${Hh - 22}"></line><text class="ox-axis" x="${X(t)}" y="${Hh - 6}" text-anchor="middle">${esc(axisFmt(m, t))}</text>`).join("");
    items.forEach((it, i) => {
      const y = T + i * rowH;
      s += `<text class="ox-lab" x="${L - 8}" y="${y + rowH / 2 + 4}" text-anchor="end">${esc(truncate(it.label, maxChars))}<title>${esc(it.label)}</title></text>`;
      if (it.sup) {
        s += `<rect class="ox-supbar" x="${L}" y="${y + 5}" width="14" height="${rowH - 10}" rx="3"></rect><text class="ox-val" x="${L + 20}" y="${y + rowH / 2 + 4}">&lt;5 (hidden)</text>`;
      } else if (it.value == null) {
        s += `<text class="ox-val ox-muted" x="${L + 4}" y="${y + rowH / 2 + 4}">no data</text>`;
      } else {
        const w = Math.max(2, X(it.value) - L);
        s += `<g class="ox-mark"><rect class="ox-bar ${it.cls || "ox-s0"}" x="${L}" y="${y + 5}" width="${w.toFixed(1)}" height="${rowH - 10}" rx="4"><title>${esc(it.label + ": " + OX.fmtValue(m, it.value) + (it.n != null ? " (n = " + it.n + ")" : ""))}</title></rect>` +
          `<text class="ox-val" x="${(L + w + 6).toFixed(1)}" y="${y + rowH / 2 + 4}">${esc(OX.fmtValue(m, it.value))}</text></g>`;
      }
    });
    return s + `</svg>`;
  };

  /** Lines over time. series: [{name, cls, points:{x: value|null|"sup"}}]; band: {lo:{x:v}, hi:{x:v}};
      flags: {x: true} marks exceedances. One y-axis only. */
  OX.lineChart = function (xs, series, m, opts) {
    opts = opts || {};
    if (!xs.length) return `<p class="empty">No data for this selection.</p>`;
    const Hh = opts.height || 240, L = 46, R = 16, T = 12, B = 34;
    const vals = [];
    series.forEach((se) => xs.forEach((x) => { const v = se.points[x]; if (typeof v === "number") vals.push(v); }));
    if (opts.band) xs.forEach((x) => { [opts.band.lo[x], opts.band.hi[x]].forEach((v) => { if (typeof v === "number") vals.push(v); }); });
    const max = isShare(m) ? Math.max(0.1, niceMax(Math.max(0, ...vals))) : niceMax(Math.max(0, ...vals));
    const X = (i) => L + (xs.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (xs.length - 1));
    const Y = (v) => T + (1 - v / max) * (Hh - T - B);
    let s = `<svg class="ox-chart" viewBox="0 0 ${W} ${Hh}" width="${W}" height="${Hh}" role="img" aria-label="${esc(opts.aria || OX.measureTitle(m) + " over time")}">`;
    [0, 0.5, 1].forEach((f) => { const v = f * max; s += `<line class="ox-grid" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"></line><text class="ox-axis" x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${esc(axisFmt(m, v))}</text>`; });
    const step = Math.max(1, Math.ceil(xs.length / (opts.maxTicks || 8)));
    const lastTick = Math.floor((xs.length - 1) / step) * step;
    xs.forEach((x, i) => { if (i % step === 0 || (i === xs.length - 1 && i - lastTick >= Math.max(1, step * 0.6))) s += `<text class="ox-axis" x="${X(i)}" y="${Hh - 10}" text-anchor="middle">${esc(String(x).length === 10 ? String(x).slice(5) : x)}</text>`; });
    if (opts.band) {
      const pts = xs.map((x, i) => [i, opts.band.lo[x], opts.band.hi[x]]).filter((p) => typeof p[1] === "number" && typeof p[2] === "number");
      if (pts.length) {
        const d = pts.map((p, k) => (k ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[2]).toFixed(1)).join(" ") + " " +
          pts.slice().reverse().map((p) => "L" + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1)).join(" ") + " Z";
        s += `<path class="ox-band" d="${d}"><title>95% prediction interval</title></path>`;
      }
    }
    series.forEach((se) => {
      let d = "", pen = false;
      xs.forEach((x, i) => { const v = se.points[x]; if (typeof v !== "number") { pen = false; return; } d += (pen ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1) + " "; pen = true; });
      if (!se.pointsOnly) s += `<path class="ox-line ${se.cls}${se.dashed ? " ox-dash" : ""}" d="${d}"></path>`;
      xs.forEach((x, i) => {
        const v = se.points[x];
        if (v === "sup") s += `<text class="ox-axis" x="${X(i)}" y="${Hh - B - 4}" text-anchor="middle">&lt;5</text>`;
        if (typeof v !== "number") return;
        const flag = opts.flags && opts.flags[x] && se.flagged;
        s += `<circle class="ox-dot ${se.cls}${flag ? " ox-flag" : ""}" cx="${X(i).toFixed(1)}" cy="${Y(v).toFixed(1)}" r="${flag ? 6 : 4}"><title>${esc(se.name + " · " + x + ": " + OX.fmtValue(m, v) + (flag ? " · above the 95% interval" : ""))}</title></circle>`;
      });
    });
    s += `</svg>`;
    if (series.length > 1 || opts.band) {
      s += `<div class="ox-legend">` + series.map((se) => `<span><i class="ox-sw ${se.cls}${se.pointsOnly ? " ox-sw-dot" : ""}"></i>${esc(se.name)}</span>`).join("") +
        (opts.band ? `<span><i class="ox-sw ox-sw-band"></i>95% interval</span>` : "") +
        (opts.flags && Object.values(opts.flags).some(Boolean) ? `<span><i class="ox-sw ox-sw-flag"></i>Above the interval</span>` : "") + `</div>`;
    }
    return s;
  };

  /** One small line chart per group (e.g. per ward), shared y-scale so panels compare. */
  OX.smallMultiples = function (groups, xs, m) {
    if (!groups.length) return `<p class="empty">No data for this selection.</p>`;
    const all = [];
    groups.forEach((g) => xs.forEach((x) => { const v = g.points[x]; if (typeof v === "number") all.push(v); }));
    const max = isShare(m) ? 1 : niceMax(Math.max(0, ...all));
    const w = 200, hh = 90, L = 4, R = 4, T = 6, B = 6;
    const X = (i) => L + (xs.length === 1 ? (w - L - R) / 2 : (i * (w - L - R)) / (xs.length - 1));
    const Y = (v) => T + (1 - v / max) * (hh - T - B);
    return `<div class="ox-multiples">` + groups.map((g) => {
      let d = "", pen = false, last = null, sup = 0;
      xs.forEach((x, i) => { const v = g.points[x]; if (v === "sup") sup++; if (typeof v !== "number") { pen = false; return; } d += (pen ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1) + " "; pen = true; last = v; });
      return `<figure class="ox-mult"><figcaption title="${esc(g.label)}">${esc(truncate(g.label, 30))}</figcaption>
        <svg viewBox="0 0 ${w} ${hh}" role="img" aria-label="${esc(g.label + ": " + OX.measureTitle(m))}"><line class="ox-grid" x1="0" x2="${w}" y1="${Y(0)}" y2="${Y(0)}"></line><path class="ox-line ox-s0" d="${d}"></path>
        ${xs.map((x, i) => (typeof g.points[x] === "number" ? `<circle class="ox-dot ox-s0" cx="${X(i).toFixed(1)}" cy="${Y(g.points[x]).toFixed(1)}" r="3.5"><title>${esc(x + ": " + OX.fmtValue(m, g.points[x]))}</title></circle>` : "")).join("")}</svg>
        <p class="ox-mult-x"><span>${esc(xs[0] || "")}</span><span>${esc(xs[xs.length - 1] || "")}</span></p><p class="ox-mult-v">${last == null ? "–" : esc(OX.fmtValue(m, last))}${sup ? ` <span class="ox-muted">· ${sup} hidden (&lt;5)</span>` : ""}</p></figure>`;
    }).join("") + `</div><p class="ox-note">Same scale in every panel (0 to ${esc(axisFmt(m, max))}); the number is the latest period.</p>`;
  };

  // ------------------------------------------------------------------ result rendering (table + chart + notes)
  /** opts: {chart: auto|bar|line|multiples|table|tiles, measure: key, total: result with no group-by, csvName,
      band: {line, lo, hi, points, flag} (keys), showTable: true|false|"details"} */
  OX.renderResult = function (el, res, cat, opts) {
    opts = opts || {};
    el.replaceChildren();
    const ms = res.meta.measures || [];
    const dims = res.meta.group_by || [];
    const applies = !!(res.meta.suppression && res.meta.suppression.applies);
    let rows = sortRows(res.rows, dims);
    if (opts.order && dims.length) { const o = opts.order.map(String); const ix = (r) => { const i = o.indexOf(String(r[dims[0]])); return i < 0 ? 999 : i; }; rows = rows.slice().sort((a, b) => ix(a) - ix(b)); }
    const lab = (mm) => (opts.labels && opts.labels[mm.key]) || null;
    const badges = h("div", { class: "ox-badges" });
    if (ms.some((m) => m.experimental)) badges.append(h("span", { class: "ox-badge exp", title: "Model output: decision support only, not for public use" }, "experimental"));
    if (applies) badges.append(h("span", { class: "ox-badge sup", title: res.meta.suppression.rule }, "small cells hidden (<5)"));
    if (badges.childNodes.length) el.append(badges);
    if (!rows.length) { el.append(h("p", { class: "empty" }, "No data for this selection yet.")); return; }
    const mkey = opts.measure && ms.find((m) => m.key === opts.measure) ? opts.measure : ms[0].key;
    const m = ms.find((x) => x.key === mkey);
    const timeDim = dims.find((d) => TIME_DIMS.includes(d));
    const otherDims = dims.filter((d) => d !== timeDim);
    let kind = opts.chart || "auto";
    if (kind === "auto") {
      if (!dims.length) kind = "tiles";
      else if (opts.band) kind = "band";
      else if (timeDim && otherDims.length === 0) kind = "line";
      else if (timeDim && otherDims.length === 1) {
        const n = new Set(rows.map((r) => r[otherDims[0]])).size;
        kind = n <= 3 ? "line" : "multiples";
      } else kind = "bar";
    }
    const chart = h("div", { class: "ox-chartbox" });
    W = Math.max(300, Math.min(1100, Math.round((el.clientWidth || el.parentNode && el.parentNode.clientWidth || 640) - 2)));
    if (kind === "tiles") {
      chart.append(h("div", { class: "ox-tiles" }, ms.map((mm) => h("div", { class: "ox-tile" + (mm.experimental ? " exp" : "") },
        h("span", { class: "ox-tile-l" }, lab(mm) || (mm.op && mm.agg !== "share_true" ? OX.measureTitle(mm) : mm.label_en)), h("b", null, OX.fmtValue(mm, rows[0][mm.key], OX.isSup(rows[0], mm.key))),
        rows[0].n && rows[0].n[mm.key] != null ? h("span", { class: "ox-tile-n" }, "n = " + fmtNum(rows[0].n[mm.key], 0)) : null))));
    } else if (kind === "bar") {
      const items = rows.map((r) => ({ label: dims.map((d) => OX.groupLabel(d, r, cat)).join(" · "), value: r[mkey], sup: OX.isSup(r, mkey), n: (r.n || {})[mkey] }));
      chart.innerHTML = OX.barChart(items.slice(0, 60), m);
      if (items.length > 60) chart.append(h("p", { class: "ox-note" }, "Chart shows the first 60 groups; the table and CSV have all."));
    } else if (kind === "line" || kind === "multiples" || kind === "band") {
      const xs = [...new Set(rows.map((r) => r[timeDim]).filter((x) => x != null))].sort();
      if (kind === "band" && opts.band) {
        const pick = (key) => { const o = {}; rows.forEach((r) => { if (r[timeDim] != null) o[r[timeDim]] = OX.isSup(r, key) ? "sup" : r[key]; }); return o; };
        const flags = {};
        if (opts.band.flag) rows.forEach((r) => { if (r[opts.band.flag] > 0) flags[r[timeDim]] = true; });
        const bm = ms.find((x) => x.key === opts.band.line) || m;
        chart.innerHTML = OX.lineChart(xs, [
          { name: (ms.find((x) => x.key === opts.band.line) || {}).label_en || "Expected", cls: "ox-s0", dashed: true, points: pick(opts.band.line) },
          { name: (ms.find((x) => x.key === opts.band.points) || {}).label_en || "Observed", cls: "ox-s1", pointsOnly: true, flagged: true, points: pick(opts.band.points) },
        ], bm, { band: { lo: pick(opts.band.lo), hi: pick(opts.band.hi) }, flags });
      } else if (kind === "line") {
        let series;
        if (otherDims.length) {
          const keys = [...new Set(rows.map((r) => r[otherDims[0]]))].slice(0, 3);
          series = keys.map((k, i) => { const pts = {}; rows.filter((r) => r[otherDims[0]] === k).forEach((r) => { pts[r[timeDim]] = OX.isSup(r, mkey) ? "sup" : r[mkey]; });
            return { name: OX.groupLabel(otherDims[0], rows.find((r) => r[otherDims[0]] === k), cat), cls: "ox-s" + i, points: pts }; });
        } else {
          const plotted = ms.filter((x) => x.unit === m.unit && x.agg === m.agg).slice(0, 3);
          series = plotted.map((mm, i) => { const pts = {}; rows.forEach((r) => { pts[r[timeDim]] = OX.isSup(r, mm.key) ? "sup" : r[mm.key]; }); return { name: mm.label_en, cls: "ox-s" + i, points: pts }; });
        }
        chart.innerHTML = OX.lineChart(xs, series, m);
      } else {
        const gd = otherDims[0];
        const keys = [...new Set(rows.map((r) => r[gd]))];
        const groups = keys.map((k) => { const pts = {}; rows.filter((r) => r[gd] === k).forEach((r) => { pts[r[timeDim]] = OX.isSup(r, mkey) ? "sup" : r[mkey]; });
          return { label: OX.groupLabel(gd, rows.find((r) => r[gd] === k), cat), points: pts }; });
        chart.innerHTML = OX.smallMultiples(groups.slice(0, 24), xs, m);
      }
    }
    if (kind === "bar" || kind === "multiples" || (kind === "line" && otherDims.length)) chart.prepend(h("p", { class: "ox-cap" }, "Chart: " + (lab(m) || OX.measureTitle(m))));
    if (kind !== "table") el.append(chart);

    // table
    const total = opts.total && opts.total.rows && opts.total.rows[0];
    const table = h("table", { class: "ox-table" });
    const thead = h("tr", null, dims.map((d) => h("th", { scope: "col" }, OX.dimTitle(d, cat))),
      ms.map((mm) => h("th", { scope: "col", class: "n" }, lab(mm) || OX.measureTitle(mm), mm.experimental ? h("span", { class: "ox-badge exp sm" }, "exp") : null)));
    table.append(h("thead", null, thead));
    const tb = h("tbody");
    rows.forEach((r) => tb.append(h("tr", null, dims.map((d) => h("td", null, OX.groupLabel(d, r, cat))),
      ms.map((mm) => { const sp = OX.isSup(r, mm.key); const n = (r.n || {})[mm.key];
        return h("td", { class: "n" + (sp ? " ox-sup" : ""), title: sp ? "Hidden: describes 1-4 people or households" : n != null ? "n = " + n : null }, OX.fmtValue(mm, r[mm.key], sp)); }))));
    if (total && dims.length === 1) {
      const cells = ms.map((mm) => { const t = OX.safeTotal(applies, rows, mm.key, total[mm.key]); return h("td", { class: "n", title: t == null && total[mm.key] != null ? "Total hidden because a part is hidden" : null }, t == null ? "–" : OX.fmtValue(mm, t, OX.isSup(total, mm.key))); });
      tb.append(h("tr", { class: "ox-total" }, h("td", null, "All"), cells));
    }
    table.append(tb);
    const wrap = h("div", { class: "ox-tablewrap", tabindex: "0", role: "region", "aria-label": "Result table" }, table);
    if (opts.showTable === false && kind !== "table") { /* chart only */ }
    else if (opts.showTable === "details" && kind !== "table") el.append(h("details", { class: "ox-details" }, h("summary", null, "Table (" + rows.length + " rows)"), wrap));
    else el.append(wrap);

    const notes = (res.meta.notes || []).slice();
    if (res.meta.truncated) notes.push("Only the first 5,000 rows are shown.");
    if (applies && rows.some((r) => (r.suppressed || []).length)) notes.push("<5 = a cell describing 1-4 people or households is hidden; totals are left out where a part is hidden.");
    notes.forEach((n) => el.append(h("p", { class: "ox-note" }, n)));
    if (opts.csvName !== false) {
      el.append(h("div", { class: "ox-acts" }, h("button", { type: "button", class: "btn small", onclick: () => OX.download((opts.csvName || "brain-query") + ".csv", OX.toCSV(res, cat)) }, "Download CSV")));
    }
  };

  // ------------------------------------------------------------------ preset panel helper
  /** Renders one preset into `el`: checks the catalog, runs the query, draws the result.
      preset: {title, spec, chart, measure, band, total (bool), note, csvName, showTable} */
  OX.runPreset = async function (el, preset, cat) {
    el.replaceChildren(h("p", { class: "ox-muted" }, "Loading…"));
    const ad = OX.adapt(cat, preset.spec);
    if (!ad.ok) {
      el.replaceChildren(h("p", { class: "empty" }, "Not available for your role, or these observations are not collected yet" +
        (ad.missing.length ? " (" + ad.missing.join(", ") + ")" : "") + "."));
      return null;
    }
    if (ad.empty) { el.replaceChildren(h("p", { class: "empty" }, "No data collected yet for this view.")); return null; }
    try {
      const res = await OX.query(ad.spec, cat);
      let total = null;
      if (preset.total && (ad.spec.group_by || []).length === 1) total = await OX.query(Object.assign({}, ad.spec, { group_by: [] }), cat);
      OX.renderResult(el, res, cat, { chart: preset.chart, measure: preset.measure, order: preset.order, labels: preset.labels, band: preset.band, total, csvName: preset.csvName || preset.id, showTable: preset.showTable == null ? "details" : preset.showTable });
      if (preset.note) el.append(h("p", { class: "ox-note" }, preset.note));
      return res;
    } catch (e) {
      el.replaceChildren(h("p", { class: "error" }, e.message));
      return null;
    }
  };

  // ------------------------------------------------------------------ the explorer
  const BLANK = () => ({ measures: [], group_by: ["area"], filters: [], date_from: "", date_to: "", cohort: { entity_type: "household", all: [], any: [], none: [] }, chart: "auto", measure: "" });
  OX.encodeState = (st) => encodeURIComponent(JSON.stringify(st));
  OX.decodeState = (s) => { try { const o = JSON.parse(decodeURIComponent(s)); return Object.assign(BLANK(), o); } catch (e) { return null; } };

  function codeSelect(cat, value, onchange, filter, label) {
    const id = nextId("code");
    const byMod = {};
    (cat.codes || []).filter(filter || (() => true)).forEach((c) => { (byMod[c.module] = byMod[c.module] || []).push(c); });
    const modLabel = {}; (cat.modules || []).forEach((m) => { modLabel[m.name] = m.label_en; });
    const sel = h("select", { id, onchange: (e) => onchange(e.target.value) }, h("option", { value: "" }, "— choose —"),
      Object.keys(byMod).sort().map((mod) => h("optgroup", { label: modLabel[mod] || mod },
        byMod[mod].map((c) => h("option", { value: c.code, selected: c.code === value }, c.label_en + (c.experimental ? " (experimental)" : "") + (c.stats && c.stats.rows ? "" : " — no data yet"))))));
    return h("label", { class: "ox-f", for: id }, h("span", null, label || "Observation"), sel);
  }
  function selectL(label, options, value, onchange, cls) {
    const id = nextId("sel");
    return h("label", { class: "ox-f " + (cls || ""), for: id }, h("span", null, label),
      h("select", { id, onchange: (e) => onchange(e.target.value) }, options.map(([v, l]) => h("option", { value: v, selected: String(v) === String(value) }, l))));
  }
  function inputL(label, value, onchange, attrs) {
    const id = nextId("in");
    return h("label", { class: "ox-f", for: id }, h("span", null, label), h("input", Object.assign({ id, value: value == null ? "" : value, onchange: (e) => onchange(e.target.value) }, attrs || {})));
  }
  function opsFor(d) {
    if (!d) return ["eq"];
    if (d.type === "bool") return ["true", "false", "exists"];
    if (d.type === "num") return ["between", "ge", "le", "gt", "lt", "eq", "exists"];
    return ["eq", "ne", "in", "nin", "exists"];
  }
  /** Min / max sliders for a numeric code, ranges from the catalog's stats. */
  function rangeSliders(d, value, onchange) {
    const lo = d.stats && d.stats.min != null ? d.stats.min : null, hi = d.stats && d.stats.max != null ? d.stats.max : null;
    if (lo == null || hi == null || hi <= lo) return inputL("Values (min,max)", Array.isArray(value) ? value.join(",") : value, (v) => onchange(v.split(",").map(Number)), { inputmode: "decimal" });
    const step = (hi - lo) > 50 ? 1 : (hi - lo) > 5 ? 0.5 : 0.1;
    const cur = Array.isArray(value) && value.length === 2 ? value : [lo, hi];
    const out = h("output", null, fmtNum(cur[0]) + " – " + fmtNum(cur[1]) + (d.unit ? " " + d.unit : ""));
    const a = h("input", { type: "range", min: lo, max: hi, step, value: cur[0], "aria-label": "Minimum " + d.label_en });
    const b = h("input", { type: "range", min: lo, max: hi, step, value: cur[1], "aria-label": "Maximum " + d.label_en });
    const upd = (fire) => { let x = Number(a.value), y = Number(b.value); if (x > y) [x, y] = [y, x]; out.textContent = fmtNum(x) + " – " + fmtNum(y) + (d.unit ? " " + d.unit : ""); if (fire) onchange([x, y]); };
    a.addEventListener("input", () => upd(false)); b.addEventListener("input", () => upd(false));
    a.addEventListener("change", () => upd(true)); b.addEventListener("change", () => upd(true));
    return h("div", { class: "ox-range" }, h("span", { class: "ox-range-l" }, "Range ", out), a, b);
  }
  function valueEditor(cat, d, op, value, onchange) {
    if (!d || ["true", "false", "exists"].includes(op)) return null;
    if (d.type === "num" && op === "between") return rangeSliders(d, value, onchange);
    if (d.type === "num") return inputL("Value" + (d.unit ? " (" + d.unit + ")" : ""), value, (v) => onchange(v === "" ? null : Number(v)), { inputmode: "decimal", type: "number", step: "any" });
    if ((d.allowed || []).length && (op === "eq" || op === "ne")) return selectL("Value", [["", "—"]].concat(d.allowed.map((a) => [a, a])), value, onchange);
    return inputL(op === "in" || op === "nin" ? "Values (comma separated)" : "Value", Array.isArray(value) ? value.join(",") : value,
      (v) => onchange(op === "in" || op === "nin" ? v.split(",").map((x) => x.trim()).filter(Boolean) : v));
  }
  function dimValueEditor(cat, dim, op, value, onchange) {
    if (op === "exists") return null;
    const dd = cat.dimensions || {};
    let opts = null;
    if (dim === "ward") opts = (dd.ward || []).map((w) => [w.id, w.label]);
    if (dim === "lsgi") opts = (dd.lsgi || []).map((w) => [w.id, w.label]);
    if (dim === "site") opts = (dd.site || []).map((w) => [w.code, w.label]);
    if (dim === "age_band") opts = (dd.age_band || []).map((a) => [a, a]);
    if (dim === "sex") opts = (dd.sex || []).map((s) => [s, SEX[s] || s]);
    if (opts && (op === "in" || op === "nin")) {
      const id = nextId("ms");
      const cur = new Set((Array.isArray(value) ? value : []).map(String));
      const sel = h("select", { id, multiple: true, size: Math.min(6, opts.length), onchange: (e) => onchange([...e.target.selectedOptions].map((o) => o.value)) },
        opts.map(([v, l]) => h("option", { value: v, selected: cur.has(String(v)) }, l)));
      return h("label", { class: "ox-f", for: id }, h("span", null, "Values (Ctrl/⌘ for several)"), sel);
    }
    if (opts) return selectL("Value", [["", "—"]].concat(opts), value, onchange);
    return inputL(dim === "month" ? "Value (YYYY-MM)" : dim === "week" ? "Value (Monday, YYYY-MM-DD)" : "Value", value, onchange);
  }

  /** The explorer UI. opts: {title, state, hashKey ("x"; false = no hash), csvName, onState} */
  OX.Explorer = function (root, cat, opts) {
    opts = opts || {};
    const hashKey = opts.hashKey === undefined ? "x" : opts.hashKey;
    let st = BLANK();
    if (hashKey) {
      const m = new RegExp("(?:^|[#&])" + hashKey + "=([^&]+)").exec(location.hash);
      const dec = m && OX.decodeState(m[1]);
      if (dec) st = dec;
    }
    if (!st.measures.length && opts.state) st = Object.assign(BLANK(), JSON.parse(JSON.stringify(opts.state)));
    if (!st.measures.length) {
      const first = (cat.codes || []).find((c) => c.stats && c.stats.rows && c.type === "bool") || (cat.codes || [])[0];
      if (first) st.measures = [{ code: first.code, agg: OX.suggestAgg(first) }];
    }
    const form = h("div", { class: "ox-form" });
    const out = h("div", { class: "ox-out", "aria-live": "polite" });
    const linkMsg = h("span", { class: "ox-muted", role: "status" });
    root.replaceChildren(h("div", { class: "ox" }, form, out));
    const allDates = (cat.codes || []).map((c) => c.stats || {}).filter((s) => s.first);
    const dmin = allDates.length ? allDates.map((s) => String(s.first).slice(0, 10)).sort()[0] : null;
    const dmax = allDates.length ? allDates.map((s) => String(s.last).slice(0, 10)).sort().slice(-1)[0] : null;

    function spec() {
      const s = { measures: st.measures.filter((m) => m.code).map((m) => {
        const x = { code: m.code, agg: m.agg || "count" };
        if (m.op) { x.op = m.op; if (m.value !== undefined && m.value !== "" && m.value !== null) x.value = m.value; }
        if (m.latest) x.latest_per_entity = true;
        return x; }),
        group_by: st.group_by.filter(Boolean).map((g) => (typeof g === "object" ? (g.bins && g.bins.length ? { code: g.code, bins: g.bins } : { code: g.code }) : g)).filter((g) => typeof g === "string" || g.code),
        filters: st.filters.filter((f) => (f.code || f.dimension) && f.op).map((f) => { const x = f.code ? { code: f.code, op: f.op } : { dimension: f.dimension, op: f.op }; if (f.value !== undefined && f.value !== "" && f.value !== null) x.value = f.value; if (f.days) x.days = Number(f.days); return x; }),
        date_from: st.date_from || null, date_to: st.date_to || null };
      const c = st.cohort || {};
      const conds = (list) => (list || []).filter((x) => x.code && x.op).map((x) => { const y = { code: x.code, op: x.op }; if (x.value !== undefined && x.value !== "" && x.value !== null) y.value = x.value; if (x.days) y.days = Number(x.days); return y; });
      const co = { entity_type: c.entity_type || "household", all: conds(c.all), any: conds(c.any), none: conds(c.none) };
      if (co.all.length || co.any.length || co.none.length) s.cohort = co;
      return s;
    }
    function saveHash() {
      if (!hashKey) return;
      const enc = OX.encodeState(st);
      const parts = location.hash.replace(/^#/, "").split("&").filter((p) => p && !p.startsWith(hashKey + "="));
      parts.push(hashKey + "=" + enc);
      history.replaceState(null, "", "#" + parts.join("&"));
      if (opts.onState) opts.onState(st);
    }

    function drawForm() {
      form.replaceChildren();
      // measures
      const mBox = h("fieldset", { class: "ox-fs" }, h("legend", null, "Measures"));
      st.measures.forEach((m, i) => {
        const d = OX.codeDef(cat, m.code);
        const aggs = d ? d.aggs : ["count"];
        const row = h("div", { class: "ox-row" },
          codeSelect(cat, m.code, (v) => { m.code = v; const nd = OX.codeDef(cat, v); m.agg = OX.suggestAgg(nd); m.op = ""; m.value = null; drawForm(); }),
          selectL("Aggregation", aggs.map((a) => [a, (AGG_LABELS[a] || a) + (d && a === OX.suggestAgg(d) ? " (suggested)" : "")]), m.agg, (v) => { m.agg = v; drawForm(); }),
          d && d.type !== "bool" && ["share_true", "rate", "count", "count_entities"].includes(m.agg)
            ? selectL("Condition", [["", "any value"]].concat(opsFor(d).map((o) => [o, OP_LABELS[o] || o])), m.op || "", (v) => { m.op = v; m.value = null; drawForm(); }) : null,
          m.op ? valueEditor(cat, d, m.op, m.value, (v) => { m.value = v; }) : null,
          d && d.temporal !== false ? h("label", { class: "ox-check" }, h("input", { type: "checkbox", checked: !!m.latest, onchange: (e) => { m.latest = e.target.checked; } }), "Latest per household / person") : null,
          d && d.experimental ? h("span", { class: "ox-badge exp" }, "experimental") : null,
          st.measures.length > 1 ? h("button", { type: "button", class: "btn small", "aria-label": "Remove measure " + (i + 1), onclick: () => { st.measures.splice(i, 1); drawForm(); } }, "Remove") : null);
        mBox.append(row);
      });
      if (st.measures.length < 6) mBox.append(h("button", { type: "button", class: "btn small", onclick: () => { st.measures.push({ code: "", agg: "count" }); drawForm(); } }, "+ Add measure"));

      // group by
      const gBox = h("fieldset", { class: "ox-fs" }, h("legend", null, "Group by"));
      const numCodes = (c) => c.type === "num" && c.stats && c.stats.rows;
      const catCodes = (c) => (c.type === "text" || c.type === "bool") && c.stats && c.stats.rows;
      st.group_by.forEach((g, i) => {
        const isCode = g && typeof g === "object";
        const mode = !isCode ? g : g.bins ? "_bins" : "_code";
        const row = h("div", { class: "ox-row" },
          selectL("Dimension " + (i + 1), [["", "—"]].concat(GROUP_DIMS.map((dd) => [dd, DIM_LABELS[dd]])).concat([["_bins", "Bands of a number (e.g. TDS)…"], ["_code", "Value of another observation…"]]), mode,
            (v) => { st.group_by[i] = v === "_bins" ? { code: "", bins: [] } : v === "_code" ? { code: "" } : v; drawForm(); }));
        if (isCode && mode === "_bins") {
          row.append(codeSelect(cat, g.code, (v) => { g.code = v; const d = OX.codeDef(cat, v); g.bins = suggestBins(d); drawForm(); }, numCodes, "Number"));
          row.append(inputL("Band edges (comma separated)", (g.bins || []).join(","), (v) => { g.bins = v.split(",").map((x) => Number(x.trim())).filter((x) => !Number.isNaN(x)); }, { inputmode: "decimal" }));
        } else if (isCode) {
          row.append(codeSelect(cat, g.code, (v) => { g.code = v; }, catCodes, "Observation"));
        }
        row.append(h("button", { type: "button", class: "btn small", "aria-label": "Remove dimension " + (i + 1), onclick: () => { st.group_by.splice(i, 1); drawForm(); } }, "Remove"));
        gBox.append(row);
      });
      if (st.group_by.length < 3) gBox.append(h("button", { type: "button", class: "btn small", onclick: () => { st.group_by.push(""); drawForm(); } }, "+ Add dimension"));

      // filters
      const fBox = h("fieldset", { class: "ox-fs" }, h("legend", null, "Filters"));
      st.filters.forEach((f, i) => {
        const isCode = f.kind === "code" || (!!f.code && f.kind !== "dimension");
        const row = h("div", { class: "ox-row" },
          selectL("Filter on", [["dimension", "A dimension (ward, age band…)"], ["code", "An observation"]], isCode ? "code" : "dimension", (v) => { st.filters[i] = { kind: v, op: v === "dimension" ? "eq" : "" }; drawForm(); }));
        if (isCode) {
          const d = OX.codeDef(cat, f.code);
          row.append(codeSelect(cat, f.code, (v) => { f.code = v; f.kind = "code"; const nd = OX.codeDef(cat, v); f.op = opsFor(nd)[0]; f.value = null; drawForm(); }));
          if (d) row.append(selectL("Condition", opsFor(d).map((o) => [o, OP_LABELS[o] || o]), f.op, (v) => { f.op = v; f.value = null; drawForm(); }));
          if (d) row.append(valueEditor(cat, d, f.op, f.value, (v) => { f.value = v; }));
          if (d && d.temporal !== false) row.append(inputL("Within days (optional)", f.days || "", (v) => { f.days = v ? Number(v) : null; }, { type: "number", min: "1", inputmode: "numeric", class: "ox-short" }));
        } else {
          row.append(selectL("Dimension", FILTER_DIMS.map((dd) => [dd, DIM_LABELS[dd]]), f.dimension || "", (v) => { f.dimension = v; f.kind = "dimension"; f.value = null; drawForm(); }));
          row.append(selectL("Condition", ["eq", "ne", "in", "nin", "ge", "le", "exists"].map((o) => [o, OP_LABELS[o]]), f.op || "eq", (v) => { f.op = v; f.value = null; drawForm(); }));
          if (f.dimension) row.append(dimValueEditor(cat, f.dimension, f.op || "eq", f.value, (v) => { f.value = v; }));
        }
        row.append(h("button", { type: "button", class: "btn small", "aria-label": "Remove filter " + (i + 1), onclick: () => { st.filters.splice(i, 1); drawForm(); } }, "Remove"));
        fBox.append(row);
      });
      fBox.append(h("button", { type: "button", class: "btn small", onclick: () => { st.filters.push({ kind: "dimension", dimension: "", op: "eq" }); drawForm(); } }, "+ Add filter"));

      // date range: inputs + slider over the catalog's date span
      const dBox = h("fieldset", { class: "ox-fs" }, h("legend", null, "Date range"));
      const fromIn = h("input", { type: "date", id: nextId("df"), value: st.date_from || "", min: dmin, max: dmax, onchange: (e) => { st.date_from = e.target.value; syncSlider(); } });
      const toIn = h("input", { type: "date", id: nextId("dt"), value: st.date_to || "", min: dmin, max: dmax, onchange: (e) => { st.date_to = e.target.value; syncSlider(); } });
      dBox.append(h("div", { class: "ox-row" }, h("label", { class: "ox-f", for: fromIn.id }, h("span", null, "From"), fromIn), h("label", { class: "ox-f", for: toIn.id }, h("span", null, "To"), toIn),
        h("button", { type: "button", class: "btn small", onclick: () => { st.date_from = ""; st.date_to = ""; drawForm(); } }, "All dates")));
      let syncSlider = () => {};
      if (dmin && dmax && dmin < dmax) {
        const day = (s) => Math.round(new Date(s + "T00:00:00Z").getTime() / 864e5);
        const iso = (n) => new Date(n * 864e5).toISOString().slice(0, 10);
        const a = h("input", { type: "range", min: day(dmin), max: day(dmax), step: 1, value: day(st.date_from || dmin), "aria-label": "Start date" });
        const b = h("input", { type: "range", min: day(dmin), max: day(dmax), step: 1, value: day(st.date_to || dmax), "aria-label": "End date" });
        const upd = () => { let x = Number(a.value), y = Number(b.value); if (x > y) [x, y] = [y, x]; st.date_from = iso(x) === dmin ? "" : iso(x); st.date_to = iso(y) === dmax ? "" : iso(y); fromIn.value = st.date_from; toIn.value = st.date_to; };
        a.addEventListener("input", upd); b.addEventListener("input", upd);
        syncSlider = () => { a.value = day(st.date_from || dmin); b.value = day(st.date_to || dmax); };
        dBox.append(h("div", { class: "ox-range" }, h("span", { class: "ox-range-l" }, "Data from " + dmin + " to " + dmax), a, b));
      }

      // cohort
      const c = st.cohort;
      const cBox = h("fieldset", { class: "ox-fs" }, h("legend", null, "Cohort (optional)"),
        h("p", { class: "ox-note" }, "Keep only records whose household or person meets these conditions, e.g. households with unsafe water AND a member with diarrhoea in the last 14 days."),
        h("div", { class: "ox-row" }, selectL("Combine at the level of", [["household", "Household"], ["person", "Person"], ["ward", "Ward"]], c.entity_type, (v) => { c.entity_type = v; })));
      [["all", "All of (AND)"], ["any", "Any of (OR)"], ["none", "None of (NOT)"]].forEach(([k, label]) => {
        const box = h("div", { class: "ox-cohort" }, h("p", { class: "ox-cl" }, label));
        (c[k] || []).forEach((x, i) => {
          const d = OX.codeDef(cat, x.code);
          box.append(h("div", { class: "ox-row" },
            codeSelect(cat, x.code, (v) => { x.code = v; const nd = OX.codeDef(cat, v); x.op = opsFor(nd)[0]; x.value = null; drawForm(); }),
            d ? selectL("Condition", opsFor(d).map((o) => [o, OP_LABELS[o] || o]), x.op, (v) => { x.op = v; x.value = null; drawForm(); }) : null,
            d ? valueEditor(cat, d, x.op, x.value, (v) => { x.value = v; }) : null,
            d && d.temporal !== false ? inputL("Within days", x.days || "", (v) => { x.days = v ? Number(v) : null; }, { type: "number", min: "1", inputmode: "numeric", class: "ox-short" }) : null,
            h("button", { type: "button", class: "btn small", "aria-label": "Remove condition", onclick: () => { c[k].splice(i, 1); drawForm(); } }, "Remove")));
        });
        box.append(h("button", { type: "button", class: "btn small", onclick: () => { (c[k] = c[k] || []).push({ code: "", op: "" }); drawForm(); } }, "+ Condition"));
        cBox.append(box);
      });

      // output options
      const oBox = h("div", { class: "ox-row ox-run" },
        selectL("Chart", [["auto", "Automatic"], ["bar", "Bars"], ["line", "Line over time"], ["multiples", "Small multiples by area"], ["table", "Table only"]], st.chart, (v) => { st.chart = v; }),
        st.measures.length > 1 ? selectL("Chart measure", st.measures.map((m, i) => [i, (OX.codeDef(cat, m.code) || {}).label_en || m.code]), st.measure || 0, (v) => { st.measure = v; }) : null,
        h("button", { type: "button", class: "btn primary", onclick: () => run(true) }, "Run"),
        h("button", { type: "button", class: "btn", onclick: copyLink }, "Copy link to this view"),
        h("button", { type: "button", class: "btn", onclick: () => { st = BLANK(); st.measures = [{ code: "", agg: "count" }]; drawForm(); out.replaceChildren(); } }, "Reset"),
        linkMsg);
      form.append(mBox, gBox, fBox, dBox, h("details", { class: "ox-details", open: (c.all || []).length + (c.any || []).length + (c.none || []).length > 0 }, h("summary", null, "Cohort builder (all / any / none)"), cBox), oBox);
    }
    function suggestBins(d) {
      if (!d || !d.stats || d.stats.min == null || d.stats.max == null) return [];
      const lo = d.stats.min, hi = d.stats.max, span = hi - lo;
      if (span <= 0) return [lo];
      const p = Math.pow(10, Math.floor(Math.log10(span / 3)));
      const step = Math.ceil(span / 3 / p) * p;
      const first = Math.ceil(lo / step) * step;
      return [first, first + step].filter((x) => x > lo && x < hi);
    }
    async function copyLink() {
      saveHash();
      try { await navigator.clipboard.writeText(location.href); linkMsg.textContent = "Link copied."; }
      catch (e) { linkMsg.textContent = "Link is in the address bar."; }
    }
    async function run(user) {
      const s = spec();
      if (!s.measures.length) { out.replaceChildren(h("p", { class: "error" }, "Choose at least one measure.")); return; }
      if (user !== false) saveHash();
      out.replaceChildren(h("p", { class: "ox-muted" }, "Running…"));
      try {
        const res = await OX.query(s, cat);
        let total = null;
        if (s.group_by.length === 1) total = await OX.query(Object.assign({}, s, { group_by: [] }), cat);
        const mk = res.meta.measures[Number(st.measure) || 0];
        OX.renderResult(out, res, cat, { chart: st.chart, measure: mk && mk.key, total, csvName: opts.csvName || "brain-explorer" });
      } catch (e) { out.replaceChildren(h("p", { class: "error" }, e.message)); }
    }
    drawForm();
    if (st.measures.some((m) => m.code)) run(false);
    return {
      setState(ns) { st = Object.assign(BLANK(), JSON.parse(JSON.stringify(ns))); drawForm(); run(); root.scrollIntoView({ behavior: "smooth", block: "start" }); },
      getSpec: spec, run,
    };
  };

  /** Preset spec → explorer state (so a preset can open in the explorer). */
  OX.specToState = function (spec, extra) {
    return Object.assign(BLANK(), {
      measures: (spec.measures || []).map((m) => ({ code: m.code, agg: m.agg, op: m.op || "", value: m.value, latest: !!m.latest_per_entity })),
      group_by: (spec.group_by || []).slice(), filters: (spec.filters || []).map((f) => Object.assign({ kind: f.code ? "code" : "dimension" }, f)),
      date_from: spec.date_from || "", date_to: spec.date_to || "",
      cohort: Object.assign({ entity_type: "household", all: [], any: [], none: [] }, spec.cohort || {}),
    }, extra || {});
  };

  window.ObsExplorer = OX;
})();
