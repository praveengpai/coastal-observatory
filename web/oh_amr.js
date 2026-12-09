/* X6 One Health AMR page (/oh/amr) and printable annual report (/oh/amr/report). No inline scripts (CSP). */
(function () {
  "use strict";
  var esc = OH.esc, REPORT = location.pathname.replace(/\/$/, "") === "/oh/amr/report";
  var SEC = { human: "Human", animal: "Poultry", environment: "Water" };
  var TREND = "environment";

  function pct(b) { return b && b.pct != null ? b.pct + "%" : (b && b.suppressed ? "<5" : "-"); }
  function ci(b) { return b && b.ci_low != null ? b.ci_low + " to " + b.ci_high + "%" : (b && b.suppressed ? "hidden" : "-"); }
  function nn(b) { return b && b.n != null ? b.n : (b && b.suppressed ? "<5" : 0); }
  function download(path, name) {
    OH.api(path).then(function (txt) {
      var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([txt], { type: "text/csv" })); a.download = name; a.click();
    }).catch(function (e) { alert(e.message); });
  }

  function headline(s) {
    var q = s.sectors, bit = function (k) { return (q[k].pct != null ? q[k].pct + "%" : "an unreported share") + " of " + SEC[k].toLowerCase() + " isolates"; };
    var t = s.n_isolates ? "ESBL E. coli was found in " + (q.environment.pct != null ? q.environment.pct + "% of water, " : "an unreported share of water, ") +
      (q.animal.pct != null ? q.animal.pct + "% of poultry and " : "an unreported share of poultry and ") +
      (q.human.pct != null ? q.human.pct + "% of human isolates" : "an unreported share of human isolates") + " in " + s.quarter + "."
      : "No AMR results have been entered yet.";
    OH.headline(document.getElementById("amr-headline"), t, "environment");
  }

  function drawTrend(s) {
    var sel = document.getElementById("amr-trend-sel");
    sel.innerHTML = ["environment", "animal", "human"].map(function (k) {
      return '<button type="button" class="oh-btn small" data-k="' + k + '" aria-selected="' + (k === TREND) + '">' + SEC[k] + "</button>";
    }).join("");
    sel.onclick = function (e) { var k = e.target.getAttribute && e.target.getAttribute("data-k"); if (k) { TREND = k; drawTrend(s); } };
    OH.trend(document.getElementById("amr-trend"), s.trend.filter(function (r) { return r.sector === TREND && r.pct != null; })
      .map(function (r) { return { x: r.quarter, y: r.pct }; }));
  }

  function indicatorRows(s) {
    var rows = [];
    s.indicators.esbl_by_sector_matrix.forEach(function (b) {
      rows.push({ ind: "% ESBL among E. coli", grp: SEC[b.sector] + " / " + b.matrix.replace(/_/g, " "), n: nn(b), val: pct(b), ci: ci(b) });
    });
    var w = s.indicators.water_concentration;
    rows.push({ ind: "ESBL E. coli in water (median per 100 mL)", grp: "Water", n: w.suppressed ? "<5" : w.n, val: w.median == null ? "-" : w.median, ci: w.pct_detected == null ? "-" : w.pct_detected + "% of samples positive" });
    s.indicators.carbapenem_resistant.forEach(function (b) {
      rows.push({ ind: "Carbapenem-resistant E. coli", grp: SEC[b.sector], n: b.n == null ? "<5" : b.n, val: b.carbapenem_resistant == null ? "<5" : b.carbapenem_resistant, ci: "" });
    });
    s.indicators.watch_reserve_share.forEach(function (b) {
      rows.push({ ind: "Watch or Reserve share of antibiotic use", grp: b.sector, n: b.records == null ? "<5" : b.records, val: pct(b), ci: ci(b) });
    });
    var h = s.indicators.household_antibiotic_use_30d;
    rows.push({ ind: "Animal-keeping households using antibiotics (30 days)", grp: "Households", n: nn(h), val: pct(h), ci: ci(h) });
    return rows;
  }

  function load() {
    OH.api("/api/oh/amr/summary").then(function (s) {
      headline(s);
      OH.cards(document.getElementById("amr-cards"), ["environment", "animal", "human"].map(function (k) {
        var b = s.sectors[k];
        return { label: SEC[k] + " isolates with ESBL E. coli", label_ml: { environment: "ജലം", animal: "കോഴി", human: "മനുഷ്യൻ" }[k],
                 value: b.suppressed ? null : (b.pct == null ? "-" : b.pct + "%"), sub: b.n == null ? "" : "n = " + b.n + (b.ci_low != null ? ", 95% CI " + b.ci_low + " to " + b.ci_high : "") };
      }));
      drawTrend(s);
      OH.table(document.getElementById("amr-ind"), [
        { key: "ind", label: "Indicator" }, { key: "grp", label: "Group" }, { key: "n", label: "n" },
        { key: "val", label: "Value" }, { key: "ci", label: "95% CI / note" }], indicatorRows(s), { csv: "amr_indicators.csv" });
      var u = s.indicators.watch_reserve_share;
      OH.table(document.getElementById("amr-use"), [{ key: "sector", label: "Sector" }, { key: "records", label: "Records", fmt: function (v) { return esc(v == null ? "<5" : v); } },
        { key: "pct", label: "% Watch or Reserve", fmt: function (v, r) { return esc(pct(r)); } }], u, { empty: "No antibiotic-use data yet." });
    }).catch(function (e) { document.getElementById("amr-headline").textContent = e.message; });
  }

  function forms(me) {
    OH.api("/api/oh/amr/config").then(function (c) {
      if (!c.can_submit) return;
      document.getElementById("amr-submit").hidden = false;
      var kind = document.getElementById("amr-kind"), tpl = document.getElementById("amr-tpl");
      function setTpl() { tpl.href = "#"; tpl.onclick = function (e) { e.preventDefault(); download("/api/oh/amr/templates/" + kind.value + ".csv", "oh_amr_" + kind.value + ".csv"); }; }
      kind.addEventListener("change", setTpl); setTpl();
      function show(r) {
        var t = "Saved: " + r.saved.samples + " samples, " + r.saved.isolates + " isolates, " + r.saved.use + " use rows. Rejected: " + r.rejected_count + ".";
        r.rejected.slice(0, 50).forEach(function (x) { t += "\n" + x.kind + " row " + x.row + (x.key ? " (" + x.key + ")" : "") + ": " + x.reasons.join("; "); });
        document.getElementById("amr-res").textContent = t; load();
      }
      function fail(e) { document.getElementById("amr-res").textContent = e.message; }
      document.getElementById("amr-up").addEventListener("submit", function (e) {
        e.preventDefault(); var f = document.getElementById("amr-file").files[0]; if (!f) return fail(new Error("Choose a CSV file first."));
        var fd = new FormData(); fd.append("file", f);
        OH.api("/api/oh/amr/upload/" + kind.value, { method: "POST", body: fd }).then(show, fail);
      });
      document.getElementById("amr-json").addEventListener("submit", function (e) {
        e.preventDefault(); var b; try { b = JSON.parse(document.getElementById("amr-body").value); } catch (x) { return fail(new Error("That is not valid JSON.")); }
        OH.api("/api/oh/amr/intake", { method: "POST", body: b }).then(show, fail);
      });
    });
    document.getElementById("amr-export").addEventListener("click", function () { download("/api/oh/amr/export.csv", "amr_tricycle.csv"); });
  }

  function tbl(cols, rows) {
    return "<table><thead><tr>" + cols.map(function (c) { return "<th>" + esc(c[1]) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      (rows.length ? rows.map(function (r) { return "<tr>" + cols.map(function (c) { return "<td>" + esc(c[2] ? c[2](r) : r[c[0]]) + "</td>"; }).join("") + "</tr>"; }).join("")
        : '<tr><td colspan="' + cols.length + '">No data.</td></tr>') + "</tbody></table>";
  }
  var PCT = [["n", "n", function (r) { return nn(r); }], ["pct", "%", pct], ["ci", "95% CI", ci]];
  function P(f) { return function (r) { return f(r); }; }

  function report() {
    document.getElementById("amr-main").hidden = true;
    var el = document.getElementById("amr-report"); el.hidden = false;
    var y = new URLSearchParams(location.search).get("year") || new Date().getFullYear();
    OH.api("/api/oh/amr/report?year=" + encodeURIComponent(y)).then(function (r) {
      var h = '<p class="oh-noprint"><a href="/oh/amr">Back</a> <button type="button" class="oh-btn small" id="amr-print">Print</button></p>' +
        "<h1>" + esc(r.title) + "</h1><p>Generated " + esc(r.generated_on) + ". " + esc(r.small_numbers_rule) + "</p>";
      r.sections.forEach(function (s) {
        h += "<h2>" + esc(SEC[s.sector]) + " (" + esc(s.sector) + "): " + s.n_isolates + " isolates</h2>" +
          "<p>ESBL among E. coli: <b>" + esc(pct(s.esbl_overall)) + "</b> (n " + esc(nn(s.esbl_overall)) + ", 95% CI " + esc(ci(s.esbl_overall)) + ")</p>" +
          tbl([["matrix", "Matrix"]].concat(PCT), s.esbl_by_matrix) + tbl([["quarter", "Quarter"]].concat(PCT), s.esbl_by_quarter) +
          tbl([["name", "Antibiotic"], ["aware", "AWaRe"], ["n", "n", function (b) { return nn(b); }], ["pct", "% resistant", pct], ["ci", "95% CI", ci]], s.resistance_by_antibiotic);
      });
      var wr = r.indicators.watch_reserve_share;
      h += "<h2>Antibiotic use</h2>" + tbl([["sector", "Sector"], ["records", "Records", function (b) { return b.records == null ? "<5" : b.records; }], ["pct", "% Watch or Reserve", pct]], wr);
      h += "<h2>Methods</h2><p>" + esc(r.methods) + "</p><h2>KARSAP</h2><p>" + esc(r.karsap.name) + ": " +
        (r.karsap.link ? '<a href="' + esc(r.karsap.link) + '">' + esc(r.karsap.link) + "</a>" : "link to be confirmed") + "</p>";
      el.innerHTML = h;
      document.getElementById("amr-print").addEventListener("click", function () { window.print(); });
    }).catch(function (e) { el.textContent = e.message; });
  }

  OH.boot({ title: REPORT ? "Annual AMR report" : "One Health AMR", title_ml: "വൺ ഹെൽത്ത് എഎംആർ", pillar: "environment", filters: false,
    onReady: function (me) { if (REPORT) report(); else { load(); forms(me); } } });
})();
