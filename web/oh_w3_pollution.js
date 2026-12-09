/* E10 pollution and land use page. Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var RECORD = ["admin", "coordinator", "scientist", "lab", "surveyor", "ward"];
  var demo = new URLSearchParams(location.search).get("demo") === "1";
  var can = false, tab = "air";
  function $(id) { return document.getElementById(id); }
  function url(p, extra) { return p + "?" + (demo ? "demo=1&" : "") + (extra || ""); }
  function say(t) { $("msg").textContent = t; }
  function when(v) { return OH.esc(String(v || "").slice(0, 16).replace("T", " ")); }
  function lvl(v) { return OH.risk(v); }
  function fail(el) { return function (e) { el.textContent = e.status === 403 ? "Your role cannot see this." : "Could not load: " + e.message; }; }
  function wardFmt(v) { return v == null ? "" : "Ward " + OH.esc(v); }
  function sig(el, list) {
    el.innerHTML = list.length ? '<ul>' + list.map(function (s) { return "<li>" + lvl(s.severity) + " " + OH.esc(s.title_en) + (demo ? " (would be raised)" : "") + "</li>"; }).join("") + "</ul>"
      : '<p class="oh-src">No signal from this rule today.</p>';
  }

  /* form(el, title, fields [{n,l,t,opts}], url, after) : a small accessible form; files post as multipart */
  function form(el, title, fields, path, after, file) {
    if (!can || demo) return;
    var f = document.createElement("form"); f.className = "oh-form";
    f.innerHTML = '<h3 style="grid-column:1/-1;margin:8px 0 0;font-size:14px">' + OH.esc(title) + "</h3>" + fields.map(function (x) {
      var id = "f" + Math.random().toString(36).slice(2, 8);
      if (x.opts) return '<label for="' + id + '">' + OH.esc(x.l) + '<select id="' + id + '" name="' + x.n + '">' + x.opts.map(function (o) { return "<option>" + OH.esc(o) + "</option>"; }).join("") + "</select></label>";
      if (x.t === "checkbox") return '<label for="' + id + '"><span>' + OH.esc(x.l) + '</span><input id="' + id + '" type="checkbox" name="' + x.n + '"></label>';
      return '<label for="' + id + '">' + OH.esc(x.l) + '<input id="' + id + '" name="' + x.n + '" type="' + (x.t || "text") + '"' + (x.req ? " required" : "") + (x.t === "number" ? ' step="any"' : "") + "></label>";
    }).join("") + '<button class="oh-btn primary" type="submit">Save</button>';
    f.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var body;
      if (file) body = new FormData(f);
      else {
        body = {};
        fields.forEach(function (x) { var i = f.elements[x.n], v = x.t === "checkbox" ? i.checked : i.value; if (v === "" || v == null) return; body[x.n] = x.t === "number" ? Number(v) : v; });
        if (body.observed_at && body.observed_at.length === 16) body.observed_at += ":00";
        if (x_list(path)) body = [body];
      }
      OH.api(path, { method: "POST", body: body }).then(function (r) {
        say("Saved" + (r.ok != null ? ": " + r.ok + " rows accepted, " + r.rejected + " rejected" + (r.errors && r.errors.length ? " (row " + r.errors[0].row + ": " + r.errors[0].reason + ")" : "") : "") + (r.signals ? ". Signals raised or updated: " + r.signals : "") + ".");
        f.reset(); after();
      }).catch(function (e) { say("Not saved: " + e.message); });
    });
    el.appendChild(f);
  }
  function x_list(p) { return p === "/api/oh/pollution/air"; }
  function csvForm(el, title, path, after) { form(el, title, [{ n: "file", l: "CSV file", t: "file", req: true }], path, after, true); }

  var loaders = {
    air: function () {
      OH.api(url("/api/oh/pollution/air")).then(function (a) {
        sig($("air-signals"), a.signals);
        OH.table($("air-daily"), [{ key: "day", label: "Day" }, { key: "station", label: "Station" }, { key: "ward_id", label: "Ward", fmt: wardFmt },
          { key: "pm25", label: "PM2.5" }, { key: "pm10", label: "PM10" }, { key: "no2", label: "NO2" }, { key: "so2", label: "SO2" }, { key: "o3", label: "O3" }, { key: "co", label: "CO" },
          { key: "aqi", label: "AQI" }, { key: "category", label: "Category", fmt: function (v, r) { return v ? lvl(r.risk) + " " + OH.esc(v) : ""; } }],
          a.daily, { csv: "air_daily_aqi.csv", empty: "No air readings yet. Upload a CSV (station, datetime, pm2.5, pm10, no2, so2, o3, co) or add a reading below; the CAAQMS feed is not connected (stations: " + a.connector.stations.join(", ") + ")." });
        OH.table($("air-readings"), [{ key: "observed_at", label: "When", fmt: when }, { key: "station", label: "Station" }, { key: "pm25", label: "PM2.5" },
          { key: "pm10", label: "PM10" }, { key: "no2", label: "NO2" }, { key: "so2", label: "SO2" }, { key: "o3", label: "O3" }, { key: "co", label: "CO" }, { key: "aqi", label: "AQI" }],
          a.readings.slice(0, 50), { csv: "air_readings.csv", empty: "No readings." });
      }).catch(fail($("air-daily")));
      if (!$("air-forms").children.length) {
        form($("air-forms"), "Add a reading", [{ n: "station", l: "Station", req: true }, { n: "observed_at", l: "Date and time", t: "datetime-local", req: true }, { n: "ward_id", l: "Ward", t: "number" },
          { n: "pm25", l: "PM2.5 ug/m3", t: "number" }, { n: "pm10", l: "PM10 ug/m3", t: "number" }, { n: "no2", l: "NO2 ug/m3", t: "number" }, { n: "so2", l: "SO2 ug/m3", t: "number" },
          { n: "o3", l: "O3 ug/m3", t: "number" }, { n: "co", l: "CO mg/m3", t: "number" }], "/api/oh/pollution/air", loaders.air);
        csvForm($("air-forms"), "Upload readings CSV", "/api/oh/pollution/air/csv", loaders.air);
      }
    },
    waste: function () {
      OH.api(url("/api/oh/pollution/waste")).then(function (r) {
        $("waste-partner").innerHTML = OH.badge("tbc") + " Cleared by the LSGI or " + OH.esc(r.partner.name) + ".";
        OH.table($("waste-hot"), [{ key: "ward_id", label: "Ward", fmt: wardFmt }, { key: "score", label: "Hotspot score" }, { key: "level", label: "Level", fmt: lvl },
          { key: "open", label: "Open", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } }, { key: "near_water", label: "Near water" }, { key: "burning", label: "Burning" },
          { key: "cleared", label: "Cleared", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } }], r.hotspots, { csv: "waste_hotspots.csv", empty: "No waste reports yet. Ward workers and surveyors can report a dump below; open reports score by type, size, water and burning." });
        sig($("waste-list"), r.signals);
        var box = document.createElement("div"); $("waste-list").appendChild(box);
        OH.table(box, [{ key: "id", label: "No." }, { key: "ward_id", label: "Ward", fmt: wardFmt }, { key: "kind", label: "Type" }, { key: "size", label: "Size" },
          { key: "near_water", label: "Near water", fmt: function (v) { return v ? "yes" : "no"; } }, { key: "burning", label: "Burning", fmt: function (v) { return v ? "yes" : "no"; } },
          { key: "reported_on", label: "Reported" }, { key: "status", label: "Status" }, { key: "cleared_by", label: "Cleared by" },
          { key: "id", label: "", fmt: function (v, row) { return can && !demo && row.status === "open" ? '<button type="button" class="oh-btn small" data-clear="' + OH.esc(v) + '">Mark cleared (LSGI)</button>' : ""; } }],
          r.reports, { csv: "waste_reports.csv", empty: "No reports." });
        box.addEventListener("click", function (e) {
          var id = e.target.getAttribute && e.target.getAttribute("data-clear");
          if (id) OH.api("/api/oh/pollution/waste/" + id + "/clear", { method: "POST", body: { cleared_by: "lsgi" } }).then(loaders.waste).catch(function (x) { say(x.message); });
        });
      }).catch(fail($("waste-hot")));
      if (!$("waste-forms").children.length) form($("waste-forms"), "Report a dump", [{ n: "ward_id", l: "Ward", t: "number", req: true },
        { n: "kind", l: "Type", opts: ["plastic", "mixed", "biomedical", "carcass", "e_waste"] }, { n: "size", l: "Size", opts: ["small", "medium", "large"] },
        { n: "lat", l: "Latitude", t: "number" }, { n: "lon", l: "Longitude", t: "number" }, { n: "near_water", l: "Near a water body", t: "checkbox" },
        { n: "burning", l: "Being burnt", t: "checkbox" }, { n: "note", l: "Note (no names)" }], "/api/oh/pollution/waste", loaders.waste);
    },
    water: function () {
      OH.api(url("/api/oh/pollution/events")).then(function (r) {
        OH.table($("water-list"), [{ key: "event_date", label: "Date" }, { key: "kind", label: "Event" }, { key: "ward_id", label: "Ward", fmt: wardFmt }, { key: "severity", label: "Severity" },
          { key: "litter_category", label: "Litter category" }, { key: "litter_count", label: "Count" }, { key: "transect_m", label: "Surveyed m" }, { key: "per_100m", label: "Per 100 m" },
          { key: "ref", label: "Fish-kill ref" }, { key: "note", label: "Note" }], r.events, { csv: "water_pollution_events.csv", empty: "No events yet. Record an oil spill, sewage outfall, industrial discharge, fish-kill link or a beach litter survey below." });
      }).catch(fail($("water-list")));
      if (!$("water-forms").children.length) form($("water-forms"), "Record an event or litter count", [{ n: "kind", l: "Event", opts: ["oil_spill", "sewage_outfall", "industrial_discharge", "fish_kill_ref", "beach_litter"] },
        { n: "ward_id", l: "Ward", t: "number" }, { n: "event_date", l: "Date", t: "date" }, { n: "severity", l: "Severity", opts: ["", "minor", "moderate", "major"] },
        { n: "ref", l: "Fish-kill record id" }, { n: "litter_category", l: "Litter category", opts: ["", "plastic", "fishing_gear", "foam", "rubber", "glass_metal", "cloth", "paper_wood", "medical_sanitary", "other"] },
        { n: "litter_count", l: "Items counted", t: "number" }, { n: "transect_m", l: "Beach length surveyed (m)", t: "number" }, { n: "note", l: "Note" }], "/api/oh/pollution/events", loaders.water);
    },
    land: function () {
      OH.api(url("/api/oh/pollution/land")).then(function (r) {
        $("land-product").innerHTML = OH.badge("tbc") + " Source: " + OH.esc(r.product.name) + " (not connected). Enter shares by hand or upload a CSV.";
        OH.table($("land-change"), [{ key: "ward_id", label: "Ward", fmt: wardFmt }, { key: "from", label: "From" }, { key: "to", label: "To" }].concat(r.classes.map(function (c) {
          return { key: "delta", label: c + " (pp)", fmt: function (d) { return d && d[c] != null ? OH.esc(d[c]) : ""; } }; })).concat([
          { key: "mangrove_loss_pct", label: "Mangrove loss %" }, { key: "mangrove_flag", label: "Mangrove loss flag", fmt: function (v) { return v ? lvl("warning") + " Flag" : "no"; } }]),
          r.changes, { csv: "land_use_change.csv", empty: "No land-use data yet. Enter yearly shares per ward (two or more years show change), or upload a CSV with ward_id, year, mangrove, wetland, builtup, agriculture, aquaculture, water." });
        OH.table($("land-rows"), [{ key: "ward_id", label: "Ward", fmt: wardFmt }, { key: "year", label: "Year" }].concat(r.classes.map(function (c) { return { key: c, label: c + " %" }; })).concat([{ key: "source", label: "Source" }]),
          r.rows, { csv: "land_use_shares.csv", empty: "No rows." });
      }).catch(fail($("land-change")));
      if (!$("land-forms").children.length) {
        form($("land-forms"), "Enter land-use shares (percent of area)", [{ n: "ward_id", l: "Ward", t: "number", req: true }, { n: "year", l: "Year", t: "number", req: true }].concat(
          ["mangrove", "wetland", "builtup", "agriculture", "aquaculture", "water"].map(function (c) { return { n: c, l: c + " %", t: "number" }; })), "/api/oh/pollution/land", loaders.land);
        csvForm($("land-forms"), "Upload land-use CSV", "/api/oh/pollution/land/csv", loaders.land);
      }
    },
    burden: function () {
      OH.api(url("/api/oh/pollution/burden")).then(function (r) {
        $("burden-method").textContent = "How it is scored: " + r.method + ".";
        OH.table($("burden"), [{ key: "ward_id", label: "Ward", fmt: wardFmt }, { key: "score", label: "Score 0-100" }, { key: "level", label: "Level", fmt: lvl },
          { key: "parts", label: "Air / waste / water / land", fmt: function (p) { return OH.esc([p.air, p.waste, p.water, p.land].join(" / ")); } },
          { key: "open_waste", label: "Open waste reports", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } },
          { key: "missing", label: "No data for", fmt: function (m) { return OH.esc((m || []).join(", ")); } }], r.wards, { csv: "ward_pollution_burden.csv", empty: "No wards can be scored yet. Enter air readings with a ward, waste reports, events or land-use data." });
      }).catch(fail($("burden")));
    }
  };

  function show(t) {
    tab = t;
    ["air", "waste", "water", "land", "burden"].forEach(function (k) { $("p-" + k).hidden = k !== t; });
    Array.prototype.forEach.call(document.querySelectorAll("#tabs button"), function (b) { b.setAttribute("aria-selected", b.getAttribute("data-tab") === t ? "true" : "false"); });
    loaders[t]();
  }

  OH.boot({ title: "Pollution and land use", title_ml: "മലിനീകരണവും ഭൂവിനിയോഗവും", pillar: "environment", filters: false,
    onReady: function (me) {
      can = RECORD.indexOf(me.role) >= 0;
      $("demo").checked = demo; $("demo-banner").hidden = !demo;
      $("demo").addEventListener("change", function (e) { location.search = e.target.checked ? "?demo=1" : ""; });
      $("tabs").addEventListener("click", function (e) { var t = e.target.getAttribute("data-tab"); if (t) show(t); });
      OH.api(url("/api/oh/pollution/summary")).then(function (s) {
        OH.headline($("headline"), s.headline, "environment");
        var c = s.cards;
        OH.cards($("cards"), [{ label: "Wards scored", label_ml: "വിലയിരുത്തിയ വാർഡുകൾ", value: c.wards_scored }, { label: "Stations with poor air today", label_ml: "മോശം വായു", value: c.poor_air_stations },
          { label: "Open waste reports", label_ml: "തുറന്ന മാലിന്യ റിപ്പോർട്ടുകൾ", value: c.open_waste }, { label: "Wards with mangrove loss", label_ml: "കണ്ടൽ നഷ്ടം", value: c.mangrove_flags },
          { label: "Signals", label_ml: "സിഗ്നലുകൾ", value: c.signals }]);
      }).catch(function (e) { $("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
      show("air");
    } });
})();
