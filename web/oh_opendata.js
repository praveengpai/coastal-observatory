/* X11 Research and open data page. Shared OH kit; no inline script. */
(function () {
  "use strict";
  var me = null;

  function load() {
    OH.api("/api/w2/opendata/summary").then(function (s) {
      OH.headline(document.getElementById("headline"), "Open data is ward-level and de-identified. Counts of 1 to 4 are hidden. Licence " + s.licence + ".", "onehealth");
      document.getElementById("tbc").hidden = !s.placeholder;
      document.getElementById("tbc-text").textContent = "Licence, DOI and dataset owner are placeholders until the governance committee confirms them.";
      OH.cards(document.getElementById("cards"), [
        { label: "Datasets", label_ml: "ഡാറ്റാസെറ്റുകൾ", value: s.datasets },
        { label: "Requests", label_ml: "അഭ്യർത്ഥനകൾ", value: Object.keys(s.requests).reduce(function (a, k) { return a + s.requests[k]; }, 0) },
        { label: "Publications", label_ml: "പ്രസിദ്ധീകരണങ്ങൾ", value: Object.keys(s.publications).reduce(function (a, k) { return a + s.publications[k]; }, 0) }]);
      document.getElementById("main").innerHTML =
        '<section class="oh-panel"><h2>Data catalogue <span class="oh-ml">ഡാറ്റ കാറ്റലോഗ്</span></h2><div id="cat"></div></section>' +
        '<section class="oh-panel"><h2>Research requests <span class="oh-ml">ഗവേഷണ അഭ്യർത്ഥനകൾ</span></h2><div id="req"></div>' +
        '<form id="newreq" class="oh-form"><label>Requester <input name="requester" required></label><label>Affiliation <input name="affiliation"></label>' +
        '<label>Purpose <input name="purpose" required></label><label>Ethics approval no. <input name="ethics"></label>' +
        '<label>Dataset keys (comma separated) <input name="datasets" required></label><button class="oh-btn primary" type="submit">Submit request</button></form>' +
        '<p class="oh-src">Decisions are made by the governance committee and recorded here by an admin or coordinator (see the governance register).</p></section>' +
        '<section class="oh-panel"><h2>Publication pipeline <span class="oh-ml">പ്രസിദ്ധീകരണ പ്രക്രിയ</span></h2><div id="pub"></div></section>';
      cat(s); reqs(s); pubs();
      document.getElementById("newreq").addEventListener("submit", function (ev) {
        ev.preventDefault();
        var f = ev.target;
        OH.api("/api/w2/opendata/requests", { method: "POST", body: { requester: f.requester.value, affiliation: f.affiliation.value, purpose: f.purpose.value,
          ethics_approval_no: f.ethics.value, datasets: f.datasets.value.split(",").map(function (x) { return x.trim(); }).filter(Boolean) } })
          .then(load).catch(function (e) { window.alert(e.message); });
      });
    }).catch(function (e) { document.getElementById("headline").textContent = e.message; });
  }

  function cat(s) {
    OH.api("/api/w2/opendata/datasets").then(function (rows) {
      OH.table(document.getElementById("cat"), [
        { key: "title", label: "Dataset" }, { key: "description", label: "Description" }, { key: "owner", label: "Owner" },
        { key: "licence", label: "Licence" }, { key: "update_frequency", label: "Updated" }, { key: "doi", label: "DOI (placeholder)" },
        { key: "columns", label: "Columns", fmt: function (c) { return OH.esc((c || []).map(function (x) { return x.name; }).join(", ")); } },
        { key: "key", label: "Download", fmt: function (k, r) { return r.exportable && (r.published || s.can_edit) ? '<button class="oh-btn small" data-k="' + OH.esc(k) + '">CSV</button>' + (r.published ? "" : " (unreleased)") : (r.exportable ? "not released yet" : ""); } }
      ], rows, {});
      document.querySelectorAll("button[data-k]").forEach(function (b) {
        b.addEventListener("click", function () {
          fetch("/api/w2/opendata/datasets/" + b.getAttribute("data-k") + "/export.csv", { headers: { Authorization: "Bearer " + sessionStorage.getItem("obs_token") } })
            .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.blob(); })
            .then(function (bl) { var a = document.createElement("a"); a.href = URL.createObjectURL(bl); a.download = b.getAttribute("data-k") + ".csv"; a.click(); })
            .catch(function (e) { window.alert(e.message); });
        });
      });
    });
  }
  function reqs() {
    OH.api("/api/w2/opendata/requests").then(function (rows) {
      OH.table(document.getElementById("req"), [
        { key: "requester", label: "Requester" }, { key: "purpose", label: "Purpose" }, { key: "ethics_approval_no", label: "Ethics no." },
        { key: "datasets", label: "Datasets", fmt: function (d) { return OH.esc((d || []).join(", ")); } },
        { key: "status", label: "Status" }, { key: "decision_note", label: "Committee note" },
        { key: "agreement", label: "Governance record", fmt: function (a) { return a ? OH.esc(a.kind + ": " + a.title + " (" + a.status + ")") : ""; } }
      ], rows, { empty: "No requests yet." });
    });
  }
  function pubs() {
    OH.api("/api/w2/opendata/publications").then(function (rows) {
      OH.table(document.getElementById("pub"), [
        { key: "title", label: "Title" }, { key: "authors", label: "Authors" }, { key: "venue", label: "Venue" },
        { key: "status", label: "Status" }, { key: "doi", label: "DOI / link" }, { key: "target_date", label: "Target" }
      ], rows, { csv: "publication_pipeline.csv", empty: "Nothing planned yet." });
    });
  }

  OH.boot({ title: "Research and open data", title_ml: "ഗവേഷണവും ഓപ്പൺ ഡാറ്റയും", pillar: "onehealth", filters: false,
    onReady: function (m) { me = m; load(); } });
})();
