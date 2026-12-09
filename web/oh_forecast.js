/* Early-warning forecast page (X5 Phases 2-3). Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var me = null, meta = null;
  function $(id) { return document.getElementById(id); }
  function say(id, txt) { $(id).textContent = txt; }
  function dname(code) { var d = (meta.diseases || []).filter(function (x) { return x.code === code; })[0]; return d ? OH.t(d.en, d.ml) : code; }
  function pct(v) { return v == null ? "n/a" : Math.round(v * 100) + "%"; }
  function num(v) { return v == null ? "n/a" : v; }

  function chart(hist, fr) {
    var el = $("chart");
    if (!hist.length && !fr.length) { el.innerHTML = '<p class="oh-ml">No data for this place and disease yet.</p>'; return; }
    var pts = hist.map(function (h) { return { x: h.week, y: h.cases, kind: "h" }; })
      .concat(fr.map(function (f) { return { x: f.target_week, y: f.mean, lo: f.lo, hi: f.hi, kind: "f" }; }));
    var max = Math.max.apply(0, pts.map(function (p) { return Math.max(p.y || 0, p.hi || 0); })) || 1, W = 600, H = 160, n = pts.length;
    function X(i) { return 30 + (W - 40) * i / Math.max(1, n - 1); }
    function Y(v) { return H - 10 - (H - 25) * v / max; }
    var s = '<svg class="oh-trend" viewBox="0 0 ' + W + " " + (H + 15) + '" role="img" aria-label="Weekly verified cases and forecast">';
    var fi = pts.map(function (p, i) { return p.kind === "f" && p.hi != null ? i : -1; }).filter(function (i) { return i >= 0; });
    if (fi.length) {
      var up = fi.map(function (i) { return X(i) + "," + Y(pts[i].hi); }), dn = fi.slice().reverse().map(function (i) { return X(i) + "," + Y(pts[i].lo); });
      s += '<polygon points="' + up.concat(dn).join(" ") + '" fill="var(--oh-x)" opacity="0.2"><title>80% interval</title></polygon>';
    }
    var line = pts.map(function (p, i) { return p.y == null ? null : X(i) + "," + Y(p.y); }).filter(Boolean);
    s += '<polyline fill="none" stroke="var(--oh-x)" stroke-width="2" points="' + line.join(" ") + '"/>';
    pts.forEach(function (p, i) {
      if (p.y == null) return;
      s += '<circle cx="' + X(i) + '" cy="' + Y(p.y) + '" r="' + (p.kind === "f" ? 4 : 2) + '" fill="' + (p.kind === "f" ? "var(--oh-watch)" : "var(--oh-x)") +
        '"><title>' + OH.esc(p.x + ": " + p.y + (p.kind === "f" ? " (forecast " + p.lo + " to " + p.hi + ")" : "")) + "</title></circle>";
    });
    el.innerHTML = s + "</svg>";
  }

  function loadSeries() {
    var u = $("unit").value, d = $("disease").value;
    if (!u || !d) { chart([], []); $("ftable").innerHTML = ""; return; }
    OH.api("/api/w2/forecast/series?unit=" + encodeURIComponent(u) + "&disease=" + encodeURIComponent(d)).then(function (r) {
      chart(r.history, r.forecast);
      OH.table($("ftable"), [
        { key: "horizon", label: "Weeks ahead" }, { key: "target_week", label: "Week of" },
        { key: "mean", label: "Expected cases", fmt: function (v, r) { return r.small ? "fewer than 5" : num(v); } },
        { key: "lo", label: "Low (10%)", fmt: function (v, r) { return r.small ? "" : num(v); } },
        { key: "hi", label: "High (90%)", fmt: function (v, r) { return r.small ? "" : num(v); } },
        { key: "model", label: "Model" }, { key: "reason", label: "Why this model" }
      ], r.forecast, { csv: "forecast_" + u + "_" + d + ".csv", empty: "No forecast made yet." });
    }).catch(function (e) { say("ftable", "Could not load: " + e.message); });
  }

  function loadAnomalies() {
    OH.api("/api/w2/forecast/anomalies").then(function (r) {
      OH.table($("anomalies"), [
        { key: "label", label: "Place" }, { key: "disease", label: "Disease", fmt: function (v) { return OH.esc(dname(v)); } },
        { key: "count", label: "Verified cases", fmt: function (v) { return v == null ? "&lt;5" : OH.esc(v); } },
        { key: "severity", label: "Level", fmt: function (v) { return OH.risk(v); } },
        { key: "flagged", label: "Flagged by", fmt: function (v) { return OH.esc((v || []).join(", ")); } }
      ], r.rows.filter(function (x) { return x.flagged.length; }), { csv: "anomaly_flags.csv", empty: "No flags in the latest week" + (r.week_start ? " (" + r.week_start + ")." : ".") });
    }).catch(function (e) { say("anomalies", "Could not load: " + e.message); });
  }

  function loadStock() {
    OH.api("/api/w2/forecast/stock/check").then(function (r) {
      OH.table($("stock"), [
        { key: "scope", label: "Facility or ward" }, { key: "item_en", label: "Item" }, { key: "qty", label: "In stock" },
        { key: "min_level", label: "Minimum" }, { key: "expected_need_4w", label: "Expected need, 4 weeks", fmt: function (v) { return v == null ? "n/a" : OH.esc(v); } },
        { key: "status", label: "Status", fmt: function (v) { return OH.risk(v === "ok" ? "normal" : v === "shortfall" ? "watch" : "warning") + " " + OH.esc(v.replace("_", " ")); } }
      ], r.rows, { csv: "stock_check.csv", empty: "No stock rows entered yet." });
    }).catch(function (e) { say("stock", "Could not load: " + e.message); });
  }

  function loadModels() {
    OH.api("/api/w2/forecast/models").then(function (r) {
      $("gate").innerHTML = "<p><strong>" + OH.esc(r.gate.message) + "</strong></p>" + Object.keys(r.gate.per_disease).map(function (d) {
        var g = r.gate.per_disease[d]; return "<div class=\"oh-src\">" + OH.esc(dname(d)) + ": " + g.weeks + " weeks, " + g.events + " event weeks" + (g.reasons.length ? " (" + OH.esc(g.reasons.join("; ")) + ")" : " (ready)") + "</div>";
      }).join("");
      OH.table($("models"), [
        { key: "disease", label: "Disease", fmt: function (v) { return OH.esc(dname(v)); } }, { key: "version", label: "Version" },
        { key: "status", label: "Status" }, { key: "train_start", label: "Trained from" }, { key: "train_end", label: "to" },
        { key: "n_events", label: "Events" },
        { key: "metrics", label: "AUC / sensitivity / PPV", fmt: function (m) { return m ? OH.esc([num(m.auc && Math.round(m.auc * 100) / 100), num(m.sensitivity), num(m.ppv)].join(" / ")) : ""; } },
        { key: "id", label: "Decision", fmt: function (id, m) { return (meta.can.approve_model && m.status === "candidate") ? '<button class="oh-btn small" data-m="' + id + '" data-a="1">Approve</button> <button class="oh-btn small" data-m="' + id + '" data-a="0">Reject</button>' : OH.esc(m.decided_by || ""); } }
      ], r.models, { empty: "Not enough local data. No model has been trained." });
      Array.prototype.forEach.call($("models").querySelectorAll("button[data-m]"), function (b) {
        b.addEventListener("click", function () {
          OH.api("/api/w2/forecast/models/" + b.getAttribute("data-m") + "/decide", { method: "POST", body: { approve: b.getAttribute("data-a") === "1", note: "" } })
            .then(loadModels).catch(function (e) { say("m-msg", e.message); });
        });
      });
    }).catch(function (e) { say("models", "Could not load: " + e.message); });
  }

  function loadAccuracy() {
    OH.api("/api/w2/forecast/accuracy").then(function (a) {
      var o = a.overall, f = a.flags;
      OH.cards($("acc"), [
        { label: "Forecasts scored", label_ml: "വിലയിരുത്തിയ പ്രവചനങ്ങൾ", value: o.n },
        { label: "Mean absolute error", label_ml: "ശരാശരി പിശക്", value: num(o.mae) },
        { label: "Interval coverage (target 80%)", label_ml: "ഇടവേള കവറേജ്", value: pct(o.coverage) },
        { label: "Flag sensitivity", label_ml: "ഫ്ലാഗ് സംവേദനക്ഷമത", value: pct(f.sensitivity), sub: f.events + " event weeks" },
        { label: "Flag PPV", label_ml: "ഫ്ലാഗ് PPV", value: pct(f.ppv), sub: f.flags + " flags" }
      ]);
    }).catch(function (e) { say("acc", "Could not load: " + e.message); });
    OH.api("/api/w2/forecast/reviews").then(function (rows) {
      OH.table($("reviews"), [
        { key: "quarter", label: "Quarter" }, { key: "scientist_by", label: "Scientist" }, { key: "scientist_note", label: "Note" },
        { key: "status", label: "Status" }, { key: "dso_by", label: "DSO" },
        { key: "id", label: "", fmt: function (id, r) { return (meta.can.review_ack && r.status === "submitted") ? '<button class="oh-btn small" data-r="' + id + '">Acknowledge</button>' : ""; } }
      ], rows, { empty: "No quarterly review yet." });
      Array.prototype.forEach.call($("reviews").querySelectorAll("button[data-r]"), function (b) {
        b.addEventListener("click", function () {
          OH.api("/api/w2/forecast/reviews/" + b.getAttribute("data-r") + "/ack", { method: "POST", body: { note: "" } }).then(loadAccuracy).catch(function (e) { say("r-msg", e.message); });
        });
      });
    }).catch(function () {});
  }

  function boot(m) {
    me = m;
    OH.api("/api/w2/forecast/meta").then(function (mt) {
      meta = mt;
      $("tbc").hidden = !mt.tbc;
      OH.headline($("headline"), mt.origin_week ? "Forecasts made from the week of " + mt.origin_week + ". Experimental." : "No forecast has been run yet. Press the job or ask an administrator.", "human");
      OH.cards($("cards"), [
        { label: "Places with a forecast", label_ml: "പ്രവചനമുള്ള സ്ഥലങ്ങൾ", value: mt.units.length },
        { label: "Priority diseases", label_ml: "മുൻഗണനാ രോഗങ്ങൾ", value: mt.diseases.length },
        { label: "Clinic sentinel feed (H10)", label_ml: "ക്ലിനിക് സെന്റിനൽ", value: mt.sentinel.available ? "on" : "not connected" }
      ]);
      $("unit").innerHTML = mt.units.map(function (u) { return '<option value="' + OH.esc(u.unit) + '">' + OH.esc(u.label) + "</option>"; }).join("");
      $("disease").innerHTML = mt.diseases.map(function (d) { return '<option value="' + OH.esc(d.code) + '">' + OH.esc(OH.t(d.en, d.ml)) + "</option>"; }).join("");
      $("s-item").innerHTML = mt.stock_items.map(function (i) { return '<option value="' + OH.esc(i.code) + '">' + OH.esc(i.name_en) + "</option>"; }).join("");
      $("stock-edit").hidden = !mt.can.stock_edit;
      $("train").hidden = !mt.can.train;
      $("rev-form").hidden = !mt.can.review_write;
      $("unit").addEventListener("change", loadSeries); $("disease").addEventListener("change", loadSeries);
      loadSeries(); loadAnomalies(); loadStock(); loadModels(); loadAccuracy();
    }).catch(function (e) { $("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
  }

  document.addEventListener("click", function (ev) {
    var id = ev.target && ev.target.id;
    if (id === "q-go") {
      OH.api("/api/w2/forecast/qa", { method: "POST", body: { question: $("q").value } }).then(function (r) {
        say("q-ans", r.answer); say("q-src", "Sources: " + (r.sources.join("; ") || "none") + ". " + r.privacy);
      }).catch(function (e) { say("q-ans", "Could not answer: " + e.message); });
    } else if (id === "s-save") {
      OH.api("/api/w2/forecast/stock", { method: "PUT", body: [{ scope_kind: $("s-kind").value, scope_key: $("s-key").value, item: $("s-item").value,
        qty: Number($("s-qty").value), min_level: $("s-min").value === "" ? null : Number($("s-min").value) }] })
        .then(function () { say("s-msg", "Saved."); loadStock(); }).catch(function (e) { say("s-msg", "Not saved: " + e.message); });
    } else if (id === "train") {
      OH.api("/api/w2/forecast/models/train", { method: "POST" }).then(function (r) { say("m-msg", r.status); loadModels(); }).catch(function (e) { say("m-msg", e.message); });
    } else if (id === "r-go") {
      OH.api("/api/w2/forecast/reviews", { method: "POST", body: { quarter: $("r-q").value, note: $("r-note").value } })
        .then(function () { say("r-msg", "Review submitted to the DSO."); loadAccuracy(); }).catch(function (e) { say("r-msg", "Not saved: " + e.message); });
    }
  });

  OH.boot({ title: "Early warning forecast", title_ml: "മുന്നറിയിപ്പ് പ്രവചനം", pillar: "human", filters: false, onReady: boot });
})();
