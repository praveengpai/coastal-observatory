/* Deployment profile + UI strings for every page (no external libraries).

   Loads GET /api/profile and GET /api/i18n/<lang>, then:
   - window.OBS_PROFILE      the public profile (branding, languages, modules, role labels, phone, standards)
   - I18N.ready             a Promise; await it before building navigation
   - I18N.t(key, fallback)  a UI string in the chosen language (falls back to English, then to `fallback`)
   - I18N.pick(en, local)   chooses between a record's English text and its field-language (*_ml) text
   - I18N.module(key)       is a module switched on in this deployment?
   - I18N.role(key)         the deployment's name for a role (e.g. asha -> "ASHA" or "Community Health Promoter")
   - I18N.lang() / I18N.setLang(code)   the chosen language (localStorage obs_lang, shared with the older pages)
   Markup hooks applied on load:
     data-brand="title|title_local|partners_line|login_line|short_name"  text from profile.branding / deployment
     data-i18n="key"       text from the strings file      data-module="key"  hidden when the module is off
     data-lang-menu        an empty element that becomes the language menu (only if the profile has 2+ languages) */
(function () {
  "use strict";
  var P = null, STR = {}, EN = {};
  function stored() { try { return localStorage.getItem("obs_lang"); } catch (e) { return null; } }
  function getJSON(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; });
  }
  function codes() { return ((P && P.languages && P.languages.available) || [{ code: "en" }]).map(function (l) { return l.code; }); }
  function lang() {
    var l = stored();
    if (l && codes().indexOf(l) >= 0) return l;
    var d = P && P.languages && (document.body && document.body.hasAttribute("data-field") ? P.languages.field_default : P.languages.desktop_default);
    return d || "en";
  }
  function t(key, fallback) { return (STR && STR[key]) || EN[key] || fallback || key; }
  function pick(en, local) {
    var field = P && P.languages && P.languages.field;
    return (lang() !== "en" && lang() === field && local) ? local : (en || local || "");
  }
  function module(key) {
    if (!P || !P.modules) return true;
    var m = P.modules[key];
    if (m && typeof m.enabled === "boolean") return m.enabled;
    return P.modules_default !== "disabled";
  }
  function role(key) { return (P && P.roles && P.roles.labels && P.roles.labels[key]) || key; }
  function brand(key) {
    if (!P) return null;
    if (key === "short_name") return P.deployment && P.deployment.short_name;
    return P.branding && P.branding[key];
  }
  function apply(root) {
    root = root || document;
    root.querySelectorAll("[data-brand]").forEach(function (el) {
      var v = brand(el.getAttribute("data-brand"));
      if (v === "" || v === null) { el.hidden = true; } else if (v) { el.textContent = v; }
    });
    root.querySelectorAll("[data-i18n]").forEach(function (el) {
      var v = STR[el.getAttribute("data-i18n")] || EN[el.getAttribute("data-i18n")];
      if (v) el.textContent = v;
    });
    root.querySelectorAll("[data-module]").forEach(function (el) { if (!module(el.getAttribute("data-module"))) el.hidden = true; });
    root.querySelectorAll("[data-lang-menu]").forEach(menu);
    if (P && P.branding && P.branding.title && document.title.indexOf("Observatory") >= 0) document.title = P.branding.title;
    if (P && P.branding && P.branding.colours && P.branding.colours.primary) document.documentElement.style.setProperty("--brand", P.branding.colours.primary);
    document.documentElement.lang = lang();
  }
  function menu(el) {
    var av = (P && P.languages && P.languages.available) || [];
    if (av.length < 2 || el.dataset.built) { if (av.length < 2) el.hidden = true; return; }
    el.dataset.built = "1";
    var sel = document.createElement("select");
    sel.setAttribute("aria-label", "Language");
    av.forEach(function (l) { var o = document.createElement("option"); o.value = l.code; o.textContent = l.native || l.name || l.code; if (l.code === lang()) o.selected = true; sel.appendChild(o); });
    sel.addEventListener("change", function () { setLang(sel.value); });
    el.appendChild(sel);
  }
  function setLang(code) { try { localStorage.setItem("obs_lang", code); } catch (e) {} location.reload(); }
  var ready = getJSON("/api/profile").then(function (p) {
    P = p && p.deployment ? p : null;
    window.OBS_PROFILE = P;
    var l = lang();
    return Promise.all([getJSON("/api/i18n/en"), l === "en" ? null : getJSON("/api/i18n/" + l)]);
  }).then(function (r) {
    EN = r[0] || {}; STR = r[1] || EN;
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { apply(); }); else apply();
    return P;
  });
  window.I18N = { ready: ready, t: t, pick: pick, module: module, role: role, brand: brand, lang: lang, setLang: setLang, apply: apply,
    profile: function () { return P; } };
})();
