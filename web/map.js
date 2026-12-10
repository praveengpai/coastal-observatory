/* Full-screen risk map page (/map). Shared OH kit for sign-in and the top bar; the map itself is web/riskmap.js. */
(function () {
  "use strict";
  OH.boot({ title: "Risk map", title_ml: "അപകടസാധ്യതാ ഭൂപടം", pillar: "environment", filters: false,
    onReady: function () {
      var p = OH.profile() || {};
      var bm = (p.geography || {}).basemap || null;
      var host = document.getElementById("riskmap");
      RiskMap.mount(host, { fetch: OH.api, full: true, basemap: bm,
        params: function () { var q = new URLSearchParams(location.search), o = {}; q.forEach(function (v, k) { o[k] = v; }); return o; } })
        .then(function () {
          var d = host._rm && host._rm.data;
          if (d && d.insights && d.insights.length) OH.headline(document.getElementById("headline"), d.insights[0].text, "environment");
        });
    } });
})();
