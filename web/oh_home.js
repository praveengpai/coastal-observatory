/* One Health home / roadmap page (GET /oh). Reads the master-plan catalogue, partner placeholders and open signal
   counts. Loaded after /static/oh/oh.js; no inline handlers (CSP script-src 'self'). */
(function () {
  "use strict";

  var PILLARS = [
    { key: "human", en: "Human health", ml: "മനുഷ്യാരോഗ്യം" },
    { key: "animal", en: "Animal health", ml: "മൃഗാരോഗ്യം" },
    { key: "environment", en: "Environmental health", ml: "പരിസ്ഥിതി ആരോഗ്യം" },
    { key: "onehealth", en: "One Health tools", ml: "" }
  ];

  var PLACEHOLDER_LABELS = {
    vet_partner: "Partner veterinary hospital",
    nio: "CSIR-NIO coastal stations and test list",
    pilot_sites: "Pilot sites (canal, bathing, landing centre)",
    nadres: "NADRES national animal data connector"
  };

  function esc(s) { return OH.esc(s); }

  function renderHeadline(total, live) {
    OH.headline(document.getElementById("oh-headline"),
      total + " modules across human, animal and environmental health; " + live + " live today.");
  }

  function renderCards(byStatus, signals) {
    var list = [
      { label: "Live", value: byStatus.live || 0 },
      { label: "Pilot", value: byStatus.pilot || 0 },
      { label: "In build · Wave 1", value: byStatus.wave1 || 0 },
      { label: "Wave 2", value: byStatus.wave2 || 0 },
      { label: "Wave 3", value: byStatus.wave3 || 0 }
    ];
    if (signals) {
      list.push({ label: "Open signals", value: signals.open || 0,
        sub: "Event Desk inbox, counts only" });
    }
    OH.cards(document.getElementById("oh-cards"), list);
  }

  function moduleTile(m) {
    var preview = !m.href;
    var inner = '<div class="v">' + esc(m.code) + "</div>" +
      '<div class="l">' + esc(m.title) + "</div>" +
      '<div class="s">' + OH.badge(m.status) +
      (preview ? ' <span class="oh-badge wave2">Preview</span>' : "") + "</div>";
    return '<a class="oh-card" href="' + esc(m.href || "/oh/preview/" + m.code) + '">' + inner + "</a>";
  }

  function renderPillars(modules) {
    var el = document.getElementById("oh-pillars");
    el.className = "oh-grid2";
    el.innerHTML = PILLARS.map(function (p) {
      var mods = modules.filter(function (m) { return m.pillar === p.key; });
      return '<section class="oh-panel" aria-labelledby="oh-p-' + p.key + '">' +
        '<h2 id="oh-p-' + p.key + '"><span class="oh-pill ' + p.key + '" aria-hidden="true"></span>' +
        OH.bi(p.en, p.ml) + " <span class=\"oh-ml\">" + mods.length + " modules</span></h2>" +
        mods.map(moduleTile).join("") + "</section>";
    }).join("");
  }

  function renderPlaceholders(cfg) {
    var el = document.getElementById("oh-placeholders");
    el.className = "oh-panel";
    var ph = cfg.placeholders || [];
    var html = "<h2>Partner details still to be confirmed</h2>";
    if (!ph.length) {
      el.innerHTML = html + "<p>Nothing is waiting for confirmation.</p>";
      return;
    }
    html += "<p>These values are placeholders. They await confirmation from Dr Pai and the partners, " +
      "and the pages that use them show them as placeholders until then.</p><p>";
    html += ph.map(function (k) {
      return '<span class="oh-badge tbc">' + esc(PLACEHOLDER_LABELS[k] || k) + "</span> ";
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

  function renderError() {
    OH.headline(document.getElementById("oh-headline"), "The One Health roadmap could not be loaded. Try again shortly.");
    document.getElementById("oh-headline").classList.add("oh-err");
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
        })
      ]).then(function (res) {
        var cat = res[0], cfg = res[1], signals = res[2];
        var byStatus = (cat.summary && cat.summary.by_status) || {};
        renderHeadline((cat.summary && cat.summary.total) || cat.modules.length, byStatus.live || 0);
        renderCards(byStatus, signals);
        renderPillars(cat.modules || []);
        renderPlaceholders(cfg);
      }).catch(renderError);
    }
  });
})();
