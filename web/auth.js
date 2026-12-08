/* Staff sign-in that lasts on this phone ("Keep me signed in"). Loaded before each staff page's own script.
   - Adds the "Keep me signed in on this phone" box to the page's #login-form and sends it with /api/auth/login
     (untouched box: the server applies the role default, ON for ASHA and JPHN).
   - The long-lived device session is an httpOnly cookie the page never sees. When a page opens without an access
     token, ObsAuth.ready asks /api/auth/refresh for one; after any 401 the request is retried once with a fresh token.
   - Removing "obs_token" from sessionStorage (every page's Sign out does this) also ends the device session on the
     server, so Sign out really signs out.
   No external libraries. */
(function () {
  "use strict";
  var KEY = "obs_token", HINT = "obs_device_hint", ROLE = "obs_last_role";
  var origFetch = window.fetch.bind(window);
  var refreshing = null, netFail = false, quietRemove = false;

  function ls(k, v) {
    try { if (v === undefined) return localStorage.getItem(k); if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); }
    catch (e) { /* storage blocked */ }
    return null;
  }
  function ss(k, v) {
    try { if (v === undefined) return sessionStorage.getItem(k); sessionStorage.setItem(k, v); } catch (e) { /* blocked */ }
    return null;
  }
  function urlOf(input) { var u = typeof input === "string" ? input : (input && input.url) || ""; try { return new URL(u, location.href).pathname; } catch (e) { return u; } }
  function bearerOf(init) {
    var h = init && init.headers; if (!h) return null;
    var v = typeof h.get === "function" ? h.get("Authorization") : (h.Authorization || h.authorization);
    return v && /^Bearer /i.test(v) ? v.slice(7) : null;
  }
  function withBearer(init, tok) {
    var h = init.headers, out = {};
    if (typeof h.forEach === "function") h.forEach(function (v, k) { out[k] = v; }); else Object.keys(h).forEach(function (k) { out[k] = h[k]; });
    delete out.authorization; out.Authorization = "Bearer " + tok;
    return Object.assign({}, init, { headers: out });
  }

  function refresh() {
    if (refreshing) return refreshing;
    refreshing = origFetch("/api/auth/refresh", { method: "POST", credentials: "same-origin" }).then(function (r) {
      netFail = false;
      if (!r.ok) { if (r.status === 401) ls(HINT, null); return null; }
      return r.json().then(function (b) { quietRemove = false; ss(KEY, b.token); ls(HINT, "1"); if (b.user) ls(ROLE, b.user.role); return b.token; });
    }).catch(function () { netFail = true; return null; });
    refreshing.then(function () { setTimeout(function () { refreshing = null; }, 0); });
    return refreshing;
  }

  window.fetch = function (input, init) {
    var path = urlOf(input);
    if (path === "/api/auth/login" && init && typeof init.body === "string") {
      try {
        var b = JSON.parse(init.body), cb = document.getElementById("remember-me");
        if (cb && cb.dataset.touched === "1") b.remember = cb.checked;
        init = Object.assign({}, init, { body: JSON.stringify(b), credentials: "same-origin" });
      } catch (e) { /* not JSON: leave it */ }
      return origFetch(input, init).then(function (r) {
        if (r.ok) r.clone().json().then(function (x) { ls(HINT, x.remembered ? "1" : null); if (x.user) ls(ROLE, x.user.role); }).catch(function () {});
        return r;
      });
    }
    var tok = init && bearerOf(init);
    if (tok && path.indexOf("/api/") === 0) {
      var cur = ss(KEY);
      if (cur && cur !== tok) { init = withBearer(init, cur); tok = cur; }     // a page holding an older token
    }
    return origFetch(input, init).then(function (r) {
      if (r.status !== 401 || !tok || path.indexOf("/api/auth/") === 0 || !ls(HINT)) return r;
      return refresh().then(function (fresh) { return fresh ? origFetch(input, withBearer(init, fresh)) : r; });
    });
  };

  // Sign out: every page removes obs_token from sessionStorage. End the device session too, unless the removal
  // follows a refresh that failed only because the phone was offline (then the next open signs in again silently).
  try {
    var origRemove = Storage.prototype.removeItem;
    Storage.prototype.removeItem = function (k) {
      if (this === window.sessionStorage && k === KEY && !quietRemove && !netFail) {
        var t = null; try { t = sessionStorage.getItem(KEY); } catch (e) { /* */ }
        ls(HINT, null);
        origFetch("/api/auth/logout", { method: "POST", credentials: "same-origin",
          headers: t ? { Authorization: "Bearer " + t } : {} }).catch(function () {});
      }
      return origRemove.call(this, k);
    };
  } catch (e) { /* very old browser */ }

  var ready = ss(KEY) || !ls(HINT) ? Promise.resolve(ss(KEY)) : refresh();

  // The checkbox on the sign-in form
  var TXT = { en: "Keep me signed in on this phone", ml: "ഈ ഫോണിൽ ലോഗിൻ ആയി തുടരുക",
    help_en: "Stay signed in until you sign out. Lost phone? Call MAGICS to sign it out.",
    help_ml: "സൈൻ ഔട്ട് ചെയ്യുന്നതുവരെ ലോഗിൻ ആയിരിക്കും. ഫോൺ നഷ്ടപ്പെട്ടാൽ MAGICS-നെ വിളിക്കുക." };
  function addBox() {
    var f = document.getElementById("login-form");
    if (!f || document.getElementById("remember-me")) return;
    var field = f.dataset.remember === "on" || ["asha", "jphn", "surveyor"].indexOf(ls(ROLE)) >= 0;
    var lab = document.createElement("label");
    lab.className = "check remember-me";
    lab.innerHTML = '<input type="checkbox" id="remember-me"> <span><b>' + TXT.en + '</b> / ' + TXT.ml +
      '<br><small class="mut small">' + TXT.help_en + " " + TXT.help_ml + "</small></span>";
    var btn = f.querySelector("button[type=submit],button:not([type])");
    f.insertBefore(lab, btn || null);
    var cb = lab.querySelector("input");
    cb.checked = field;
    cb.addEventListener("change", function () { cb.dataset.touched = "1"; });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", addBox); else addBox();

  window.ObsAuth = {
    ready: ready, refresh: refresh,
    remembered: function () { return !!ls(HINT); },
    // Signing out of a page that forgets to clear sessionStorage: call this.
    logout: function () { try { sessionStorage.removeItem(KEY); } catch (e) { /* */ } },
  };
})();
