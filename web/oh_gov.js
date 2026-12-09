/* Governance register (X7): data-sharing agreements, MoUs, ethics approvals, SOPs, committees, data requests. */
(function () {
  "use strict";
  var esc = OH.esc, root = document.getElementById("oh-root"), can = false, rows = [];

  function load() {
    OH.api("/api/oh/joint/agreements").then(function (d) {
      can = d.can_edit; rows = d.agreements;
      var exp = rows.filter(function (r) { return r.days_left !== null && r.days_left <= 30 && r.status !== "withdrawn"; }).length;
      var h = '<p id="head"></p><div class="oh-panel"><div id="tbl"></div><p id="msg" class="oh-err" role="alert"></p></div>';
      if (can) h += '<div class="oh-panel"><h2>Add or update a record</h2><p class="oh-ml">Reference documents by URL or file path only. No passwords or tokens.</p>' +
        '<form id="f" class="oh-form"><input type="hidden" name="id">' +
        '<label>Kind<select name="kind">' + d.kinds.map(function (k) { return "<option>" + k + "</option>"; }).join("") + "</select></label>" +
        '<label>Status<select name="status"><option>draft</option><option>under_review</option><option>signed</option><option>expired</option><option>withdrawn</option></select></label>' +
        '<label style="grid-column:1/-1">Title<input name="title" required></label><label>Parties<input name="parties"></label>' +
        '<label>Signed on<input type="date" name="signed_on"></label><label>Valid until<input type="date" name="valid_until"></label>' +
        '<label>Document reference<input name="doc_ref"></label><label>Data scope (tables or modules)<input name="data_scope"></label>' +
        '<label><span>Partner still to be confirmed</span><input type="checkbox" name="placeholder"></label>' +
        '<label style="grid-column:1/-1">Notes<textarea name="notes" rows="2"></textarea></label>' +
        '<button class="oh-btn primary" type="submit">Save</button></form></div>';
      root.innerHTML = h;
      OH.headline(document.getElementById("head"), rows.length + " records, " + d.n_placeholder + " still placeholders, " + exp + " expiring within 30 days or expired.");
      OH.table(document.getElementById("tbl"), [
        { key: "kind", label: "Kind" }, { key: "title", label: "Title", fmt: function (v, r) { return esc(v) + (r.placeholder ? ' <span class="oh-badge tbc">To be confirmed</span>' : ""); } },
        { key: "parties", label: "Parties" }, { key: "status", label: "Status" }, { key: "signed_on", label: "Signed" },
        { key: "valid_until", label: "Valid until", fmt: function (v, r) { return esc(v || "") + (r.days_left !== null && r.days_left <= 30 ? " " + OH.risk(r.days_left < 0 ? "warning" : "watch") : ""); } },
        { key: "doc_ref", label: "Document" }, { key: "data_scope", label: "Data scope" },
        { key: "id", label: "", fmt: function (v) { return can ? '<button type="button" class="oh-btn small" data-edit="' + v + '">Edit</button>' : ""; } }
      ], rows, { csv: "oh_governance.csv" });
      root.addEventListener("click", function (e) {
        var id = e.target.getAttribute("data-edit"); if (!id) return;
        var r = rows.filter(function (x) { return x.id === +id; })[0], f = document.getElementById("f");
        Object.keys(r).forEach(function (k) { if (f[k] && f[k].type !== "checkbox") f[k].value = r[k] || ""; });
        f.placeholder.checked = !!r.placeholder; f.id.value = r.id; f.scrollIntoView();
      });
      var f = document.getElementById("f");
      if (f) f.addEventListener("submit", function (e) {
        e.preventDefault();
        var b = {}; ["kind", "status", "title", "parties", "signed_on", "valid_until", "doc_ref", "data_scope", "notes"].forEach(function (k) { b[k] = f[k].value || null; });
        b.placeholder = f.placeholder.checked;
        var id = f.id.value;
        OH.api("/api/oh/joint/agreements" + (id ? "/" + id : ""), { method: id ? "PATCH" : "POST", body: b }).then(load).catch(function (er) { document.getElementById("msg").textContent = er.message; });
      });
    }).catch(function (e) { root.innerHTML = '<div class="oh-panel oh-err">' + esc(e.message) + "</div>"; });
  }
  OH.boot({ title: "Governance register", title_ml: "ഭരണ രജിസ്റ്റർ", filters: false, onReady: load });
})();
