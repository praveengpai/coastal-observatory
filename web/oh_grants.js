/* Surveyor permissions page (Wave 2). Admin and coordinator tick capabilities per surveyor. No inline script. */
(function () {
  "use strict";
  var D = null;

  function render() {
    OH.headline(document.getElementById("headline"),
      OH.t(D.surveyors.length + " surveyors. Grant field permissions one person at a time.",
           D.surveyors.length + " സർവേയർമാർ. ഓരോരുത്തർക്കും വെവ്വേറെ അനുമതി നൽകുക."), "onehealth");
    var cols = [{ key: "username", label: "Surveyor", fmt: function (v, r) { return OH.esc(v) + (r.full_name ? " · " + OH.esc(r.full_name) : "") + (r.active ? "" : " (inactive)"); } }];
    D.capabilities.forEach(function (c) {
      cols.push({ key: c.key, label: c.en, fmt: function (v, r) {
        var on = r.capabilities.indexOf(c.key) >= 0;
        return '<input type="checkbox" data-u="' + OH.esc(r.username) + '" data-c="' + OH.esc(c.key) + '"' + (on ? " checked" : "") + ' aria-label="' + OH.esc(c.en + " " + r.username) + '">';
      } });
    });
    var el = document.getElementById("grid");
    OH.table(el, cols, D.surveyors);
    Array.prototype.forEach.call(el.querySelectorAll("input[data-u]"), function (cb) {
      cb.addEventListener("change", function () {
        var u = cb.getAttribute("data-u"), c = cb.getAttribute("data-c"), msg = document.getElementById("msg");
        OH.api("/api/w2/grants/" + encodeURIComponent(u) + "/" + encodeURIComponent(c), { method: "PUT", body: { on: cb.checked } })
          .then(function () { msg.textContent = (cb.checked ? "Granted " : "Withdrawn ") + c + " for " + u + "."; })
          .catch(function (e) { msg.textContent = "Could not save: " + e.message; cb.checked = !cb.checked; });
      });
    });
  }

  function load() { OH.api("/api/w2/grants").then(function (d) { D = d; render(); })
    .catch(function (e) { document.getElementById("headline").textContent = e.message; }); }

  OH.boot({ title: "Surveyor permissions", title_ml: "സർവേയർ അനുമതികൾ", pillar: "onehealth", filters: false, onReady: load });
})();
