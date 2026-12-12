/* One Health home / roadmap page (GET /oh). Reads the master-plan catalogue, partner placeholders and open signal
   counts, and draws: a hero with a progress ring, one overview card per pillar (icon, count, status bar), status
   filter chips and search (kept in the URL so a shared link opens the same view), then module tiles grouped by
   pillar (name first, code secondary, status chip). Second-language labels come from the deployment profile's field
   language via /api/i18n/<lang> (Malayalam for kerala-coastal), so other profiles show their own language or none.
   Loaded after /static/oh/oh.js; no inline handlers (CSP script-src 'self'). */
(function () {
  "use strict";

  var PILLARS = [
    { key: "human", en: "Human health", colour: "#2F6FDE", tint: "#EAF1FD" },
    { key: "animal", en: "Animal health", colour: "#9B4D96", tint: "#F5EAF4" },
    { key: "environment", en: "Environmental health", colour: "#0E8A7E", tint: "#E2F3F1" },
    { key: "onehealth", en: "One Health tools", colour: "#475569", tint: "#EEF1F5" }
  ];

  /* 24x24 stroke icons, drawn inline so the page needs no image requests. */
  var ICONS = {
    human: '<circle cx="12" cy="7" r="4"/><path d="M4 21c0-4.4 3.6-8 8-8s8 3.6 8 8"/>',
    animal: '<circle cx="5" cy="10.5" r="2"/><circle cx="9" cy="5.5" r="2"/><circle cx="15" cy="5.5" r="2"/>' +
      '<circle cx="19" cy="10.5" r="2"/><path d="M12 12c-3 0-6 4.2-6 6.6 0 2.3 2.6 2.6 6 1.2 3.4 1.4 6 1.1 6-1.2C18 16.2 15 12 12 12z"/>',
    environment: '<path d="M12 3c3.5 2.2 4.6 5.6 2 9.5C10.6 11.2 9.6 7 12 3z"/><path d="M12 12.5V9"/>' +
      '<path d="M2 17c2.5-2 4.5-2 7 0s4.5 2 7 0 4.5-2 6 0"/><path d="M2 21c2.5-2 4.5-2 7 0s4.5 2 7 0 4.5-2 6 0"/>',
    onehealth: '<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="18" r="2.5"/>' +
      '<path d="M12 7.5V12M12 12l-5.2 4.2M12 12l5.2 4.2M7.5 18h9"/>'
  };

  var STATUSES = [
    { key: "live", en: "Live" },
    { key: "pilot", en: "Pilot" },
    { key: "wave1", en: "In build · Wave 1" },
    { key: "wave2", en: "Wave 2" },
    { key: "wave3", en: "Wave 3" }
  ];
  var RING = { live: "#2E7D32", pilot: "#0E8A7E", wave1: "#7C93B8", wave2: "#C7D2E3", wave3: "#E2E8F0" };

  var PLACEHOLDER_LABELS = {
    vet_partner: "Partner veterinary hospital",
    nio: "CSIR-NIO coastal stations and test list",
    pilot_sites: "Pilot sites (canal, bathing, landing centre)",
    nadres: "NADRES national animal data connector",
    karsap: "KARSAP (Kerala AMR action plan) link"
  };

  var STR = {};          // field-language strings for this profile (may be empty)
  var MODULES = [];

  function esc(s) { return OH.esc(s); }
  function second(key) { return STR[key] || ""; }
  function icon(key) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" ' +
      'stroke-linejoin="round" aria-hidden="true">' + (ICONS[key] || ICONS.onehealth) + "</svg>";
  }
  function statusLabel(s) {
    var f = STATUSES.filter(function (x) { return x.key === s; })[0];
    return f ? f.en : s;
  }
  function chip(s) { return '<span class="ohh-status ' + esc(s) + '">' + esc(statusLabel(s)) + "</span>"; }
  function pillarVars(p) { return "--pc:" + p.colour + ";--pt:" + p.tint; }
  function count(list, status) { return list.filter(function (m) { return m.status === status; }).length; }

  /* ---- hero ---- */
  function renderHero(total, byStatus, signals) {
    var live = byStatus.live || 0, pilot = byStatus.pilot || 0, w1 = byStatus.wave1 || 0;
    var h1 = document.getElementById("oh-headline");
    h1.className = "";
    h1.innerHTML = esc(total + " modules across human, animal and environmental health") +
      (second("oh.home.title") ? '<span class="oh-ml" lang="' + esc(fieldLang()) + '">' + esc(second("oh.home.title")) + "</span>" : "");
    document.getElementById("oh-lede").textContent = live + " are live and " + pilot + " are in pilot today. " +
      w1 + " more are in build in Wave 1, with the rest planned for Waves 2 and 3.";

    var r = 54, C = 2 * Math.PI * r, off = 0, segs = "";
    STATUSES.forEach(function (s) {
      var n = byStatus[s.key] || 0;
      if (!n || !total) return;
      var len = C * n / total;
      segs += '<circle cx="66" cy="66" r="' + r + '" fill="none" stroke="' + RING[s.key] + '" stroke-width="14" ' +
        'stroke-dasharray="' + Math.max(0, len - 1.5).toFixed(1) + " " + (C - len + 1.5).toFixed(1) + '" ' +
        'stroke-dashoffset="' + (-off).toFixed(1) + '" transform="rotate(-90 66 66)"></circle>';
      off += len;
    });
    var running = live + pilot;
    var svg = '<svg viewBox="0 0 132 132" role="img" aria-label="' + running + " of " + total + ' modules live or in pilot">' +
      '<circle cx="66" cy="66" r="' + r + '" fill="none" stroke="#EEF1F5" stroke-width="14"></circle>' + segs +
      '<text x="66" y="64" text-anchor="middle" font-size="30" font-weight="700" fill="#0B2545">' + running + "</text>" +
      '<text x="66" y="84" text-anchor="middle" font-size="12" fill="#5B6B7C">of ' + total + " running</text></svg>";
    var legend = STATUSES.map(function (s) {
      return '<li><span class="ohh-sw ' + s.key + '" aria-hidden="true"></span>' + esc(s.en) + "<b>" + (byStatus[s.key] || 0) + "</b></li>";
    }).join("");
    if (signals) {
      legend += '<li title="Event Desk inbox, counts only"><span class="ohh-sw signals" aria-hidden="true"></span>Open signals<b>' +
        esc(signals.open || 0) + "</b></li>";
    }
    document.getElementById("oh-ring").innerHTML = svg + '<ul class="ohh-legend">' + legend + "</ul>";
  }

  /* ---- pillar overview cards ---- */
  function renderPillarCards() {
    document.getElementById("oh-cards").innerHTML = PILLARS.map(function (p) {
      var mods = MODULES.filter(function (m) { return m.pillar === p.key; });
      if (!mods.length) return "";
      var n = mods.length, running = count(mods, "live") + count(mods, "pilot");
      var bar = STATUSES.map(function (s) {
        var c = count(mods, s.key);
        return c ? '<i class="' + s.key + '" style="width:' + (100 * c / n).toFixed(2) + '%" title="' + esc(s.en) + ": " + c + '"></i>' : "";
      }).join("");
      var ml = second("oh.pillar." + p.key);
      return '<a class="ohh-pcard" href="#oh-p-' + p.key + '" style="' + pillarVars(p) + '">' +
        '<div class="ohh-phead"><span class="ohh-icon">' + icon(p.key) + "</span>" +
        '<div><div class="ohh-pname">' + esc(p.en) + "</div>" + (ml ? '<span class="oh-ml" lang="' + esc(fieldLang()) + '">' + esc(ml) + "</span>" : "") + "</div></div>" +
        '<div class="ohh-pcount"><b>' + n + "</b><span>modules</span></div>" +
        '<div class="ohh-bar" role="img" aria-label="' + running + " of " + n + ' live or in pilot">' + bar + "</div>" +
        '<div class="ohh-pnote">' + running + " running · " + count(mods, "wave1") + " in build · " +
        (count(mods, "wave2") + count(mods, "wave3")) + " planned</div></a>";
    }).join("");
  }

  /* ---- filter chips + search (state kept in the URL) ---- */
  function state() {
    var q = new URLSearchParams(location.search);
    return { status: q.get("status") || "", q: q.get("q") || "" };
  }
  function setState(k, v) {
    var q = new URLSearchParams(location.search);
    if (v) q.set(k, v); else q.delete(k);
    history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash);
  }

  function renderToolbar() {
    var st = state();
    var chips = [{ key: "", en: "All", n: MODULES.length }].concat(STATUSES.map(function (s) {
      return { key: s.key, en: s.en, n: count(MODULES, s.key) };
    }));
    var el = document.getElementById("oh-toolbar");
    el.innerHTML = '<div class="ohh-chips" role="group" aria-label="Filter by status">' + chips.map(function (c) {
      return '<button type="button" class="ohh-chip" data-status="' + c.key + '" aria-pressed="' + (st.status === c.key) + '">' +
        esc(c.en) + " <span>" + c.n + "</span></button>";
    }).join("") + "</div>" +
      '<input type="search" class="ohh-search" id="oh-search" placeholder="Search modules by name or code" ' +
      'aria-label="Search modules" value="' + esc(st.q) + '">';
    el.addEventListener("click", function (e) {
      var b = e.target.closest("[data-status]");
      if (!b) return;
      setState("status", b.getAttribute("data-status"));
      el.querySelectorAll("[data-status]").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      applyFilter();
    });
    document.getElementById("oh-search").addEventListener("input", function (e) {
      setState("q", e.target.value.trim());
      applyFilter();
    });
  }

  /* ---- module tiles by pillar ---- */
  function moduleTile(m, p) {
    var preview = !m.href;
    return '<a class="ohh-tile" href="' + esc(m.href || "/oh/preview/" + m.code) + '" data-status="' + esc(m.status) + '" ' +
      'data-text="' + esc((m.code + " " + m.title).toLowerCase()) + '" style="' + pillarVars(p) + '">' +
      '<div class="ohh-ttop"><span class="ohh-code">' + esc(m.code) + "</span>" + chip(m.status) + "</div>" +
      '<div class="ohh-tname">' + esc(m.title) + "</div>" +
      '<div class="ohh-tgo">' + (preview ? "See preview screen" : "Open module") + " &rarr;</div></a>";
  }

  function renderPillars() {
    var el = document.getElementById("oh-pillars");
    el.innerHTML = PILLARS.map(function (p) {
      var mods = MODULES.filter(function (m) { return m.pillar === p.key; });
      if (!mods.length) return "";
      var ml = second("oh.pillar." + p.key);
      return '<section class="ohh-section" id="oh-p-' + p.key + '" aria-labelledby="oh-h-' + p.key + '" style="' + pillarVars(p) + '">' +
        '<div class="ohh-shead"><span class="ohh-icon">' + icon(p.key) + "</span>" +
        '<h2 id="oh-h-' + p.key + '">' + esc(p.en) + (ml ? '<span class="oh-ml" lang="' + esc(fieldLang()) + '">' + esc(ml) + "</span>" : "") + "</h2>" +
        '<span class="ohh-scount" data-count="' + p.key + '">' + mods.length + " modules</span></div>" +
        '<div class="ohh-tiles">' + mods.map(function (m) { return moduleTile(m, p); }).join("") + "</div></section>";
    }).join("") + '<p class="ohh-empty" id="oh-none" hidden>No module matches this filter.</p>';
    applyFilter();
  }

  function applyFilter() {
    var st = state(), q = st.q.toLowerCase(), any = false;
    document.querySelectorAll("#oh-pillars .ohh-section").forEach(function (sec) {
      var shown = 0, tiles = sec.querySelectorAll(".ohh-tile");
      tiles.forEach(function (t) {
        var ok = (!st.status || t.getAttribute("data-status") === st.status) &&
          (!q || t.getAttribute("data-text").indexOf(q) >= 0);
        t.hidden = !ok;
        if (ok) shown++;
      });
      sec.hidden = !shown;
      var c = sec.querySelector(".ohh-scount");
      c.textContent = shown === tiles.length ? tiles.length + " modules" : shown + " of " + tiles.length + " modules";
      if (shown) any = true;
    });
    document.getElementById("oh-none").hidden = any;
  }

  /* ---- partner placeholders ---- */
  function renderPlaceholders(cfg) {
    var el = document.getElementById("oh-placeholders");
    el.className = "oh-panel ohh-ph";
    var ph = cfg.placeholders || [];
    var html = "<h2>Partner details still to be confirmed</h2>";
    if (!ph.length) {
      el.innerHTML = html + "<p>Nothing is waiting for confirmation.</p>";
      return;
    }
    html += "<p>These values are placeholders. They await confirmation from Dr Pai and the partners, " +
      "and the pages that use them show them as placeholders until then.</p><p>";
    html += ph.map(function (k) {
      return '<span class="oh-badge tbc">' + esc(PLACEHOLDER_LABELS[k] || k) + "</span>";
    }).join("");
    html += "</p>";
    if (cfg.vet_partner && cfg.vet_partner.name) {
      html += '<p class="oh-src">Vet partner name: ' + esc(cfg.vet_partner.name) +
        (cfg.nio_lead ? " · NIO lead: " + esc(cfg.nio_lead) : "") + "</p>";
    }
    html += '<h2>NIO test list</h2><div id="oh-nio-table"></div>';
    el.innerHTML = html;

    var rows = (cfg.test_list || []).map(function (t) {
      return { code: t.code, label: t.label, matrix: (t.matrix || []).join(", "), unit: t.unit };
    });
    OH.table(document.getElementById("oh-nio-table"), [
      { key: "code", label: "Code" },
      { key: "label", label: "Test" },
      { key: "matrix", label: "Matrix" },
      { key: "unit", label: "Unit", fmt: function (v) { return v ? esc(v) : "&mdash;"; } }
    ], rows, { csv: "nio_test_list.csv", empty: "No tests listed yet." });
  }

  function fieldLang() {
    var p = OH.profile();
    return (p && p.languages && p.languages.field) || "";
  }
  function loadStrings() {
    var lang = fieldLang();
    if (!lang) return Promise.resolve({});
    return OH.api("/api/i18n/" + encodeURIComponent(lang)).catch(function () { return {}; });
  }

  function renderError() {
    var h = document.getElementById("oh-headline");
    h.textContent = "The One Health roadmap could not be loaded. Try again shortly.";
    h.classList.add("oh-err");
  }

  OH.boot({
    title: "One Health",
    title_ml: "ഏകാരോഗ്യം",
    filters: false,
    onReady: function () {
      Promise.all([
        OH.api("/api/oh/catalogue"),
        OH.api("/api/oh/config"),
        OH.api("/api/oh/signals/summary").catch(function (e) {
          if (e && e.status === 403) return null;
          throw e;
        }),
        loadStrings()
      ]).then(function (res) {
        var cat = res[0], cfg = res[1], signals = res[2];
        STR = res[3] || {};
        MODULES = cat.modules || [];
        (cat.pillar_colours ? PILLARS : []).forEach(function (p) {
          if (cat.pillar_colours[p.key]) p.colour = cat.pillar_colours[p.key];
        });
        var byStatus = (cat.summary && cat.summary.by_status) || {};
        renderHero((cat.summary && cat.summary.total) || MODULES.length, byStatus, signals);
        renderPillarCards();
        renderToolbar();
        renderPillars();
        renderPlaceholders(cfg);
      }).catch(renderError);
    }
  });
})();
