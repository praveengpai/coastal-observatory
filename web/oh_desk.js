/* One Health Event Desk (X3): inbox of signals from every module, triage buttons, events with timeline. */
(function () {
  "use strict";
  var esc = OH.esc, root = document.getElementById("oh-root"), me = null, state = { sel: null };
  var NEXT = { "new": ["triage"], triage: ["verified", "discarded"], verified: ["monitoring", "escalated"],
    monitoring: ["escalated", "closed"], escalated: ["closed"], discarded: ["triage", "closed"], closed: [] };
  var NEEDS = ["discarded", "escalated", "closed"];
  var CAN = ["admin", "coordinator", "scientist", "dso", "vet", "mo"];

  function layout() {
    root.innerHTML = '<p id="head"></p><div id="cards"></div>' +
      '<div class="oh-grid2"><div class="oh-panel"><h2>Map</h2><div id="map"></div></div>' +
      '<div class="oh-panel"><h2>Event <span class="oh-ml">ഇവന്റ്</span></h2><div id="event"><p class="oh-ml">Pick an event below to see its timeline.</p></div></div></div>' +
      '<div class="oh-panel"><h2>Signals <span class="oh-ml">സൂചനകൾ</span></h2>' +
      '<div class="oh-filters oh-noprint"><label>Status<select id="f-status"><option value="">All</option></select></label>' +
      '<label>Severity<select id="f-sev"><option value="">All</option></select></label>' +
      '<label>Source module<select id="f-src"><option value="">All</option></select></label>' +
      '<button type="button" class="oh-btn small" id="b-group">Group selected into event</button> ' +
      '<button type="button" class="oh-btn small" id="b-fuse">Run fusion</button></div>' +
      '<div id="sigs"></div><p id="msg" class="oh-err" role="alert"></p></div>' +
      '<div class="oh-grid2"><div class="oh-panel"><h2>Events</h2><div id="events"></div></div>' +
      '<div class="oh-panel"><h2>Add a signal (media, rumour, phone tip)</h2>' +
      '<p class="oh-ml">Describe the place and the problem. Do not write the name or phone number of any person.</p>' +
      '<form id="manual" class="oh-form"><label>Kind<select name="kind"><option>media</option><option>rumour</option><option>phone</option><option>other</option></select></label>' +
      '<label>Pillar<select name="pillar"><option value="human">Human</option><option value="animal">Animal</option><option value="environment">Environment</option></select></label>' +
      '<label>Severity<select name="severity"><option>watch</option><option>warning</option><option>alert</option></select></label>' +
      '<label>Ward id<input name="ward_id" inputmode="numeric"></label><label>Source (e.g. newspaper)<input name="source_text"></label>' +
      '<label style="grid-column:1/-1">What was reported<textarea name="title" rows="2" required></textarea></label>' +
      '<button class="oh-btn primary" type="submit">Add signal</button></form></div></div>' +
      '<div class="oh-panel"><h2>Human-side items (IDSP alerts, epidemic engine; read-only)</h2><div id="human"></div></div>';
    root.addEventListener("click", onClick);
    document.getElementById("manual").addEventListener("submit", addManual);
    ["f-status", "f-sev", "f-src"].forEach(function (id) { document.getElementById(id).addEventListener("change", load); });
  }
  function msg(t) { var m = document.getElementById("msg"); if (m) m.textContent = t || ""; }
  function pill(p) { return '<span class="oh-pill ' + esc(p) + '"></span>' + esc(p); }

  function load() {
    var q = OH.query({ status: val("f-status"), severity: val("f-sev") || OH.filters().risk, source_module: val("f-src") });
    OH.api("/api/oh/joint/desk?" + q).then(function (d) { render(d); }).catch(function (e) { root.innerHTML = '<div class="oh-panel oh-err">' + esc(e.message) + "</div>"; });
  }
  function val(id) { var e = document.getElementById(id); return e ? e.value : ""; }
  function fill(id, list) {
    var s = document.getElementById(id), cur = s.value;
    s.innerHTML = '<option value="">All</option>' + list.map(function (x) { return "<option>" + esc(x) + "</option>"; }).join("");
    s.value = cur;
  }

  function render(d) {
    OH.headline(document.getElementById("head"), d.headline);
    var el = document.getElementById("cards");
    var list = ["human", "animal", "environment"].map(function (p) {
      return { label: p.charAt(0).toUpperCase() + p.slice(1) + " open", value: d.by_pillar[p].open, sub: d.by_pillar[p].new + " new, worst " + d.by_pillar[p].worst };
    });
    list.push({ label: "JRAs signal to action done", label_ml: "പൂർത്തിയായ വിലയിരുത്തലുകൾ", value: d.metrics.jra_signal_to_action_done, sub: d.metrics.jra_total + " assessments in all" });
    OH.cards(el, list);
    var cs = el.querySelectorAll(".oh-card"); ["human", "animal", "environment"].forEach(function (p, i) { cs[i].querySelector(".l").insertAdjacentHTML("afterbegin", '<span class="oh-pill ' + p + '"></span>'); });
    fill("f-status", d.statuses); fill("f-sev", d.severities); fill("f-src", d.sources);
    OH.map(document.getElementById("map"), d.signals.map(function (s) { return { lat: s.lat, lon: s.lon, label: s.title_en, level: s.severity }; }));
    var can = CAN.indexOf(me.role) >= 0;
    OH.table(document.getElementById("sigs"), [
      { key: "id", label: "Select", fmt: function (v) { return can ? '<input type="checkbox" data-sel="' + v + '" aria-label="Select signal ' + v + '">' : ""; } },
      { key: "pillar", label: "Pillar", fmt: function (v) { return pill(v); } },
      { key: "source_module", label: "Source" }, { key: "title_en", label: "Signal" },
      { key: "severity", label: "Severity", fmt: function (v) { return OH.risk(v); } },
      { key: "status", label: "Status" }, { key: "ward_id", label: "Ward" },
      { key: "route_to", label: "Route to" },
      { key: "event_id", label: "Event", fmt: function (v) { return v ? '<a href="#" data-ev="' + v + '">#' + v + "</a>" : ""; } },
      { key: "raised_at", label: "Raised", fmt: function (v) { return esc((v || "").slice(0, 10)); } },
      { key: "id", label: "Triage", fmt: function (v, r) {
          if (!can) return "";
          return (NEXT[r.status] || []).map(function (to) { return '<button type="button" class="oh-btn small" data-sid="' + v + '" data-to="' + to + '">' + to + "</button>"; }).join(" ");
        } }
    ], d.signals, { csv: "oh_signals.csv", empty: "No signals in this period." });
    OH.table(document.getElementById("events"), [
      { key: "id", label: "#", fmt: function (v) { return '<a href="#" data-ev="' + v + '">' + v + "</a>"; } },
      { key: "title", label: "Event" }, { key: "pillars", label: "Pillars", fmt: function (v) { return v.map(pill).join(" "); } },
      { key: "joint", label: "Joint", fmt: function (v) { return v ? OH.risk("warning").replace("Warning", "Joint") : ""; } },
      { key: "lead_agency", label: "Lead" }, { key: "status", label: "Status" }, { key: "n_signals", label: "Signals" }
    ], d.events, { empty: "No open events." });
    OH.table(document.getElementById("human"), [
      { key: "origin", label: "Origin" }, { key: "title_en", label: "Item" }, { key: "severity", label: "Severity", fmt: OH.risk },
      { key: "site_code", label: "Site" }, { key: "ward_id", label: "Ward" }, { key: "at", label: "At", fmt: function (v) { return esc((v || "").slice(0, 10)); } }
    ], d.human_feed, { empty: "Nothing from IDSP or the epidemic engine." });
    if (state.sel) showEvent(state.sel);
  }

  function showEvent(id) {
    state.sel = id;
    OH.api("/api/oh/joint/events/" + id).then(function (e) {
      var h = "<p><b>#" + e.id + " " + esc(e.title) + "</b> " + e.pillars.map(pill).join(" ") + (e.joint ? " " + OH.risk("warning").replace("Warning", "Joint") : "") + "</p>" +
        "<p>Lead agency: " + esc(e.lead_agency) + " | Owner: " + esc(e.owner_role || "-") + " | Status: " + esc(e.status) + " | Route to: " + esc(e.route_to.join(", ")) + "</p>" +
        '<p class="oh-noprint"><a href="/oh/review">Joint risk assessment and monthly review</a></p><ol>';
      h += e.timeline.map(function (t) { return "<li>" + esc(t.at.replace("T", " ")) + " " + esc(t.user) + " (" + esc(t.role) + "): " + esc(t.action) + (t.to ? " " + esc((t.from || "") + " > " + t.to) : "") + (t.note ? " - " + esc(t.note) : "") + "</li>"; }).join("");
      document.getElementById("event").innerHTML = h + "</ol>";
    });
  }

  function ids() { return Array.prototype.map.call(root.querySelectorAll("[data-sel]:checked"), function (c) { return +c.getAttribute("data-sel"); }); }

  function onClick(ev) {
    var t = ev.target;
    if (t.getAttribute("data-ev")) { ev.preventDefault(); showEvent(+t.getAttribute("data-ev")); return; }
    if (t.getAttribute("data-to")) {
      var to = t.getAttribute("data-to"), note = null;
      if (NEEDS.indexOf(to) >= 0) { note = window.prompt("Why? (needed to move to " + to + "; no names or phone numbers)"); if (!note) return; }
      OH.api("/api/oh/joint/signals/" + t.getAttribute("data-sid") + "/status", { method: "POST", body: { to: to, note: note } }).then(function () { msg(""); load(); }).catch(function (e) { msg(e.message); });
    } else if (t.id === "b-group") {
      var s = ids(); if (!s.length) { msg("Tick one or more signals first."); return; }
      var title = window.prompt("Event title (place and problem, no names)"); if (!title) return;
      OH.api("/api/oh/joint/events", { method: "POST", body: { title: title, signal_ids: s } }).then(function (e) { state.sel = e.id; msg(""); load(); }).catch(function (e) { msg(e.message); });
    } else if (t.id === "b-fuse") {
      OH.api("/api/oh/joint/fuse", { method: "POST", body: { days: 14 } }).then(function (r) { msg(r.fused.length + " fused One Health signal(s) checked."); load(); }).catch(function (e) { msg(e.message); });
    }
  }

  function addManual(e) {
    e.preventDefault();
    var f = e.target, b = {};
    ["kind", "pillar", "severity", "title", "source_text"].forEach(function (k) { if (f[k].value) b[k] = f[k].value; });
    if (f.ward_id.value) b.ward_id = +f.ward_id.value;
    OH.api("/api/oh/joint/signals", { method: "POST", body: b }).then(function (r) {
      msg((r.warnings || []).join(" ")); f.reset(); load();
    }).catch(function (er) { msg(er.message); });
  }

  OH.boot({ title: "One Health Event Desk", title_ml: "വൺ ഹെൽത്ത് ഇവന്റ് ഡെസ്ക്", filters: true,
    onReady: function (m) { me = m; if (!document.getElementById("head")) layout(); load(); } });
})();
