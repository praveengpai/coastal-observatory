/* Livelihood, food security and equity page (H6, X13). Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var RECORD = ["asha", "jphn", "coordinator", "admin", "surveyor"];
  function el(id) { return document.getElementById(id); }
  function n(v) { return v == null ? "<5" : OH.esc(v); }
  function rs(v) { return v == null ? "<5" : OH.esc(Math.round(v).toLocaleString("en-IN")); }
  function pct(v) { return v == null ? "" : Math.round(v * 100) + "%"; }
  function msg(t) { el("msg").textContent = t; }
  function report(r) { return r.ok + " saved, " + r.rejected + " rejected" + (r.errors && r.errors.length ? ": " + r.errors.slice(0, 3).map(function (x) { return "row " + x.row + " " + x.reason; }).join("; ") : ""); }

  function load() {
    OH.api("/api/oh/livelihood/summary").then(function (s) {
      OH.headline(el("headline"), OH.t(s.headline, s.headline_ml), "human");
      el("tbc").hidden = !s.placeholder; el("ban").hidden = !s.ban_active;
      var c = s.cards;
      OH.cards(el("cards"), [
        { label: "Anganwadi centres reporting", label_ml: "റിപ്പോർട്ട് ചെയ്യുന്ന അങ്കണവാടികൾ", value: c.centres_reporting, sub: "of " + c.centres },
        { label: "Centres with SAM", label_ml: "SAM ഉള്ള കേന്ദ്രങ്ങൾ", value: c.sam_centres },
        { label: "Wards with high severe food insecurity", label_ml: "ഭക്ഷ്യ അരക്ഷിതത്വം കൂടിയ വാർഡുകൾ", value: c.fies_wards_high, sub: "of " + c.fies_wards + " scored" },
        { label: "Fishing days lost, latest month", label_ml: "നഷ്ടപ്പെട്ട മത്സ്യബന്ധന ദിവസങ്ങൾ", value: c.fishing_days_lost_latest == null ? "none" : c.fishing_days_lost_latest },
        { label: "Illness episodes", label_ml: "രോഗ എപ്പിസോഡുകൾ", value: c.episodes },
        { label: "Cost of illness (Rs)", label_ml: "രോഗച്ചെലവ് (രൂപ)", value: c.cost_total_rs == null ? null : Math.round(c.cost_total_rs).toLocaleString("en-IN") }
      ]);
      OH.table(el("awc"), [
        { key: "name", label: "Centre" }, { key: "ward", label: "Ward" }, { key: "month", label: "Month" },
        { key: "children_enrolled", label: "Enrolled" }, { key: "weighed", label: "Weighed" },
        { key: "underweight", label: "Underweight", fmt: n }, { key: "stunted", label: "Stunted", fmt: n }, { key: "wasted", label: "Wasted", fmt: n },
        { key: "sam", label: "SAM", fmt: n }, { key: "mam", label: "MAM", fmt: n },
        { key: "plw_covered", label: "Women covered" }, { key: "thr_children", label: "THR children" }, { key: "thr_plw", label: "THR women" }
      ], s.anganwadi, { csv: "anganwadi_latest.csv", empty: "No centres yet." });
      OH.table(el("fies"), [
        { key: "ward", label: "Ward" }, { key: "households", label: "Households", fmt: n },
        { key: "severe_share", label: "Severe", fmt: function (v, r) { return r.enough ? pct(v) : "too few"; } },
        { key: "moderate_plus_share", label: "Moderate or severe", fmt: function (v) { return pct(v); } },
        { key: "mean_raw", label: "Mean score (0-8)" }
      ], s.fies, { csv: "fies_by_ward.csv", empty: "No FIES surveys yet." });
      OH.trend(el("trend"), s.fishing.map(function (r) { return { x: r.month, y: r.days_lost }; }));
      OH.table(el("fish"), [
        { key: "month", label: "Month" }, { key: "households", label: "Households" }, { key: "days_at_sea", label: "At sea" },
        { key: "lost_weather", label: "Weather" }, { key: "lost_illness", label: "Illness" }, { key: "lost_ban", label: "Ban" },
        { key: "catch_kg", label: "Catch kg" }
      ], s.fishing, { csv: "fishing_days.csv", empty: "No fishing days yet." });
      var strata = s.economics.by_stratum;
      OH.table(el("equity"), [
        { key: "dimension", label: "Stratum" }, { key: "group", label: "Group" },
        { key: "episodes", label: "Episodes", fmt: n }, { key: "days_lost", label: "Days lost", fmt: n },
        { key: "mean_cost_rs", label: "Mean cost (Rs)", fmt: rs }
      ], strata, { csv: "equity_breakdown.csv", empty: "No illness episodes in this period." });
      var o = s.economics.overall;
      OH.cards(el("coi"), [
        { label: "Episodes", value: o.episodes }, { label: "Workdays lost", label_ml: "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", value: o.days_lost },
        { label: "Medical (Rs)", value: Math.round(o.medical_rs) }, { label: "Transport (Rs)", value: Math.round(o.transport_rs) },
        { label: "Lost wages (Rs)", value: Math.round(o.wages_rs), sub: "at Rs " + s.economics.daily_wage_rs + " a day" }
      ]);
      OH.table(el("coi-ward"), [
        { key: "ward", label: "Ward" }, { key: "month", label: "Month" }, { key: "episodes", label: "Episodes", fmt: n },
        { key: "days_lost", label: "Days lost", fmt: n }, { key: "total_rs", label: "Total cost (Rs)", fmt: rs }
      ], s.economics.by_ward_month, { csv: "cost_of_illness_ward_month.csv", empty: "No episodes." });
      var v = s.silver;
      OH.cards(el("silver"), [
        { label: "Skills registered", value: v.registered }, { label: "Older persons with skills", label_ml: "കഴിവുള്ള വയോജനങ്ങൾ", value: v.older_with_skills },
        { label: "Willing to work or volunteer", value: v.willing }, { label: "Matched to an opportunity", value: v.matched }
      ]);
      var sel = el("awc-centre");
      if (sel) sel.innerHTML = s.anganwadi.map(function (x) { return '<option value="' + OH.esc(x.centre_code) + '">' + OH.esc(x.name) + "</option>"; }).join("");
    }).catch(function (e) { el("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
  }

  function formData(form, ints) {
    var o = {};
    Array.prototype.forEach.call(new FormData(form).entries(), function (kv) { if (kv[1] !== "") o[kv[0]] = kv[1]; });
    return o;
  }
  function post(id, url, shape) {
    el(id).addEventListener("submit", function (ev) {
      ev.preventDefault();
      OH.api(url, { method: "POST", body: shape(ev.target) }).then(function (r) { msg(report(r)); load(); })
        .catch(function (e) { msg("Not saved: " + e.message); });
    });
  }

  OH.boot({ title: "Livelihood, food security and equity", title_ml: "ഉപജീവനം, ഭക്ഷ്യ സുരക്ഷ, തുല്യത", pillar: "human", filters: false,
    onReady: function (me) {
      load();
      if (RECORD.indexOf(me.role) >= 0) el("entry-panel").hidden = false;
      post("f-awc", "/api/oh/livelihood/anganwadi", function (f) { return [formData(f)]; });
      post("f-fish", "/api/oh/livelihood/fishing", function (f) { return [formData(f)]; });
      post("u-awc", "/api/oh/livelihood/anganwadi/csv", function (f) { return new FormData(f); });
      post("u-fish", "/api/oh/livelihood/fishing/csv", function (f) { return new FormData(f); });
      post("u-prof", "/api/oh/livelihood/profile/csv", function (f) { return new FormData(f); });
      el("f-cea").addEventListener("submit", function (ev) {
        ev.preventDefault();
        var d = formData(ev.target);
        ["programme_cost_rs", "baseline_cases", "reduction", "saved_per_case_rs"].forEach(function (k) { d[k] = Number(d[k] || 0); });
        OH.api("/api/oh/livelihood/cea", { method: "POST", body: d }).then(function (r) {
          el("cea-out").textContent = "Cases averted " + r.cases_averted + "; net cost Rs " + r.net_cost_rs + "; per case averted " +
            (r.cost_per_case_averted_rs == null ? "n/a" : "Rs " + r.cost_per_case_averted_rs) + "; DALYs averted " +
            (r.dalys_averted == null ? "n/a" : r.dalys_averted) + "; per DALY " + (r.cost_per_daly_averted_rs == null ? "n/a" : "Rs " + r.cost_per_daly_averted_rs) +
            (r.placeholder_weights ? " (DALY weights are placeholders)" : "");
        }).catch(function (e) { el("cea-out").textContent = "Check the inputs: " + e.message; });
      });
    } });
})();
