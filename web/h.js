/* Public household page (QR sticker landing). No libraries, no inline scripts, same-origin fetch only.
   Shows nothing about this specific home until a phone OTP has been confirmed. */
(function () {
  "use strict";

  const m = location.pathname.match(/\/h\/([^/?#]+)/);
  const CODE = m ? decodeURIComponent(m[1]) : "";
  const API = "/api/public/h/" + encodeURIComponent(CODE);
  const S = { lang: "ml", data: null, view: "home", intent: null, token: null, phone: "", otpSent: false, me: null,
              msg: "", err: "", busy: false, speaking: false };

  // ------------------------------------------------------------ text (Malayalam is machine-assisted; English is the reference)
  const T = {
    part: { en: "This home is part of the Kerala Coastal One Health Observatory",
            ml: "ഈ വീട് കേരള തീരദേശ വൺ ഹെൽത്ത് ഒബ്സർവേറ്ററിയുടെ ഭാഗമാണ്" },
    about: { en: "A project of MAGICS, CSIR-NIO and partners to keep coastal drinking water and health safe.",
             ml: "തീരദേശത്തെ കുടിവെള്ളവും ആരോഗ്യവും സുരക്ഷിതമാക്കാൻ മാജിക്സ് (MAGICS), CSIR-NIO, പങ്കാളികൾ എന്നിവർ ചേർന്ന് നടത്തുന്ന പദ്ധതി." },
    unknown: { en: "This code is not recognised. Please check the sticker, or ask your ASHA or ward member.",
               ml: "ഈ കോഡ് തിരിച്ചറിഞ്ഞില്ല. സ്റ്റിക്കർ പരിശോധിക്കുക, അല്ലെങ്കിൽ ആശാ പ്രവർത്തകയോട് ചോദിക്കുക." },
    ward: { en: "Ward", ml: "വാർഡ്" },
    waterH: { en: "Drinking water in your ward", ml: "നിങ്ങളുടെ വാർഡിലെ കുടിവെള്ളം" },
    green: { en: "Most tests were safe", ml: "മിക്ക പരിശോധനകളും സുരക്ഷിതം" },
    amber: { en: "Some tests found contamination. Boil drinking water.", ml: "ചില പരിശോധനകളിൽ മലിനീകരണം കണ്ടെത്തി. കുടിവെള്ളം തിളപ്പിക്കുക." },
    red: { en: "Many tests found contamination. Drink only boiled or chlorinated water.", ml: "പല പരിശോധനകളിലും മലിനീകരണം കണ്ടെത്തി. തിളപ്പിച്ചതോ ക്ലോറിനേറ്റ് ചെയ്തതോ ആയ വെള്ളം മാത്രം കുടിക്കുക." },
    collecting: { en: "Data is being collected for your ward", ml: "നിങ്ങളുടെ വാർഡിലെ വിവരങ്ങൾ ശേഖരിച്ചു കൊണ്ടിരിക്കുന്നു" },
    counts: { en: "{t} samples tested in the last 30 days; {u} had contamination.", ml: "കഴിഞ്ഞ 30 ദിവസത്തിൽ {t} സാമ്പിൾ പരിശോധിച്ചു; {u} എണ്ണത്തിൽ മലിനീകരണം കണ്ടെത്തി." },
    updated: { en: "Last result: {d}", ml: "ഏറ്റവും പുതിയ ഫലം: {d}" },
    tipsH: { en: "Advice for this season", ml: "ഈ സമയത്തെ ആരോഗ്യ നിർദേശങ്ങൾ" },
    eventsH: { en: "Coming up in your ward", ml: "വാർഡിൽ വരാനിരിക്കുന്ന പരിപാടികൾ" },
    report: { en: "Report illness at this home", ml: "ഈ വീട്ടിൽ അസുഖം റിപ്പോർട്ട് ചെയ്യുക" },
    test: { en: "Request a water test", ml: "വെള്ള പരിശോധന ആവശ്യപ്പെടുക" },
    phc: { en: "Nearest health centre", ml: "അടുത്തുള്ള ആരോഗ്യ കേന്ദ്രം" },
    asha: { en: "ASHA worker", ml: "ആശാ പ്രവർത്തക" },
    call: { en: "Call", ml: "വിളിക്കുക" },
    emerH: { en: "Emergency numbers", ml: "അടിയന്തര നമ്പറുകൾ" },
    verify: { en: "(to be confirmed)", ml: "(സ്ഥിരീകരിക്കാനുണ്ട്)" },
    verified: { en: "(verified)", ml: "(സ്ഥിരീകരിച്ചത്)" },
    danger: { en: "Trouble breathing, very drowsy, severe bleeding or a seizure: call 108 now.",
              ml: "ശ്വാസംമുട്ടൽ, അമിത മയക്കം, കഠിനമായ രക്തസ്രാവം, ഫിറ്റ്സ് എന്നിവയുണ്ടെങ്കിൽ ഉടൻ 108 വിളിക്കുക." },
    listen: { en: "🔊 Listen", ml: "🔊 കേൾക്കുക" },
    stop: { en: "■ Stop", ml: "■ നിർത്തുക" },
    noVoice: { en: "This phone has no Malayalam voice. Please read the page.", ml: "ഈ ഫോണിൽ മലയാളം ശബ്ദം ലഭ്യമല്ല. പേജ് വായിക്കുക." },
    mine: { en: "This is my home", ml: "ഇത് എന്റെ വീടാണ്" },
    staff: { en: "Staff login", ml: "ജീവനക്കാരുടെ ലോഗിൻ" },
    back: { en: "← Back", ml: "← പിന്നോട്ട്" },
    phoneL: { en: "Phone or WhatsApp number registered for this home", ml: "ഈ വീടിനായി രജിസ്റ്റർ ചെയ്ത ഫോൺ / വാട്സ്ആപ്പ് നമ്പർ" },
    sendOtp: { en: "Send code", ml: "കോഡ് അയയ്ക്കുക" },
    sendWa: { en: "Send on WhatsApp", ml: "വാട്സ്ആപ്പിൽ അയയ്ക്കുക" },
    sendSms: { en: "Send by SMS", ml: "SMS ആയി അയയ്ക്കുക" },
    otpL: { en: "6-digit code (WhatsApp or SMS)", ml: "6 അക്ക കോഡ് (വാട്സ്ആപ്പ് / SMS)" },
    confirm: { en: "Confirm", ml: "സ്ഥിരീകരിക്കുക" },
    passH: { en: "Enter your passcode", ml: "നിങ്ങളുടെ പാസ്കോഡ് നൽകുക" },
    passL: { en: "Passcode (8 characters, from your card or water report)", ml: "പാസ്കോഡ് (8 അക്ഷരങ്ങൾ, കാർഡിലോ വെള്ള റിപ്പോർട്ടിലോ ഉള്ളത്)" },
    passGo: { en: "Open my home page", ml: "എന്റെ വീടിന്റെ പേജ് തുറക്കുക" },
    passWhy: { en: "The passcode keeps this home's page private. Capital or small letters, spaces and the hyphen do not matter.",
               ml: "ഈ വീടിന്റെ പേജ് സ്വകാര്യമായി നിലനിർത്താനാണ് പാസ്കോഡ്. വലിയ/ചെറിയ അക്ഷരങ്ങളും ഇടവും ഹൈഫനും പ്രശ്നമല്ല." },
    passNo: { en: "No passcode yet, or lost it? Ask your ASHA for one.", ml: "പാസ്കോഡ് ഇല്ലേ, അല്ലെങ്കിൽ നഷ്ടപ്പെട്ടോ? ആശാ പ്രവർത്തകയോട് ചോദിക്കുക." },
    badPass: { en: "That passcode is not correct, or there were too many wrong tries. Wait 15 minutes or ask your ASHA.",
               ml: "പാസ്കോഡ് തെറ്റാണ്, അല്ലെങ്കിൽ ഒരുപാട് തെറ്റായ ശ്രമങ്ങൾ നടന്നു. 15 മിനിറ്റ് കാത്തിരിക്കുക അല്ലെങ്കിൽ ആശാ പ്രവർത്തകയോട് ചോദിക്കുക." },
    usePhone: { en: "Use a code sent to my phone instead", ml: "പകരം ഫോണിലേക്ക് അയച്ച കോഡ് ഉപയോഗിക്കുക" },
    usePass: { en: "Use my passcode instead", ml: "പകരം പാസ്കോഡ് ഉപയോഗിക്കുക" },
    otpWhy: { en: "To protect your privacy we confirm your phone number first. Nothing about this home is shown without it.",
              ml: "നിങ്ങളുടെ സ്വകാര്യത സംരക്ഷിക്കാൻ ആദ്യം ഫോൺ നമ്പർ സ്ഥിരീകരിക്കുന്നു. ഇതില്ലാതെ ഈ വീടിനെക്കുറിച്ച് ഒന്നും കാണിക്കില്ല." },
    otpNo: { en: "No message? Ask your ASHA to check the number held for this home.", ml: "സന്ദേശം കിട്ടിയില്ലേ? ഈ വീട്ടിലെ നമ്പർ പരിശോധിക്കാൻ ആശാ പ്രവർത്തകയോട് ആവശ്യപ്പെടുക." },
    reportH: { en: "Report illness at this home", ml: "ഈ വീട്ടിലെ അസുഖം റിപ്പോർട്ട് ചെയ്യുക" },
    howMany: { en: "How many people are ill?", ml: "എത്ര പേർക്കാണ് അസുഖം?" },
    symptoms: { en: "Symptoms", ml: "ലക്ഷണങ്ങൾ" },
    diarrhoea: { en: "Diarrhoea (loose stools)", ml: "വയറിളക്കം" },
    vomiting: { en: "Vomiting", ml: "ഛർദ്ദി" },
    fever: { en: "Fever", ml: "പനി" },
    jaundice: { en: "Yellow eyes or skin (jaundice)", ml: "കണ്ണിനോ ശരീരത്തിനോ മഞ്ഞനിറം" },
    other: { en: "Other", ml: "മറ്റുള്ളവ" },
    daysIll: { en: "Days ill so far", ml: "എത്ര ദിവസമായി അസുഖം" },
    workLost: { en: "Workdays lost so far (all people)", ml: "ജോലി നഷ്ടപ്പെട്ട ദിവസങ്ങൾ (എല്ലാവരും ചേർത്ത്)" },
    submit: { en: "Send report", ml: "റിപ്പോർട്ട് അയയ്ക്കുക" },
    pickSym: { en: "Please choose at least one symptom.", ml: "ഒരു ലക്ഷണമെങ്കിലും തിരഞ്ഞെടുക്കുക." },
    testDone: { en: "Your request has been noted. The field team will contact the household.", ml: "നിങ്ങളുടെ അഭ്യർത്ഥന രേഖപ്പെടുത്തി. ഫീൽഡ് ടീം വീട്ടുകാരെ ബന്ധപ്പെടും." },
    mineH: { en: "Your home", ml: "നിങ്ങളുടെ വീട്" },
    results: { en: "Water test results", ml: "വെള്ള പരിശോധനാ ഫലങ്ങൾ" },
    noResults: { en: "No water results for this home yet.", ml: "ഈ വീടിന് ഇതുവരെ വെള്ള പരിശോധനാ ഫലമില്ല." },
    safe: { en: "No contamination", ml: "മലിനീകരണമില്ല" },
    unsafe: { en: "Contamination found", ml: "മലിനീകരണം കണ്ടെത്തി" },
    wait: { en: "Result awaited", ml: "ഫലം കാത്തിരിക്കുന്നു" },
    download: { en: "Download water report", ml: "വെള്ള റിപ്പോർട്ട് ഡൗൺലോഡ് ചെയ്യുക" },
    sources: { en: "Water sources used", ml: "ഉപയോഗിക്കുന്ന ജലസ്രോതസ്സുകൾ" },
    shared: { en: "shared", ml: "പൊതു" },
    advH: { en: "Advice sent to this home", ml: "ഈ വീട്ടിലേക്ക് അയച്ച നിർദേശങ്ങൾ" },
    remH: { en: "Reminders", ml: "ഓർമ്മപ്പെടുത്തലുകൾ" },
    histH: { en: "History of this home", ml: "ഈ വീടിന്റെ ചരിത്രം" },
    histWater: { en: "Water test", ml: "വെള്ള പരിശോധന" },
    histAdv: { en: "Advice", ml: "നിർദേശം" },
    histNote: { en: "Newest first. Water results and the advice sent to this home.", ml: "പുതിയത് ആദ്യം. വെള്ള പരിശോധനാ ഫലങ്ങളും ഈ വീട്ടിലേക്ക് അയച്ച നിർദേശങ്ങളും." },
    histStrip: { en: "Water results over time (red = contamination found)", ml: "കാലക്രമത്തിലുള്ള വെള്ള ഫലങ്ങൾ (ചുവപ്പ് = മലിനീകരണം)" },
    none: { en: "Nothing to show.", ml: "കാണിക്കാൻ ഒന്നുമില്ല." },
    expired: { en: "Please confirm your phone number again.", ml: "ദയവായി ഫോൺ നമ്പർ വീണ്ടും സ്ഥിരീകരിക്കുക." },
    fail: { en: "Something went wrong. Please try again.", ml: "എന്തോ പിശക് സംഭവിച്ചു. വീണ്ടും ശ്രമിക്കുക." },
    slow: { en: "Too many tries. Please wait a few minutes.", ml: "ഒരുപാട് ശ്രമങ്ങൾ. കുറച്ച് മിനിറ്റ് കാത്തിരിക്കുക." },
    badOtp: { en: "That code is not correct or has expired. Ask for a new code.", ml: "കോഡ് തെറ്റാണ് അല്ലെങ്കിൽ കാലാവധി കഴിഞ്ഞു. പുതിയ കോഡ് ആവശ്യപ്പെടുക." },
    foot: { en: "Malayalam text is machine-assisted; English is the reference. This page shows nothing about your home unless you confirm your phone.",
            ml: "മലയാളം ഭാഗം യന്ത്രസഹായത്തോടെ തയ്യാറാക്കിയതാണ്; ഇംഗ്ലീഷ് ആണ് അടിസ്ഥാനം. ഫോൺ സ്ഥിരീകരിക്കാതെ ഈ പേജ് നിങ്ങളുടെ വീടിനെക്കുറിച്ച് ഒന്നും കാണിക്കില്ല." },
    loading: { en: "Loading…", ml: "ലോഡ് ചെയ്യുന്നു…" },
    offline: { en: "Could not load. Check your connection. Emergency: call 108.", ml: "ലോഡ് ചെയ്യാനായില്ല. കണക്ഷൻ പരിശോധിക്കുക. അടിയന്തരം: 108 വിളിക്കുക." },
  };
  const t = (k, vars) => {
    let s = (T[k] && (T[k][S.lang] || T[k].en)) || k;
    if (vars) for (const x in vars) s = s.replace("{" + x + "}", vars[x]);
    return s;
  };
  const pick = (o, base) => (S.lang === "ml" && o[base + "_ml"]) || o[base + "_en"] || "";

  // ------------------------------------------------------------ small helpers
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const k in attrs || {}) {
      const v = attrs[k];
      if (v === false || v == null) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
    return el;
  }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } return null; }
  function fmtDate(iso) {
    try { return new Date(iso + "T00:00:00").toLocaleDateString(S.lang === "ml" ? "ml-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" }); }
    catch (e) { return iso; }
  }
  async function call(path, opts) {
    opts = opts || {};
    const headers = {};
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
    if (opts.auth && S.token) headers.Authorization = "Bearer " + S.token;
    const r = await fetch(path, { method: opts.method || "GET", headers, body: opts.body });
    if (opts.blob && r.ok) return r.blob();
    let body = null;
    try { body = await r.json(); } catch (e) { /* not json */ }
    if (!r.ok) { const err = new Error((body && body.detail) || "error"); err.status = r.status; throw err; }
    return body;
  }
  const app = () => document.getElementById("app");
  function go(view, intent) { S.view = view; if (intent !== undefined) S.intent = intent; S.msg = ""; S.err = ""; render(); app().focus({ preventScroll: true }); window.scrollTo(0, 0); }
  function errText(e) {
    if (e.status === 429) return t("slow");
    if (e.status === 401) return t("expired");
    return t("fail");
  }

  // ------------------------------------------------------------ views
  function alertsView(d) {
    return (d.alerts || []).map((a) => h("section", { class: "alert " + (a.level || "info"), role: a.level === "danger" ? "alert" : "region" },
      h("b", null, pick(a, "title")), h("p", null, pick(a, "body"))));
  }
  function waterView(d) {
    const w = d.ward_water || {};
    const status = w.status || "collecting";
    const label = status === "collecting" ? t("collecting") : t(status);
    return h("section", { class: "card", "aria-labelledby": "wh" },
      h("h2", { id: "wh" }, t("waterH")),
      d.ward ? h("p", { class: "muted small" }, [d.ward.lsgi_name_ml && S.lang === "ml" ? d.ward.lsgi_name_ml : d.ward.lsgi_name_en,
        d.ward.ward_no ? t("ward") + " " + parseInt(d.ward.ward_no, 10) : null,
        (S.lang === "ml" && d.ward.ward_name_ml) || d.ward.ward_name_en].filter(Boolean).join(" · ")) : null,
      h("div", { class: "lv" }, h("span", { class: "dot " + (status === "collecting" ? "" : status), "aria-hidden": "true" }),
        h("p", { class: "big" }, label)),
      w.tested != null ? h("p", null, t("counts", { t: w.tested, u: w.unsafe })) : null,
      w.updated ? h("p", { class: "muted small" }, t("updated", { d: fmtDate(w.updated) })) : null);
  }
  function tipsView(d) {
    if (!(d.tips || []).length) return null;
    return h("section", { class: "card", "aria-labelledby": "th" }, h("h2", { id: "th" }, t("tipsH")),
      d.tips.map((x) => h("div", { class: "tip" }, h("b", null, pick(x, "title")), h("p", null, pick(x, "body")))));
  }
  function eventsView(d) {
    if (!(d.events || []).length) return null;
    return h("section", { class: "card", "aria-labelledby": "eh" }, h("h2", { id: "eh" }, t("eventsH")),
      h("ul", { class: "plain" }, d.events.map((e) => h("li", null, h("b", null, fmtDate(e.date)), " · ", pick(e, "title"),
        e.venue ? h("span", { class: "muted" }, " · " + e.venue) : null))));
  }
  function telBtn(label, number, cls) {
    const clean = String(number || "").replace(/[^\d+]/g, "");
    return h("a", { class: "btn " + (cls || ""), href: "tel:" + clean }, "📞 " + label + " ", h("span", { dir: "ltr" }, number));
  }
  function actionsView(d) {
    const c = d.contacts || {};
    const kids = [];
    if (d.valid && d.active) {
      kids.push(h("button", { class: "btn primary", type: "button", onclick: () => go("pass", "report") }, t("report")));
      kids.push(h("button", { class: "btn", type: "button", onclick: requestTest, disabled: S.busy }, t("test")));
    }
    if (c.phc_phone) kids.push(telBtn(t("phc") + (c.phc_name ? ": " + c.phc_name : ""), c.phc_phone));
    if (c.asha_phone) kids.push(telBtn(t("asha") + (c.asha_name ? ": " + c.asha_name : ""), c.asha_phone));
    return h("section", { class: "btns", "aria-label": "Actions" }, kids, S.msg ? h("p", { class: "ok", role: "status" }, S.msg) : null,
      S.err && S.view === "home" ? h("p", { class: "err", role: "alert" }, S.err) : null);
  }
  function emergencyView(d) {
    return h("section", { class: "card", "aria-labelledby": "emh" }, h("h2", { id: "emh" }, t("emerH")),
      h("p", null, t("danger")),
      h("div", { class: "btns" }, (d.emergency || []).map((e) =>
        telBtn(pick(e, "label") + " " + (e.verified ? t("verified") : t("verify")), e.number, e.number === "108" ? "danger" : ""))));
  }
  function homeView() {
    const d = S.data;
    if (!d.valid) return [h("section", { class: "card" }, h("h1", null, t("unknown"))), emergencyView(d)];
    return [
      ...alertsView(d),
      h("section", { class: "card" }, h("h1", null, t("part")), h("p", null, t("about")),
        h("p", { class: "muted small", dir: "ltr" }, d.display)),
      listenBtn(),
      waterView(d), tipsView(d), eventsView(d), actionsView(d), emergencyView(d),
      d.active ? h("button", { class: "btn", type: "button", onclick: () => go("pass", "mine") }, t("mine")) : null,
    ];
  }
  function backBtn() { return h("button", { class: "btn", type: "button", onclick: () => go("home") }, t("back")); }

  function loadChannels() {
    if (S.channels === undefined) {          // which channels the server offers (the same for every home)
      S.channels = [];
      call("/api/public/otp/channels").then((r) => { S.channels = r.channels || []; if (S.view === "otp" || S.view === "pass") render(); }).catch(() => {});
    }
  }
  // Passcode: 8 characters, shown XXXX-XXXX. Tolerant of case, spaces, hyphens and other separators.
  const cleanPass = (v) => String(v || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  const prettyPass = (v) => { const c = cleanPass(v).slice(0, 8); return c.length > 4 ? c.slice(0, 4) + "-" + c.slice(4) : c; };
  function afterLogin(r) {
    S.token = r.token; S.otpSent = false;
    return S.intent === "mine" ? loadMine().then(() => go("mine")) : go("report");
  }
  function passView() {
    loadChannels();
    const pass = h("input", { id: "pc", type: "text", inputmode: "text", autocomplete: "off", autocapitalize: "characters",
      spellcheck: "false", maxlength: "14", "aria-describedby": "passwhy", style: "font-family:ui-monospace,Menlo,Consolas,monospace;font-size:1.3em;letter-spacing:.12em", dir: "ltr",
      oninput: () => { pass.value = prettyPass(pass.value); } });
    const err = h("p", { class: "err", role: "alert" }, S.err);
    const form = h("form", { class: "card", novalidate: true, onsubmit: async (ev) => {
      ev.preventDefault();
      S.err = "";
      const c = cleanPass(pass.value);
      if (c.length !== 8) { S.err = t("badPass"); render(); return; }
      try {
        const r = await call(API + "/passcode", { method: "POST", json: { passcode: c } });
        await afterLogin(r);
        return;
      } catch (e) { S.err = e.status === 400 ? t("badPass") : errText(e); }
      render();
    } },
      h("h2", null, S.intent === "mine" ? t("mine") : t("report")),
      h("h3", null, t("passH")),
      h("p", { id: "passwhy", class: "muted" }, t("passWhy")),
      h("label", null, t("passL"), pass),
      h("button", { class: "btn primary", type: "submit" }, t("passGo")),
      err, h("p", { class: "muted small" }, t("passNo")),
      S.channels && S.channels.length ? h("button", { class: "btn", type: "button", onclick: () => go("otp") }, t("usePhone")) : null);
    return [backBtn(), form];
  }

  function otpView() {
    loadChannels();
    let chosen = null;
    const phone = h("input", { id: "ph", type: "tel", inputmode: "numeric", autocomplete: "tel", maxlength: "15", value: S.phone, "aria-describedby": "otpwhy" });
    const code = h("input", { id: "otp", type: "text", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "6", pattern: "[0-9]*" });
    const err = h("p", { class: "err", role: "alert" }, S.err);
    const info = h("p", { class: "ok", role: "status" }, S.msg);
    const form = h("form", { class: "card", novalidate: true, onsubmit: async (ev) => {
      ev.preventDefault();
      S.err = "";
      try {
        if (!S.otpSent) {
          S.phone = phone.value.trim();
          const r = await call(API + "/otp", { method: "POST", json: { phone: S.phone, channel: chosen, lang: S.lang } });
          S.otpSent = true; S.msg = S.lang === "ml" ? r.message_ml : r.message_en;
        } else {
          const r = await call(API + "/otp/verify", { method: "POST", json: { phone: S.phone, otp: code.value.trim() } });
          await afterLogin(r);
          return;
        }
      } catch (e) { S.err = e.status === 400 ? t("badOtp") : errText(e); }
      render();
    } },
      h("h2", null, S.intent === "mine" ? t("mine") : t("report")),
      h("p", { id: "otpwhy", class: "muted" }, t("otpWhy")),
      h("label", null, t("phoneL"), phone),
      S.otpSent ? h("label", null, t("otpL"), code) : null,
      S.otpSent ? h("button", { class: "btn primary", type: "submit" }, t("confirm"))
        : (S.channels.length > 1
          ? [h("button", { class: "btn primary", type: "submit", onclick: () => { chosen = "whatsapp"; } }, t("sendWa")),
             h("button", { class: "btn", type: "submit", onclick: () => { chosen = "sms"; } }, t("sendSms"))]
          : h("button", { class: "btn primary", type: "submit" },
              S.channels[0] === "whatsapp" ? t("sendWa") : S.channels[0] === "sms" ? t("sendSms") : t("sendOtp"))),
      info, err, S.otpSent ? h("p", { class: "muted small" }, t("otpNo")) : null,
      h("button", { class: "btn", type: "button", onclick: () => go("pass") }, t("usePass")));
    return [backBtn(), form];
  }

  function reportView() {
    const sel = {};
    const count = h("input", { id: "cnt", type: "number", inputmode: "numeric", min: "1", max: "20", value: "1" });
    const days = h("input", { id: "days", type: "number", inputmode: "numeric", min: "0", max: "60", value: "1" });
    const work = h("input", { id: "work", type: "number", inputmode: "numeric", min: "0", max: "200", value: "0" });
    const err = h("p", { class: "err", role: "alert" }, S.err);
    const boxes = ["diarrhoea", "vomiting", "fever", "jaundice", "other"].map((k) => {
      const cb = h("input", { type: "checkbox", value: k, onchange: () => { sel[k] = cb.checked; } });
      return h("label", { class: "chk" }, cb, t(k));
    });
    const form = h("form", { class: "card", novalidate: true, onsubmit: async (ev) => {
      ev.preventDefault();
      const symptoms = Object.keys(sel).filter((k) => sel[k]);
      if (!symptoms.length) { err.textContent = t("pickSym"); return; }
      try {
        const r = await call(API + "/report-illness", { method: "POST", auth: true, json: {
          ill_count: parseInt(count.value, 10) || 1, symptoms, days_ill: parseInt(days.value, 10) || 0,
          workdays_lost: parseInt(work.value, 10) || 0 } });
        S.msg = S.lang === "ml" ? r.message_ml : r.message_en; go("home");
      } catch (e) { if (e.status === 401) { S.token = null; go("pass", "report"); S.err = t("expired"); render(); } else err.textContent = errText(e); }
    } },
      h("h2", null, t("reportH")),
      h("label", null, t("howMany"), count),
      h("fieldset", { class: "checks", style: "border:0;padding:0;margin:0" }, h("legend", { style: "font-weight:600;margin-bottom:6px" }, t("symptoms")), boxes),
      h("label", null, t("daysIll"), days), h("label", null, t("workLost"), work),
      h("p", { class: "muted" }, t("danger")),
      h("button", { class: "btn primary", type: "submit" }, t("submit")), err);
    return [backBtn(), form];
  }

  async function loadMine() { S.me = await call(API + "/me", { auth: true }); }
  async function downloadReport() {
    try {
      const blob = await call(API + "/report", { auth: true, blob: true });
      const a = h("a", { href: URL.createObjectURL(blob), download: "water-report.html" });
      document.body.append(a); a.click(); a.remove();
    } catch (e) { S.err = errText(e); render(); }
  }
  function mineView() {
    const me = S.me;
    if (!me) return [backBtn()];
    const verdictPill = (v) => h("span", { class: "pill " + (v || "wait") }, t(v || "wait"));
    return [backBtn(),
      h("section", { class: "card" }, h("h1", null, t("mineH")), h("p", { class: "muted small", dir: "ltr" }, me.display)),
      (me.reminders || []).length ? h("section", { class: "alert warning" }, h("b", null, t("remH")),
        me.reminders.map((r) => h("p", null, r[S.lang] || r.en))) : null,
      h("section", { class: "card" }, h("h2", null, t("results")),
        me.water.length ? h("ul", { class: "plain" }, me.water.map((w) => h("li", null,
          h("b", { dir: "ltr" }, w.sample), " · ", w.collected_on ? fmtDate(w.collected_on) : "", " ", verdictPill(w.verdict),
          w.ecoli_cfu != null ? h("p", { class: "muted small" }, "E. coli: " + w.ecoli_cfu + " / 100 mL") : null)))
          : h("p", { class: "muted" }, t("noResults")),
        me.report_url ? h("button", { class: "btn", type: "button", onclick: downloadReport }, "⬇ " + t("download")) : null),
      h("section", { class: "card" }, h("h2", null, t("sources")),
        me.sources.length ? h("ul", { class: "plain" }, me.sources.map((s) => h("li", null, (s.label || s.kind) +
          (s.shared ? " (" + t("shared") + ")" : "")))) : h("p", { class: "muted" }, t("none"))),
      historyView(me),
      S.err ? h("p", { class: "err", role: "alert" }, S.err) : null];
  }

  // One list of the home's water results and the advice sent to it, newest first, with a small strip of results.
  function historyView(me) {
    const items = [];
    (me.water || []).forEach((w) => items.push({ on: w.collected_on || w.tested_on || "", kind: "water", w }));
    (me.advisories || []).forEach((a) => items.push({ on: a.on || "", kind: "adv", a }));
    if (!items.length) return h("section", { class: "card" }, h("h2", null, t("histH")), h("p", { class: "muted" }, t("none")));
    items.sort((x, y) => (x.on < y.on ? 1 : x.on > y.on ? -1 : 0));
    const tested = (me.water || []).filter((w) => w.verdict && w.collected_on).slice().reverse();
    let strip = null;
    if (tested.length > 1) {
      const NS = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(NS, "svg");
      const W = 300, H = 34, step = Math.min(36, (W - 20) / Math.max(1, tested.length - 1));
      svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("class", "hist-strip"); svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", t("histStrip") + ": " + tested.map((w) => w.collected_on + " " + t(w.verdict)).join(", "));
      const line = document.createElementNS(NS, "line");
      line.setAttribute("x1", 10); line.setAttribute("x2", 10 + step * (tested.length - 1)); line.setAttribute("y1", 17); line.setAttribute("y2", 17); line.setAttribute("class", "hist-line");
      svg.append(line);
      tested.forEach((w, i) => {
        const c = document.createElementNS(NS, "circle");
        c.setAttribute("cx", 10 + step * i); c.setAttribute("cy", 17); c.setAttribute("r", 7); c.setAttribute("class", "hist-dot " + w.verdict);
        const ti = document.createElementNS(NS, "title"); ti.textContent = w.collected_on + ": " + t(w.verdict); c.append(ti);
        svg.append(c);
      });
      strip = h("figure", { class: "hist-fig" }, svg, h("figcaption", { class: "muted small" }, t("histStrip")));
    }
    return h("section", { class: "card", "aria-labelledby": "hist" }, h("h2", { id: "hist" }, t("histH")),
      h("p", { class: "muted small" }, t("histNote")), strip,
      h("ol", { class: "plain hist" }, items.map((x) => x.kind === "water"
        ? h("li", { class: "hist-i" }, h("span", { class: "muted small" }, x.on ? fmtDate(x.on) : ""), " ", h("b", null, t("histWater")), " ",
            h("span", { class: "pill " + (x.w.verdict || "wait") }, t(x.w.verdict || "wait")),
            x.w.ecoli_cfu != null ? h("span", { class: "muted small" }, " · E. coli " + x.w.ecoli_cfu + " / 100 mL") : null)
        : h("li", { class: "hist-i" }, h("span", { class: "muted small" }, x.on ? fmtDate(x.on) : ""), " ", h("b", null, t("histAdv")),
            h("p", null, S.lang === "ml" ? x.a.text_ml : x.a.text_en)))));
  }

  async function requestTest() {
    S.busy = true; S.msg = ""; S.err = "";
    try { await call(API + "/request-test", { method: "POST", json: {} }); S.msg = t("testDone"); }
    catch (e) { S.err = errText(e); }
    S.busy = false; render();
  }

  // ------------------------------------------------------------ listen (browser speech; Sarvam TTS can plug in later)
  const tts = "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
  function speechText() {
    const d = S.data; const out = [];
    if (!d || !d.valid) return t("unknown");
    (d.alerts || []).forEach((a) => out.push(pick(a, "title") + ". " + pick(a, "body")));
    out.push(t("part") + ".");
    const w = d.ward_water || {};
    out.push(t("waterH") + ". " + (w.status === "collecting" || !w.status ? t("collecting") : t(w.status)) + ".");
    (d.tips || []).slice(0, 3).forEach((x) => out.push(pick(x, "title") + ". " + pick(x, "body")));
    out.push(t("danger"));
    return out.join(" ");
  }
  function findVoice(lang) {
    const vs = window.speechSynthesis.getVoices() || [];
    return vs.find((v) => v.lang.replace("_", "-").toLowerCase().startsWith(lang));
  }
  async function listen() {
    if (S.speaking) { window.speechSynthesis.cancel(); S.speaking = false; render(); return; }
    const text = speechText();
    // TODO(sarvam): when server-side Malayalam TTS (Sarvam) is configured, define window.obsServerTts(text, lang)
    // to fetch and play audio from the server; it takes priority over the browser voice.
    if (typeof window.obsServerTts === "function") {
      try { await window.obsServerTts(text, S.lang); return; } catch (e) { /* fall back to the browser voice */ }
    }
    const lang = S.lang === "ml" ? "ml" : "en";
    const voice = findVoice(lang);
    if (S.lang === "ml" && !voice) { S.err = t("noVoice"); render(); return; }
    const u = new SpeechSynthesisUtterance(text);
    u.lang = S.lang === "ml" ? "ml-IN" : "en-IN";
    if (voice) u.voice = voice;
    u.onend = u.onerror = () => { S.speaking = false; render(); };
    S.speaking = true; S.err = "";
    window.speechSynthesis.cancel(); window.speechSynthesis.speak(u);
    render();
  }
  function listenBtn() {
    if (!tts) return null;
    return h("div", { class: "btns" }, h("button", { class: "btn", type: "button", onclick: listen, "aria-pressed": S.speaking ? "true" : "false" },
      S.speaking ? t("stop") : t("listen")), S.err && S.view === "home" && S.err === t("noVoice") ? h("p", { class: "muted" }, S.err) : null);
  }

  // ------------------------------------------------------------ shell
  function render() {
    document.documentElement.lang = S.lang;
    document.getElementById("lang").textContent = S.lang === "ml" ? "English" : "മലയാളം";
    document.getElementById("foot-note").textContent = t("foot");
    const link = document.getElementById("staff-link");
    link.textContent = t("staff"); link.href = "/staff/hh/" + encodeURIComponent(CODE);
    const root = app(); root.replaceChildren();
    if (!S.data) { root.append(h("p", { class: "muted" }, S.err || t("loading"))); return; }
    const views = { home: homeView, pass: passView, otp: otpView, report: reportView, mine: mineView };
    root.append(...[].concat(views[S.view]()).filter(Boolean));
  }

  async function init() {
    const saved = store("obs_lang");
    S.lang = saved === "en" || saved === "ml" ? saved : "ml";
    document.getElementById("lang").addEventListener("click", () => {
      S.lang = S.lang === "ml" ? "en" : "ml"; store("obs_lang", S.lang);
      if (tts && S.speaking) { window.speechSynthesis.cancel(); S.speaking = false; }
      S.err = ""; render();
    });
    render();
    try { S.data = await call(API); }
    catch (e) { S.err = e.status === 404 ? "" : t("offline"); S.data = e.status === 404 ? { valid: false, emergency: [
      { label_en: "Ambulance", label_ml: "ആംബുലൻസ്", number: "108" }] } : null; }
    render();
  }
  init();
})();
