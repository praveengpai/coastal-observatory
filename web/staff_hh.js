/* Household staff page: scan a sticker, tag the house, link bottles, add people. No external libraries. */
(function () {
  "use strict";

  // ------------------------------------------------------------ identifiers (port of app/ids.py)
  const VD = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],
    [5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]];
  const VP = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],[9,4,5,3,1,2,6,8,7,0],
    [4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]];
  function verhoeffOk(s) {
    let c = 0; const r = s.split("").reverse();
    for (let i = 0; i < r.length; i++) c = VD[c][VP[i % 8][Number(r[i])]];
    return c === 0;
  }
  function normalise(code) {
    let c = String(code || "").trim();
    if (c.includes("/h/")) c = c.split("/h/").pop().split("?")[0];
    return c.replace(/[\s\-_/.]/g, "").toUpperCase();
  }
  function bottleKind(raw) {
    const c = normalise(raw);
    const m = /^W(\d{2})(\d{6})(\d)$/.exec(c);
    if (m && verhoeffOk(c.slice(1))) return "w";
    if (/^WS\d{6}$/.test(c)) return "legacy";
    return "invalid";
  }
  function displayBottle(raw) {
    const c = normalise(raw), m = /^W(\d{2})(\d{6})(\d)$/.exec(c);
    if (m) return `W${m[1]}-${m[2]}-${m[3]}`;
    return /^WS\d{6}$/.test(c) ? "WS-" + c.slice(2) : c;
  }
  function displayHh(raw) {
    const c = normalise(raw), m = /^KL(\d{2})(\d{3})(\d{3})(\d{4})(\d)$/.exec(c);
    return m ? "KL-" + m.slice(1).join("-") : c;
  }
  function hhValid(raw) {
    const c = normalise(raw);
    if (/^KL\d{13}$/.test(c)) return verhoeffOk(c.slice(2));
    return /^[A-Z]{2,5}\d{3,4}$/.test(c);   // legacy CVB014 (hyphen stripped by normalise)
  }
  // The compact legacy code keeps its hyphen on the server (CVB-014); send it back that way.
  function serverCode(raw) {
    const c = normalise(raw);
    const m = /^([A-Z]{2,5})(\d{3,4})$/.exec(c);
    return m && !/^KL\d{13}$/.test(c) ? m[1] + "-" + m[2] : c;
  }

  // ------------------------------------------------------------ language
  const T = {
    en: {
      title: "Household visit", username: "Username", password: "Password", signin: "Sign in", signout: "Sign out", dashboard: "Dashboard",
      find_house: "Find a household", code_lbl: "Household code", open: "Open",
      loc_lbl: "Location", capture: "Capture location here (on site)", send_loc: "Save this location",
      act_lbl: "First visit", act_title: "Activate this house", act_help: "Stand at the house, capture the location above, then fill what you know. Location is sent with this form.",
      sticker: "Sticker status", st_on_wall: "On the wall", st_inside_door: "Inside the door", st_pending: "To be put up later", st_refused: "Refused", st_printed: "Printed, not yet placed", st_none: "None",
      head: "Head of household", phone: "Phone", house_name: "House name", landmark: "Landmark", flat: "Flat no.", premises: "Premises (shared building)", act_btn: "Activate house",
      water: "Water", link_sample: "Link a water sample", scan: "Scan bottle barcode", photo: "Photo of barcode", cancel: "Cancel",
      bottle_code: "Bottle code (type if scan fails)", scope: "Whose water", sc_this: "This house only", sc_shared: "Shared source", src_kind: "Source", src_existing: "Existing source", link_btn: "Link sample",
      people: "People", add_member: "Add member", how: "How", m_camp: "Camp ID + OP number", m_person: "Person ID", m_new: "New person",
      camp_id: "Camp ID", op_no: "OP number (1-999)", person_id: "Person ID", age: "Age (years)", sex: "Sex", female: "Female", male: "Male", other: "Other", name: "Name", add_btn: "Add to household",
      extra: "Extra questions", consent: "Household agrees (consent)", members_total: "People living here", n_under5: "Children under 5", n_over60: "People aged 60+",
      hh_sharing: "Households sharing the source", sampled_kind: "Source sampled", ill2: "Anyone ill in the last 2 weeks", ill_count: "How many ill", symptoms: "Symptoms",
      s_diarrhoea: "Diarrhoea", s_vomiting: "Vomiting", s_fever: "Fever", s_jaundice: "Jaundice", workdays: "Work days lost", schooldays: "School days lost", nio_ref: "NIO record reference (if any)", save: "Save",
      foot: "Malayalam text is a machine-assisted translation; English is the reference. Every page you open is recorded in the audit log.",
      // dynamic
      status: "Status", sticker_l: "Sticker", ward: "Ward", district: "District", loc_pending: "Location not captured yet", loc_ok: "Location saved", loc_poor: "Location saved but weak (flagged)",
      acc: "accuracy", m: "m", src_phone: "phone", src_nio: "NIO app", src_none: "none",
      locating: "Getting a GPS reading… stand outside, in the open, and wait.", no_gps: "This phone cannot give a location here. Open this page in Chrome with location allowed.",
      denied: "Location was refused. Allow location for this site in the browser settings and try again.", gps_fail: "No GPS reading. Move to an open spot and try again.",
      warn_acc: "Accuracy is worse than 50 m. It will be saved but flagged. Better: wait outside and capture again.", good_acc: "Good reading.", read_at: "Reading",
      need_loc: "Capture the location first (button above). It cannot be sent without a GPS reading.", recapture: "Capture again",
      not_activated: "This code is valid but the house is not activated yet.", invalid_code: "This code is not valid. Check the digits.", unknown_code: "This code has not been issued.",
      not_found: "Household not found", no_pii: "Names and phones are hidden for your role.",
      members: "Members", samples: "Water samples", sources: "Water sources", issues: "Open issues", addon_l: "Latest extra questions", none_yet: "None yet",
      positive: "Positive", negative: "Negative", awaiting: "Awaiting result", shared: "shared", this_house: "this house", persons_age: "age",
      valid_w: "Valid bottle code", valid_legacy: "Valid (old format) bottle code", invalid_bottle: "Check digit does not match. Re-scan or re-type.",
      scanning: "Point the camera at the bottle barcode.", no_scanner: "Live scanning is not available in this browser. Use Photo of barcode, or type the code.",
      cam_fail: "Camera not available. Use Photo of barcode, or type the code.", decoding: "Reading the photo…", decode_none: "Could not read a barcode from the photo. Type the code instead.",
      scanned: "Scanned", linked: "Sample linked.", saved: "Saved.", activated: "House activated.", member_added: "Member added.", loc_saved: "Location saved.",
      need_bottle: "Enter a valid bottle code first.", need_member: "Fill in the fields for this way of adding.", sending: "Sending…", login_fail: "Sign-in failed",
      sess_end: "Session ended. Sign in again.", conflict_new: "Not accepted: this code is not in an issued batch. It has been reported for checking.",
      collected: "collected", ecoli: "E. coli", coliform: "coliform", tested: "tested", src_new: "New source", err: "Could not complete: ",
    },
    ml: {
      title: "വീട് സന്ദർശനം", username: "ഉപയോക്തൃനാമം", password: "പാസ്‌വേഡ്", signin: "പ്രവേശിക്കുക", signout: "പുറത്തുകടക്കുക", dashboard: "ഡാഷ്ബോർഡ്",
      find_house: "വീട് കണ്ടെത്തുക", code_lbl: "വീടിന്റെ കോഡ്", open: "തുറക്കുക",
      loc_lbl: "സ്ഥാനം", capture: "ഇവിടെ സ്ഥാനം രേഖപ്പെടുത്തുക (വീട്ടിൽ നിന്ന്)", send_loc: "ഈ സ്ഥാനം സേവ് ചെയ്യുക",
      act_lbl: "ആദ്യ സന്ദർശനം", act_title: "ഈ വീട് സജീവമാക്കുക", act_help: "വീടിനടുത്ത് നിന്ന് മുകളിൽ സ്ഥാനം രേഖപ്പെടുത്തി അറിയാവുന്നവ പൂരിപ്പിക്കുക. സ്ഥാനം ഈ ഫോമിനൊപ്പം അയയ്ക്കും.",
      sticker: "സ്റ്റിക്കർ നില", st_on_wall: "ചുമരിൽ", st_inside_door: "വാതിലിനുള്ളിൽ", st_pending: "പിന്നീട് ഒട്ടിക്കും", st_refused: "നിരസിച്ചു", st_printed: "അച്ചടിച്ചു, ഒട്ടിച്ചിട്ടില്ല", st_none: "ഇല്ല",
      head: "കുടുംബനാഥൻ/നാഥ", phone: "ഫോൺ", house_name: "വീട്ടുപേര്", landmark: "അടയാളം", flat: "ഫ്ലാറ്റ് നമ്പർ", premises: "കെട്ടിടം (പങ്കിട്ടത്)", act_btn: "വീട് സജീവമാക്കുക",
      water: "വെള്ളം", link_sample: "ജല സാമ്പിൾ ബന്ധിപ്പിക്കുക", scan: "കുപ്പിയുടെ ബാർകോഡ് സ്കാൻ ചെയ്യുക", photo: "ബാർകോഡിന്റെ ഫോട്ടോ", cancel: "റദ്ദാക്കുക",
      bottle_code: "കുപ്പി കോഡ് (സ്കാൻ പറ്റിയില്ലെങ്കിൽ ടൈപ്പ് ചെയ്യുക)", scope: "ആരുടെ വെള്ളം", sc_this: "ഈ വീട് മാത്രം", sc_shared: "പങ്കിട്ട സ്രോതസ്സ്", src_kind: "സ്രോതസ്സ്", src_existing: "നിലവിലെ സ്രോതസ്സ്", link_btn: "സാമ്പിൾ ബന്ധിപ്പിക്കുക",
      people: "ആളുകൾ", add_member: "അംഗത്തെ ചേർക്കുക", how: "എങ്ങനെ", m_camp: "ക്യാമ്പ് ഐഡി + ഒപി നമ്പർ", m_person: "വ്യക്തി ഐഡി", m_new: "പുതിയ വ്യക്തി",
      camp_id: "ക്യാമ്പ് ഐഡി", op_no: "ഒപി നമ്പർ (1-999)", person_id: "വ്യക്തി ഐഡി", age: "പ്രായം (വർഷം)", sex: "ലിംഗം", female: "സ്ത്രീ", male: "പുരുഷൻ", other: "മറ്റുള്ളവ", name: "പേര്", add_btn: "വീട്ടിലേക്ക് ചേർക്കുക",
      extra: "അധിക ചോദ്യങ്ങൾ", consent: "വീട്ടുകാർ സമ്മതിച്ചു", members_total: "വീട്ടിലെ ആളുകൾ", n_under5: "5 വയസ്സിൽ താഴെയുള്ള കുട്ടികൾ", n_over60: "60+ പ്രായമുള്ളവർ",
      hh_sharing: "സ്രോതസ്സ് പങ്കിടുന്ന വീടുകൾ", sampled_kind: "സാമ്പിൾ എടുത്ത സ്രോതസ്സ്", ill2: "കഴിഞ്ഞ 2 ആഴ്ചയിൽ ആർക്കെങ്കിലും അസുഖം", ill_count: "എത്ര പേർക്ക്", symptoms: "ലക്ഷണങ്ങൾ",
      s_diarrhoea: "വയറിളക്കം", s_vomiting: "ഛർദ്ദി", s_fever: "പനി", s_jaundice: "മഞ്ഞപ്പിത്തം", workdays: "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", schooldays: "നഷ്ടപ്പെട്ട സ്കൂൾ ദിവസങ്ങൾ", nio_ref: "NIO റെക്കോർഡ് റഫറൻസ് (ഉണ്ടെങ്കിൽ)", save: "സേവ് ചെയ്യുക",
      foot: "മലയാളം പാഠം യന്ത്രസഹായത്തോടെയുള്ള പരിഭാഷയാണ്; ഇംഗ്ലീഷാണ് അടിസ്ഥാനം. നിങ്ങൾ തുറക്കുന്ന ഓരോ പേജും ഓഡിറ്റ് ലോഗിൽ രേഖപ്പെടുത്തും.",
      status: "നില", sticker_l: "സ്റ്റിക്കർ", ward: "വാർഡ്", district: "ജില്ല", loc_pending: "സ്ഥാനം ഇതുവരെ രേഖപ്പെടുത്തിയിട്ടില്ല", loc_ok: "സ്ഥാനം സേവ് ചെയ്തു", loc_poor: "സ്ഥാനം സേവ് ചെയ്തു, പക്ഷേ കൃത്യത കുറവ്",
      acc: "കൃത്യത", m: "മീ", src_phone: "ഫോൺ", src_nio: "NIO ആപ്പ്", src_none: "ഇല്ല",
      locating: "GPS റീഡിങ് എടുക്കുന്നു… പുറത്ത് തുറന്ന സ്ഥലത്ത് കാത്തുനിൽക്കുക.", no_gps: "ഈ ഫോണിൽ സ്ഥാനം ലഭ്യമല്ല. ലൊക്കേഷൻ അനുവദിച്ച് Chrome-ൽ തുറക്കുക.",
      denied: "ലൊക്കേഷൻ നിരസിച്ചു. ബ്രൗസർ ക്രമീകരണത്തിൽ അനുവദിച്ച് വീണ്ടും ശ്രമിക്കുക.", gps_fail: "GPS റീഡിങ് കിട്ടിയില്ല. തുറന്ന സ്ഥലത്ത് പോയി വീണ്ടും ശ്രമിക്കുക.",
      warn_acc: "കൃത്യത 50 മീറ്ററിലും മോശമാണ്. സേവ് ചെയ്യും, പക്ഷേ അടയാളപ്പെടുത്തും. പുറത്ത് കാത്തുനിന്ന് വീണ്ടും എടുക്കുന്നതാണ് നല്ലത്.", good_acc: "നല്ല റീഡിങ്.", read_at: "റീഡിങ്",
      need_loc: "ആദ്യം സ്ഥാനം രേഖപ്പെടുത്തുക (മുകളിലെ ബട്ടൺ). GPS റീഡിങ് ഇല്ലാതെ അയയ്ക്കാനാവില്ല.", recapture: "വീണ്ടും എടുക്കുക",
      not_activated: "ഈ കോഡ് ശരിയാണ്, പക്ഷേ വീട് ഇതുവരെ സജീവമാക്കിയിട്ടില്ല.", invalid_code: "ഈ കോഡ് ശരിയല്ല. അക്കങ്ങൾ പരിശോധിക്കുക.", unknown_code: "ഈ കോഡ് നൽകിയിട്ടില്ല.",
      not_found: "വീട് കണ്ടെത്തിയില്ല", no_pii: "നിങ്ങളുടെ റോളിന് പേരും ഫോണും കാണാനാവില്ല.",
      members: "അംഗങ്ങൾ", samples: "ജല സാമ്പിളുകൾ", sources: "ജല സ്രോതസ്സുകൾ", issues: "തുറന്ന പ്രശ്നങ്ങൾ", addon_l: "ഏറ്റവും പുതിയ അധിക ചോദ്യങ്ങൾ", none_yet: "ഇതുവരെ ഇല്ല",
      positive: "പോസിറ്റീവ്", negative: "നെഗറ്റീവ്", awaiting: "ഫലം കാത്തിരിക്കുന്നു", shared: "പങ്കിട്ടത്", this_house: "ഈ വീട്", persons_age: "പ്രായം",
      valid_w: "ശരിയായ കുപ്പി കോഡ്", valid_legacy: "ശരിയായ (പഴയ രൂപം) കുപ്പി കോഡ്", invalid_bottle: "ചെക്ക് ഡിജിറ്റ് ശരിയല്ല. വീണ്ടും സ്കാൻ ചെയ്യുക/ടൈപ്പ് ചെയ്യുക.",
      scanning: "ക്യാമറ കുപ്പിയുടെ ബാർകോഡിലേക്ക് പിടിക്കുക.", no_scanner: "ഈ ബ്രൗസറിൽ ലൈവ് സ്കാൻ ഇല്ല. ബാർകോഡിന്റെ ഫോട്ടോ എടുക്കുക, അല്ലെങ്കിൽ കോഡ് ടൈപ്പ് ചെയ്യുക.",
      cam_fail: "ക്യാമറ ലഭ്യമല്ല. ഫോട്ടോ എടുക്കുക, അല്ലെങ്കിൽ കോഡ് ടൈപ്പ് ചെയ്യുക.", decoding: "ഫോട്ടോ വായിക്കുന്നു…", decode_none: "ഫോട്ടോയിൽ നിന്ന് ബാർകോഡ് വായിക്കാനായില്ല. കോഡ് ടൈപ്പ് ചെയ്യുക.",
      scanned: "സ്കാൻ ചെയ്തു", linked: "സാമ്പിൾ ബന്ധിപ്പിച്ചു.", saved: "സേവ് ചെയ്തു.", activated: "വീട് സജീവമാക്കി.", member_added: "അംഗത്തെ ചേർത്തു.", loc_saved: "സ്ഥാനം സേവ് ചെയ്തു.",
      need_bottle: "ആദ്യം ശരിയായ കുപ്പി കോഡ് നൽകുക.", need_member: "ഈ രീതിക്കുള്ള വിവരങ്ങൾ പൂരിപ്പിക്കുക.", sending: "അയയ്ക്കുന്നു…", login_fail: "പ്രവേശിക്കാനായില്ല",
      sess_end: "സെഷൻ കഴിഞ്ഞു. വീണ്ടും പ്രവേശിക്കുക.", conflict_new: "സ്വീകരിച്ചില്ല: ഈ കോഡ് നൽകിയ ബാച്ചിൽ ഇല്ല. പരിശോധനയ്ക്കായി അറിയിച്ചിട്ടുണ്ട്.",
      collected: "ശേഖരിച്ചത്", ecoli: "ഇ. കോളി", coliform: "കോളിഫോം", tested: "പരിശോധിച്ചത്", src_new: "പുതിയ സ്രോതസ്സ്", err: "പൂർത്തിയാക്കാനായില്ല: ",
    },
  };
  // epidemic follow-up on the scan page (ASHA / JPHN / MO)
  Object.assign(T.en, {
    pc_lbl: "Household passcode", pc_issue: "Issue passcode", pc_reset: "Reset passcode", pc_none: "No passcode issued yet.",
    pc_has: "Passcode issued", pc_by: "by", pc_used: "last used", pc_never: "never used", pc_locked: "Locked after wrong tries (15 minutes).",
    pc_confirm: "This replaces the old passcode: the card the household already has will stop working. Continue?",
    pc_once: "Shown once only. Write it on the card or print it now: it cannot be looked up later.", pc_print: "Print card", pc_done: "Passcode ready.",
    pc_role: "Only ASHA, doctor, coordinator or admin can issue passcodes.", pc_help: "The household opens its own page with this passcode, without waiting for WhatsApp or SMS.",
    pw_lbl: "First sign-in", pw_title: "Choose your own password", pw_help: "You signed in with a one-time password. Choose a new one (at least 10 characters) before you continue.",
    pw_old: "Current (one-time) password", pw_new: "New password", pw_new2: "New password again", pw_save: "Save password",
    pw_differ: "The two new passwords differ.", pw_short: "Use at least 10 characters.", pw_done: "Password changed.",
    whatsapp: "WhatsApp (optional, only if the family agrees)", wa_bad: "WhatsApp must be a 10-digit mobile number.",
    epi_lbl: "Health follow-up", epi_title: "Visits due for this house", epi_none: "No verification or follow-up is open for this house.",
    due: "due", overdue: "overdue", outcome: "Outcome", days_ill: "Days ill", work_days: "Workdays lost", school_days: "School days lost",
    care: "Care sought", notes: "Notes", fu_save: "Save follow-up", fu_saved: "Follow-up saved.", day7_cancelled: "Day-7 visit no longer needed.",
    review_made: "The medical officer has been asked to review.", v_confirmed: "Confirmed: is ill", v_not_case: "Not a case", v_unreachable: "Could not reach",
    verified_ok: "Verification saved.", need_outcome: "Choose an outcome.",
    verify_all: "Verify all for this household", verify_all_help: "Same report or visit: one choice for every person below.", verified_all_ok: "Saved for all.",
    out_recovered: "Recovered", out_still_ill: "Still ill", out_worse: "Worse", out_referred: "Referred", out_admitted: "Admitted", out_died: "Died",
    care_none: "None", care_home: "Home care", care_pharmacy: "Pharmacy", care_govt: "Government hospital / PHC", care_private: "Private hospital / clinic", care_admitted: "Admitted",
  });
  Object.assign(T.ml, {
    pc_lbl: "വീടിന്റെ പാസ്കോഡ്", pc_issue: "പാസ്കോഡ് നൽകുക", pc_reset: "പാസ്കോഡ് റീസെറ്റ് ചെയ്യുക", pc_none: "ഇതുവരെ പാസ്കോഡ് നൽകിയിട്ടില്ല.",
    pc_has: "പാസ്കോഡ് നൽകി", pc_by: "നൽകിയത്", pc_used: "അവസാനം ഉപയോഗിച്ചത്", pc_never: "ഇതുവരെ ഉപയോഗിച്ചിട്ടില്ല", pc_locked: "തെറ്റായ ശ്രമങ്ങൾക്ക് ശേഷം പൂട്ടി (15 മിനിറ്റ്).",
    pc_confirm: "ഇത് പഴയ പാസ്കോഡ് മാറ്റും: വീട്ടുകാരുടെ കൈവശമുള്ള കാർഡ് ഇനി പ്രവർത്തിക്കില്ല. തുടരണോ?",
    pc_once: "ഒരു തവണ മാത്രം കാണിക്കും. ഇപ്പോൾ തന്നെ കാർഡിൽ എഴുതുക അല്ലെങ്കിൽ പ്രിന്റ് ചെയ്യുക: പിന്നീട് കാണാൻ കഴിയില്ല.", pc_print: "കാർഡ് പ്രിന്റ് ചെയ്യുക", pc_done: "പാസ്കോഡ് തയ്യാർ.",
    pc_role: "ആശാ, ഡോക്ടർ, കോർഡിനേറ്റർ, അഡ്മിൻ എന്നിവർക്ക് മാത്രമേ പാസ്കോഡ് നൽകാനാകൂ.", pc_help: "വാട്സ്ആപ്പ്/SMS കാത്തിരിക്കാതെ ഈ പാസ്കോഡ് ഉപയോഗിച്ച് വീട്ടുകാർക്ക് സ്വന്തം പേജ് തുറക്കാം.",
    pw_lbl: "ആദ്യ സൈൻ ഇൻ", pw_title: "സ്വന്തം പാസ്‌വേഡ് തിരഞ്ഞെടുക്കുക", pw_help: "ഒറ്റത്തവണ പാസ്‌വേഡ് ഉപയോഗിച്ചാണ് നിങ്ങൾ പ്രവേശിച്ചത്. തുടരുന്നതിന് മുമ്പ് പുതിയ പാസ്‌വേഡ് (കുറഞ്ഞത് 10 അക്ഷരങ്ങൾ) തിരഞ്ഞെടുക്കുക.",
    pw_old: "ഇപ്പോഴത്തെ (ഒറ്റത്തവണ) പാസ്‌വേഡ്", pw_new: "പുതിയ പാസ്‌വേഡ്", pw_new2: "പുതിയ പാസ്‌വേഡ് വീണ്ടും", pw_save: "പാസ്‌വേഡ് സേവ് ചെയ്യുക",
    pw_differ: "രണ്ട് പുതിയ പാസ്‌വേഡുകളും ഒന്നല്ല.", pw_short: "കുറഞ്ഞത് 10 അക്ഷരങ്ങൾ ഉപയോഗിക്കുക.", pw_done: "പാസ്‌വേഡ് മാറ്റി.",
    whatsapp: "വാട്ട്‌സ്ആപ്പ് (ഐച്ഛികം, കുടുംബം സമ്മതിച്ചാൽ മാത്രം)", wa_bad: "വാട്ട്‌സ്ആപ്പ് നമ്പർ 10 അക്കമുള്ള മൊബൈൽ നമ്പറായിരിക്കണം.",
    epi_lbl: "ആരോഗ്യ തുടർനടപടി", epi_title: "ഈ വീട്ടിൽ ചെയ്യേണ്ട സന്ദർശനങ്ങൾ", epi_none: "ഈ വീട്ടിൽ സ്ഥിരീകരണമോ തുടർ സന്ദർശനമോ ബാക്കിയില്ല.",
    due: "അവസാന തീയതി", overdue: "വൈകി", outcome: "ഫലം", days_ill: "അസുഖമുണ്ടായിരുന്ന ദിവസങ്ങൾ", work_days: "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", school_days: "നഷ്ടപ്പെട്ട സ്കൂൾ ദിവസങ്ങൾ",
    care: "ലഭിച്ച ചികിത്സ", notes: "കുറിപ്പ്", fu_save: "തുടർ സന്ദർശനം സേവ് ചെയ്യുക", fu_saved: "തുടർ സന്ദർശനം സേവ് ചെയ്തു.", day7_cancelled: "7-ആം ദിവസത്തെ സന്ദർശനം ഇനി വേണ്ട.",
    review_made: "മെഡിക്കൽ ഓഫീസറോട് പരിശോധിക്കാൻ ആവശ്യപ്പെട്ടു.", v_confirmed: "സ്ഥിരീകരിച്ചു: അസുഖമുണ്ട്", v_not_case: "അസുഖമില്ല", v_unreachable: "ബന്ധപ്പെടാനായില്ല",
    verified_ok: "സ്ഥിരീകരണം സേവ് ചെയ്തു.", need_outcome: "ഫലം തിരഞ്ഞെടുക്കുക.",
    verify_all: "ഈ വീട്ടിലെ എല്ലാം സ്ഥിരീകരിക്കുക", verify_all_help: "ഒരേ റിപ്പോർട്ട് / സന്ദർശനം: താഴെയുള്ള എല്ലാവർക്കും ഒരേ തീരുമാനം.", verified_all_ok: "എല്ലാവർക്കും സേവ് ചെയ്തു.",
    out_recovered: "സുഖപ്പെട്ടു", out_still_ill: "ഇപ്പോഴും അസുഖം", out_worse: "കൂടുതൽ മോശം", out_referred: "റഫർ ചെയ്തു", out_admitted: "ആശുപത്രിയിൽ പ്രവേശിപ്പിച്ചു", out_died: "മരിച്ചു",
    care_none: "ഒന്നുമില്ല", care_home: "വീട്ടിൽ ചികിത്സ", care_pharmacy: "ഫാർമസി", care_govt: "സർക്കാർ ആശുപത്രി / PHC", care_private: "സ്വകാര്യ ആശുപത്രി / ക്ലിനിക്ക്", care_admitted: "പ്രവേശിപ്പിച്ചു",
  });
  const OUTCOMES = ["recovered", "still_ill", "worse", "referred", "admitted", "died"];
  const CARE = ["none", "home", "pharmacy", "govt", "private", "admitted"];
  const EPI_ROLES = ["admin", "asha", "jphn", "mo"];
  const PC_ROLES = ["admin", "coordinator", "doctor", "asha"];

  const KINDS = { piped: ["Piped supply", "പൈപ്പ് വെള്ളം"], open_well: ["Open well", "തുറന്ന കിണർ"], borewell: ["Borewell", "ബോർവെൽ"],
    public_well: ["Public well", "പൊതു കിണർ"], public_tap: ["Public tap", "പൊതു ടാപ്പ്"], tanker: ["Tanker", "ടാങ്കർ"], sump: ["Sump / tank", "സമ്പ് / ടാങ്ക്"],
    pond: ["Pond", "കുളം"], backwater: ["Backwater", "കായൽ"], packaged: ["Packaged water", "പാക്കേജ്ഡ് വെള്ളം"], other: ["Other", "മറ്റുള്ളവ"] };
  const ISSUE = { location_pending: ["Location pending", "സ്ഥാനം ബാക്കി"], ward_review: ["Ward review (after ward change)", "വാർഡ് പുനഃപരിശോധന"], location_conflict: ["Phone and NIO locations differ", "ഫോൺ, NIO സ്ഥാനങ്ങൾ വ്യത്യസ്തം"],
    unknown_bottle: ["Unknown bottle code", "അറിയാത്ത കുപ്പി കോഡ്"], bottle_reused: ["Bottle code reused", "കുപ്പി കോഡ് വീണ്ടും ഉപയോഗിച്ചു"],
    gps_poor: ["Weak GPS reading", "GPS കൃത്യത കുറവ്"], bad_code: ["Bad code", "തെറ്റായ കോഡ്"], nio_proposed: ["NIO match to confirm", "NIO പൊരുത്തം സ്ഥിരീകരിക്കണം"] };

  let lang = "en";
  try { lang = localStorage.getItem("obs_lang") || "en"; } catch (e) { /* blocked */ }
  const t = (k) => (T[lang][k] != null ? T[lang][k] : T.en[k] != null ? T.en[k] : k);
  const kindName = (k) => (KINDS[k] ? KINDS[k][lang === "ml" ? 1 : 0] : k);

  // ------------------------------------------------------------ state + helpers
  const S = { token: null, user: null, code: "", hh: null, loc: null, scanTimer: null, stream: null, busy: false, epi: null };
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const piiOk = () => !!(S.user && S.user.pii);

  function flash(msg, bad) {
    const el = $("#flash");
    el.textContent = msg || "";
    el.className = "hh-flash" + (msg ? (bad ? " bad" : " good") : "");
    if (msg) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({ Authorization: "Bearer " + S.token }, opts.headers || {});
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts = Object.assign({}, opts, { body: JSON.stringify(opts.json) }); }
    const r = await fetch(path, Object.assign({}, opts, { headers }));
    if (r.status === 401) { logout(); throw Object.assign(new Error(t("sess_end")), { status: 401 }); }
    const ct = r.headers.get("content-type") || "";
    const body = ct.includes("json") ? await r.json().catch(() => null) : await r.text();
    if (!r.ok) {
      let d = body && body.detail;
      if (Array.isArray(d)) d = d.map((x) => (x.loc ? x.loc.slice(-1)[0] + ": " : "") + (x.msg || "")).join("; ");
      else if (d && typeof d === "object") d = JSON.stringify(d);
      throw Object.assign(new Error(d || (r.status === 404 ? "Not available yet (" + path + ")" : "Request failed (" + r.status + ")")), { status: r.status, body });
    }
    return body;
  }

  function applyLang() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-i]").forEach((el) => { el.textContent = t(el.dataset.i); });
    $("#lang-btn").textContent = lang === "ml" ? "English" : "മലയാളം";
    document.querySelectorAll("select").forEach((sel) => { if (sel.id === "src-kind" || sel.classList.contains("kind-sel")) fillKinds(sel); });
    document.title = t("title") + " · " + (S.code ? displayHh(S.code) : "");
    if (S.user && S.pwChange) showPasswordChange();
    else if (S.user) renderAll();
    if (window.Register) window.Register.lang();
  }
  function fillKinds(sel) {
    const cur = sel.value;
    sel.innerHTML = `<option value="">–</option>` + Object.keys(KINDS).map((k) => `<option value="${k}">${esc(kindName(k))}</option>`).join("");
    sel.value = cur;
  }

  // ------------------------------------------------------------ auth
  function showLogin() { $("#login").hidden = false; $("#app").hidden = true; $("#u").focus(); }
  function logout() {
    stopScan();
    S.token = null; S.user = null;
    try { sessionStorage.removeItem("obs_token"); } catch (e) { /* blocked */ }
    showLogin();
  }
  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#login-error").textContent = "";
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("#u").value, password: $("#p").value }) });
      const body = await r.json();
      if (!r.ok) throw new Error(body.detail || t("login_fail"));
      S.token = body.token;
      try { sessionStorage.setItem("obs_token", body.token); } catch (err) { /* blocked */ }
      $("#p").value = "";
      await start();
    } catch (err) { $("#login-error").textContent = err.message; }
  });

  // ------------------------------------------------------------ loading
  function codeFromUrl() {
    const p = location.pathname.split("/staff/hh/")[1];
    return p ? decodeURIComponent(p.split("/")[0]) : (new URLSearchParams(location.search).get("code") || "");
  }

  async function start() {
    S.user = await api("/api/me");
    $("#login").hidden = true; $("#app").hidden = false;
    let acct = null;
    try { acct = await api("/api/onboarding/account"); } catch (e) { if (e.status === 401) throw e; acct = null; }
    S.pwChange = !!(acct && acct.must_change_password);
    if (S.pwChange) { showPasswordChange(); return; }
    document.querySelectorAll(".pii").forEach((el) => { el.hidden = !piiOk(); });
    S.code = codeFromUrl();
    applyLang();
    if (!S.code) { renderAll(); return; }
    await load();
  }

  // first sign-in with a one-time password: nothing else until it is changed (the server refuses other calls too)
  function showPasswordChange() {
    document.querySelectorAll("#app > section").forEach((x) => { x.hidden = true; });
    const el = $("#sec-head");
    el.hidden = false;
    el.innerHTML = `<p class="lbl">${esc(t("pw_lbl"))}</p><h1>${esc(t("pw_title"))}</h1><p class="mut">${esc(t("pw_help"))}</p>
      <form id="pw-form" class="fgrid" autocomplete="off">
        <label class="hh-full"><span>${esc(t("pw_old"))}</span><input name="old" type="password" autocomplete="current-password" required></label>
        <label><span>${esc(t("pw_new"))}</span><input name="new1" type="password" autocomplete="new-password" minlength="10" required></label>
        <label><span>${esc(t("pw_new2"))}</span><input name="new2" type="password" autocomplete="new-password" minlength="10" required></label>
        <button class="btn primary big" type="submit">${esc(t("pw_save"))}</button></form>`;
    $("#pw-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target.elements;
      if (f.new1.value !== f.new2.value) { flash(t("pw_differ"), true); return; }
      if (f.new1.value.length < 10) { flash(t("pw_short"), true); return; }
      try {
        await api("/api/onboarding/password", { method: "POST", json: { old_password: f.old.value, new_password: f.new1.value } });
        flash(t("pw_done")); await start();
      } catch (err) { flash(t("err") + err.message, true); }
    });
  }

  async function load() {
    S.hh = null; S.err = null;
    const code = serverCode(S.code);
    if (!hhValid(S.code)) { S.err = "invalid"; renderAll(); return; }
    S.epi = null;
    try { S.hh = await api("/api/hh/" + encodeURIComponent(code)); }
    catch (e) {
      // GET /api/hh/{code} creates the row for any code in an issued batch, so a 404 {"detail":"unknown"} means
      // the code was never issued (valid:true) or is malformed (valid:false). Neither can be activated here.
      if (e.status === 404 && e.body && e.body.detail === "unknown") S.err = e.body.valid ? "unknown" : "invalid";
      else if (e.status === 404) S.err = "new";      // endpoint not deployed yet: still allow activation attempt
      else { S.err = "error"; S.errMsg = e.message; }
    }
    if (S.hh && S.user && EPI_ROLES.includes(S.user.role)) {
      try { S.epi = await api(`/api/epidemic/hh/${encodeURIComponent(code)}/tasks`); }
      catch (e) { S.epi = null; }
    }
    S.pc = null;
    if (S.hh && S.user && PC_ROLES.includes(S.user.role)) {
      try { S.pc = await api(`/api/hh/${encodeURIComponent(code)}/passcode`); } catch (e) { S.pc = null; }
    }
    renderAll();
  }

  // ------------------------------------------------------------ household passcode (shown once, with a print link)
  function renderPasscode(el) {
    if (!S.hh || !S.user || !PC_ROLES.includes(S.user.role)) return;
    const pc = S.pc, box = document.createElement("div");
    box.className = "pc-box";
    const status = !pc ? "" : pc.exists
      ? `${esc(t("pc_has"))} ${esc((pc.created_at || "").slice(0, 10))}${pc.created_by ? " " + esc(t("pc_by")) + " " + esc(pc.created_by) : ""} · ${pc.last_used_at ? esc(t("pc_used")) + " " + esc(pc.last_used_at.slice(0, 10)) : esc(t("pc_never"))}${pc.locked ? " " + pill(t("pc_locked"), "warn") : ""}`
      : esc(t("pc_none"));
    box.innerHTML = `<p class="lbl">${esc(t("pc_lbl"))}</p><p class="mut small">${esc(t("pc_help"))}</p><p class="mut" id="pc-status">${status}</p>
      <button class="btn" type="button" id="pc-issue">${esc(pc && pc.exists ? t("pc_reset") : t("pc_issue"))}</button><div id="pc-out" aria-live="polite"></div>`;
    el.append(box);
    $("#pc-issue").addEventListener("click", async () => {
      if (S.pc && S.pc.exists && !window.confirm(t("pc_confirm"))) return;
      flash(t("sending"));
      try {
        const r = await api(`/api/hh/${encodeURIComponent(serverCode(S.code))}/passcode`, { method: "POST" });
        flash(t("pc_done"));
        S.pc = { exists: true, created_at: new Date().toISOString(), created_by: S.user.username, last_used_at: null, locked: false };
        $("#pc-issue").textContent = t("pc_reset");
        $("#pc-status").textContent = t("pc_has") + " " + S.pc.created_at.slice(0, 10) + " " + t("pc_by") + " " + S.user.username;
        const out = $("#pc-out");
        out.innerHTML = `<p class="big-acc"><b class="mono" dir="ltr" style="font-size:1.8em;letter-spacing:.12em">${esc(r.passcode)}</b></p><p class="mut small">${esc(t("pc_once"))}</p><button class="btn primary" type="button" id="pc-print">${esc(t("pc_print"))}</button>`;
        $("#pc-print").addEventListener("click", () => {
          const url = URL.createObjectURL(new Blob([r.card_html], { type: "text/html" }));
          window.open(url, "_blank", "noopener");
          setTimeout(() => URL.revokeObjectURL(url), 60000);
        });
      } catch (err) { flash(t("err") + err.message, true); }
    });
  }

  // ------------------------------------------------------------ render
  function pill(text, cls) { return `<span class="pill ${cls || ""}">${esc(text)}</span>`; }

  function renderAll() {
    const hh = S.hh, has = !!S.code;
    $("#sec-lookup").hidden = has && !(S.err === "invalid" || S.err === "unknown" || S.err === "error");
    const usable = has && (hh || S.err === "new");
    const activated = hh && hh.status && hh.status !== "issued";
    $("#sec-loc").hidden = !usable || !activated;           // a new house gets its location in "Register this house"
    $("#sec-activate").hidden = !(has && !hh && S.err === "new");   // the registration flow replaces the old form
    $("#sec-sample").hidden = !hh || !activated;
    $("#sec-member").hidden = !hh || !activated;
    $("#sec-addon").hidden = !hh || !activated;
    $("#sec-hist").hidden = !hh;
    renderHead(); renderLoc(); renderHist(); renderEpi();
    if (window.Register) window.Register.onRender();
    if (window.HousePhoto) window.HousePhoto.onRender();
    if (S.regOpen) document.querySelectorAll("#app > section, #app > footer").forEach((x) => { x.hidden = true; });
  }

  // ------------------------------------------------------------ epidemic verification and follow-up
  function renderEpi() {
    const el = $("#sec-epi");
    if (!S.epi || !S.hh) { el.hidden = true; el.innerHTML = ""; return; }
    el.hidden = false;
    const rows = (S.epi.rows || []).filter((r) => r.kind === "followup" || r.kind === "verify" || r.kind === "visit");
    const opt = (list, pre) => list.map((k) => `<option value="${k}">${esc(t(pre + k))}</option>`).join("");
    let firstFu = true;
    const item = (r) => {
      const title = lang === "ml" && r.title_ml ? r.title_ml : r.title_en;
      const x = r.report;
      const who = x ? [x.name, x.age != null ? x.age + " y" : ({ u5: "<5", "5_14": "5-14", "15_59": "15-59", "60p": "60+" }[x.age_group] || null),
        x.sex].filter(Boolean).join(", ") : "";
      const rep = x ? `<br><span class="small">${x.danger ? `<b style="color:#B3261E">⚠ ${esc(lang === "ml" ? "അപകട ലക്ഷണം" : "DANGER SIGNS")}${(x.danger_en || []).length ? ": " + esc((lang === "ml" ? x.danger_ml : x.danger_en).join(", ")) : ""}</b><br>` : ""}` +
        `${who ? esc(who) + " · " : ""}${esc(((lang === "ml" ? x.symptoms_ml : x.symptoms_en) || []).join(", "))}${x.onset ? " · " + esc(x.onset) : ""}</span>` : "";
      const head = `<p><b>${esc(title)}</b>${r.overdue ? " " + pill(t("overdue"), "red") : ""}${rep}<br><span class="mut small">${esc(t("due"))} ${esc(r.due || "–")}${r.detail ? " · " + esc(r.detail) : ""}</span></p>`;
      if (r.kind === "verify") {
        return `<li class="epi-task">${head}<div class="chips">
          <button class="btn small ok" type="button" data-act="epi-verify" data-id="${r.id}" data-outcome="confirmed">${esc(t("v_confirmed"))}</button>
          <button class="btn small" type="button" data-act="epi-verify" data-id="${r.id}" data-outcome="not_case">${esc(t("v_not_case"))}</button>
          <button class="btn small" type="button" data-act="epi-verify" data-id="${r.id}" data-outcome="unreachable">${esc(t("v_unreachable"))}</button></div></li>`;
      }
      if (r.kind !== "followup") return `<li class="epi-task">${head}</li>`;
      const open = firstFu; firstFu = false;      // the earliest follow-up open; later ones folded
      return `<li class="epi-task">${head}<details${open ? " open" : ""}><summary>${esc(t("fu_save"))}</summary><form class="fgrid epi-fu" data-task="${r.id}" autocomplete="off">
        <label><span>${esc(t("outcome"))}</span><select name="outcome" required><option value="">–</option>${opt(OUTCOMES, "out_")}</select></label>
        <label><span>${esc(t("care"))}</span><select name="care"><option value="">–</option>${opt(CARE, "care_")}</select></label>
        <label><span>${esc(t("days_ill"))}</span><input name="days_ill" type="number" min="0" max="200" inputmode="numeric"></label>
        <label><span>${esc(t("work_days"))}</span><input name="work_days" type="number" min="0" max="200" inputmode="numeric"></label>
        <label><span>${esc(t("school_days"))}</span><input name="school_days" type="number" min="0" max="200" inputmode="numeric"></label>
        <label><span>${esc(t("notes"))}</span><input name="notes" maxlength="500"></label>
        <button class="btn primary big" type="submit">${esc(t("fu_save"))}</button></form></details></li>`;
    };
    // several pending verifications from the same report / visit (server `batch` key): one action for all of them
    const groups = {};
    rows.forEach((r) => { if (r.kind === "verify" && r.batch) (groups[r.batch] = groups[r.batch] || []).push(r.id); });
    const shown = new Set();
    const batchItem = (r) => {
      const ids = r.kind === "verify" && r.batch ? groups[r.batch] : null;
      if (!ids || ids.length < 2 || shown.has(r.batch)) return "";
      shown.add(r.batch);
      const b = (o, cls, k) => `<button class="btn small${cls}" type="button" data-act="epi-verify-all" data-ids="${esc(ids.join(","))}" data-outcome="${o}">${esc(t(k))}</button>`;
      return `<li class="epi-task epi-batch"><p><b>${esc(t("verify_all"))} (${ids.length})</b><br><span class="mut small">${esc(t("verify_all_help"))}</span></p><div class="chips">
          ${b("confirmed", " ok", "v_confirmed")}${b("not_case", "", "v_not_case")}${b("unreachable", "", "v_unreachable")}</div></li>`;
    };
    el.innerHTML = `<p class="lbl">${esc(t("epi_lbl"))}</p><h2>${esc(t("epi_title"))}</h2>` +
      (rows.length ? `<ul class="hlist epi-list">${rows.map((r) => batchItem(r) + item(r)).join("")}</ul>` : `<p class="empty">${esc(t("epi_none"))}</p>`);
  }

  async function saveFollowup(form) {
    const f = vals(form);
    if (!f.outcome) { flash(t("need_outcome"), true); return; }
    const body = { task_id: Number(form.dataset.task), outcome: f.outcome };
    ["days_ill", "work_days", "school_days"].forEach((k) => { if (f[k] != null) body[k] = Number(f[k]); });
    if (f.care) body.care = f.care;
    if (f.notes) body.notes = f.notes;
    flash(t("sending"));
    try {
      const r = await api(`/api/epidemic/hh/${encodeURIComponent(serverCode(S.code))}/followup`, { method: "POST", json: body });
      flash([t("fu_saved"), r.day7_cancelled ? t("day7_cancelled") : "", r.review_task ? t("review_made") : ""].filter(Boolean).join(" "));
      await load();
    } catch (err) { flash(t("err") + err.message, true); }
  }

  async function verifyTask(id, outcome) {
    flash(t("sending"));
    try { await api(`/api/epidemic/verify/${encodeURIComponent(id)}`, { method: "POST", json: { outcome } }); flash(t("verified_ok")); await load(); }
    catch (err) { flash(t("err") + err.message, true); }
  }

  async function verifyAll(ids, outcome) {
    flash(t("sending"));
    try {
      await api("/api/epidemic/verify-batch", { method: "POST", json: { task_ids: ids.split(",").map(Number), outcome } });
      flash(t("verified_all_ok")); await load();
    } catch (err) { flash(t("err") + err.message, true); }
  }

  function renderHead() {
    const el = $("#sec-head"), hh = S.hh;
    if (!S.code) { el.innerHTML = `<p class="lbl">${esc(t("title"))}</p><h1>${esc(t("find_house"))}</h1>`; return; }
    let body = "";
    if (hh) {
      const w = hh.ward || {};
      body = `<div class="chips">${pill(hh.status || "–", hh.status === "active" ? "" : "warn")}
        ${pill(t("sticker_l") + ": " + (hh.sticker_status || "–"), hh.sticker_status === "on_wall" || hh.sticker_status === "inside_door" ? "" : "warn")}</div>
        <p class="mut">${esc(t("ward"))}: <b>${esc([w.lsgi_name, w.ward_no ? "ward " + w.ward_no : "", w.ward_name].filter(Boolean).join(" · ") || "–")}</b>${w.district_name || w.district ? " · " + esc(w.district_name || w.district) : ""}</p>`;
      if (hh.head && (hh.head.name || hh.head.house_name)) body += `<p><b>${esc(hh.head.name || "")}</b> ${esc(hh.head.house_name || "")}<br><span class="mut">${esc([hh.head.phone, hh.head.landmark].filter(Boolean).join(" · "))}</span></p>`;
      else if (!piiOk()) body += `<p class="mut small">${esc(t("no_pii"))}</p>`;
    } else if (S.err === "new") body = `<p class="mut">${esc(t("not_activated"))}</p>`;
    else if (S.err === "invalid") body = `<p class="error">${esc(t("invalid_code"))}</p>`;
    else if (S.err === "unknown") body = `<p class="error">${esc(t("unknown_code"))}</p>`;
    else if (S.err === "error") body = `<p class="error">${esc(S.errMsg || "")}</p>`;
    el.innerHTML = `<p class="lbl">${esc(t("title"))}</p><h1 class="codeh">${esc(hh && hh.display ? hh.display : displayHh(S.code))}</h1>${body}`;
    renderPasscode(el);
  }

  function locLine(l) {
    if (!l) return "";
    const acc = l.accuracy_m;
    const bad = acc != null && acc > 50;
    return `${esc(Number(l.lat).toFixed(5))}, ${esc(Number(l.lon).toFixed(5))} · ${esc(t("acc"))} ${acc == null ? "?" : esc(Math.round(acc))} ${esc(t("m"))}${bad ? " " + pill(t("loc_poor"), "warn") : ""}`;
  }

  function renderLoc() {
    const hh = S.hh, el = $("#loc-state");
    const loc = hh && hh.location;
    if (loc && !loc.pending && loc.lat != null) {
      el.innerHTML = `<p>${pill(t("loc_ok"))} <span class="mut">(${esc(loc.source || "")})</span></p><p class="mut">${locLine(loc)}</p>`;
      $("#btn-capture").textContent = t("recapture");
      $("#btn-capture").classList.remove("primary");
    } else {
      el.innerHTML = `<p>${pill(t("loc_pending"), "warn")}</p>`;
      $("#btn-capture").textContent = t("capture");
      $("#btn-capture").classList.add("primary");
    }
    const needSend = S.hh && S.hh.status && S.hh.status !== "issued";   // activated house: separate send; new house: sent with activation
    $("#btn-send-loc").hidden = !(S.loc && needSend);
    renderReading();
  }

  function renderReading() {
    const el = $("#loc-read"), l = S.loc;
    if (!l) { el.innerHTML = ""; return; }
    const warn = l.accuracy_m > 50;
    el.innerHTML = `<p class="big-acc ${warn ? "bad" : "good"}"><b>${esc(Math.round(l.accuracy_m))} ${esc(t("m"))}</b> ${esc(t("acc"))}</p>
      <p class="mut small">${esc(Number(l.lat).toFixed(5))}, ${esc(Number(l.lon).toFixed(5))} · ${esc(t("read_at"))} ${esc(new Date(l.captured_at).toLocaleTimeString())}</p>
      <p class="${warn ? "error" : "mut"}">${esc(warn ? t("warn_acc") : t("good_acc"))}</p>`;
  }

  function renderHist() {
    const hh = S.hh, el = $("#sec-hist");
    if (!hh) { el.innerHTML = ""; return; }
    const mem = (hh.members || []).map((m) => `<li>${esc(m.name || m.person_id)} <span class="mut">${esc(m.person_id)} · ${esc(t("persons_age"))} ${esc(m.age == null ? "–" : m.age)} · ${esc(m.sex || "")}</span></li>`).join("");
    const smp = (hh.samples || []).map((s) => {
      const r = s.result;
      const res = r ? `${pill(r.positive ? t("positive") : t("negative"), r.positive ? "red" : "")} <span class="mut small">${r.ecoli_cfu != null ? esc(t("ecoli")) + " " + esc(r.ecoli_cfu) : ""} ${r.coliform_cfu != null ? esc(t("coliform")) + " " + esc(r.coliform_cfu) : ""} ${r.tested_on ? esc(t("tested")) + " " + esc(r.tested_on) : ""}</span>` : pill(t("awaiting"), "warn");
      return `<li><b class="mono">${esc(s.display || s.sample_id)}</b> <span class="mut small">${esc(s.collected_on || "")} · ${esc(s.scope === "shared" ? t("shared") : t("this_house"))}</span><br>${res}</li>`;
    }).join("");
    const src = (hh.sources || []).map((s) => `<li>${esc(kindName(s.kind))}${s.shared ? " " + pill(t("shared")) : ""} <span class="mut small">${esc(s.label || "")} ${esc(s.source_id)}</span></li>`).join("");
    const iss = (hh.issues || []).map((i) => `<li>${pill((ISSUE[i.kind] ? ISSUE[i.kind][lang === "ml" ? 1 : 0] : i.kind), "warn")}</li>`).join("");
    const list = (h, x) => `<h3>${esc(t(h))}</h3>${x ? `<ul class="hlist">${x}</ul>` : `<p class="empty">${esc(t("none_yet"))}</p>`}`;
    let add = "";
    if (hh.addon_latest) {
      const a = hh.addon_latest;
      add = `<h3>${esc(t("addon_l"))}</h3><p class="mut small">${esc(a.collected_on || "")} · ${esc(a.mode || "")}${a.members_total != null ? " · " + esc(t("members_total")) + " " + esc(a.members_total) : ""}${a.ill_2wk ? " · " + esc(t("ill2")) + " (" + esc(a.ill_count == null ? "?" : a.ill_count) + ")" : ""}</p>`;
    }
    el.innerHTML = `<p class="lbl">${esc(t("members"))} · ${esc(t("samples"))}</p>${list("members", mem)}${list("samples", smp)}${list("sources", src)}${iss ? `<h3>${esc(t("issues"))}</h3><ul class="hlist">${iss}</ul>` : ""}${add}`;
    // existing sources dropdown
    const ex = $("#src-existing"), exl = $("#src-existing-l");
    const shared = (hh.sources || []);
    ex.innerHTML = `<option value="">${esc(t("src_new"))}</option>` + shared.map((s) => `<option value="${esc(s.source_id)}">${esc(kindName(s.kind))} ${esc(s.label || "")} ${esc(s.source_id)}</option>`).join("");
    exl.hidden = !shared.length;
  }

  // ------------------------------------------------------------ location
  function capture() {
    if (!navigator.geolocation) { flash(t("no_gps"), true); return; }
    const btn = $("#btn-capture");
    btn.disabled = true; flash(t("locating"));
    navigator.geolocation.getCurrentPosition((pos) => {
      btn.disabled = false;
      S.loc = { lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy_m: pos.coords.accuracy, captured_at: new Date(pos.timestamp || Date.now()).toISOString() };
      flash(""); renderLoc();
    }, (err) => {
      btn.disabled = false; S.loc = null; renderLoc();
      flash(err && err.code === 1 ? t("denied") : t("gps_fail"), true);
    }, { enableHighAccuracy: true, timeout: 30000, maximumAge: 0 });
  }
  function locPayload() {
    if (!S.loc || !isFinite(S.loc.lat) || !isFinite(S.loc.lon) || S.loc.accuracy_m == null) return null;
    return { lat: S.loc.lat, lon: S.loc.lon, accuracy_m: S.loc.accuracy_m, captured_at: S.loc.captured_at };
  }
  async function sendLoc() {
    const p = locPayload();
    if (!p) { flash(t("need_loc"), true); return; }
    flash(t("sending"));
    try { await api(`/api/hh/${encodeURIComponent(serverCode(S.code))}/location`, { method: "POST", json: p }); S.loc = null; flash(t("loc_saved")); await load(); }
    catch (e) { flash(t("err") + e.message, true); }
  }

  // ------------------------------------------------------------ forms
  const vals = (form) => {
    const o = {};
    new FormData(form).forEach((v, k) => { const s = String(v).trim(); if (s !== "") o[k] = s; });
    return o;
  };

  async function activate(e) {
    e.preventDefault();
    const p = locPayload();
    if (!p) { flash(t("need_loc"), true); $("#sec-loc").scrollIntoView({ behavior: "smooth" }); return; }
    const body = Object.assign({}, vals(e.target), p);
    if (body.whatsapp && !/^(\+?91|0)?[6-9]\d{9}$/.test(body.whatsapp.replace(/[\s-]/g, ""))) { flash(t("wa_bad"), true); return; }
    flash(t("sending"));
    try {
      await api(`/api/hh/${encodeURIComponent(serverCode(S.code))}/activate`, { method: "POST", json: body });
      S.loc = null; flash(t("activated")); await load();
    } catch (err) { flash(err.status === 409 ? t("conflict_new") : t("err") + err.message, true); }
  }

  // bottle code check
  function checkBottle() {
    const v = $("#bottle-code").value, el = $("#bottle-check");
    if (!v.trim()) { el.textContent = ""; el.className = "mut small hh-full"; return null; }
    const k = bottleKind(v);
    el.className = "small hh-full " + (k === "invalid" ? "error" : "good-t");
    el.textContent = k === "invalid" ? t("invalid_bottle") : (k === "w" ? t("valid_w") : t("valid_legacy")) + ": " + displayBottle(v);
    return k;
  }
  function setBottle(raw, method) {
    $("#bottle-code").value = displayBottle(raw);
    $("#bottle-code").dataset.method = method;
    checkBottle();
  }

  async function linkSample(e) {
    e.preventDefault();
    const v = $("#bottle-code").value;
    if (!v.trim() || bottleKind(v) === "invalid") { flash(t("need_bottle"), true); return; }
    const f = vals(e.target);
    const body = { bottle_code: normalise(v), method: $("#bottle-code").dataset.method || "manual", scope: f.scope || "this_house" };
    if (f.source_id) body.source_id = f.source_id; else if (f.source_kind) body.source_kind = f.source_kind;
    if (S.photoB64) body.photo_b64 = S.photoB64;
    flash(t("sending"));
    try {
      await api(`/api/hh/${encodeURIComponent(serverCode(S.code))}/samples`, { method: "POST", json: body });
      e.target.reset(); $("#bottle-code").dataset.method = ""; S.photoB64 = null; checkBottle(); flash(t("linked")); await load();
    } catch (err) { flash(err.status === 409 ? t("conflict_new") : t("err") + err.message, true); }
  }

  async function addMember(e) {
    e.preventDefault();
    const mode = $("#mem-mode").value, f = vals(e.target);
    let body;
    if (mode === "camp") { if (!f.camp_id || !f.op_no) { flash(t("need_member"), true); return; } body = { camp_id: f.camp_id.toUpperCase(), op_no: Number(f.op_no) }; }
    else if (mode === "person") { if (!f.person_id) { flash(t("need_member"), true); return; } body = { person_id: f.person_id.toUpperCase() }; }
    else {
      if (f.age == null || !f.sex) { flash(t("need_member"), true); return; }
      body = { age: Number(f.age), sex: f.sex }; if (f.name) body.name = f.name; if (f.mphone) body.phone = f.mphone;
    }
    flash(t("sending"));
    try { await api(`/api/hh/${encodeURIComponent(serverCode(S.code))}/members`, { method: "POST", json: body }); e.target.reset(); flash(t("member_added")); await load(); }
    catch (err) { flash(t("err") + err.message, true); }
  }

  async function saveAddon(e) {
    e.preventDefault();
    const fd = new FormData(e.target), body = { mode: "phone", consent: !!fd.get("consent") };
    ["members_total", "n_under5", "n_over60", "households_sharing", "ill_count", "workdays_lost", "schooldays_lost"].forEach((k) => {
      const v = String(fd.get(k) || "").trim(); if (v !== "") body[k] = Number(v);
    });
    ["sampled_source_kind", "nio_record_ref"].forEach((k) => { const v = String(fd.get(k) || "").trim(); if (v) body[k] = v; });
    body.ill_2wk = !!fd.get("ill_2wk");
    body.ill_symptoms = body.ill_2wk ? fd.getAll("sym").join(" ") : "";
    body.collected_on = new Date().toISOString().slice(0, 10);
    flash(t("sending"));
    try { await api(`/api/hh/${encodeURIComponent(serverCode(S.code))}/addon`, { method: "POST", json: body }); flash(t("saved")); await load(); }
    catch (err) { flash(t("err") + err.message, true); }
  }

  // ------------------------------------------------------------ barcode scanning
  async function startScan() {
    const supported = "BarcodeDetector" in window;
    if (!supported) { flash(t("no_scanner"), true); return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { flash(t("cam_fail"), true); return; }
    let det;
    try { det = new window.BarcodeDetector({ formats: ["code_128", "qr_code", "ean_13", "code_39"] }); }
    catch (e) { det = new window.BarcodeDetector(); }
    try { S.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false }); }
    catch (e) { flash(t("cam_fail"), true); return; }
    const v = $("#scan-video");
    v.srcObject = S.stream; await v.play().catch(() => {});
    $("#scan-box").hidden = false; flash(t("scanning"));
    S.scanTimer = setInterval(async () => {
      if (v.readyState < 2) return;
      try {
        const found = await det.detect(v);
        for (const f of found) {
          const k = bottleKind(f.rawValue);
          if (k !== "invalid") { stopScan(); setBottle(f.rawValue, "scan"); flash(t("scanned") + ": " + displayBottle(f.rawValue)); return; }
        }
      } catch (e) { /* frame not ready */ }
    }, 300);
  }
  function stopScan() {
    if (S.scanTimer) { clearInterval(S.scanTimer); S.scanTimer = null; }
    if (S.stream) { S.stream.getTracks().forEach((x) => x.stop()); S.stream = null; }
    const v = $("#scan-video"); if (v) v.srcObject = null;
    const b = $("#scan-box"); if (b) b.hidden = true;
  }

  function blobToB64(blob) {
    return new Promise((res) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1] || ""); r.readAsDataURL(blob); });
  }
  async function photoScan(file) {
    if (!file) return;
    flash(t("decoding"));
    S.photoB64 = null;
    // 1. on-device decoder when present
    if ("BarcodeDetector" in window) {
      try {
        const det = new window.BarcodeDetector({ formats: ["code_128", "qr_code", "ean_13", "code_39"] });
        const bmp = await createImageBitmap(file);
        for (const f of await det.detect(bmp)) { if (bottleKind(f.rawValue) !== "invalid") { setBottle(f.rawValue, "photo"); flash(t("scanned") + ": " + displayBottle(f.rawValue)); S.photoB64 = await blobToB64(file); return; } }
      } catch (e) { /* fall through to server */ }
    }
    // 2. server decode
    try {
      const fd = new FormData(); fd.append("photo", file);
      const r = await api("/api/bottles/decode", { method: "POST", body: fd });
      if (r && r.code && bottleKind(r.code) !== "invalid") { setBottle(r.code, "photo"); S.photoB64 = await blobToB64(file); flash(t("scanned") + ": " + displayBottle(r.code)); return; }
    } catch (e) { /* endpoint missing or failed: fall back to typing */ }
    flash(t("decode_none"), true); $("#bottle-code").focus();
  }

  // ------------------------------------------------------------ wiring
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const a = b.dataset.act;
    if (a === "lang") { lang = lang === "en" ? "ml" : "en"; try { localStorage.setItem("obs_lang", lang); } catch (x) { /* blocked */ } applyLang(); }
    else if (a === "logout") logout();
    else if (a === "capture") capture();
    else if (a === "send-loc") sendLoc();
    else if (a === "scan-start") startScan();
    else if (a === "scan-stop") { stopScan(); flash(""); }
    else if (a === "epi-verify") verifyTask(b.dataset.id, b.dataset.outcome);
    else if (a === "epi-verify-all") verifyAll(b.dataset.ids, b.dataset.outcome);
  });
  document.addEventListener("submit", (e) => {
    const f = e.target.closest("form.epi-fu");
    if (!f) return;
    e.preventDefault();
    saveFollowup(f);
  });
  $("#activate-form").addEventListener("submit", activate);
  $("#sample-form").addEventListener("submit", linkSample);
  $("#member-form").addEventListener("submit", addMember);
  $("#addon-form").addEventListener("submit", saveAddon);
  $("#bottle-code").addEventListener("input", () => { $("#bottle-code").dataset.method = "manual"; checkBottle(); });
  $("#photo-in").addEventListener("change", (e) => { photoScan(e.target.files[0]); e.target.value = ""; });
  $("#ill-2wk").addEventListener("change", (e) => { $("#ill-more").hidden = !e.target.checked; });
  $("#mem-mode").addEventListener("change", (e) => {
    document.querySelectorAll(".mm").forEach((d) => { d.hidden = !d.classList.contains("mm-" + e.target.value); });
  });
  $("#lookup-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const c = normalise($("#lookup-code").value);
    if (c) location.href = "/staff/hh/" + encodeURIComponent(c);
  });
  window.addEventListener("pagehide", stopScan);

  // ------------------------------------------------------------ for web/register.js (the registration flow)
  window.StaffHH = {
    api, flash, normalise, bottleKind, displayBottle, hhValid,
    display: displayHh, code: () => serverCode(S.code), hh: () => S.hh, user: () => S.user, lang: () => lang,
    token: () => { try { return sessionStorage.getItem("obs_token") || S.token; } catch (e) { return S.token; } },
    reload: () => load(),
    showMain: (show) => { S.regOpen = !show; renderAll(); },   // the registration flow takes the whole page
  };

  (async function boot() {
    document.querySelectorAll("#src-kind,.kind-sel").forEach(fillKinds);
    applyLang();
    await (window.ObsAuth ? window.ObsAuth.ready : Promise.resolve()).catch(() => null);
    try { S.token = sessionStorage.getItem("obs_token"); } catch (e) { S.token = null; }
    if (!S.token) return showLogin();
    try { await start(); } catch (e) { showLogin(); }
  })();
})();
