/* Shared page kit for the Wave 1 One Health pages (design brief "one template, many modules").
   Page layout: top bar -> global filters -> headline sentence -> metric cards -> map + trend -> table.
   No external libraries (CSP is script-src 'self'). Load after /static/auth.js:
     <link rel="stylesheet" href="/static/oh/tokens.css">
     <script src="/static/auth.js"></script><script src="/static/oh/oh.js"></script><script src="/static/oh_x.js"></script>
   Usage:  OH.boot({title:"...", title_ml:"...", pillar:"animal", onReady: function(me){ ... }}) */
(function () {
  "use strict";
  var KEY = "obs_token";
  var lang = (function () { try { return localStorage.getItem("obs_lang") || "en"; } catch (e) { return "en"; } })();

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]; }); }
  function tok() { try { return sessionStorage.getItem(KEY); } catch (e) { return null; } }

  function api(path, opts) {
    opts = opts || {};
    var h = Object.assign({}, opts.headers || {});
    var t = tok(); if (t) h.Authorization = "Bearer " + t;
    var init = { method: opts.method || "GET", headers: h };
    if (opts.body !== undefined) {
      if (opts.body instanceof FormData) init.body = opts.body;
      else { h["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
    }
    return fetch(path, init).then(function (r) {
      var ct = r.headers.get("content-type") || "";
      var p = ct.indexOf("json") >= 0 ? r.json() : r.text();
      return p.then(function (b) { if (!r.ok) { var e = new Error((b && b.detail) || ("HTTP " + r.status)); e.status = r.status; throw e; } return b; });
    });
  }

  /* Global filters (place, date range, pillar, risk) live in the URL so a shared link opens the same view. */
  function filters() {
    var q = new URLSearchParams(location.search);
    return { ward: q.get("ward") || "", site: q.get("site") || "", range: q.get("range") || "28",
             pillar: q.get("pillar") || "", risk: q.get("risk") || "" };
  }
  function setFilter(k, v) {
    var q = new URLSearchParams(location.search); if (v) q.set(k, v); else q.delete(k);
    history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : ""));
  }
  function query(extra) {
    var f = filters(), q = new URLSearchParams();
    ["ward", "site", "pillar", "risk"].forEach(function (k) { if (f[k]) q.set(k, f[k]); });
    q.set("days", f.range);
    Object.keys(extra || {}).forEach(function (k) { if (extra[k] !== "" && extra[k] != null) q.set(k, extra[k]); });
    return q.toString();
  }

  /* The second language comes from the deployment profile (languages.field; "ml" for kerala-coastal). Records keep
     it in their *_ml fields whatever the language is. */
  var FIELD = "ml", NATIVE = "മലയാളം", PROFILE = null;
  function t(en, ml) { return lang === FIELD && ml ? ml : en; }
  function bi(en, ml) { return esc(en) + (ml ? '<span class="oh-ml">' + esc(ml) + "</span>" : ""); }
  function risk(level) { level = level || "normal"; return '<span class="oh-risk ' + esc(level) + '">' + esc(level.charAt(0).toUpperCase() + level.slice(1)) + "</span>"; }
  function badge(status) {
    var L = {live:"Live", pilot:"Pilot", wave1:"In build · Wave 1", wave2:"Wave 2", wave3:"Wave 3", tbc:"To be confirmed"};
    return '<span class="oh-badge ' + esc(status) + '">' + esc(L[status] || status) + "</span>";
  }

  function headline(el, text, pillar) { el.className = "oh-headline " + (pillar || ""); el.textContent = text; }

  /* cards: [{label, label_ml, value, sub}] ; value null -> "<5" (suppressed) */
  function cards(el, list) {
    el.className = "oh-cards";
    el.innerHTML = list.map(function (c) {
      var v = c.value === null ? "&lt;5" : esc(c.value);
      return '<div class="oh-card"><div class="v">' + v + '</div><div class="l">' + bi(c.label, c.label_ml) + "</div>" +
        (c.sub ? '<div class="s">' + esc(c.sub) + "</div>" : "") + "</div>";
    }).join("");
  }

  /* table(el, columns [{key,label,fmt?}], rows, {csv:"name.csv"}) - with a CSV download button */
  function table(el, cols, rows, o) {
    o = o || {};
    var h = '<table class="oh-t"><thead><tr>' + cols.map(function (c) { return "<th>" + esc(c.label) + "</th>"; }).join("") + "</tr></thead><tbody>";
    h += rows.length ? rows.map(function (r) {
      return "<tr>" + cols.map(function (c) { var v = r[c.key]; return "<td>" + (c.fmt ? c.fmt(v, r) : esc(v)) + "</td>"; }).join("") + "</tr>";
    }).join("") : '<tr><td colspan="' + cols.length + '" class="oh-ml">' + esc(o.empty || "Nothing yet.") + "</td></tr>";
    h += "</tbody></table>";
    if (o.csv) h += '<p class="oh-noprint"><button type="button" class="oh-btn small" data-csv>Download CSV</button></p>';
    el.innerHTML = h;
    var b = el.querySelector("[data-csv]");
    if (b) b.addEventListener("click", function () {
      var lines = [cols.map(function (c) { return c.label; })].concat(rows.map(function (r) { return cols.map(function (c) { return r[c.key] == null ? "" : r[c.key]; }); }));
      var csv = lines.map(function (l) { return l.map(function (v) { v = String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }).join(","); }).join("\n");
      var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" })); a.download = o.csv; a.click();
    });
  }

  /* map(el, points [{lat, lon, label, level}]) - dots coloured by risk on a plain box; the list view is the table. */
  function map(el, pts) {
    pts = pts.filter(function (p) { return p.lat != null && p.lon != null; });
    if (!pts.length) { el.innerHTML = '<p class="oh-ml">No mapped points.</p>'; return; }
    var la = pts.map(function (p) { return p.lat; }), lo = pts.map(function (p) { return p.lon; });
    var a = Math.min.apply(0, la) - .02, b = Math.max.apply(0, la) + .02, c = Math.min.apply(0, lo) - .02, d = Math.max.apply(0, lo) + .02;
    var col = { normal: "var(--oh-normal)", watch: "var(--oh-watch)", warning: "var(--oh-warning)", alert: "var(--oh-alert)" };
    var s = '<svg class="oh-map" viewBox="0 0 400 280" role="img" aria-label="Map of points">';
    pts.forEach(function (p) {
      var x = 10 + 380 * (p.lon - c) / (d - c), y = 270 - 260 * (p.lat - a) / (b - a);
      s += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="7" fill="' + (col[p.level] || "var(--oh-x)") + '" stroke="#fff"><title>' + esc(p.label) + "</title></circle>";
    });
    el.innerHTML = s + "</svg>";
  }

  /* trend(el, [{x, y}]) - bars, with values in the title for screen readers */
  function trend(el, pts) {
    if (!pts.length) { el.innerHTML = '<p class="oh-ml">No data in this period.</p>'; return; }
    var max = Math.max.apply(0, pts.map(function (p) { return p.y || 0; })) || 1, w = 400 / pts.length;
    var s = '<svg class="oh-trend" viewBox="0 0 400 120" role="img" aria-label="Trend">';
    pts.forEach(function (p, i) {
      var h = 110 * (p.y || 0) / max;
      s += '<rect x="' + (i * w + 1).toFixed(1) + '" y="' + (115 - h).toFixed(1) + '" width="' + Math.max(1, w - 2).toFixed(1) + '" height="' + h.toFixed(1) + '" fill="var(--oh-x)"><title>' + esc(p.x) + ": " + esc(p.y) + "</title></rect>";
    });
    el.innerHTML = s + "</svg>";
  }

  /* boot: sign-in (reuses the dashboard login API), language switch, sign out, filter bar, then onReady(me). */
  function boot(o) {
    fetch("/api/profile", { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      .then(function (p) {
        PROFILE = p;
        if (p && p.languages) {
          FIELD = p.languages.field || null;
          var f = (p.languages.available || []).filter(function (l) { return l.code === FIELD; })[0];
          NATIVE = f ? (f.native || f.name) : null;
        }
        boot2(o);
      });
  }
  function boot2(o) {
    document.body.classList.add("oh");
    var root = document.getElementById("oh-root") || document.body;
    var top = document.createElement("header"); top.className = "oh-top";
    top.innerHTML = '<span><a href="/">Dashboard</a> · <a href="/oh">One Health</a> · <span class="oh-title">' + esc(t(o.title, o.title_ml)) + '</span></span>' +
      '<span>' + (FIELD ? '<button type="button" class="oh-btn small" id="oh-lang">' + esc(lang === FIELD ? "English" : NATIVE) + '</button> ' : '') +
      '<button type="button" class="oh-btn small" id="oh-out">Sign out</button></span>';
    root.parentNode.insertBefore(top, root);
    if (FIELD) document.getElementById("oh-lang").addEventListener("click", function () { try { localStorage.setItem("obs_lang", lang === FIELD ? "en" : FIELD); } catch (e) {} location.reload(); });
    document.getElementById("oh-out").addEventListener("click", function () { try { sessionStorage.removeItem(KEY); } catch (e) {} location.href = "/"; });
    var ready = (window.ObsAuth && window.ObsAuth.ready) ? window.ObsAuth.ready : Promise.resolve();
    Promise.resolve(ready).then(function () { return api("/api/me"); }).then(function (me) {
      if (o.filters !== false) filterBar(root, o.onFilter || function () { o.onReady(me); });
      o.onReady(me);
    }).catch(function () {
      root.innerHTML = '<div class="oh-panel"><p>Please <a href="/">sign in on the dashboard</a>, then come back to this page.</p></div>';
    });
  }

  function filterBar(root, onChange) {
    var f = filters(), bar = document.createElement("div"); bar.className = "oh-filters oh-noprint";
    bar.innerHTML = '<label>Ward<input id="oh-f-ward" inputmode="numeric" size="6" value="' + esc(f.ward) + '"></label>' +
      '<label>Period<select id="oh-f-range"><option value="7">Last 7 days</option><option value="28">Last 4 weeks</option><option value="90">Last 3 months</option><option value="365">Last 12 months</option></select></label>' +
      '<label>Pillar<select id="oh-f-pillar"><option value="">All</option><option value="human">Human</option><option value="animal">Animal</option><option value="environment">Environment</option></select></label>' +
      '<label>Risk<select id="oh-f-risk"><option value="">All</option><option value="watch">Watch</option><option value="warning">Warning</option><option value="alert">Alert</option></select></label>';
    root.insertBefore(bar, root.firstChild);
    bar.querySelector("#oh-f-range").value = f.range; bar.querySelector("#oh-f-pillar").value = f.pillar; bar.querySelector("#oh-f-risk").value = f.risk;
    bar.addEventListener("change", function (e) {
      var k = e.target.id.replace("oh-f-", ""); setFilter(k, e.target.value); onChange(filters());
    });
  }

  window.OH = { profile: function () { return PROFILE; }, module: function (k) { var m = PROFILE && PROFILE.modules && PROFILE.modules[k]; return m ? m.enabled !== false : !(PROFILE && PROFILE.modules_default === "disabled"); }, api: api, esc: esc, t: t, bi: bi, lang: function () { return lang; }, filters: filters, query: query,
    risk: risk, badge: badge, headline: headline, cards: cards, table: table, map: map, trend: trend, boot: boot };
})();
