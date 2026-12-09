/* X9 citizen science (mobile, Malayalam first). Citizens submit samples / observations and see only their own;
   scientists see the QC queue and accept or reject. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var esc = OH.esc;
  var QCL = { pending: ["Waiting for check", "പരിശോധനയ്ക്ക് കാത്തിരിക്കുന്നു"], accepted: ["Accepted", "അംഗീകരിച്ചു"], rejected: ["Rejected", "നിരസിച്ചു"], na: ["", ""] };
  var KINDS = { fish_kill: ["Fish kill", "മീൻ ചത്തുപൊങ്ങി"], foul_water: ["Foul water", "ദുർഗന്ധമുള്ള വെള്ളം"], algal_bloom: ["Algal bloom", "പായൽ / നിറം മാറ്റം"],
                dead_animal: ["Dead animal", "ചത്ത മൃഗം"], bather_illness: ["Illness after bathing", "കുളിച്ചശേഷം അസുഖം"], other: ["Other", "മറ്റുള്ളവ"] };

  function qcLabel(s) { var l = QCL[s] || [s, ""]; return l[0] ? OH.bi(l[0], l[1]) : ""; }
  function lbl(en, ml) { return "<span>" + esc(ml) + '</span><span class="oh-ml">' + esc(en) + "</span>"; }

  function home(me) {
    $("c-home").innerHTML = '<button type="button" class="oh-btn primary big" id="b-sample">' + lbl("Submit a water sample", "സാമ്പിൾ നൽകുക") + "</button>" +
      '<button type="button" class="oh-btn big" id="b-obs">' + lbl("Report what I saw", "കണ്ടത് അറിയിക്കുക") + "</button>";
    $("b-sample").addEventListener("click", function () { form("sample"); });
    $("b-obs").addEventListener("click", function () { form("obs"); });
  }

  function gpsFill() {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(function (p) {
      $("f-lat").value = p.coords.latitude.toFixed(5); $("f-lon").value = p.coords.longitude.toFixed(5);
      $("f-gps").textContent = "GPS ✓";
    }, function () { $("f-gps").textContent = "GPS: type the position"; }, { enableHighAccuracy: true, timeout: 10000 });
  }

  function siteOptions(sites) {
    return '<option value="">-</option>' + sites.map(function (s) { return '<option value="' + esc(s.code) + '">' + esc(s.code + " " + s.name) + "</option>"; }).join("");
  }

  function form(kind) {
    var box = $("c-form"); box.hidden = false;
    OH.api("/api/oh/places").then(function (pl) {
      var sites = pl.sites.filter(function (s) { return ["canal", "bathing", "landing_centre"].indexOf(s.kind) >= 0; });
      var h = '<form id="f" class="oh-form"><label>' + lbl("Place", "സ്ഥലം") + '<select id="f-site">' + siteOptions(sites) + "</select></label>";
      if (kind === "sample") {
        h += '<label>' + lbl("TDS (ppm)", "ടിഡിഎസ്") + '<input id="f-tds" inputmode="decimal"></label>' +
             '<label>' + lbl("pH", "പിഎച്ച്") + '<input id="f-ph" inputmode="decimal"></label>' +
             '<label>' + lbl("Aquadip result", "അക്വാഡിപ് ഫലം") + '<select id="f-aq"><option value="">-</option><option value="pos">Positive / പോസിറ്റീവ്</option><option value="neg">Negative / നെഗറ്റീവ്</option></select></label>';
      } else {
        h += '<label>' + lbl("What did you see?", "എന്താണ് കണ്ടത്?") + '<select id="f-kind">' + Object.keys(KINDS).map(function (k) { return '<option value="' + k + '">' + esc(KINDS[k][1] + " / " + KINDS[k][0]) + "</option>"; }).join("") + "</select></label>";
      }
      h += '<label>' + lbl("Note", "കുറിപ്പ്") + '<textarea id="f-note" rows="2" maxlength="300"></textarea></label>' +
           '<input type="hidden" id="f-lat"><input type="hidden" id="f-lon"><p id="f-gps" class="oh-src">GPS…</p>' +
           '<button type="submit" class="oh-btn primary big">' + lbl("Send", "അയയ്ക്കുക") + '</button><p id="f-msg" aria-live="polite"></p></form>';
      box.innerHTML = h; gpsFill();
      $("f").addEventListener("submit", function (ev) {
        ev.preventDefault();
        var body = { oh_site_code: $("f-site").value, lat: $("f-lat").value, lon: $("f-lon").value, note: $("f-note").value };
        if (kind === "sample") body.readings = { tds: $("f-tds").value, ph: $("f-ph").value, aquadip: $("f-aq").value };
        else body.kind = $("f-kind").value;
        OH.api(kind === "sample" ? "/api/oh/pilots/citizen/samples" : "/api/oh/pilots/citizen/observations", { method: "POST", body: body })
          .then(function (r) { box.hidden = true; mine(); $("oh-headline").textContent = "നന്ദി! Thank you. " + (r.sample_code || r.obs_code); })
          .catch(function (e) { $("f-msg").className = "oh-err"; $("f-msg").textContent = e.message; });
      });
    });
  }

  function mine() {
    OH.api("/api/oh/pilots/citizen/mine").then(function (d) {
      var h = "<h2>" + lbl("My submissions", "എന്റെ സമർപ്പണങ്ങൾ") + "</h2>";
      var items = d.samples.map(function (s) { return [s.collected_at, "Sample " + s.sample_code + " " + (s.oh_site_code || ""), s.qc_status, (s.results || []).map(function (r) { return r.test_code + " " + (r.result || r.value); }).join(", ")]; })
        .concat(d.observations.map(function (o) { return [o.observed_at, KINDS[o.kind][0] + " " + o.obs_code, o.qc_status, o.qc_note || ""]; }));
      items.sort(function (a, b) { return a[0] < b[0] ? 1 : -1; });
      h += items.length ? "<ul>" + items.map(function (i) { return "<li>" + esc(i[1]) + " · " + qcLabel(i[2]) + (i[3] ? '<span class="oh-ml">' + esc(i[3]) + "</span>" : "") + "</li>"; }).join("") + "</ul>" : '<p class="oh-ml">Nothing yet. ഇതുവരെ ഒന്നുമില്ല.</p>';
      $("c-mine").innerHTML = h;
      OH.headline($("oh-headline"), items.length + " submissions. " + items.filter(function (i) { return i[2] === "accepted"; }).length + " accepted. / " + items.length + " സമർപ്പണങ്ങൾ.", "environment");
    });
  }

  function qc() {
    var box = $("c-qc"); box.hidden = false;
    OH.api("/api/oh/pilots/qc").then(function (d) {
      var h = "<h2>QC queue · പരിശോധനാ ക്യൂ</h2>";
      var rows = d.samples.map(function (s) { return { kind: "sample", code: s.sample_code, text: "Sample at " + (s.oh_site_code || "?") + " " + JSON.stringify(s.readings) + " " + (s.note || "") + " (" + s.lat + ", " + s.lon + ")" }; })
        .concat(d.observations.map(function (o) { return { kind: "observation", code: o.obs_code, text: KINDS[o.kind][0] + " at " + (o.oh_site_code || "?") + " " + (o.note || "") }; }));
      h += rows.length ? rows.map(function (r) {
        return '<div class="oh-card"><div class="l">' + esc(r.code + ": " + r.text) + '</div><button type="button" class="oh-btn small primary" data-k="' + r.kind + '" data-c="' + esc(r.code) + '" data-d="accept">Accept</button> ' +
               '<button type="button" class="oh-btn small" data-k="' + r.kind + '" data-c="' + esc(r.code) + '" data-d="reject">Reject</button></div>';
      }).join("") : "<p>Queue is empty.</p>";
      box.innerHTML = h;
      box.addEventListener("click", function (ev) {
        var b = ev.target.closest("button[data-d]"); if (!b) return;
        OH.api("/api/oh/pilots/qc/" + b.dataset.k + "/" + encodeURIComponent(b.dataset.c), { method: "POST", body: { decision: b.dataset.d } }).then(qc);
      }, { once: true });
    });
  }

  OH.boot({ title: "Citizen science", title_ml: "പൗര ശാസ്ത്രം", pillar: "environment", filters: false, onReady: function (me) {
    if (me.role === "citizen") { home(me); mine(); }
    else { $("c-home").hidden = true; $("c-mine").hidden = true; OH.headline($("oh-headline"), "Citizen submissions waiting for a scientist's check.", "environment"); qc(); }
  } });
})();
