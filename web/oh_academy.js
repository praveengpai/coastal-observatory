/* X10 Capacity building academy page. Shared OH kit; no inline script. */
(function () {
  "use strict";
  var TRAINER = ["admin", "coordinator", "scientist", "doctor", "mo", "dso", "vet", "medcol"];
  var me = null, current = null;

  function load() {
    OH.api("/api/w2/academy/courses").then(function (cs) {
      OH.headline(document.getElementById("headline"), cs.length + " courses. Starter content is a draft for review.", "onehealth");
      document.getElementById("tbc").hidden = !cs.some(function (c) { return c.content_draft; });
      document.getElementById("tbc-text").textContent = "Course content is outline text, labelled draft for review.";
      var enrolled = cs.reduce(function (a, c) { return a + c.enrolled; }, 0), done = cs.reduce(function (a, c) { return a + c.completed; }, 0);
      OH.cards(document.getElementById("cards"), [
        { label: "Courses", label_ml: "കോഴ്സുകൾ", value: cs.length }, { label: "Enrolled", label_ml: "ചേർന്നവർ", value: enrolled },
        { label: "Completed", label_ml: "പൂർത്തിയാക്കിയവർ", value: done }]);
      document.getElementById("main").innerHTML = '<section class="oh-panel"><h2>Courses <span class="oh-ml">കോഴ്സുകൾ</span></h2><div id="ct"></div></section><div id="detail"></div>';
      OH.table(document.getElementById("ct"), [
        { key: "code", label: "Code" }, { key: "title_en", label: "Course" }, { key: "audience", label: "For" },
        { key: "pass_mark", label: "Pass %" }, { key: "enrolled", label: "Enrolled" }, { key: "completed", label: "Completed" },
        { key: "status", label: "Status", fmt: function (v, r) { return OH.esc(v) + (r.content_draft ? ' <span class="oh-badge tbc">draft</span>' : ""); } },
        { key: "id", label: "", fmt: function (id) { return '<button class="oh-btn small" data-c="' + id + '">Open</button>'; } }
      ], cs, { csv: "academy_courses.csv" });
      document.querySelectorAll("button[data-c]").forEach(function (b) { b.addEventListener("click", function () { open(b.getAttribute("data-c")); }); });
    }).catch(function (e) { document.getElementById("headline").textContent = e.message; });
  }

  function open(id) {
    Promise.all([OH.api("/api/w2/academy/courses/" + id), OH.api("/api/w2/academy/courses/" + id + "/enrolments").catch(function () { return null; })]).then(function (r) {
      var c = r[0], en = r[1];
      current = c;
      var h = '<section class="oh-panel"><h2>' + OH.esc(c.title_en) + '<span class="oh-ml">' + OH.esc(c.title_ml || "") + "</span></h2>";
      if (c.draft_note) h += '<p class="oh-src"><span class="oh-badge tbc">draft</span> ' + OH.esc(c.draft_note) + "</p>";
      c.modules.forEach(function (m) { h += "<h3>" + m.position + ". " + OH.esc(m.title_en) + '</h3><pre class="oh-src" style="white-space:pre-wrap">' + OH.esc(m.content_md) + "</pre>"; });
      h += "<h3>Quiz (" + c.questions.length + " questions, pass mark " + c.pass_mark + "%)</h3><ol>" + c.questions.map(function (q) { return "<li>" + OH.esc(q.text_en) + "</li>"; }).join("") + "</ol></section>";
      h += '<section class="oh-panel"><h2>Participants <span class="oh-ml">പങ്കാളികൾ</span></h2><div id="pt"></div>';
      if (TRAINER.indexOf(me.role) >= 0) h += '<form id="enrol" class="oh-form"><label>Name <input name="name" required></label><label>Phone <input name="phone"></label>' +
        '<label><input type="checkbox" name="consent"> Name may show on public certificate check</label><button class="oh-btn primary" type="submit">Enrol</button></form>' +
        '<form id="sess" class="oh-form"><label>Session date <input name="held_on" type="date"></label><label>Venue <input name="venue"></label><button class="oh-btn" type="submit">Add session</button></form>';
      document.getElementById("detail").innerHTML = h + "</section>";
      if (en) OH.table(document.getElementById("pt"), [
        { key: "participant", label: "Participant" }, { key: "status", label: "Status" }, { key: "attended", label: "Sessions" },
        { key: "best_score", label: "Best score" }, { key: "completed_on", label: "Completed" },
        { key: "cert_code", label: "Certificate", fmt: function (v) { return v ? '<a href="/oh/academy/certificate/' + OH.esc(v) + '" target="_blank">' + OH.esc(v) + "</a>" : ""; } }
      ], en, { csv: "academy_participants.csv", empty: "No participants yet." });
      var f = document.getElementById("enrol");
      if (f) f.addEventListener("submit", function (ev) {
        ev.preventDefault();
        OH.api("/api/w2/academy/courses/" + c.id + "/enrolments", { method: "POST", body: { name: f.name.value, phone: f.phone.value, consent_name: f.consent.checked } })
          .then(function () { open(c.id); }).catch(function (e) { window.alert(e.message); });
      });
      var s = document.getElementById("sess");
      if (s) s.addEventListener("submit", function (ev) {
        ev.preventDefault();
        OH.api("/api/w2/academy/courses/" + c.id + "/sessions", { method: "POST", body: { held_on: s.held_on.value, venue: s.venue.value } })
          .then(function () { window.alert("Session added. Mark attendance through the API or the next release's roll call."); }).catch(function (e) { window.alert(e.message); });
      });
    });
  }

  OH.boot({ title: "Capacity building academy", title_ml: "ശേഷി വികസന അക്കാദമി", pillar: "onehealth", filters: false,
    onReady: function (m) { me = m; load(); } });
})();
