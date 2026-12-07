/* Public household page (QR sticker landing). No libraries, no inline scripts, same-origin fetch only.
   Shows nothing about this specific home until a phone OTP has been confirmed. */
(function () {
  "use strict";

  const m = location.pathname.match(/\/h\/([^/?#]+)/);
  const CODE = m ? decodeURIComponent(m[1]) : "";
  const API = "/api/public/h/" + encodeURIComponent(CODE);
  const S = { lang: "ml", data: null, view: "home", intent: null, token: null, phone: "", otpSent: false, me: null,
              msg: "", err: "", busy: false, speaking: false, f: {}, vocab: null, done: null, pending: null };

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
    staffGo: { en: "Staff: open the staff page / Register this house", ml: "ജീവനക്കാർക്ക്: സ്റ്റാഫ് പേജ് തുറക്കുക / ഈ വീട് രജിസ്റ്റർ ചെയ്യുക" },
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
    // ---- help desk: symptom / incident / question, and the private page extras
    repSym: { en: "Report a symptom / illness", ml: "ലക്ഷണം / അസുഖം റിപ്പോർട്ട് ചെയ്യുക" },
    repInc: { en: "Report an incident", ml: "ഒരു സംഭവം റിപ്പോർട്ട് ചെയ്യുക" },
    askQ: { en: "Ask a question", ml: "ഒരു ചോദ്യം ചോദിക്കുക" },
    login: { en: "Login: phone + passcode", ml: "ലോഗിൻ: ഫോൺ + പാസ്കോഡ്" },
    loginWhy: { en: "Log in to see your home's own water report, camp visits and replies to your questions.",
                ml: "നിങ്ങളുടെ വീടിന്റെ വെള്ള റിപ്പോർട്ട്, ക്യാമ്പ് സന്ദർശനങ്ങൾ, ചോദ്യങ്ങൾക്കുള്ള മറുപടി എന്നിവ കാണാൻ ലോഗിൻ ചെയ്യുക." },
    anonNote: { en: "You are not logged in: this is sent without your name, linked only to your ward. Log in to link it to your home and see the reply.",
                ml: "നിങ്ങൾ ലോഗിൻ ചെയ്തിട്ടില്ല: പേരില്ലാതെ, വാർഡുമായി മാത്രം ബന്ധിപ്പിച്ച് അയയ്ക്കും. വീടുമായി ബന്ധിപ്പിക്കാനും മറുപടി കാണാനും ലോഗിൻ ചെയ്യുക." },
    homeNote: { en: "Logged in: this is linked to your home. The reply will appear on your home page.",
                ml: "ലോഗിൻ ചെയ്തിട്ടുണ്ട്: ഇത് നിങ്ങളുടെ വീടുമായി ബന്ധിപ്പിക്കും. മറുപടി വീടിന്റെ പേജിൽ കാണാം." },
    loginFirst: { en: "Log in first (recommended)", ml: "ആദ്യം ലോഗിൻ ചെയ്യുക (ശുപാർശ)" },
    optPhone: { en: "Phone number to call you back (optional)", ml: "തിരികെ വിളിക്കാനുള്ള ഫോൺ നമ്പർ (ഐച്ഛികം)" },
    catL: { en: "What is it about?", ml: "എന്തിനെക്കുറിച്ച്?" },
    qL: { en: "Your question", ml: "നിങ്ങളുടെ ചോദ്യം" },
    incL: { en: "What did you see?", ml: "എന്താണ് കണ്ടത്?" },
    detailL: { en: "Details: where, since when (optional)", ml: "വിവരങ്ങൾ: എവിടെ, എപ്പോൾ മുതൽ (ഐച്ഛികം)" },
    send: { en: "Send", ml: "അയയ്ക്കുക" },
    tooShort: { en: "Please write a little more.", ml: "കുറച്ചു കൂടി എഴുതുക." },
    cat_water: { en: "Water report", ml: "വെള്ള പരിശോധനാ റിപ്പോർട്ട്" },
    cat_health: { en: "Health / camp", ml: "ആരോഗ്യം / ക്യാമ്പ്" },
    cat_services: { en: "ASHA / services", ml: "ആശ / സേവനങ്ങൾ" },
    cat_schemes: { en: "Programmes / schemes", ml: "പദ്ധതികൾ" },
    cat_other: { en: "Other", ml: "മറ്റുള്ളവ" },
    inc_contamination: { en: "Water contamination (colour, smell, taste)", ml: "വെള്ളം മലിനമായി (നിറം, മണം, രുചി)" },
    inc_mosquito: { en: "Mosquito breeding", ml: "കൊതുക് പെരുകൽ" },
    inc_garbage: { en: "Garbage dumping", ml: "മാലിന്യം തള്ളൽ" },
    inc_flooding: { en: "Flooding / waterlogging", ml: "വെള്ളക്കെട്ട്" },
    inc_dead_animals: { en: "Dead animals / fish / birds", ml: "ചത്ത മൃഗങ്ങൾ / മീൻ / പക്ഷികൾ" },
    inc_sewage: { en: "Sewage / septic tank overflow", ml: "സെപ്റ്റിക് ടാങ്ക് / മലിനജലം കവിഞ്ഞൊഴുകൽ" },
    inc_other: { en: "Other", ml: "മറ്റുള്ളവ" },
    membersH: { en: "Members of this home", ml: "ഈ വീട്ടിലെ അംഗങ്ങൾ" },
    campH: { en: "Camp visits and referrals", ml: "ക്യാമ്പ് സന്ദർശനങ്ങളും റഫറലുകളും" },
    referred: { en: "Referred to", ml: "റഫർ ചെയ്തത്" },
    seenAt: { en: "Seen at", ml: "പരിശോധിച്ച കൗണ്ടറുകൾ" },
    fuH: { en: "Follow-up visits", ml: "ഫോളോ-അപ്പ് സന്ദർശനങ്ങൾ" },
    itemsH: { en: "My reports and questions", ml: "എന്റെ റിപ്പോർട്ടുകളും ചോദ്യങ്ങളും" },
    st_new: { en: "Received", ml: "ലഭിച്ചു" }, st_in_progress: { en: "Being looked at", ml: "പരിശോധിക്കുന്നു" },
    st_answered: { en: "Answered", ml: "മറുപടി നൽകി" }, st_closed: { en: "Closed", ml: "അവസാനിച്ചു" },
    st_open: { en: "Due", ml: "വരാനുണ്ട്" }, st_done: { en: "Done", ml: "പൂർത്തിയായി" }, st_not_done: { en: "Not done", ml: "നടന്നില്ല" },
    replyL: { en: "Reply from the team", ml: "ടീമിന്റെ മറുപടി" },
    k_question: { en: "Question", ml: "ചോദ്യം" }, k_incident: { en: "Incident", ml: "സംഭവം" }, k_symptom: { en: "Illness report", ml: "അസുഖ റിപ്പോർട്ട്" },
    yrs: { en: "yrs", ml: "വയസ്സ്" }, logout: { en: "Log out", ml: "ലോഗൗട്ട്" },
    phoneP: { en: "Phone number of this home", ml: "ഈ വീടിന്റെ ഫോൺ നമ്പർ" },
    // ---- structured reports, confirmation, layout (Malayalam: simple spoken words)
    actionsH: { en: "What do you want to do?", ml: "എന്താണ് ചെയ്യേണ്ടത്?" },
    contactsH: { en: "Call for help", ml: "സഹായത്തിന് വിളിക്കുക" },
    emer108: { en: "Emergency: call 108 (ambulance)", ml: "അടിയന്തരം: 108 വിളിക്കുക (ആംബുലൻസ്)" },
    myHome: { en: "My home page", ml: "എന്റെ വീടിന്റെ പേജ്" },
    whoH: { en: "1. Who is ill?", ml: "1. ആർക്കാണ് അസുഖം?" },
    whoHint: { en: "Tick everyone who is ill. One report can cover several people.", ml: "അസുഖമുള്ള എല്ലാവരെയും ടിക്ക് ചെയ്യുക. ഒരു റിപ്പോർട്ടിൽ പലരെയും ചേർക്കാം." },
    anonWho: { en: "Names are not asked. Only age and male or female, for each person.", ml: "പേര് ചോദിക്കുന്നില്ല. ഓരോരുത്തരുടെയും പ്രായവും ആണോ പെണ്ണോ എന്നതും മാത്രം." },
    noMembers: { en: "No members are listed for this home yet. Use 'Someone else' below.", ml: "ഈ വീട്ടിലെ അംഗങ്ങളുടെ പട്ടിക ഇതുവരെ ഇല്ല. താഴെയുള്ള 'മറ്റൊരാൾ' ഉപയോഗിക്കുക." },
    someoneElse: { en: "Someone else (a visitor, or not in this list)", ml: "മറ്റൊരാൾ (അതിഥി, അല്ലെങ്കിൽ ഈ പട്ടികയിൽ ഇല്ലാത്തയാൾ)" },
    visitor: { en: "Someone else", ml: "മറ്റൊരാൾ" },
    member: { en: "Member", ml: "അംഗം" },
    addPerson: { en: "+ Add one more person", ml: "+ ഒരാളെ കൂടി ചേർക്കുക" },
    removePerson: { en: "Remove", ml: "നീക്കുക" },
    howManyHouse: { en: "How many people in this house are ill?", ml: "ഈ വീട്ടിൽ എത്ര പേർക്ക് അസുഖമുണ്ട്?" },
    personN: { en: "Person {n}", ml: "ആൾ {n}" },
    phoneNo: { en: "Phone number (optional)", ml: "ഫോൺ നമ്പർ (വേണമെങ്കിൽ)" },
    ageGroup: { en: "Age", ml: "പ്രായം" },
    sexL: { en: "Male or female", ml: "ആണോ പെണ്ണോ" },
    symH: { en: "2. What problems do they have?", ml: "2. എന്തെല്ലാം ബുദ്ധിമുട്ടുകളാണ്?" },
    symHint: { en: "Tick all that apply. If people have different illnesses, send one report for each.", ml: "ഉള്ളതെല്ലാം ടിക്ക് ചെയ്യുക. ഓരോരുത്തർക്കും വേറെ വേറെ അസുഖമാണെങ്കിൽ ഓരോരുത്തർക്കും വെവ്വേറെ റിപ്പോർട്ട് അയയ്ക്കുക." },
    otherL: { en: "What else? (a few words)", ml: "മറ്റെന്താണ്? (ചുരുക്കി എഴുതുക)" },
    feverDays: { en: "How many days of fever?", ml: "എത്ര ദിവസമായി പനി?" },
    d7: { en: "7 to 9", ml: "7 മുതൽ 9 വരെ" }, d14: { en: "2 weeks or more", ml: "2 ആഴ്ചയോ അതിലധികമോ" },
    onsetH: { en: "3. When did it start?", ml: "3. എപ്പോഴാണ് തുടങ്ങിയത്?" },
    pickDate: { en: "Choose a date", ml: "തീയതി തിരഞ്ഞെടുക്കുക" },
    earlier: { en: "Earlier (choose a date)", ml: "അതിനു മുമ്പ് (തീയതി)" },
    dangerH: { en: "4. Danger signs: does anyone have any of these?", ml: "4. അപകട ലക്ഷണങ്ങൾ: ആർക്കെങ്കിലും ഇവയിൽ ഏതെങ്കിലുമുണ്ടോ?" },
    dangerHint: { en: "Leave empty if none.", ml: "ഒന്നുമില്ലെങ്കിൽ ഒഴിച്ചിടുക." },
    dangerNow: { en: "Danger sign: call 108 or go to the hospital NOW. Do not wait for our call.", ml: "അപകട ലക്ഷണം: ഇപ്പോൾ തന്നെ 108 വിളിക്കുക, അല്ലെങ്കിൽ ആശുപത്രിയിൽ പോകുക. ഞങ്ങളുടെ വിളിക്കായി കാത്തിരിക്കരുത്." },
    call108: { en: "📞 Call 108 now", ml: "📞 ഇപ്പോൾ 108 വിളിക്കുക" },
    careH: { en: "5. Has a doctor seen them?", ml: "5. ഡോക്ടറെ കാണിച്ചോ?" },
    careWhere: { en: "Where? (name of the hospital or clinic, if you like)", ml: "എവിടെ? (ആശുപത്രിയുടെ / ക്ലിനിക്കിന്റെ പേര്, വേണമെങ്കിൽ)" },
    contactH: { en: "Your phone number (if you want a call back)", ml: "നിങ്ങളുടെ ഫോൺ നമ്പർ (തിരികെ വിളിക്കണമെങ്കിൽ)" },
    consentL: { en: "I agree that the health team may call me on this number about this. The number is not shared with anyone else.", ml: "ഇതിനെക്കുറിച്ച് ആരോഗ്യ ടീം ഈ നമ്പറിൽ എന്നെ വിളിക്കുന്നതിൽ എനിക്ക് സമ്മതമാണ്. നമ്പർ മറ്റാർക്കും നൽകില്ല." },
    needWho: { en: "Please tick who is ill.", ml: "ആർക്കാണ് അസുഖമെന്ന് ടിക്ക് ചെയ്യുക." },
    needAgeSex: { en: "Please choose the age and male or female for each person.", ml: "ഓരോരുത്തരുടെയും പ്രായവും ആണോ പെണ്ണോ എന്നതും തിരഞ്ഞെടുക്കുക." },
    needOnset: { en: "Please say when it started.", ml: "എപ്പോൾ തുടങ്ങിയെന്ന് തിരഞ്ഞെടുക്കുക." },
    needConsent: { en: "Please tick the box to agree, or leave the phone number empty.", ml: "സമ്മതം ടിക്ക് ചെയ്യുക, അല്ലെങ്കിൽ ഫോൺ നമ്പർ ഒഴിവാക്കുക." },
    needPhone: { en: "Please give a phone number for the reply.", ml: "മറുപടിക്കായി ഫോൺ നമ്പർ നൽകുക." },
    needCat: { en: "Please choose what it is about.", ml: "എന്തിനെക്കുറിച്ചാണെന്ന് തിരഞ്ഞെടുക്കുക." },
    needInc: { en: "Please choose what you saw.", ml: "എന്താണ് കണ്ടതെന്ന് തിരഞ്ഞെടുക്കുക." },
    needWhere: { en: "Please say where it is.", ml: "എവിടെയാണെന്ന് തിരഞ്ഞെടുക്കുക." },
    dangerStopH: { en: "Danger signs", ml: "അപകട ലക്ഷണങ്ങൾ" },
    dangerStop: { en: "Please call 108 or take the person to the nearest hospital now. You can also send this report, but do not wait for a reply.", ml: "ഇപ്പോൾ തന്നെ 108 വിളിക്കുക, അല്ലെങ്കിൽ അടുത്തുള്ള ആശുപത്രിയിൽ കൊണ്ടുപോകുക. ഈ റിപ്പോർട്ടും അയയ്ക്കാം, പക്ഷേ മറുപടിക്കായി കാത്തിരിക്കരുത്." },
    sendToo: { en: "Also send the report to the health team", ml: "റിപ്പോർട്ട് ആരോഗ്യ ടീമിനും അയയ്ക്കുക" },
    doneH: { en: "Sent", ml: "അയച്ചു" },
    refL: { en: "Your reference number", ml: "നിങ്ങളുടെ റഫറൻസ് നമ്പർ" },
    refHint: { en: "Write it down or take a screenshot. Say this number if you call about it.", ml: "ഇത് എഴുതി വയ്ക്കുക, അല്ലെങ്കിൽ സ്ക്രീൻഷോട്ട് എടുക്കുക. ഇതിനെക്കുറിച്ച് വിളിക്കുമ്പോൾ ഈ നമ്പർ പറയുക." },
    nextH: { en: "What happens next", ml: "ഇനി എന്ത് നടക്കും" },
    seeMine: { en: "See my reports and questions", ml: "എന്റെ റിപ്പോർട്ടുകളും ചോദ്യങ്ങളും കാണുക" },
    backHome: { en: "Back to the home page", ml: "ഹോം പേജിലേക്ക് മടങ്ങുക" },
    loginFollow: { en: "Log in next time to follow your reports and see the replies here.", ml: "റിപ്പോർട്ടുകളുടെ നിലയും മറുപടിയും ഇവിടെ കാണാൻ അടുത്ത തവണ ലോഗിൻ ചെയ്യുക." },
    replyH: { en: "How should we reply?", ml: "മറുപടി എങ്ങനെ വേണം?" },
    anonReply: { en: "You are not logged in, so a reply cannot be shown on this page.", ml: "നിങ്ങൾ ലോഗിൻ ചെയ്തിട്ടില്ല, അതിനാൽ മറുപടി ഈ പേജിൽ കാണിക്കാനാവില്ല." },
    phoneFor: { en: "Phone or WhatsApp number for the reply", ml: "മറുപടിക്കുള്ള ഫോൺ / വാട്സ്ആപ്പ് നമ്പർ" },
    whereH: { en: "Where is it?", ml: "എവിടെയാണ്?" },
    placeL: { en: "Place or landmark (if you like)", ml: "സ്ഥലം / അടയാളം (വേണമെങ്കിൽ)" },
    whenH: { en: "When did you see it?", ml: "എപ്പോഴാണ് കണ്ടത്?" },
    photoNote: { en: "Photos cannot be sent from this page yet. If you took a photo, keep it and show it to your ASHA or JPHN.", ml: "ഈ പേജിൽ നിന്ന് ഇപ്പോൾ ഫോട്ടോ അയയ്ക്കാനാവില്ല. ഫോട്ടോ എടുത്തിട്ടുണ്ടെങ്കിൽ സൂക്ഷിച്ച് ആശാ പ്രവർത്തകയെയോ JPHN-നെയോ കാണിക്കുക." },
    dangerPill: { en: "Danger signs", ml: "അപകട ലക്ഷണം" },
    whoShort: { en: "Who", ml: "ആർക്ക്" },
    waitReply: { en: "No reply yet.", ml: "ഇതുവരെ മറുപടി ഇല്ല." },
    testNext: { en: "The field team will contact this home on its registered phone number to plan a visit. You do not need to do anything now.", ml: "സന്ദർശനം തീരുമാനിക്കാൻ ഫീൽഡ് ടീം ഈ വീടിന്റെ രജിസ്റ്റർ ചെയ്ത നമ്പറിൽ ബന്ധപ്പെടും. ഇപ്പോൾ ഒന്നും ചെയ്യേണ്ടതില്ല." },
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
    for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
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
  function go(view, intent) {
    if (view !== S.view && !(view === "danger" || S.view === "danger")) S.f = {};
    S.view = view; if (intent !== undefined) S.intent = intent; S.msg = ""; S.err = ""; render(); app().focus({ preventScroll: true }); window.scrollTo(0, 0);
  }
  // The household token lives for this browser tab only (sessionStorage), so a reload does not log the family out.
  const TOK_KEY = "obs_hh_tok:" + CODE;
  function setToken(tok) {
    S.token = tok || null;
    try { if (tok) sessionStorage.setItem(TOK_KEY, tok); else sessionStorage.removeItem(TOK_KEY); } catch (e) { /* blocked */ }
    if (!tok) { S.me = null; S.extra = null; }
  }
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
    return h("a", { class: "btn tel " + (cls || ""), href: "tel:" + clean }, h("span", null, "📞 " + label), h("span", { class: "num", dir: "ltr" }, number));
  }
  function actionsView(d) {
    const kids = [];
    if (d.valid && d.active) {
      kids.push(h("button", { class: "btn primary", type: "button", onclick: () => go("report") }, "🤒 " + t("repSym")));
      kids.push(h("button", { class: "btn", type: "button", onclick: () => go("incident") }, "⚠️ " + t("repInc")));
      kids.push(h("button", { class: "btn", type: "button", onclick: () => go("ask") }, "❓ " + t("askQ")));
      kids.push(h("button", { class: "btn", type: "button", onclick: requestTest, disabled: S.busy }, "💧 " + t("test")));
      kids.push(S.token ? h("button", { class: "btn primary alt", type: "button", onclick: () => loadMine().then(() => go("mine")).catch((e) => { if (e.status === 401) setToken(null); S.err = errText(e); render(); }) }, "🏠 " + t("myHome"))
        : h("button", { class: "btn primary alt", type: "button", onclick: () => go("pass", "mine") }, "🔑 " + t("login")));
    }
    kids.push(h("a", { class: "btn danger", href: "tel:108" }, "📞 " + t("emer108")));
    return h("section", { class: "card", "aria-labelledby": "acth" }, h("h2", { id: "acth" }, t("actionsH")),
      h("div", { class: "btns" }, kids), d.active && !S.token ? h("p", { class: "muted small" }, t("loginWhy")) : null,
      S.err && S.view === "home" ? h("p", { class: "err", role: "alert" }, S.err) : null);
  }
  function contactsView(d) {
    const c = d.contacts || {};
    const kids = [];
    if (c.phc_phone) kids.push(telBtn(t("phc") + (c.phc_name ? ": " + c.phc_name : ""), c.phc_phone));
    if (c.asha_phone) kids.push(telBtn(t("asha") + (c.asha_name ? ": " + c.asha_name : ""), c.asha_phone));
    return kids.length ? h("section", { class: "card", "aria-labelledby": "cth" }, h("h2", { id: "cth" }, t("contactsH")), h("div", { class: "btns" }, kids)) : null;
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
      actionsView(d), listenBtn(),
      waterView(d), tipsView(d), eventsView(d), contactsView(d), emergencyView(d),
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
  async function afterLogin(r) {
    setToken(r.token); S.otpSent = false;
    try { await loadMine(); } catch (e) { /* the forms still work without the member list */ }
    if (S.intent === "ask" || S.intent === "incident" || S.intent === "report") return go(S.intent);
    return go("mine");
  }
  function passView() {
    loadChannels();
    const pass = h("input", { id: "pc", type: "text", inputmode: "text", autocomplete: "off", autocapitalize: "characters",
      spellcheck: "false", maxlength: "14", "aria-describedby": "passwhy", style: "font-family:ui-monospace,Menlo,Consolas,monospace;font-size:1.3em;letter-spacing:.12em", dir: "ltr",
      oninput: () => { pass.value = prettyPass(pass.value); } });
    const phoneIn = h("input", { id: "pph", type: "tel", inputmode: "numeric", autocomplete: "tel", maxlength: "15", value: S.phone, dir: "ltr" });
    const err = h("p", { class: "err", role: "alert" }, S.err);
    const form = h("form", { class: "card", novalidate: true, onsubmit: async (ev) => {
      ev.preventDefault();
      S.err = "";
      S.phone = phoneIn.value.trim();
      const c = cleanPass(pass.value);
      if (c.length !== 8) { S.err = t("badPass"); render(); return; }
      try {
        const r = await call(API + "/passcode", { method: "POST", json: S.phone ? { passcode: c, phone: S.phone } : { passcode: c } });
        await afterLogin(r);
        return;
      } catch (e) { S.err = e.status === 400 ? t("badPass") : errText(e); }
      render();
    } },
      h("h2", null, S.intent === "mine" ? t("login") : t("report")),
      h("h3", null, t("passH")),
      h("p", { id: "passwhy", class: "muted" }, t("passWhy")),
      h("label", null, t("phoneP"), phoneIn),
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

  async function loadMine() {
    S.me = await call(API + "/me", { auth: true });
    try { S.extra = await call(API + "/me/extra", { auth: true }); } catch (e) { S.extra = null; }
  }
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
      h("section", { class: "card" }, h("h1", null, t("mineH")), h("p", { class: "muted small", dir: "ltr" }, me.display),
        h("div", { class: "btns" },
          h("button", { class: "btn primary", type: "button", onclick: () => go("report") }, "🤒 " + t("repSym")),
          h("button", { class: "btn", type: "button", onclick: () => go("incident") }, "⚠️ " + t("repInc")),
          h("button", { class: "btn", type: "button", onclick: () => go("ask") }, "❓ " + t("askQ")))),
      (me.reminders || []).length ? h("section", { class: "alert warning" }, h("b", null, t("remH")),
        me.reminders.map((r) => h("p", null, r[S.lang] || r.en))) : null,
      itemsView(S.extra),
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
      ...extraView(S.extra),
      h("section", { class: "btns" },
        h("button", { class: "btn", type: "button", onclick: () => { setToken(null); go("home"); } }, t("logout"))),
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
    if (S.busy) return;
    S.busy = true; S.err = "";
    try {
      const r = await call(API + "/request-test", { method: "POST", json: {} });
      S.done = { ok: true, message_en: r.message_en, message_ml: r.message_ml, next_en: T.testNext.en, next_ml: T.testNext.ml, tied_to_home: false };
      S.busy = false; go("done");
    } catch (e) { S.busy = false; S.err = errText(e); render(); }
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

  // ------------------------------------------------------------ help desk views
  function stPill(s) {
    return h("span", { class: "pill " + (s === "answered" || s === "done" ? "safe" : s === "new" || s === "open" ? "wait" : "") }, t("st_" + s));
  }
  function personsText(d) {
    return (d.persons || []).map((p) => p.name || [p.member ? t("member") : t("visitor"), p.age != null ? p.age + " " + t("yrs") : lab("age_groups", p.age_group),
      p.sex ? lab("sex", p.sex) : null].filter(Boolean).join(", ")).join(" · ");
  }
  function itemsView(x) {
    if (!x) return null;
    return h("section", { class: "card", id: "myitems", "aria-labelledby": "ith" }, h("h2", { id: "ith" }, t("itemsH")),
      x.items.length ? h("ul", { class: "plain" }, x.items.map((q) => {
        const d = q.detail || {};
        const what = q.kind === "incident" ? t("inc_" + q.incident_type) : q.kind === "symptom" ? (q.symptoms || []).map((s) => lab("symptoms", s)).join(", ") : lab("categories", q.category);
        return h("li", { class: q.danger ? "danger-item" : null },
          h("b", null, t("k_" + q.kind) + " · ", h("span", { dir: "ltr" }, q.ref)), " ", stPill(q.status),
          q.danger ? h("span", { class: "pill unsafe" }, t("dangerPill")) : null,
          h("p", { class: "small" }, (q.created ? fmtDate(q.created) : "") + " · " + what),
          q.kind === "symptom" && (d.persons || []).length ? h("p", { class: "small" }, t("whoShort") + ": " + personsText(d)) : null,
          q.kind !== "symptom" && q.text ? h("p", null, q.text) : null,
          q.reply ? h("div", { class: "alert info" }, h("b", null, t("replyL") + (q.replied_on ? " · " + fmtDate(q.replied_on) : "")), h("p", null, q.reply))
            : h("p", { class: "muted small" }, q.status === "closed" ? "" : t("waitReply")));
      })) : h("p", { class: "muted" }, t("none")));
  }
  function extraView(x) {
    if (!x) return [];
    const st = stPill;
    const both = (o) => (S.lang === "ml" ? o.ml || o.en : o.en);
    return [
      h("section", { class: "card" }, h("h2", null, t("membersH")),
        x.members.length ? h("ul", { class: "plain" }, x.members.map((m) => h("li", null, (m.name || "—") + " · " +
          (m.age != null ? m.age + " " + t("yrs") : "") + (m.sex ? " · " + lab("sex", m.sex) : "")))) : h("p", { class: "muted" }, t("none"))),
      h("section", { class: "card" }, h("h2", null, t("campH")),
        x.camp_visits.length ? h("ul", { class: "plain" }, x.camp_visits.map((v) => h("li", null,
          h("b", null, (v.name || "") + " · OP " + v.op_no), h("p", { class: "muted small" }, v.camp + (v.date ? " · " + fmtDate(v.date) : "")),
          v.stations.length ? h("p", { class: "small" }, t("seenAt") + ": " + v.stations.map(both).join(", ")) : null,
          v.referrals.length ? h("p", { class: "ok" }, t("referred") + ": " + v.referrals.map(both).join(", ")) : null)))
          : h("p", { class: "muted" }, t("none"))),
      x.followups.length ? h("section", { class: "card" }, h("h2", null, t("fuH")),
        h("ul", { class: "plain" }, x.followups.map((f) => h("li", null, (S.lang === "ml" && f.title_ml) || f.title_en, " ",
          f.due ? h("span", { class: "muted small" }, fmtDate(f.due) + " ") : null, st(f.status))))) : null,
    ];
  }
  // ------------------------------------------------------------ structured reports (who is ill, symptoms, danger signs)
  // Labels come from /api/public/helpdesk/options (the same tables the staff pages use), in both languages.
  const lab = (tab, code) => { const o = ((S.vocab || {})[tab] || {})[code]; return o ? (S.lang === "ml" ? o.ml || o.en : o.en) : code; };
  const codes = (tab) => Object.keys((S.vocab || {})[tab] || {});
  function keepScroll(fn) { const y = window.scrollY; fn(); window.scrollTo(0, y); }
  function rerender() { keepScroll(render); }
  function radios(name, opts, cur, onpick, cls) {
    return h("div", { class: "chips " + (cls || ""), role: "radiogroup" }, opts.map(([v, l]) => {
      const inp = h("input", { type: "radio", name, value: v, checked: cur === v, onchange: () => onpick(v) });
      return h("label", { class: "chip" }, inp, h("span", null, l));
    }));
  }
  function ticks(opts, sel, onchange, cls) {
    return h("div", { class: "checks" }, opts.map(([v, l, sub]) => {
      const cb = h("input", { type: "checkbox", value: v, checked: !!sel[v], onchange: () => { sel[v] = cb.checked; if (onchange) onchange(v, cb.checked); } });
      return h("label", { class: "chk " + (cls || "") }, cb, h("span", null, l, sub ? h("span", { class: "muted small sub" }, sub) : null));
    }));
  }
  function step(title, hint, ...kids) {
    return h("fieldset", { class: "step" }, h("legend", null, title), hint ? h("p", { class: "muted small" }, hint) : null, kids);
  }
  function call108Box(text) {
    return h("div", { class: "alert danger big108", role: "alert" }, h("b", null, "⚠️ " + (text || t("dangerNow"))),
      h("a", { class: "btn danger solid", href: "tel:108" }, t("call108")));
  }
  function consentBlock(f) {
    const ph = h("input", { type: "tel", inputmode: "numeric", autocomplete: "tel", maxlength: "15", dir: "ltr", value: f.phone || "",
      oninput: () => { const had = !!f.phone; f.phone = ph.value.trim(); if (had !== !!f.phone) rerender(); } });
    const cb = h("input", { type: "checkbox", checked: !!f.consent, onchange: () => { f.consent = cb.checked; } });
    return [h("label", null, f.phoneLabel || t("optPhone"), ph),
      f.phone ? h("label", { class: "chk" }, cb, h("span", null, t("consentL"))) : null];
  }
  function errBox() { return h("p", { class: "err", role: "alert", id: "form-err" }, S.err || ""); }
  function fail(msg) { S.err = msg; rerender(); const e = document.getElementById("form-err"); if (e) e.scrollIntoView({ block: "center" }); }

  function illnessView() {
    if (!S.vocab) return [backBtn(), h("p", { class: "muted" }, t("loading"))];
    const f = S.f;
    const logged = !!S.token;
    const members = (S.extra && S.extra.members) || [];
    f.sym = f.sym || {}; f.dang = f.dang || {}; f.mem = f.mem || {}; f.visitors = f.visitors || []; f.count = f.count || 1;
    f.people = f.people || [{}];
    const personRow = (p, i, removable) => h("div", { class: "person" },
      h("p", { class: "plabel" }, logged ? t("visitor") + (f.visitors.length > 1 ? " " + (i + 1) : "") : t("personN", { n: i + 1 }),
        removable ? h("button", { class: "linkbtn", type: "button", onclick: () => { f.visitors.splice(i, 1); if (!f.visitors.length) f.other = false; rerender(); } }, t("removePerson")) : null),
      h("p", { class: "small" }, t("ageGroup")),
      radios("ag" + i + (logged ? "v" : "a"), codes("age_groups").map((k) => [k, lab("age_groups", k)]), p.age_group, (v) => { p.age_group = v; }, "grid2"),
      h("p", { class: "small" }, t("sexL")),
      radios("sx" + i + (logged ? "v" : "a"), ["f", "m", "o"].map((k) => [k, lab("sex", k)]), p.sex, (v) => { p.sex = v; }, "grid3"));
    let who;
    if (logged) {
      const opts = members.filter((m) => m.ref).map((m) => [m.ref, m.name || t("member"),
        [m.age != null ? m.age + " " + t("yrs") : null, m.sex ? lab("sex", m.sex) : null].filter(Boolean).join(" · ")]);
      who = step(t("whoH"), t("whoHint"),
        opts.length ? ticks(opts, f.mem) : h("p", { class: "muted" }, t("noMembers")),
        ticks([["other", t("someoneElse")]], f, (k, on) => { if (on && !f.visitors.length) f.visitors.push({}); if (!on) f.visitors = []; rerender(); }),
        f.other ? [f.visitors.map((p, i) => personRow(p, i, true)),
          h("button", { class: "btn", type: "button", onclick: () => { f.visitors.push({}); rerender(); } }, t("addPerson"))] : null);
    } else {
      const set = (n) => { f.count = Math.max(1, Math.min(10, n)); while (f.people.length < f.count) f.people.push({}); f.people.length = f.count; rerender(); };
      who = step(t("whoH"), t("anonWho"),
        h("p", { class: "small b" }, t("howManyHouse")),
        h("div", { class: "stepper" }, h("button", { class: "btn", type: "button", "aria-label": "−1", onclick: () => set(f.count - 1) }, "−"),
          h("output", { "aria-live": "polite" }, String(f.count)),
          h("button", { class: "btn", type: "button", "aria-label": "+1", onclick: () => set(f.count + 1) }, "+")),
        f.people.map((p, i) => personRow(p, i, false)));
    }
    const symOpts = codes("symptoms").map((k) => [k, lab("symptoms", k)]);
    const fdays = h("select", { "aria-label": t("feverDays"), onchange: () => { f.fever_days = parseInt(fdays.value, 10) || null; } },
      h("option", { value: "" }, "—"), [1, 2, 3, 4, 5, 6, 7, 10, 14].map((n) => h("option", { value: n, selected: f.fever_days === n }, n === 14 ? t("d14") : n === 7 ? t("d7") : String(n))));
    const other = h("input", { type: "text", maxlength: "200", value: f.other_text || "", oninput: () => { f.other_text = other.value; } });
    const symptoms = step(t("symH"), t("symHint"), ticks(symOpts, f.sym, (k) => { if (k === "fever" || k === "other") rerender(); }, "sym"),
      f.sym.fever ? h("label", null, t("feverDays"), fdays) : null,
      f.sym.other ? h("label", null, t("otherL"), other) : null);
    const dateIn = h("input", { type: "date", max: new Date().toISOString().slice(0, 10), value: f.onset_date || "",
      onchange: () => { f.onset_date = dateIn.value || null; if (f.onset_date) { f.onset = "date"; rerender(); } } });
    const onset = step(t("onsetH"), null,
      radios("onset", codes("onset").map((k) => [k, lab("onset", k)]).concat([["date", t("pickDate")]]), f.onset, (v) => { f.onset = v; if (v !== "date") f.onset_date = null; rerender(); }, "grid2"),
      f.onset === "date" ? h("label", null, t("pickDate"), dateIn) : null);
    const anyDanger = Object.keys(f.dang).some((k) => f.dang[k]);
    const danger = step(t("dangerH"), t("dangerHint"),
      ticks(codes("danger").map((k) => [k, lab("danger", k)]), f.dang, () => rerender(), "danger"),
      anyDanger ? call108Box() : null);
    const where = h("input", { type: "text", maxlength: "120", value: f.care_where || "", oninput: () => { f.care_where = where.value; } });
    const care = step(t("careH"), null,
      radios("care", codes("care").map((k) => [k, lab("care", k)]), f.care, (v) => { f.care = v; rerender(); }, "col"),
      f.care === "govt" || f.care === "private" || f.care === "admitted" ? h("label", null, t("careWhere"), where) : null);
    const form = h("form", { class: "card", novalidate: true, onsubmit: (ev) => { ev.preventDefault(); submitIllness(); } },
      h("h2", null, "🤒 " + t("repSym")), whoNote("report"),
      who, symptoms, onset, danger, care,
      logged ? null : step(t("contactH"), null, consentBlock(Object.assign(f, { phoneLabel: t("phoneNo") }))),
      errBox(),
      h("button", { class: "btn primary", type: "submit" }, t("submit")));
    return [backBtn(), form];
  }
  function illnessPayload() {
    const f = S.f;
    const on = (o) => Object.keys(o).filter((k) => o[k]);
    const symptoms = on(f.sym);
    let persons;
    if (S.token) {
      persons = on(f.mem).map((m) => ({ member: m })).concat((f.other ? f.visitors : []).map((p) => ({ age_group: p.age_group, sex: p.sex })));
      if (!persons.length) return t("needWho");
      if ((f.other ? f.visitors : []).some((p) => !p.age_group || !p.sex)) return t("needAgeSex");
    } else {
      persons = f.people.map((p) => ({ age_group: p.age_group, sex: p.sex }));
      if (persons.some((p) => !p.age_group || !p.sex)) return t("needAgeSex");
    }
    if (!symptoms.length) return t("pickSym");
    if (!f.onset || (f.onset === "date" && !f.onset_date)) return t("needOnset");
    if (!S.token && f.phone && !f.consent) return t("needConsent");
    const body = { persons, symptoms, danger: on(f.dang), other_text: f.sym.other ? (f.other_text || null) : null,
      fever_days: f.sym.fever ? (f.fever_days || null) : null, care: f.care || null, care_where: f.care_where || null };
    if (f.onset === "date") body.onset_date = f.onset_date; else body.onset = f.onset;
    if (S.token) body.ill_count = persons.length;
    else { body.ill_count = f.count; body.phone = f.phone || null; body.consent = f.phone ? !!f.consent : null; }
    return body;
  }
  async function submitIllness(confirmed) {
    const body = illnessPayload();
    if (typeof body === "string") { fail(body); return; }
    if (body.danger.length && !confirmed) { S.pending = body; go("danger"); return; }
    await sendItem(S.token ? "/report-illness" : "/symptom", body);
  }
  function dangerView() {
    return [h("section", { class: "card" }, h("h1", { class: "red" }, "⚠️ " + t("dangerStopH")),
      h("p", { class: "big" }, t("dangerStop")),
      h("a", { class: "btn danger solid huge", href: "tel:108" }, t("call108")),
      h("button", { class: "btn primary", type: "button", onclick: () => sendItem(S.token ? "/report-illness" : "/symptom", S.pending) }, t("sendToo")),
      h("button", { class: "btn", type: "button", onclick: () => { S.view = "report"; render(); } }, t("back")), errBox())];
  }

  async function sendItem(path, json) {
    if (S.busy) return;
    S.busy = true; S.err = "";
    try {
      const r = await call(API + path, { method: "POST", auth: true, json: Object.assign({ lang: S.lang }, json) });
      S.done = r;
      if (S.token) { try { await loadMine(); } catch (e) { /* still show the confirmation */ } }
      S.busy = false; go("done");
    } catch (e) {
      S.busy = false;
      if (e.status === 401) { setToken(null); fail(t("expired")); return; }
      fail(e.status === 422 && e.message && e.message !== "error" && S.lang === "en" ? e.message : errText(e));
    }
  }
  function doneView() {
    const r = S.done || {};
    const kids = [];
    if (r.urgent_en) kids.push(call108Box(S.lang === "ml" ? r.urgent_ml : r.urgent_en));
    kids.push(h("section", { class: "card done" }, h("p", { class: "tick", "aria-hidden": "true" }, "✓"),
      h("h1", null, t("doneH")), h("p", null, S.lang === "ml" ? r.message_ml : r.message_en),
      r.ref ? h("div", { class: "refbox" }, h("p", { class: "small" }, t("refL")), h("p", { class: "ref", dir: "ltr" }, r.ref),
        h("p", { class: "muted small" }, t("refHint"))) : null,
      r.next_en ? h("div", null, h("h2", null, t("nextH")), h("p", null, S.lang === "ml" ? r.next_ml : r.next_en)) : null,
      S.token && r.tied_to_home !== false && r.ref ? h("button", { class: "btn primary", type: "button", onclick: () => { go("mine"); const el = document.getElementById("myitems"); if (el) el.scrollIntoView(); } }, t("seeMine")) : null,
      !S.token && r.ref ? h("p", { class: "muted small" }, t("loginFollow")) : null,
      h("button", { class: "btn", type: "button", onclick: () => go(S.token ? "mine" : "home") }, S.token ? t("myHome") : t("backHome"))));
    return kids;
  }

  function whoNote(intent) {
    return S.token ? h("p", { class: "ok small" }, t("homeNote"))
      : h("div", { class: "alert info" }, h("p", null, t("anonNote")),
          h("button", { class: "btn", type: "button", onclick: () => go("pass", intent) }, "🔑 " + t("loginFirst")));
  }
  function askView() {
    if (!S.vocab) return [backBtn(), h("p", { class: "muted" }, t("loading"))];
    const f = S.f;
    f.cat = f.cat || null;
    if (!f.pref) f.pref = S.token ? "page" : "none";
    if (S.token && f.phone === undefined) f.phone = S.phone || "";
    const text = h("textarea", { id: "qt", rows: "4", maxlength: "1000", oninput: () => { f.text = text.value; } });
    text.value = f.text || "";
    const prefs = (S.token ? ["page", "call", "whatsapp"] : ["call", "whatsapp", "none"]).map((k) => [k, lab("reply_prefs", k)]);
    const needPhone = f.pref === "call" || f.pref === "whatsapp";
    const form = h("form", { class: "card", novalidate: true, onsubmit: (ev) => {
      ev.preventDefault();
      if (!f.cat) { fail(t("needCat")); return; }
      if ((f.text || "").trim().length < 3) { fail(t("tooShort")); return; }
      if (needPhone && !f.phone) { fail(t("needPhone")); return; }
      if (f.phone && (needPhone || !S.token) && !f.consent) { fail(t("needConsent")); return; }
      const phone = needPhone || !S.token ? f.phone || null : null;
      sendItem("/ask", { category: f.cat, text: f.text.trim(), phone, reply_pref: f.pref, consent: phone ? !!f.consent : null });
    } }, h("h2", null, "❓ " + t("askQ")), whoNote("ask"),
      step(t("catL"), null, radios("cat", codes("categories").map((k) => [k, lab("categories", k)]), f.cat, (v) => { f.cat = v; }, "col")),
      step(t("qL"), null, text),
      step(t("replyH"), S.token ? null : t("anonReply"), radios("pref", prefs, f.pref, (v) => { f.pref = v; rerender(); }, "col"),
        needPhone || !S.token ? consentBlock(Object.assign(f, { phoneLabel: needPhone ? t("phoneFor") : t("optPhone") })) : null),
      errBox(), h("button", { class: "btn primary", type: "submit" }, t("send")));
    return [backBtn(), form];
  }
  function incidentView() {
    if (!S.vocab) return [backBtn(), h("p", { class: "muted" }, t("loading"))];
    const f = S.f;
    const text = h("textarea", { id: "it", rows: "3", maxlength: "1000", oninput: () => { f.text = text.value; } });
    text.value = f.text || "";
    const place = h("input", { type: "text", maxlength: "200", value: f.place || "", oninput: () => { f.place = place.value; } });
    const dateIn = h("input", { type: "date", max: new Date().toISOString().slice(0, 10), value: f.seen_date || "", onchange: () => { f.seen_date = dateIn.value; } });
    const today = new Date(); const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const form = h("form", { class: "card", novalidate: true, onsubmit: (ev) => {
      ev.preventDefault();
      if (!f.type) { fail(t("needInc")); return; }
      if (!f.where) { fail(t("needWhere")); return; }
      if (!S.token && f.phone && !f.consent) { fail(t("needConsent")); return; }
      const seen = f.when === "today" ? iso(today) : f.when === "yesterday" ? iso(new Date(today.getTime() - 864e5)) : f.when === "date" ? f.seen_date || null : null;
      sendItem("/incident", { incident_type: f.type, where: f.where, place: f.place || null, seen_on: seen, text: (f.text || "").trim() || null,
        phone: S.token ? null : f.phone || null, consent: !S.token && f.phone ? !!f.consent : null });
    } }, h("h2", null, "⚠️ " + t("repInc")), whoNote("incident"),
      step(t("incL"), null, radios("inc", codes("incidents").map((k) => [k, t("inc_" + k)]), f.type, (v) => { f.type = v; }, "col")),
      step(t("whereH"), null, radios("where", codes("where").map((k) => [k, lab("where", k)]), f.where, (v) => { f.where = v; }, "col"), h("label", null, t("placeL"), place)),
      step(t("whenH"), null, radios("when", [["today", lab("onset", "today")], ["yesterday", lab("onset", "yesterday")], ["date", t("earlier")]], f.when, (v) => { f.when = v; rerender(); }, "grid3"),
        f.when === "date" ? h("label", null, t("pickDate"), dateIn) : null),
      step(t("detailL"), null, text),
      h("p", { class: "muted small" }, "📷 " + t("photoNote")),
      S.token ? null : step(t("contactH"), null, consentBlock(Object.assign(f, { phoneLabel: t("phoneNo") }))),
      errBox(), h("button", { class: "btn primary", type: "submit" }, t("send")));
    return [backBtn(), form];
  }

  // ------------------------------------------------------------ shell
  function render() {
    document.documentElement.lang = S.lang;
    document.getElementById("lang").textContent = S.lang === "ml" ? "English" : "മലയാളം";
    document.getElementById("foot-note").textContent = t("foot");
    const link = document.getElementById("staff-link");
    link.textContent = t("staff"); link.href = "/staff/hh/" + encodeURIComponent(CODE);
    const root = app(); root.replaceChildren();
    // Staff already signed in on this phone (device session or this tab): one big button to the staff page.
    let staff = false;
    try { staff = !!(localStorage.getItem("obs_device_hint") || sessionStorage.getItem("obs_token")); } catch (e) { staff = false; }
    if (staff && CODE && S.view === "home") {
      root.append(h("a", { class: "btn primary alt huge staff-go", href: "/staff/hh/" + encodeURIComponent(CODE), id: "staff-go" }, "🩺 " + t("staffGo")));
    }
    if (!S.data) { root.append(h("p", { class: "muted" }, S.err || t("loading"))); return; }
    const views = { home: homeView, pass: passView, otp: otpView, report: illnessView, symptom: illnessView, mine: mineView,
                    ask: askView, incident: incidentView, danger: dangerView, done: doneView };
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
    try { S.token = sessionStorage.getItem(TOK_KEY) || null; } catch (e) { S.token = null; }
    call("/api/public/helpdesk/options").then((v) => { S.vocab = v; if (S.view !== "home") render(); }).catch(() => {});
    if (S.token) { loadMine().then(() => render()).catch(() => setToken(null)); }
    try { S.data = await call(API); }
    catch (e) { S.err = e.status === 404 ? "" : t("offline"); S.data = e.status === 404 ? { valid: false, emergency: [
      { label_en: "Ambulance", label_ml: "ആംബുലൻസ്", number: "108" }] } : null; }
    render();
  }
  init();
})();
