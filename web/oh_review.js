/* Monthly joint review console (X4): agenda, joint risk assessment with risk matrix, record meeting, printable minutes. */
(function () {
  "use strict";
  var esc = OH.esc, root = document.getElementById("oh-root"), me = null, matrix = null, minutesMode = /\/minutes$/.test(location.pathname);
  var CAN = ["admin", "coordinator", "scientist", "dso", "vet", "mo"];
  function pill(p) { return '<span class="oh-pill ' + esc(p) + '"></span>' + esc(p); }
  function month() { var q = new URLSearchParams(location.search).get("month"); return q || new Date().toISOString().slice(0, 7); }
  function err(e) { var m = document.getElementById("msg"); if (m) m.textContent = e.message; }

  function minutes() {
    OH.api("/api/oh/joint/reviews/" + month()).then(function (r) {
      var a = r.agenda || {};
      root.innerHTML = '<div class="oh-panel"><h2>One Health joint review: minutes, ' + esc(r.month) + "</h2>" +
        "<p>Held on " + esc(r.held_on) + ". Attendees (roles): " + esc(r.attendees.join(", ")) + ". Recorded by " + esc(r.recorded_by) + ".</p>" +
        "<h3>Agenda</h3><ul>" + (a.joint_events || []).map(function (e) { return "<li>Event #" + e.id + " " + esc(e.title) + " (" + esc(e.pillars.join(" + ")) + ", " + esc(e.status) + ")</li>"; }).join("") +
        (a.open_jras || []).map(function (j) { return "<li>JRA #" + j.id + ": " + esc(j.question) + " (" + esc(j.overall) + ", " + esc(j.status) + ")</li>"; }).join("") + "</ul>" +
        "<h3>Decisions</h3><p style='white-space:pre-wrap'>" + esc(r.decisions || "") + "</p><h3>Minutes</h3><p style='white-space:pre-wrap'>" + esc(r.minutes || "") + "</p>" +
        '<p class="oh-noprint"><button type="button" class="oh-btn primary" id="print">Print</button></p></div>';
      document.getElementById("print").addEventListener("click", function () { window.print(); });
    }).catch(function () { root.innerHTML = '<div class="oh-panel"><p>No meeting has been recorded for ' + esc(month()) + ' yet. <a href="/oh/review?month=' + esc(month()) + '">Open the review console</a>.</p></div>'; });
  }

  function load() {
    Promise.all([OH.api("/api/oh/joint/review/agenda?month=" + month()), OH.api("/api/oh/joint/risk-matrix")]).then(function (r) { matrix = r[1]; render(r[0]); }).catch(err);
  }

  function render(a) {
    var can = CAN.indexOf(me.role) >= 0, p = a.signals_raised_by_pillar;
    var h = '<p id="head"></p><div id="cards"></div>' +
      '<div class="oh-panel"><label class="oh-noprint">Month <input type="month" id="mon" value="' + esc(a.month) + '"></label>' +
      "<h2>Agenda: joint events</h2><div id='ev'></div><h2>Open joint risk assessments</h2><div id='jr'></div>" +
      "<h2>Agreements expiring</h2><div id='ag'></div></div>" +
      (can ? '<div class="oh-panel"><h2>Joint risk assessment</h2>' + jraForm(a) + "</div>" +
        '<div class="oh-panel"><h2>Record the meeting</h2><form id="mt" class="oh-form"><label>Held on<input type="date" name="held_on" value="' + new Date().toISOString().slice(0, 10) + '"></label>' +
        "<fieldset><legend>Attendees (by role)</legend>" + a.members.concat(["mo"]).filter(function (x, i, l) { return l.indexOf(x) === i; }).map(function (m) { return '<label><input type="checkbox" name="att" value="' + esc(m) + '"> ' + esc(m) + "</label>"; }).join("") + "</fieldset>" +
        '<label style="grid-column:1/-1">Decisions<textarea name="decisions" rows="3"></textarea></label><label style="grid-column:1/-1">Minutes<textarea name="minutes" rows="5"></textarea></label>' +
        '<button class="oh-btn primary" type="submit">Record meeting</button> <a class="oh-btn" href="/oh/review/minutes?month=' + esc(a.month) + '">Printable minutes</a></form></div>' : "") +
      '<p id="msg" class="oh-err" role="alert"></p>';
    root.innerHTML = h;
    OH.headline(document.getElementById("head"), a.joint_events.length + " joint events and " + a.open_jras.length + " open assessments for the " + a.month + " review (meets around day " + a.day_of_month + ").");
    OH.cards(document.getElementById("cards"), [
      { label: "Human signals this month", value: p.human }, { label: "Animal signals this month", value: p.animal }, { label: "Environment signals this month", value: p.environment },
      { label: "JRAs from signal to action done", label_ml: "സൂചനയിൽ നിന്ന് നടപടി വരെ", value: a.metrics.jra_signal_to_action_done, sub: a.metrics.jra_total + " in all, " + a.metrics.jra_agreed + " agreed" }]);
    OH.table(document.getElementById("ev"), [{ key: "id", label: "#" }, { key: "title", label: "Event" }, { key: "pillars", label: "Pillars", fmt: function (v) { return v.map(pill).join(" "); } },
      { key: "lead_agency", label: "Lead" }, { key: "status", label: "Status" }], a.joint_events, { empty: "No joint events." });
    OH.table(document.getElementById("jr"), [{ key: "id", label: "#" }, { key: "event_title", label: "Event" }, { key: "question", label: "Question" },
      { key: "overall", label: "Overall", fmt: OH.risk }, { key: "status", label: "Status" },
      { key: "signoffs", label: "Signed by", fmt: function (v) { return esc(Object.keys(v).join(", ")); } },
      { key: "id", label: "", fmt: function (v, r) { return can ? '<button type="button" class="oh-btn small" data-sign="' + v + '">' + (r.status === "draft" ? "Sign off" : "") + "</button>" : ""; } }], a.open_jras, { empty: "None open." });
    OH.table(document.getElementById("ag"), [{ key: "title", label: "Agreement" }, { key: "valid_until", label: "Valid until" }, { key: "days_left", label: "Days left" }], a.agreements_expiring, { empty: "None." });
    document.getElementById("mon").addEventListener("change", function (e) { history.replaceState(null, "", "?month=" + e.target.value); load(); });
    root.onclick = function (e) {
      var s = e.target.getAttribute("data-sign"); if (!s) return;
      var sector = null; if (["admin", "coordinator"].indexOf(me.role) >= 0) { sector = window.prompt("Sign off for which sector? health, vet or scientist"); if (!sector) return; }
      OH.api("/api/oh/joint/jra/" + s + "/signoff", { method: "POST", body: { sector: sector } }).then(load).catch(err);
    };
    var jf = document.getElementById("jra"), mt = document.getElementById("mt");
    if (jf) { jf.addEventListener("submit", saveJra); jf.addEventListener("input", showRisk); showRisk(); }
    if (mt) mt.addEventListener("submit", record);
  }

  function jraForm(a) {
    var opts = function (o) { return Object.keys(o).map(function (k) { return '<option value="' + k + '">' + k + " - " + esc(o[k]) + "</option>"; }).join(""); };
    var grid = '<table class="oh-t" aria-label="Risk matrix"><tr><th>Likelihood \\ Impact</th>' + [1, 2, 3, 4].map(function (i) { return "<th>" + i + "</th>"; }).join("") + "</tr>" +
      matrix.grid.map(function (row, l) { return "<tr><th>" + (l + 1) + "</th>" + row.map(function (c, i) { return '<td data-cell="' + (l + 1) + "-" + (i + 1) + '">' + OH.risk(c) + "</td>"; }).join("") + "</tr>"; }).join("") + "</table>";
    return '<form id="jra" class="oh-form"><label>Event<select name="event_id">' + a.joint_events.map(function (e) { return '<option value="' + e.id + '">#' + e.id + " " + esc(e.title) + "</option>"; }).join("") + "</select></label>" +
      '<label>Likelihood<select name="likelihood">' + opts(matrix.likelihood) + '</select></label><label>Impact<select name="impact">' + opts(matrix.impact) + "</select></label>" +
      '<label>Confidence<select name="confidence"><option>low</option><option>medium</option><option>high</option></select></label>' +
      '<label style="grid-column:1/-1">Risk question<textarea name="question" rows="2" required></textarea></label>' +
      '<label style="grid-column:1/-1">Rationale<textarea name="rationale" rows="2"></textarea></label>' +
      '<label style="grid-column:1/-1">Recommended actions (one per line: action | owner agency | due date YYYY-MM-DD)<textarea name="actions" rows="3"></textarea></label>' +
      '<div>Overall risk: <span id="overall"></span></div><div>' + grid + '</div><button class="oh-btn primary" type="submit">Save draft JRA</button></form>';
  }
  function showRisk() {
    var f = document.getElementById("jra"); if (!f) return;
    OH.api("/api/oh/joint/risk-matrix?likelihood=" + f.likelihood.value + "&impact=" + f.impact.value).then(function (r) { document.getElementById("overall").innerHTML = OH.risk(r.overall); });
  }
  function saveJra(e) {
    e.preventDefault(); var f = e.target;
    var acts = f.actions.value.split("\n").map(function (l) { var p = l.split("|").map(function (x) { return x.trim(); }); return p[0] ? { action: p[0], owner_agency: p[1] || "health", due: p[2] || null } : null; }).filter(Boolean);
    OH.api("/api/oh/joint/jra", { method: "POST", body: { event_id: +f.event_id.value, question: f.question.value, rationale: f.rationale.value || null, likelihood: +f.likelihood.value, impact: +f.impact.value, confidence: f.confidence.value, actions: acts } }).then(load).catch(err);
  }
  function record(e) {
    e.preventDefault(); var f = e.target;
    var att = Array.prototype.map.call(f.querySelectorAll("[name=att]:checked"), function (c) { return c.value; });
    OH.api("/api/oh/joint/reviews", { method: "POST", body: { month: month(), held_on: f.held_on.value, attendees: att, decisions: f.decisions.value, minutes: f.minutes.value } })
      .then(function () { location.href = "/oh/review/minutes?month=" + month(); }).catch(err);
  }

  OH.boot({ title: "Monthly joint review", title_ml: "പ്രതിമാസ സംയുക്ത അവലോകനം", filters: false, onReady: function (m) { me = m; if (minutesMode) minutes(); else load(); } });
})();
