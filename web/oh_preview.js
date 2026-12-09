/* Module preview page (GET /oh/preview/<code>): purpose, planned tools and invented sample screens for a module that is
   not built yet. Loaded after /static/oh/oh.js; no inline handlers (CSP script-src 'self'). */
(function () {
  "use strict";
  var LABELS = { live: "live", pilot: "in pilot", wave1: "in build (Wave 1)", wave2: "planned for Wave 2", wave3: "planned for Wave 3" };
  var LABELS_ML = { live: "ലഭ്യമാണ്", pilot: "പൈലറ്റിലാണ്", wave1: "നിർമ്മാണത്തിലാണ് (ഘട്ടം 1)", wave2: "ഘട്ടം 2-ൽ ആസൂത്രണം ചെയ്തത്", wave3: "ഘട്ടം 3-ൽ ആസൂത്രണം ചെയ്തത്" };
  function esc(s) { return OH.esc(s); }
  function el(id) { return document.getElementById(id); }
  function panel(id, title, ml, body) { var e = el(id); e.innerHTML = "<h2>" + OH.bi(title, ml) + "</h2>" + body; }
  function list(items) { return "<ul>" + items.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>"; }

  function code() { var p = location.pathname.split("/").filter(Boolean); return (p[p.length - 1] || "").toUpperCase(); }

  /* Line trend with axis labels, drawn here so the sample trend has units; OH.trend is the bar fallback. */
  function chart(box, tr, colour) {
    var pts = tr.points, n = pts.length, ys = pts.map(function (p) { return p.y; });
    var lo = Math.min.apply(0, ys), hi = Math.max.apply(0, ys), span = (hi - lo) || 1;
    var W = 420, H = 160, L = 40, B = 24, T = 10, R = 10, d = "", dots = "", labels = "";
    pts.forEach(function (p, i) {
      var x = L + (W - L - R) * i / (n - 1), y = T + (H - T - B) * (1 - (p.y - lo) / span);
      d += (i ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
      dots += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="3" fill="' + colour + '"><title>' + esc(p.x) + ": " + esc(p.y) + " " + esc(tr.unit) + "</title></circle>";
      if (i % 2 === 0) labels += '<text x="' + x.toFixed(1) + '" y="' + (H - 8) + '" font-size="9" text-anchor="middle" fill="#5B6B7C">' + esc(p.x) + "</text>";
    });
    box.innerHTML = '<svg viewBox="0 0 ' + W + " " + H + '" class="oh-trend" style="height:200px" role="img" aria-label="' + esc(tr.title) + ', sample data, ' + esc(tr.unit) + '">' +
      '<line x1="' + L + '" y1="' + (H - B) + '" x2="' + (W - R) + '" y2="' + (H - B) + '" stroke="#D9E0E8"/>' +
      '<line x1="' + L + '" y1="' + T + '" x2="' + L + '" y2="' + (H - B) + '" stroke="#D9E0E8"/>' +
      '<text x="' + (L - 4) + '" y="' + (T + 8) + '" font-size="9" text-anchor="end" fill="#5B6B7C">' + esc(hi) + "</text>" +
      '<text x="' + (L - 4) + '" y="' + (H - B) + '" font-size="9" text-anchor="end" fill="#5B6B7C">' + esc(lo) + "</text>" +
      '<path d="' + d + '" fill="none" stroke="' + colour + '" stroke-width="2.5"/>' + dots + labels + "</svg>" +
      '<p class="oh-src">Unit: ' + esc(tr.unit) + ". Invented sample data.</p>";
  }

  function render(r) {
    var m = r.module, s = r.spec, colour = r.pillar_colour || "#475569";
    document.title = m.code + " " + m.title + " · Preview";
    var b = el("pv-banner");
    OH.headline(b, "Preview: this module is " + (LABELS[m.status] || m.status) + ". Screens below use invented sample data to show what it will do.", m.pillar);
    b.style.borderColor = colour;
    b.insertAdjacentHTML("beforeend", '<span class="oh-ml">പ്രിവ്യൂ: ഈ മൊഡ്യൂൾ ' + esc(LABELS_ML[m.status] || m.status) +
      ". താഴെയുള്ള സ്ക്രീനുകൾ ഇത് എന്തു ചെയ്യുമെന്ന് കാണിക്കാൻ കണ്ടുപിടിച്ച മാതൃകാ വിവരങ്ങൾ ഉപയോഗിക്കുന്നു.</span>");

    var o = el("pv-open");
    if (r.open_href) {
      o.className = "oh-panel";
      o.innerHTML = '<p><a class="oh-btn primary" style="display:inline-flex;align-items:center;text-decoration:none" href="' + esc(r.open_href) +
        '">Open the module · മൊഡ്യൂൾ തുറക്കുക</a></p><p class="oh-src">This module already has a working page. The preview below shows the fuller plan.</p>';
    }

    panel("pv-purpose", m.code + " · " + m.title, "", "<p>" + esc(s.purpose) + "</p>" +
      '<p><b>Who uses it:</b> ' + esc(s.users) + "</p>" +
      '<p class="oh-src"><span class="oh-pill ' + esc(m.pillar) + '" aria-hidden="true"></span>' + OH.badge(m.status) + " " + esc(s.wave_label) + "</p>");
    OH.cards(el("pv-cards"), s.metrics.map(function (c) { return { label: c.label, value: c.value, sub: c.sub + " (sample)" }; }));
    panel("pv-tools", "Planned tools", "ആസൂത്രണം ചെയ്ത ഉപകരണങ്ങൾ", list(s.planned_tools));
    panel("pv-sources", "Data sources and partners", "ഡാറ്റാ ഉറവിടങ്ങളും പങ്കാളികളും",
      "<ul>" + s.sources.map(function (x) { return "<li>" + esc(x.name) + (x.tbc ? " " + OH.badge("tbc") : "") + "</li>"; }).join("") + "</ul>" +
      "<h2>Standards</h2>" + list(s.standards));

    var t = s.table, cols = t.columns.map(function (c, i) { return { key: "c" + i, label: c }; });
    var rows = t.rows.map(function (r0) { var o2 = {}; r0.forEach(function (v, i) { o2["c" + i] = v; }); return o2; });
    el("pv-table").innerHTML = "<h2>" + OH.bi("Sample table (invented data)", "മാതൃകാ പട്ടിക") + '</h2><div id="pv-table-in"></div>';
    OH.table(el("pv-table-in"), cols, rows, { csv: "sample_" + m.code.toLowerCase() + "_table.csv" });
    el("pv-trend").innerHTML = "<h2>" + esc(s.trend.title) + ' <span class="oh-ml">Sample trend, invented data</span></h2><div id="pv-trend-in"></div>';
    chart(el("pv-trend-in"), s.trend, colour);
    panel("pv-done", "Done when", "പൂർത്തിയാകുന്നത്", "<p>" + esc(s.done_when) + "</p>");
  }

  OH.boot({
    title: "Module preview", title_ml: "മൊഡ്യൂൾ പ്രിവ്യൂ", filters: false,
    onReady: function () {
      OH.api("/api/oh/preview/" + encodeURIComponent(code())).then(render).catch(function (e) {
        var b = el("pv-banner");
        OH.headline(b, e && e.status === 404 ? "There is no module with this code. Go back to the One Health home page to pick one." :
          "The preview could not be loaded. Try again shortly.");
        b.classList.add("oh-err");
      });
    }
  });
})();
