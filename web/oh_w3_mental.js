/* H11 mental health after climate events. Uses the OH kit; no inline script. */
(function () {
  "use strict";
  var SCREEN = ["asha", "jphn", "doctor", "mo", "admin"], INDIV = ["doctor", "mo", "admin"], EVENT = ["admin", "coordinator", "mo", "jphn", "doctor"];
  var me = null, tab = "summary", inst = null, evs = [];
  var body = function () { return document.getElementById("body"); };
  var demo = function () { return /[?&]demo=1/.test(location.search); };
  var q = function () { return demo() ? "?demo=1" : ""; };
  var panel = function (h) { return '<section class="oh-panel">' + h + "</section>"; };
  var pct = function (v) { return v == null ? "&lt;5" : Math.round(v * 100) + "%"; };

  function summary() {
    OH.api("/api/oh/mental/summary" + q()).then(function (s) {
      OH.headline(document.getElementById("headline"), s.headline, "human");
      if (s.dmhp.contact) document.getElementById("dmhp").textContent = s.dmhp.contact;
      OH.cards(document.getElementById("cards"), [
        { label: "Climate events", label_ml: "കാലാവസ്ഥാ സംഭവങ്ങൾ", value: s.cards.events },
        { label: "People screened", label_ml: "സ്ക്രീൻ ചെയ്തവർ", value: s.cards.people_screened },
        { label: "Urgent referrals open", label_ml: "അടിയന്തര റഫറൽ", value: s.cards.urgent_open },
        { label: "Wards above threshold", label_ml: "പരിധി കടന്ന വാർഡുകൾ", value: s.cards.wards_above_threshold, sub: "watch " + Math.round(s.thresholds.watch * 100) + "%, warning " + Math.round(s.thresholds.warning * 100) + "%, at least " + s.thresholds.min_screened + " screened" }]);
      var b = body(); b.innerHTML = panel('<h2>Ward summary <span class="oh-ml">വാർഡ് സംഗ്രഹം</span></h2><div id="t1"></div>') +
        panel('<h2>Screening coverage <span class="oh-ml">സ്ക്രീനിംഗ് കവറേജ്</span></h2><div id="t2"></div>') +
        panel('<h2>Referral completion <span class="oh-ml">റഫറൽ പൂർത്തീകരണം</span></h2><p id="ref"></p>');
      OH.table(document.getElementById("t1"), [{ key: "event", label: "Event" }, { key: "ward_id", label: "Ward" }, { key: "screened", label: "Screened", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } },
        { key: "positive", label: "Positive", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } }, { key: "positive_share", label: "Positive share", fmt: pct },
        { key: "severe", label: "Severe or self-harm risk", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } }], s.wards,
        { csv: "mental_ward_summary.csv", empty: "No screens yet. Wards appear here once people are screened after a registered event. Counts of 1 to 4 are hidden for most roles." });
      OH.table(document.getElementById("t2"), [{ key: "event", label: "Event" }, { key: "kind", label: "Kind" }, { key: "event_date", label: "Date" },
        { key: "households_displaced", label: "Households displaced" }, { key: "households_screened", label: "Households screened", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } },
        { key: "coverage", label: "Coverage", fmt: pct }], s.coverage, { empty: "No events registered yet." });
      var r = s.referrals;
      document.getElementById("ref").innerHTML = r.total === 0 ? "No referrals yet. A referral is made automatically for self-harm risk or a severe PHQ-4 band (urgent), moderate PHQ-4 or a positive trauma screen (routine)."
        : "Referrals: " + (r.total == null ? "&lt;5" : OH.esc(r.total)) + ", completed " + (r.completed == null ? "&lt;5" : OH.esc(r.completed)) + " (" + pct(r.completion) + "), urgent still open " + (r.urgent_open == null ? "&lt;5" : OH.esc(r.urgent_open)) + ".";
    }).catch(function (e) { document.getElementById("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
  }

  function events() {
    OH.api("/api/oh/mental/events" + q()).then(function (d) {
      evs = d.events;
      var can = EVENT.indexOf(me.role) >= 0 && !demo();
      body().innerHTML = panel('<h2>Climate events register <span class="oh-ml">കാലാവസ്ഥാ സംഭവങ്ങൾ</span></h2><div id="t"></div>') + (can ? panel(
        '<h2>Register an event</h2><form id="fe" class="oh-form"><label>Kind <select name="kind">' + d.kinds.map(function (k) { return "<option>" + OH.esc(k) + "</option>"; }).join("") + '</select></label>' +
        '<label>Date <input type="date" name="event_date" required></label><label>Name <input name="name" maxlength="80"></label>' +
        '<label>Ward ids (comma separated) <input name="wards"></label><label>Households displaced <input type="number" min="0" name="hd" value="0"></label>' +
        '<button class="oh-btn primary" type="submit">Save</button></form><p id="msg" class="oh-src" role="status"></p>') : "");
      OH.table(document.getElementById("t"), [{ key: "event_date", label: "Date" }, { key: "kind", label: "Kind" }, { key: "name", label: "Name" },
        { key: "ward_ids", label: "Wards", fmt: function (v) { return OH.esc((v || []).join(", ")); } }, { key: "households_displaced", label: "Households displaced" }], d.events,
        { csv: "climate_events.csv", empty: "No events yet. Register a flood, cyclone, storm surge, sea erosion or relief camp, then screen people after it." });
      var f = document.getElementById("fe");
      if (f) f.addEventListener("submit", function (ev) {
        ev.preventDefault(); var fd = new FormData(f);
        OH.api("/api/oh/mental/events", { method: "POST", body: { kind: fd.get("kind"), event_date: fd.get("event_date"), name: fd.get("name") || null,
          ward_ids: String(fd.get("wards") || "").split(",").map(function (x) { return parseInt(x, 10); }).filter(function (x) { return !isNaN(x); }), households_displaced: parseInt(fd.get("hd"), 10) || 0 } })
          .then(function () { events(); }).catch(function (e) { document.getElementById("msg").textContent = e.message; });
      });
    });
  }

  function screen() {
    if (SCREEN.indexOf(me.role) < 0) { body().innerHTML = panel("<p>Your role can see summaries but not record screens.</p>"); return; }
    Promise.all([OH.api("/api/oh/mental/instruments"), OH.api("/api/oh/mental/events")]).then(function (r) {
      inst = r[0]; evs = r[1].events;
      if (!evs.length) { body().innerHTML = panel("<h2>Screen a person</h2><p>No climate event is registered yet. Ask the MO or coordinator to register the event first.</p>"); return; }
      function items(k) {
        var I = inst[k];
        return I.items.map(function (it, i) {
          return '<fieldset><legend>' + (i + 1) + ". " + OH.esc(it.en) + ' <span class="oh-ml">' + OH.esc(it.ml) + "</span></legend>" + I.choices.map(function (c, v) {
            return '<label><input type="radio" name="a' + i + '" value="' + v + '"' + (v === 0 ? " required" : "") + "> " + OH.esc(c) + "</label> ";
          }).join("") + "</fieldset>";
        }).join("");
      }
      body().innerHTML = panel('<h2>Screen a person <span class="oh-ml">സ്ക്രീനിംഗ്</span></h2>' +
        '<p class="oh-src"><span class="oh-badge tbc">To be confirmed</span> Malayalam item text is machine-assisted, pending validated translation.</p>' +
        '<form id="fs" class="oh-form"><label>Event <select name="event_id">' + evs.map(function (e) { return '<option value="' + e.id + '">' + OH.esc(e.event_date + " " + e.kind + " " + (e.name || "")) + "</option>"; }).join("") + "</select></label>" +
        '<label>Person sticker code <input name="person_id" required pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{2,15}"></label><label>Ward id (if not known from the household) <input type="number" name="ward_id"></label>' +
        '<label>Screen <select name="instrument"><option value="phq4">PHQ-4 (anxiety and depression)</option><option value="pcptsd5">Trauma screen (PC-PTSD-5 style)</option></select></label>' +
        '<div id="items"></div><label><input type="checkbox" name="sh"> The person spoke of harming themselves, or I am worried about their safety</label>' +
        '<label><input type="checkbox" name="consent" required> The person has said yes to being screened</label><button class="oh-btn primary" type="submit">Save screen</button></form>' +
        '<p id="msg" role="status"></p>');
      var f = document.getElementById("fs"), pick = function () { document.getElementById("items").innerHTML = items(f.instrument.value); };
      pick(); f.instrument.addEventListener("change", pick);
      f.addEventListener("submit", function (ev) {
        ev.preventDefault(); var fd = new FormData(f), n = inst[fd.get("instrument")].items.length, a = [];
        for (var i = 0; i < n; i++) a.push(parseInt(fd.get("a" + i), 10));
        OH.api("/api/oh/mental/screens", { method: "POST", body: { event_id: parseInt(fd.get("event_id"), 10), person_id: fd.get("person_id"), instrument: fd.get("instrument"),
          answers: a, self_harm_risk: !!fd.get("sh"), consent: !!fd.get("consent"), ward_id: fd.get("ward_id") ? parseInt(fd.get("ward_id"), 10) : null } }).then(function (o) {
          var m = "Saved." + (o.score != null ? " Score " + o.score + " (" + o.band + ")." : "") + (o.urgent ? " " + o.message : o.referral_created ? " A routine referral to the MO was made." : "");
          document.getElementById("msg").textContent = m; f.reset(); pick();
        }).catch(function (e) { document.getElementById("msg").textContent = e.message; });
      });
    });
  }

  function followup() {
    if (INDIV.indexOf(me.role) < 0) { body().innerHTML = panel("<h2>Follow-up list</h2><p>Individual referrals are visible only to the doctor, MO and admin. Other roles see ward summaries.</p>"); return; }
    OH.api("/api/oh/mental/followup" + q()).then(function (d) {
      body().innerHTML = panel('<h2>Follow-up list <span class="oh-ml">തുടർനടപടി പട്ടിക</span></h2><p class="oh-src">Urgent first. Helpline: ' + OH.esc(d.helpline.name) + " " + OH.esc(d.helpline.number) + '. Referral to MO / DMHP.</p><div id="t"></div>');
      OH.table(document.getElementById("t"), [{ key: "urgency", label: "Urgency", fmt: function (v) { return OH.risk(v === "urgent" ? "alert" : "watch") + " " + OH.esc(v); } },
        { key: "person_id", label: "Person code" }, { key: "ward_id", label: "Ward" }, { key: "to", label: "To" }, { key: "reason", label: "Reason" }, { key: "status", label: "Status" }, { key: "created_at", label: "Since" },
        { key: "id", label: "Action", fmt: function (v) { return demo() ? "" : '<button type="button" class="oh-btn small" data-id="' + OH.esc(v) + '" data-s="contacted">Contacted</button> <button type="button" class="oh-btn small" data-id="' + OH.esc(v) + '" data-s="completed">Completed</button>'; } }],
        d.followup, { csv: "mental_followup.csv", empty: "Nobody is waiting for follow-up. Referrals appear here when a screen shows self-harm risk, a severe band, a moderate band or a positive trauma screen." });
      body().addEventListener("click", function h(ev) {
        var b = ev.target.closest("[data-id]"); if (!b) return;
        body().removeEventListener("click", h);
        OH.api("/api/oh/mental/referrals/" + b.getAttribute("data-id"), { method: "PATCH", body: { status: b.getAttribute("data-s") } }).then(followup);
      });
    }).catch(function (e) { body().innerHTML = panel("<p>" + OH.esc(e.message) + "</p>"); });
  }

  function show(t) { tab = t; ({ summary: summary, events: events, screen: screen, followup: followup })[t](); if (t !== "summary") OH.api("/api/oh/mental/summary" + q()).then(function (s) { OH.headline(document.getElementById("headline"), s.headline, "human"); }).catch(function () {}); }

  OH.boot({ title: "Mental health after climate events", title_ml: "കാലാവസ്ഥാ സംഭവങ്ങൾക്ക് ശേഷമുള്ള മാനസികാരോഗ്യം", pillar: "human", filters: false,
    onReady: function (u) {
      me = u;
      var cb = document.getElementById("demo"); cb.checked = demo(); document.getElementById("demo-banner").hidden = !demo();
      cb.addEventListener("change", function () { location.search = cb.checked ? "?demo=1" : ""; });
      Array.prototype.forEach.call(document.querySelectorAll("#tabs [data-tab]"), function (b) { b.addEventListener("click", function () { show(b.getAttribute("data-tab")); }); });
      show(tab);
    } });
})();
