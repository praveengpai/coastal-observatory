/* Shared helpers for the biodiversity register pages (public library and expert desk). */
(function () {
  "use strict";
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  var FIELD = null, meta = null, DEMO = new URLSearchParams(location.search).get("demo") === "1";
  /* Demo register (?demo=1): every register API call and picture goes to the read-only demo data. */
  function u(path) { return DEMO && path && path.indexOf("/api/bdr/") === 0 ? path + (path.indexOf("?") >= 0 ? "&" : "?") + "demo=1" : path; }
  function page(path) { return DEMO ? path.replace(/^([^#]*)/, function (x) { return x + (x.indexOf("?") >= 0 ? "&" : "?") + "demo=1"; }) : path; }

  function tok() { try { return sessionStorage.getItem("obs_token"); } catch (e) { return null; } }
  function api(path, opts) {
    opts = opts || {};
    var h = {}, t = tok(); if (t) h.Authorization = "Bearer " + t;
    var init = { method: opts.method || "GET", headers: h };
    if (opts.body !== undefined) { h["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
    return fetch(u(path), init).then(function (r) {
      var ct = r.headers.get("content-type") || "";
      return (ct.indexOf("json") >= 0 ? r.json() : r.text()).then(function (b) {
        if (!r.ok) {
          var d = b && b.detail; if (Array.isArray(d)) d = d.map(function (x) { return (x.loc || []).slice(-1)[0] + ": " + x.msg; }).join("; ");
          var e = new Error(d || ("HTTP " + r.status)); e.status = r.status; throw e;
        }
        return b;
      });
    });
  }
  /* <img> cannot send the sign-in header: pending pictures (experts only) are fetched and shown as data: URLs. */
  function authImg(img) {
    var src = u(img.getAttribute("data-auth-src")); if (!src) return;
    var h = {}, t = tok(); if (t) h.Authorization = "Bearer " + t;
    fetch(src, { headers: h }).then(function (r) { if (!r.ok) throw 0; return r.blob(); }).then(function (b) {
      var fr = new FileReader(); fr.onload = function () { img.src = fr.result; }; fr.readAsDataURL(b);
    }).catch(function () { img.alt = "Could not load the picture"; });
  }
  function bi(en, ml) { return esc(en) + (FIELD === "ml" && ml ? '<span class="oh-ml">' + esc(ml) + "</span>" : ""); }
  function group(key) { var g = (meta && meta.groups || []).filter(function (x) { return x.key === key; })[0]; return g || { key: key, en: key || "", ml: null }; }
  function groupOptions(withCats, sel) {
    var h = '<option value="">' + (withCats ? "All groups" : "Not sure") + "</option>";
    if (withCats) h += '<optgroup label="Broad groups">' + meta.categories.map(function (c) { return '<option value="' + c.key + '">' + esc(c.en) + (FIELD === "ml" && c.ml ? " · " + esc(c.ml) : "") + "</option>"; }).join("") + "</optgroup>";
    h += '<optgroup label="Groups">' + meta.groups.map(function (g) { return '<option value="' + g.key + '"' + (g.key === sel ? " selected" : "") + ">" + esc(g.en) + (FIELD === "ml" && g.ml ? " · " + esc(g.ml) : "") + "</option>"; }).join("") + "</optgroup>";
    return h;
  }
  function opts(list, sel, blank) { return (blank != null ? '<option value="">' + esc(blank) + "</option>" : "") + list.map(function (x) { return '<option value="' + esc(x) + '"' + (x === sel ? " selected" : "") + ">" + esc(x.replace(/_/g, " ")) + "</option>"; }).join(""); }
  function areaName(code) { var a = (meta.areas || []).filter(function (x) { return x.code === code; })[0]; return a ? a.name_en : code; }
  function card(c, extra) {
    var pic = c.thumb ? '<img alt="" loading="lazy" src="' + esc(u(c.thumb)) + '">' : "No picture yet";
    return '<button type="button" class="bdr-card" data-sp="' + c.id + '"><span class="ph">' + pic + '</span><span class="tx">' +
      '<span class="cn">' + esc(c.common_name_en || c.scientific_name) + "</span>" + (FIELD === "ml" && c.common_name_ml ? '<span class="oh-ml">' + esc(c.common_name_ml) + "</span>" : "") +
      '<span class="sn" style="display:block">' + esc(c.scientific_name) + "</span>" +
      '<span class="bdr-chip">' + esc(group(c.taxon_group).en) + "</span>" + (c.iucn_status && ["VU", "EN", "CR"].indexOf(c.iucn_status) >= 0 ? '<span class="bdr-chip bad">IUCN ' + esc(c.iucn_status) + "</span>" : "") +
      (c.origin === "invasive" ? '<span class="bdr-chip warn">Invasive</span>' : "") +
      (c.one_health ? '<span class="bdr-chip oh" title="' + esc(c.one_health.note_en) + '">One Health: ' + esc(c.one_health.label_en) + "</span>" : "") + (extra || "") + "</span></button>";
  }

  /* Read a picture or PDF chosen on the phone or computer. Photos are shrunk on the device before upload. */
  function readFile(file) {
    return new Promise(function (ok, bad) {
      if (!file) return bad(new Error("No file"));
      var fr = new FileReader();
      fr.onerror = function () { bad(new Error("Could not read the file")); };
      if (file.type === "application/pdf") {
        if (file.size > 15e6) return bad(new Error("The PDF is larger than 15 MB."));
        fr.onload = function () { ok({ b64: fr.result, kind: "document", preview: null, name: file.name }); };
        return fr.readAsDataURL(file);
      }
      if (!/^image\/(jpeg|png|webp)$/.test(file.type)) return bad(new Error("Choose a JPEG, PNG or WebP picture, or a PDF."));
      fr.onload = function () {
        var img = new Image();
        img.onload = function () {
          var max = 2400, s = Math.min(1, max / Math.max(img.width, img.height));
          var c = document.createElement("canvas"); c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
          c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
          var d = c.toDataURL("image/jpeg", 0.85);
          ok({ b64: d, kind: "photo", preview: d, name: file.name });
        };
        img.onerror = function () { bad(new Error("Could not read the picture")); };
        img.src = fr.result;
      };
      fr.readAsDataURL(file);
    });
  }

  /* Form blocks shared by the public contribution form and the expert desk. */
  function inp(id, label, val, attrs) { return "<label>" + label + '<input id="' + id + '" value="' + esc(val == null ? "" : val) + '" ' + (attrs || "") + "></label>"; }
  function area(id, label, val, attrs) { return "<label>" + label + '<textarea id="' + id + '" ' + (attrs || "") + ">" + esc(val == null ? "" : val) + "</textarea></label>"; }
  function sel(id, label, html) { return "<label>" + label + '<select id="' + id + '">' + html + "</select></label>"; }
  function speciesBlock(p, s, expert) {
    s = s || {};
    var h = inp(p + "common_name_en", "Common name (English)", s.common_name_en, 'maxlength="160"') +
      inp(p + "common_name_ml", "Local-language name" + (FIELD === "ml" ? " · മലയാളം പേര്" : ""), s.common_name_ml, 'maxlength="240"') +
      inp(p + "local_names", "Other local names", s.local_names, 'maxlength="300"') +
      inp(p + "scientific_name", "Scientific name" + (expert ? " (required)" : " (if you know it)"), s.scientific_name, 'maxlength="160"') +
      sel(p + "taxon_group", "Group" + (FIELD === "ml" ? " · വിഭാഗം" : ""), groupOptions(false, s.taxon_group)) +
      area(p + "description_en", "Description: what it looks like, where it grows or lives", s.description_en, 'maxlength="8000"');
    if (expert) {
      h += inp(p + "authority", "Authority", s.authority, 'maxlength="120"') + inp(p + "family", "Family", s.family, 'maxlength="80"') +
        sel(p + "iucn_status", "IUCN Red List category", opts(meta.iucn, s.iucn_status, "Not assessed here")) +
        sel(p + "origin", "Origin", opts(meta.origins, s.origin || "unknown")) +
        area(p + "description_ml", "Description (local language)", s.description_ml, 'maxlength="12000"') +
        area(p + "uses_en", "Uses and traditional knowledge", s.uses_en, 'maxlength="4000"') +
        sel(p + "uses_restricted", "Who sees uses and traditional knowledge", '<option value="1"' + (s.uses_restricted !== false ? " selected" : "") + '>Experts only (needs the knowledge holder\'s consent to publish)</option><option value="0"' + (s.uses_restricted === false ? " selected" : "") + ">Everyone</option>") +
        sel(p + "sensitive", "Sensitive species (hide exact locations)", '<option value="0">No</option><option value="1"' + (s.sensitive ? " selected" : "") + ">Yes</option>");
    } else {
      h += area(p + "uses_en", "Local uses or knowledge (optional; experts decide what is published)", s.uses_en, 'maxlength="4000"');
    }
    return h;
  }
  function recordBlock(p, r, expert) {
    r = r || {};
    var h = inp(p + "observed_on", "Date seen", r.observed_on, 'type="date"') + inp(p + "locality", "Place (for example: canal bank near the school)", r.locality, 'maxlength="160"') +
      inp(p + "habitat", "Habitat (for example: mangrove, paddy field, garden)", r.habitat, 'maxlength="120"') +
      inp(p + "lat", "Latitude", r.lat, 'type="number" step="any"') + inp(p + "lon", "Longitude", r.lon, 'type="number" step="any"') +
      sel(p + "abundance", "How many did you see?", opts(meta.abundance, r.abundance || "unknown")) +
      area(p + "notes", "Notes", r.notes, 'maxlength="2000"');
    if (expert) {
      h += sel(p + "basis", "Basis of record", opts(meta.basis, r.basis || "observation")) + inp(p + "accession_no", "Accession or voucher number", r.accession_no, 'maxlength="40"') +
        inp(p + "repository", "Herbarium or collection", r.repository, 'maxlength="120"') + inp(p + "collector_credit", "Collector or observer (as credited)", r.collector_credit, 'maxlength="160"') +
        inp(p + "determined_by", "Identified by", r.determined_by, 'maxlength="120"') + inp(p + "reference", "Literature reference", r.reference, 'maxlength="300"');
    }
    return h;
  }
  var SP = ["scientific_name", "authority", "common_name_en", "common_name_ml", "local_names", "taxon_group", "family", "iucn_status", "origin", "description_en", "description_ml", "uses_en", "uses_restricted", "sensitive"];
  var RC = ["basis", "observed_on", "locality", "lat", "lon", "habitat", "abundance", "accession_no", "repository", "collector_credit", "determined_by", "reference", "notes"];
  function collect(p, keys, keepEmpty) {
    var o = {};
    keys.forEach(function (k) {
      var e = document.getElementById(p + k); if (!e) return;
      var v = e.value.trim();
      if (k === "lat" || k === "lon") v = v === "" ? null : Number(v);
      else if (k === "uses_restricted" || k === "sensitive") v = v === "1";
      else if (v === "") v = null;
      if (v !== null || keepEmpty) o[k] = v;
    });
    return o;
  }
  function locate(p, msgEl) {
    if (!navigator.geolocation) { msgEl.textContent = "This device cannot share its location."; return; }
    msgEl.textContent = "Finding your location...";
    navigator.geolocation.getCurrentPosition(function (pos) {
      document.getElementById(p + "lat").value = pos.coords.latitude.toFixed(6);
      document.getElementById(p + "lon").value = pos.coords.longitude.toFixed(6);
      msgEl.textContent = "Location added (accuracy about " + Math.round(pos.coords.accuracy) + " m).";
    }, function () { msgEl.textContent = "Location not available. You can leave it empty."; }, { enableHighAccuracy: true, timeout: 15000 });
  }

  function boot() {
    var ready = (window.ObsAuth && window.ObsAuth.ready) ? window.ObsAuth.ready : Promise.resolve();
    return Promise.resolve(ready).catch(function () {}).then(function () { return Promise.all([fetch("/api/profile").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }), api("/api/bdr/meta")])
      .then(function (r) { FIELD = r[0] && r[0].languages ? r[0].languages.field : null; meta = r[1]; return meta; }); });
  }

  window.BDR = { demo: function () { return DEMO; }, u: u, page: page, api: api, esc: esc, bi: bi, boot: boot, meta: function () { return meta; }, field: function () { return FIELD; }, group: group, groupOptions: groupOptions,
    opts: opts, areaName: areaName, card: card, readFile: readFile, speciesBlock: speciesBlock, recordBlock: recordBlock, collect: collect, SP: SP, RC: RC,
    inp: inp, area: area, sel: sel, locate: locate, authImg: authImg };
})();
