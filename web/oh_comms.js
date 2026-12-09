/* X8 Risk communication page. Shared OH kit; no inline script. */
(function () {
  "use strict";
  var COMPOSE = ["admin", "coordinator", "scientist", "doctor", "mo", "dso", "vet"], APPROVE = ["mo", "admin"], PUBLISH = ["mo", "admin", "coordinator"];
  var me = null, templates = [];

  function panel(id, en, ml) { return '<section class="oh-panel" id="' + id + '"><h2>' + OH.esc(en) + '<span class="oh-ml">' + OH.esc(ml) + "</span></h2><div class=\"body\"></div></section>"; }
  function body(id) { return document.querySelector("#" + id + " .body"); }
  function act(url, data, then) {
    OH.api(url, { method: "POST", body: data || {} }).then(function () { load(); }).catch(function (e) { window.alert(e.message); });
  }

  function load() {
    OH.api("/api/w2/comms/summary").then(function (s) {
      OH.headline(document.getElementById("headline"), "Advisories need MO approval before anything is public. " + s.messages.draft + " draft, " + s.messages.approved + " approved, " + s.messages.published + " published.", "onehealth");
      document.getElementById("tbc").hidden = !s.placeholder;
      document.getElementById("tbc-text").textContent = "WhatsApp provider is a placeholder and switched off. Nothing is sent by this software.";
      OH.cards(document.getElementById("cards"), [
        { label: "Drafts waiting", label_ml: "അംഗീകാരത്തിനു കാത്തിരിക്കുന്നവ", value: s.messages.draft },
        { label: "Published", label_ml: "പ്രസിദ്ധീകരിച്ചത്", value: s.messages.published },
        { label: "WhatsApp outbox queued", label_ml: "വാട്സ്ആപ്പ് ഔട്ട്ബോക്സ്", value: s.outbox_queued, sub: s.whatsapp_enabled ? "provider on" : "provider off" },
        { label: "Rumours open", label_ml: "തുറന്ന കിംവദന്തികൾ", value: s.rumours_open, sub: s.rumours_unchecked + " unchecked" }]);
    }).catch(function (e) { document.getElementById("headline").textContent = e.status === 403 ? "Your role cannot see this page." : e.message; });
    OH.api("/api/w2/comms/templates").then(function (t) { templates = t; renderTemplates(); });
    OH.api("/api/w2/comms/messages").then(renderMessages);
    OH.api("/api/w2/comms/rumours").then(renderRumours).catch(function () {});
    if (PUBLISH.indexOf(me.role) >= 0) OH.api("/api/w2/comms/outbox").then(renderOutbox).catch(function () {});
  }

  function renderTemplates() {
    OH.table(body("tpl"), [
      { key: "hazard", label: "Hazard" }, { key: "title_en", label: "Title" },
      { key: "text_en", label: "English" }, { key: "text_ml", label: "Malayalam" },
      { key: "ml_machine", label: "ML status", fmt: function (v) { return v ? '<span class="oh-badge tbc">machine-assisted</span>' : "reviewed"; } }
    ], templates, { csv: "advisory_templates.csv" });
    var f = document.getElementById("newmsg");
    if (COMPOSE.indexOf(me.role) < 0 || !f) return;
    f.querySelector("[name=template_key]").innerHTML = templates.map(function (t) { return '<option value="' + OH.esc(t.key) + '">' + OH.esc(t.title_en) + "</option>"; }).join("");
  }

  function renderMessages(rows) {
    OH.table(body("msg"), [
      { key: "id", label: "#" }, { key: "hazard", label: "Hazard" }, { key: "audience", label: "Audience" },
      { key: "status", label: "Status" }, { key: "text_en", label: "English" },
      { key: "ml_machine", label: "ML", fmt: function (v) { return v ? "machine-assisted" : "edited"; } },
      { key: "channels", label: "Channels", fmt: function (v) { return OH.esc((v || []).join(", ")); } },
      { key: "id", label: "Action", fmt: function (id, r) {
          var b = "";
          if (r.status === "draft" && APPROVE.indexOf(me.role) >= 0) b += '<button class="oh-btn small" data-a="approve" data-id="' + id + '">Approve</button> <button class="oh-btn small" data-a="reject" data-id="' + id + '">Reject</button> ';
          if (r.status === "approved" && PUBLISH.indexOf(me.role) >= 0) b += '<button class="oh-btn small primary" data-a="publish" data-id="' + id + '">Publish</button>';
          if (r.status === "published" && PUBLISH.indexOf(me.role) >= 0) b += '<button class="oh-btn small" data-a="withdraw" data-id="' + id + '">Withdraw</button>';
          return b; } }
    ], rows, { empty: "No messages yet." });
    body("msg").querySelectorAll("button[data-a]").forEach(function (b) {
      b.addEventListener("click", function () {
        var a = b.getAttribute("data-a"), id = b.getAttribute("data-id");
        if (a === "reject") { var n = window.prompt("Reason for rejecting"); if (!n) return; act("/api/w2/comms/messages/" + id + "/reject", { note: n }); }
        else act("/api/w2/comms/messages/" + id + "/" + a);
      });
    });
  }

  function renderOutbox(o) {
    body("out").innerHTML = '<p class="oh-src">' + OH.esc(o.note) + " Provider: " + OH.esc(o.provider || "none") + " (" + (o.enabled ? "enabled" : "disabled") + "). Token variable: " + OH.esc(o.token_env || "") + ".</p><div id=\"outt\"></div>";
    OH.table(document.getElementById("outt"), [
      { key: "id", label: "#" }, { key: "audience_label", label: "Send to" }, { key: "status", label: "Status" }, { key: "text", label: "Text to copy" },
      { key: "id", label: "", fmt: function (id, r) { return r.status === "queued" ? '<button class="oh-btn small" data-h="' + id + '">Mark sent by hand</button>' : ""; } }
    ], o.rows, { csv: "whatsapp_outbox.csv", empty: "Outbox is empty." });
    document.querySelectorAll("button[data-h]").forEach(function (b) { b.addEventListener("click", function () { act("/api/w2/comms/outbox/" + b.getAttribute("data-h") + "/handled"); }); });
  }

  function renderRumours(rows) {
    OH.table(body("rum"), [
      { key: "heard_at", label: "Heard" }, { key: "heard_where", label: "Where" }, { key: "claim", label: "Claim" },
      { key: "verified", label: "Verified" }, { key: "response", label: "Response" }, { key: "status", label: "Status" },
      { key: "id", label: "", fmt: function (id, r) { return COMPOSE.indexOf(me.role) >= 0 && r.status !== "closed" ? '<button class="oh-btn small" data-r="' + id + '">Update</button>' : ""; } }
    ], rows, { csv: "rumour_log.csv", empty: "No rumours logged." });
    body("rum").querySelectorAll("button[data-r]").forEach(function (b) {
      b.addEventListener("click", function () {
        var v = window.prompt("Verified? true / false / unclear"); if (!v) return;
        var resp = window.prompt("Response (internal; a public reply must go through an approved message)") || "";
        OH.api("/api/w2/comms/rumours/" + b.getAttribute("data-r"), { method: "PUT", body: { verified: v, response: resp, status: "closed" } })
          .then(load).catch(function (e) { window.alert(e.message); });
      });
    });
  }

  function forms() {
    var main = document.getElementById("main");
    main.innerHTML = panel("tpl", "Advisory templates", "ഉപദേശക മാതൃകകൾ") +
      '<section class="oh-panel" id="compose" hidden><h2>New draft <span class="oh-ml">പുതിയ കരട്</span></h2>' +
      '<form id="newmsg" class="oh-form"><label>Template <select name="template_key"></select></label>' +
      '<label>Place <input name="place" placeholder="Ward 12, Azhikode"></label>' +
      '<label>Audience <select name="audience"><option>ward</option><option>lsgi</option><option>fishers</option><option>public</option></select></label>' +
      '<label>Ward id <input name="ward_id" type="number"></label>' +
      '<label><input type="checkbox" name="household_page" checked> Household page</label> <label><input type="checkbox" name="ward_channel"> Ward channel</label> <label><input type="checkbox" name="whatsapp"> WhatsApp outbox</label>' +
      '<button class="oh-btn primary" type="submit">Save draft</button></form>' +
      '<p class="oh-src">Malayalam is machine-assisted until a person reviews it. An MO must approve before publishing.</p></section>' +
      panel("msg", "Messages and approval", "സന്ദേശങ്ങളും അംഗീകാരവും") +
      (PUBLISH.indexOf(me.role) >= 0 ? panel("out", "WhatsApp outbox (nothing is sent)", "വാട്സ്ആപ്പ് ഔട്ട്ബോക്സ്") : "") +
      panel("rum", "Rumour log", "കിംവദന്തി രേഖ") +
      '<section class="oh-panel"><h2>Log a rumour <span class="oh-ml">കിംവദന്തി രേഖപ്പെടുത്തുക</span></h2><form id="newrum" class="oh-form">' +
      '<label>Heard where <input name="heard_where" required></label><label>Claim <input name="claim" required></label>' +
      '<label>Ward id <input name="ward_id" type="number"></label><button class="oh-btn primary" type="submit">Log</button></form></section>';
    if (COMPOSE.indexOf(me.role) >= 0) document.getElementById("compose").hidden = false;
    document.getElementById("newmsg").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var f = ev.target, ch = ["household_page", "ward_channel", "whatsapp"].filter(function (k) { return f[k].checked; });
      OH.api("/api/w2/comms/messages", { method: "POST", body: { template_key: f.template_key.value, place: f.place.value, audience: f.audience.value,
        ward_id: f.ward_id.value ? Number(f.ward_id.value) : null, channels: ch } }).then(load).catch(function (e) { window.alert(e.message); });
    });
    document.getElementById("newrum").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var f = ev.target;
      OH.api("/api/w2/comms/rumours", { method: "POST", body: { heard_where: f.heard_where.value, claim: f.claim.value, ward_id: f.ward_id.value ? Number(f.ward_id.value) : null } })
        .then(function () { f.reset(); load(); }).catch(function (e) { window.alert(e.message); });
    });
  }

  OH.boot({ title: "Risk communication", title_ml: "അപകട സന്ദേശ വിനിമയം", pillar: "onehealth", filters: false,
    onReady: function (m) { me = m; forms(); load(); } });
})();
