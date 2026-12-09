/* Lab and genomics link page. Uses the OH kit; no inline script. */
(function () {
  "use strict";
  var RECORD = ["lab", "scientist", "admin"], me = null, partners = [];
  var body = function () { return document.getElementById("body"); };
  var demo = function () { return /[?&]demo=1/.test(location.search); };
  var q = function () { return demo() ? "?demo=1" : ""; };
  var panel = function (h) { return '<section class="oh-panel">' + h + "</section>"; };
  var next = { referred: "received", received: "sequenced", sequenced: "result" };
  var sel = function (name, opts) { return '<select name="' + name + '">' + opts.map(function (o) { return "<option>" + OH.esc(o) + "</option>"; }).join("") + "</select>"; };

  function head() {
    OH.api("/api/oh/genomics/summary" + q()).then(function (s) {
      OH.headline(document.getElementById("headline"), s.headline, "");
      OH.cards(document.getElementById("cards"), [{ label: "Referred", label_ml: "റഫർ ചെയ്തത്", value: s.cards.referrals }, { label: "Not yet resulted", label_ml: "ഫലം ലഭിക്കാത്തത്", value: s.cards.in_progress },
        { label: "Sequencing results", label_ml: "സീക്വൻസിംഗ് ഫലങ്ങൾ", value: s.cards.results }, { label: "Cross-pillar clusters", label_ml: "ക്ലസ്റ്ററുകൾ", value: s.cards.cross_pillar_clusters }]);
    }).catch(function (e) { document.getElementById("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
  }

  function referrals() {
    Promise.all([OH.api("/api/oh/genomics/referrals" + q()), OH.api("/api/oh/genomics/partners")]).then(function (r) {
      partners = r[1].partners.map(function (p) { return p.code; });
      var can = RECORD.indexOf(me.role) >= 0 && !demo();
      body().innerHTML = panel('<h2>Referrals and chain of custody <span class="oh-ml">റഫറലുകൾ</span></h2><div id="t"></div>') + (can ? panel(
        '<h2>Refer a sample</h2><form id="f" class="oh-form"><label>Source (module:sample id) <input name="source_ref" required placeholder="E1:W260000109"></label>' +
        '<label>Pillar ' + sel("pillar", ["human", "animal", "environment"]) + '</label><label>Partner lab ' + sel("partner_code", partners) + '</label>' +
        '<label>Pathogen (if known) <input name="pathogen" maxlength="80"></label><label>Collected on <input type="date" name="collected_on"></label>' +
        '<button class="oh-btn primary" type="submit">Refer</button></form><p id="msg" class="oh-src" role="status"></p>') : "");
      OH.table(document.getElementById("t"), [{ key: "source_ref", label: "Sample" }, { key: "pillar", label: "Pillar" }, { key: "pathogen", label: "Pathogen" }, { key: "partner_code", label: "Partner" },
        { key: "status", label: "Custody", fmt: function (v, row) { return OH.esc(v) + ' <span class="oh-src">' + OH.esc((row.history || []).map(function (h) { return h.status + " " + h.on; }).join(" > ")) + "</span>"; } },
        { key: "id", label: "Next step", fmt: function (v, row) { return can && next[row.status] ? '<button type="button" class="oh-btn small" data-id="' + OH.esc(v) + '" data-s="' + next[row.status] + '">Mark ' + next[row.status] + "</button>" : ""; } }],
        r[0].referrals, { csv: "genomic_referrals.csv", empty: "No referrals yet. Refer an isolate or sample to a partner lab here; its custody steps (referred, received, sequenced, result) will be tracked." });
      var f = document.getElementById("f");
      if (f) f.addEventListener("submit", function (ev) {
        ev.preventDefault(); var fd = new FormData(f), o = {};
        fd.forEach(function (v, k) { if (v !== "") o[k] = v; });
        OH.api("/api/oh/genomics/referrals", { method: "POST", body: o }).then(function () { head(); referrals(); }).catch(function (e) { document.getElementById("msg").textContent = e.message; });
      });
      body().onclick = function (ev) {
        var b = ev.target.closest("[data-id]"); if (!b) return;
        OH.api("/api/oh/genomics/referrals/" + b.getAttribute("data-id") + "/status", { method: "POST", body: { status: b.getAttribute("data-s") } }).then(function () { head(); referrals(); });
      };
    });
  }

  function results() {
    OH.api("/api/oh/genomics/results" + q()).then(function (d) {
      var can = RECORD.indexOf(me.role) >= 0 && !demo();
      body().innerHTML = panel('<h2>Sequencing results <span class="oh-ml">സീക്വൻസിംഗ് ഫലങ്ങൾ</span></h2><div id="t"></div>') + (can ? panel(
        '<h2>Record a result</h2><form id="f" class="oh-form"><label>Source (module:sample id) <input name="source_ref" required></label><label>Pillar ' + sel("pillar", ["human", "animal", "environment"]) + "</label>" +
        '<label>Collected on <input type="date" name="collected_on" required></label><label>Pathogen <input name="pathogen" required maxlength="80"></label><label>Lineage <input name="lineage"></label>' +
        '<label>Clade <input name="clade"></label><label>ST <input name="st"></label><label>AMR genes (comma separated) <input name="amr"></label>' +
        '<label>Accession database ' + sel("accession_db", ["pending", "ENA", "NCBI"]) + '</label><label>Accession <input name="accession" placeholder="placeholder until submitted"></label>' +
        '<button class="oh-btn primary" type="submit">Save result</button></form><p id="msg" class="oh-src" role="status"></p>') : "");
      OH.table(document.getElementById("t"), [{ key: "source_ref", label: "Source sample" }, { key: "pillar", label: "Pillar" }, { key: "pathogen", label: "Pathogen" }, { key: "lineage", label: "Lineage" },
        { key: "clade", label: "Clade" }, { key: "st", label: "ST" }, { key: "amr_genes", label: "AMR genes", fmt: function (v) { return OH.esc((v || []).join(", ")); } },
        { key: "accession", label: "Accession", fmt: function (v, r) { return OH.esc(v ? r.accession_db + " " + v : "pending"); } }, { key: "collected_on", label: "Collected" }],
        d.results, { csv: "genomic_results.csv", empty: "No sequencing results yet. Results come from partner labs: pathogen, lineage or ST, AMR genes and an ENA/NCBI accession, linked to the source sample." });
      var f = document.getElementById("f");
      if (f) f.addEventListener("submit", function (ev) {
        ev.preventDefault(); var fd = new FormData(f), o = { amr_genes: String(fd.get("amr") || "").split(",").map(function (x) { return x.trim(); }).filter(Boolean) };
        fd.forEach(function (v, k) { if (v !== "" && k !== "amr") o[k] = v; });
        OH.api("/api/oh/genomics/results", { method: "POST", body: o }).then(function () { head(); results(); }).catch(function (e) { document.getElementById("msg").textContent = e.message; });
      });
    });
  }

  function clusters() {
    OH.api("/api/oh/genomics/clusters" + q()).then(function (d) {
      body().innerHTML = panel('<h2>Genomic clusters <span class="oh-ml">ജീനോമിക് ക്ലസ്റ്ററുകൾ</span></h2><p class="oh-src">Samples sharing pathogen and ST or lineage within ' + d.window_days + ' days. A cluster across human, animal or environment samples raises a signal in the Event Desk.</p><div id="t"></div>');
      OH.table(document.getElementById("t"), [{ key: "key", label: "Pathogen and type" }, { key: "n", label: "Isolates" },
        { key: "pillars", label: "Pillars", fmt: function (v, r) { return OH.esc(v.join(", ")) + (r.cross_pillar ? " " + OH.risk("warning").replace("Warning", "Cross-pillar") : ""); } },
        { key: "first", label: "First" }, { key: "last", label: "Last" }, { key: "amr_genes", label: "AMR genes", fmt: function (v) { return OH.esc(v.join(", ")); } },
        { key: "sources", label: "Samples", fmt: function (v) { return OH.esc(v.join(", ")); } }], d.clusters,
        { csv: "genomic_clusters.csv", empty: "No clusters. A cluster needs two or more sequenced samples with the same pathogen and ST or lineage collected within " + d.window_days + " days." });
    });
  }

  function partnersTab() {
    OH.api("/api/oh/genomics/partners").then(function (d) {
      body().innerHTML = panel('<h2>Partner labs <span class="oh-ml">പങ്കാളി ലാബുകൾ</span></h2><div id="t"></div>');
      OH.table(document.getElementById("t"), [{ key: "name", label: "Partner" }, { key: "kind", label: "Kind" }, { key: "placeholder", label: "Status", fmt: function (v) { return v ? OH.badge("tbc") : "Confirmed"; } },
        { key: "connector", label: "Connector", fmt: function (c) { return c.enabled ? "On" : "Off (stub)"; } }], d.partners, { empty: "No partner labs listed." });
    });
  }

  function show(t) { ({ referrals: referrals, results: results, clusters: clusters, partners: partnersTab })[t](); }

  OH.boot({ title: "Lab and genomics link", title_ml: "ലാബ്, ജീനോമിക്സ് ബന്ധം", pillar: "tools", filters: false,
    onReady: function (u) {
      me = u;
      var cb = document.getElementById("demo"); cb.checked = demo(); document.getElementById("demo-banner").hidden = !demo();
      cb.addEventListener("change", function () { location.search = cb.checked ? "?demo=1" : ""; });
      Array.prototype.forEach.call(document.querySelectorAll("#tabs [data-tab]"), function (b) { b.addEventListener("click", function () { show(b.getAttribute("data-tab")); }); });
      head(); show("referrals");
    } });
})();
