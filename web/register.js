/* "Register this house": the step-by-step household registration on the staff page (Malayalam + English).
   One tap starts the visit (device + server time, GPS in the background), then consent, the survey set (Essential
   ≈5 min / Priority / Full, or a small "add-on only" link; lists in survey_spec.TIERS), household, bottle, NIO's
   questions, the MAGICS add-on, location if still needed, review, save in ONE call (POST /api/hh/{code}/register).
   "Save and exit" on every step saves what is answered so far through the same call (and the same offline queue);
   the rest stays pending. "Continue survey" on the staff page reopens the stepper with only the pending questions
   (all, or the Priority set), "Add NIO questions" opts an add-on house into NIO's survey, and "Review / edit
   answers" shows every answer for corrections (GET /api/hh/{code}/survey gives the merged answers). Questions, options and rules come from GET /api/survey/spec (app/survey_spec.py,
   app/nio_schema.py), so the web and the ODK form are the same questionnaire. The draft is kept in memory and in
   sessionStorage (a call or a screen lock loses nothing); a save that cannot reach the server waits in localStorage
   and is retried automatically. Needs web/staff_hh.js (window.StaffHH). No external libraries. */
(function () {
  "use strict";
  const H = window.StaffHH;
  if (!H) return;
  const $ = (s, el) => (el || document).querySelector(s);
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const QKEY = "obs_reg_queue", SPEC_KEY = "obs_survey_spec", DKEY = (code) => "obs_reg_draft:" + code;
  const GPS_WINDOW_MS = 20000, GOOD_M = 50, FIELD_ROLES = ["admin", "coordinator", "asha", "doctor", "jphn", "mo", "surveyor"];

  // ------------------------------------------------------------ text
  const T = {
    en: {
      reg_btn: "Register this house", reg_btn_alt: "ഈ വീട് രജിസ്റ്റർ ചെയ്യുക", reg_again: "Register again / update",
      reg_help: "Stand at the house. Location, consent, household, bottle and survey in one go.",
      resume: "Continue the unfinished registration", discard: "Discard it", started: "started",
      gps_wait: "GPS…", gps_good: "GPS", gps_poor: "GPS weak", gps_none: "No GPS", gps_denied: "GPS refused", m: "m",
      next: "Next", back: "Back", save: "Save", saving: "Saving…", cancel_reg: "Stop and keep the draft",
      required: "Please answer this.", check: "Please check this value.",
      s_consent: "Consent", s_basic: "Household", s_bottle: "Water bottle", s_mode: "What to fill", s_addon: "Health and water (MAGICS)",
      s_location: "Location of the house", s_review: "Check and save", s_refusal: "Refused",
      consent_q: "May we ask a few questions about the household's health and water, and use the answers without names for the study? Care and water testing are the same whether or not you agree.",
      yes: "Yes", no: "No",
      bottle_help: "Scan the barcode on bottle A, or take a photo of it, or type the code.",
      scan: "Scan barcode with camera", photo: "Take a photo of the barcode", type_code: "Or type the bottle code", no_sample: "No sample from this house",
      scanning: "Point the camera at the barcode.", no_scanner: "Live scan is not available on this phone. Take a photo or type the code.",
      cam_fail: "Camera not available. Take a photo or type the code.", decoding: "Reading the photo…", decode_none: "Could not read a barcode. Type the code.",
      bottle_bad: "Check digit does not match. Scan again or re-type.", bottle_ok: "Bottle", change: "Change", stop: "Stop camera",
      whose: "Whose water is in this bottle?", this_house: "This house only", shared: "Shared with other houses (sump, public tap)",
      need_bottle: "Link a bottle, or choose 'No sample from this house'.",
      mode_q: "What will you fill in?", mode_full: "Full survey (includes NIO questions)", mode_full_sub: "NIO's household survey + MAGICS questions",
      mode_addon: "Add-on only (NIO team filled their app)", mode_addon_sub: "Only the MAGICS questions",
      loc_help: "Stand at the entrance of the house, in the open, and tap the button. Wait up to 20 seconds.",
      loc_btn: "Capture location now", loc_trying: "Reading GPS… keep the phone still, in the open.",
      loc_good: "Good location", loc_poor: "Weak location (worse than 50 m). Try again outside, or save as it is (it will be flagged).",
      loc_denied: "Location is blocked for this site. Allow location in the browser settings, or save without it.",
      loc_none: "No GPS reading.", loc_skip: "Save without location", loc_skip_note: "The house will be on the 'location pending' list for a later visit.",
      loc_only_here: "Location is taken only from this phone, at this house. Never type it or take it elsewhere.",
      rev_consent: "Consent", rev_head: "Head of household", rev_phone: "Phone", rev_people: "People (under 5 / 60+)", rev_bottle: "Bottle",
      rev_mode: "Survey", rev_answers: "NIO answers", rev_ill: "Ill in last 2 weeks", rev_loc: "Location", edit: "Edit",
      none: "none", pending: "pending (no good reading)", refused_note: "Only the refusal is saved. No name, phone, location or answers.",
      save_refusal: "Save refusal",
      done: "Saved", done_q: "Saved on this phone. It will be sent automatically when there is network.",
      done_refused: "Refusal recorded.", loc_pending_note: "Location is pending: the house is on the list for a later visit.",
      remind: "Now: stick the small QR copy on the household slip and fill this house's row on the ward sheet.",
      next_house: "Next house (scan the QR)", back_house: "Back to this house",
      scan_qr: "Point the camera at the next house's QR sticker.", qr_fallback: "No live scanner here: use the phone's camera app to scan the next sticker, or type the code.",
      open: "Open", waiting: "waiting to send", wait_one: "1 waiting to send", wait_n: " waiting to send", errors_n: " need attention",
      send_now: "Send now", sign_in_send: "Sign in to send", q_title: "Saved registrations not yet sent",
      q_err: "Not accepted", q_fix: "Edit", q_drop: "Delete", q_drop_confirm: "Delete this saved registration? It has not reached the server.",
      sent: "Sent", spec_fail: "The questionnaire could not be loaded. Check the network and try again.", not_allowed: "Your role cannot register houses.", need_field: "Sign out and sign in as an ASHA / field staff login to register.",
      outside: "This house is outside your wards.", unknown: "This code has not been issued.", sec_of: "of",
      n_selected: "selected", other_lang: "ml",
      set_q: "Which survey? Choose by the time the family has.", tier_essential: "Essential (≈5 min)", tier_essential_sub: "Household, drinking water, toilet and septic tank, flooding, illness",
      tier_priority: "Priority survey", tier_priority_sub: "NIO's priority questions + Essential",
      tier_full: "Full survey", tier_full_sub: "Every question (NIO + MAGICS)", tier_addon: "Add-on only",
      addon_link: "NIO already filled their app – add-on only", need_set: "Choose one of the three.",
      save_exit: "Save and exit", save_exit_sub: "Saves the answers so far. The rest stays pending for the next visit.",
      prog_line: "Survey: {x} of {y} done · {z} pending", prog_done: "Survey complete: {y} of {y} done", prog_last: "last visit {d} by {u}",
      prog_partial: "(saved part-way)", prog_none: "No survey yet.", prog_offline: "Survey progress needs the network.",
      cont_all: "Continue survey: all pending ({n})", cont_priority: "Complete Priority set ({n})", add_nio: "Add NIO questions",
      review_edit: "Review / edit answers", t_continue: "Continue survey", t_edit: "Review / edit answers",
      cont_nothing: "Nothing to ask in this set now.", rev_given: "Answers in this visit", rev_changed: "Answers changed",
      done_left: "Saved. {z} questions left for a later visit.", done_complete: "Survey complete for this house.",
      s_cont_basic: "Household", s_cont_addon: "Health and water (MAGICS)",
    },
    ml: {
      reg_btn: "ഈ വീട് രജിസ്റ്റർ ചെയ്യുക", reg_btn_alt: "Register this house", reg_again: "വീണ്ടും രജിസ്റ്റർ / പുതുക്കുക",
      reg_help: "വീട്ടിൽ നിൽക്കുക. സ്ഥാനം, സമ്മതം, വീട്ടുവിവരം, കുപ്പി, സർവേ എല്ലാം ഒന്നിച്ച്.",
      resume: "പൂർത്തിയാകാത്ത രജിസ്ട്രേഷൻ തുടരുക", discard: "ഉപേക്ഷിക്കുക", started: "തുടങ്ങിയത്",
      gps_wait: "GPS…", gps_good: "GPS", gps_poor: "GPS ദുർബലം", gps_none: "GPS ഇല്ല", gps_denied: "GPS നിരസിച്ചു", m: "മീ",
      next: "അടുത്തത്", back: "പിന്നോട്ട്", save: "സേവ് ചെയ്യുക", saving: "സേവ് ചെയ്യുന്നു…", cancel_reg: "നിർത്തുക, ഡ്രാഫ്റ്റ് സൂക്ഷിക്കുക",
      required: "ദയവായി ഉത്തരം നൽകുക.", check: "ഈ മൂല്യം ഒന്നുകൂടി പരിശോധിക്കുക.",
      s_consent: "സമ്മതം", s_basic: "വീട്ടുവിവരം", s_bottle: "വെള്ള കുപ്പി", s_mode: "എന്ത് പൂരിപ്പിക്കണം", s_addon: "ആരോഗ്യവും വെള്ളവും (MAGICS)",
      s_location: "വീടിന്റെ സ്ഥാനം", s_review: "പരിശോധിച്ച് സേവ് ചെയ്യുക", s_refusal: "വിസമ്മതിച്ചു",
      consent_q: "വീട്ടിലെ ആരോഗ്യത്തെയും വെള്ളത്തെയും കുറിച്ച് ചില ചോദ്യങ്ങൾ ചോദിക്കാനും ഉത്തരങ്ങൾ പേരില്ലാതെ പഠനത്തിന് ഉപയോഗിക്കാനും സമ്മതമാണോ? സമ്മതിച്ചാലും ഇല്ലെങ്കിലും ചികിത്സയും ജല പരിശോധനയും ഒരുപോലെ ലഭിക്കും.",
      yes: "അതെ", no: "ഇല്ല",
      bottle_help: "കുപ്പി A-യിലെ ബാർകോഡ് സ്കാൻ ചെയ്യുക, അല്ലെങ്കിൽ ഫോട്ടോ എടുക്കുക, അല്ലെങ്കിൽ കോഡ് ടൈപ്പ് ചെയ്യുക.",
      scan: "ക്യാമറ കൊണ്ട് ബാർകോഡ് സ്കാൻ ചെയ്യുക", photo: "ബാർകോഡിന്റെ ഫോട്ടോ എടുക്കുക", type_code: "അല്ലെങ്കിൽ കുപ്പി കോഡ് ടൈപ്പ് ചെയ്യുക", no_sample: "ഈ വീട്ടിൽ നിന്ന് സാമ്പിൾ ഇല്ല",
      scanning: "ക്യാമറ ബാർകോഡിലേക്ക് പിടിക്കുക.", no_scanner: "ഈ ഫോണിൽ ലൈവ് സ്കാൻ ഇല്ല. ഫോട്ടോ എടുക്കുക അല്ലെങ്കിൽ കോഡ് ടൈപ്പ് ചെയ്യുക.",
      cam_fail: "ക്യാമറ ലഭ്യമല്ല. ഫോട്ടോ എടുക്കുക അല്ലെങ്കിൽ കോഡ് ടൈപ്പ് ചെയ്യുക.", decoding: "ഫോട്ടോ വായിക്കുന്നു…", decode_none: "ബാർകോഡ് വായിക്കാനായില്ല. കോഡ് ടൈപ്പ് ചെയ്യുക.",
      bottle_bad: "ചെക്ക് ഡിജിറ്റ് ശരിയല്ല. വീണ്ടും സ്കാൻ / ടൈപ്പ് ചെയ്യുക.", bottle_ok: "കുപ്പി", change: "മാറ്റുക", stop: "ക്യാമറ നിർത്തുക",
      whose: "ഈ കുപ്പിയിലെ വെള്ളം ആരുടേതാണ്?", this_house: "ഈ വീട് മാത്രം", shared: "മറ്റു വീടുകളുമായി പങ്കിടുന്നത് (സംപ്, പൊതു ടാപ്പ്)",
      need_bottle: "കുപ്പി ബന്ധിപ്പിക്കുക, അല്ലെങ്കിൽ 'ഈ വീട്ടിൽ നിന്ന് സാമ്പിൾ ഇല്ല' തിരഞ്ഞെടുക്കുക.",
      mode_q: "എന്താണ് പൂരിപ്പിക്കുന്നത്?", mode_full: "പൂർണ്ണ സർവേ (NIO ചോദ്യങ്ങൾ ഉൾപ്പെടെ)", mode_full_sub: "NIO ഗൃഹ സർവേ + MAGICS ചോദ്യങ്ങൾ",
      mode_addon: "അധിക ചോദ്യങ്ങൾ മാത്രം (NIO ടീം അവരുടെ ആപ്പിൽ പൂരിപ്പിച്ചു)", mode_addon_sub: "MAGICS ചോദ്യങ്ങൾ മാത്രം",
      loc_help: "വീടിന്റെ പ്രവേശന കവാടത്തിൽ, തുറന്ന സ്ഥലത്ത് നിന്ന് ബട്ടൺ അമർത്തുക. 20 സെക്കൻഡ് വരെ കാത്തിരിക്കുക.",
      loc_btn: "ഇപ്പോൾ സ്ഥാനം എടുക്കുക", loc_trying: "GPS വായിക്കുന്നു… ഫോൺ അനക്കാതെ തുറന്ന സ്ഥലത്ത് പിടിക്കുക.",
      loc_good: "നല്ല സ്ഥാനം", loc_poor: "സ്ഥാനം ദുർബലം (50 മീറ്ററിലും മോശം). പുറത്തുനിന്ന് വീണ്ടും ശ്രമിക്കുക, അല്ലെങ്കിൽ ഇതേപടി സേവ് ചെയ്യുക (അടയാളപ്പെടുത്തും).",
      loc_denied: "ഈ സൈറ്റിന് ലൊക്കേഷൻ തടഞ്ഞിരിക്കുന്നു. ബ്രൗസർ ക്രമീകരണത്തിൽ അനുവദിക്കുക, അല്ലെങ്കിൽ സ്ഥാനമില്ലാതെ സേവ് ചെയ്യുക.",
      loc_none: "GPS റീഡിങ് ഇല്ല.", loc_skip: "സ്ഥാനമില്ലാതെ സേവ് ചെയ്യുക", loc_skip_note: "പിന്നീട് സന്ദർശിക്കാൻ വീട് 'സ്ഥാനം ബാക്കി' പട്ടികയിൽ വരും.",
      loc_only_here: "സ്ഥാനം ഈ ഫോണിൽ നിന്ന്, ഈ വീട്ടിൽ വച്ച് മാത്രം. ഒരിക്കലും ടൈപ്പ് ചെയ്യുകയോ മറ്റിടത്തുനിന്ന് എടുക്കുകയോ ചെയ്യരുത്.",
      rev_consent: "സമ്മതം", rev_head: "കുടുംബനാഥൻ/നാഥ", rev_phone: "ഫോൺ", rev_people: "ആളുകൾ (5-ൽ താഴെ / 60+)", rev_bottle: "കുപ്പി",
      rev_mode: "സർവേ", rev_answers: "NIO ഉത്തരങ്ങൾ", rev_ill: "കഴിഞ്ഞ 2 ആഴ്ചയിൽ അസുഖം", rev_loc: "സ്ഥാനം", edit: "മാറ്റുക",
      none: "ഇല്ല", pending: "ബാക്കി (നല്ല റീഡിങ് ഇല്ല)", refused_note: "വിസമ്മതം മാത്രം സേവ് ചെയ്യും. പേര്, ഫോൺ, സ്ഥാനം, ഉത്തരങ്ങൾ ഒന്നുമില്ല.",
      save_refusal: "വിസമ്മതം സേവ് ചെയ്യുക",
      done: "സേവ് ചെയ്തു", done_q: "ഈ ഫോണിൽ സേവ് ചെയ്തു. നെറ്റ്‌വർക്ക് കിട്ടുമ്പോൾ തനിയെ അയയ്ക്കും.",
      done_refused: "വിസമ്മതം രേഖപ്പെടുത്തി.", loc_pending_note: "സ്ഥാനം ബാക്കി: പിന്നീട് സന്ദർശിക്കാനുള്ള പട്ടികയിൽ വീട് ഉണ്ട്.",
      remind: "ഇനി: ചെറിയ QR പകർപ്പ് വീട്ടുകാരുടെ സ്ലിപ്പിൽ ഒട്ടിക്കുക, വാർഡ് ഷീറ്റിൽ ഈ വീടിന്റെ വരി പൂരിപ്പിക്കുക.",
      next_house: "അടുത്ത വീട് (QR സ്കാൻ ചെയ്യുക)", back_house: "ഈ വീട്ടിലേക്ക് മടങ്ങുക",
      scan_qr: "അടുത്ത വീടിന്റെ QR സ്റ്റിക്കറിലേക്ക് ക്യാമറ പിടിക്കുക.", qr_fallback: "ഇവിടെ ലൈവ് സ്കാനർ ഇല്ല: ഫോണിന്റെ ക്യാമറ ആപ്പ് ഉപയോഗിച്ച് അടുത്ത സ്റ്റിക്കർ സ്കാൻ ചെയ്യുക, അല്ലെങ്കിൽ കോഡ് ടൈപ്പ് ചെയ്യുക.",
      open: "തുറക്കുക", waiting: "അയയ്ക്കാൻ ബാക്കി", wait_one: "1 എണ്ണം അയയ്ക്കാൻ ബാക്കി", wait_n: " എണ്ണം അയയ്ക്കാൻ ബാക്കി", errors_n: " ശ്രദ്ധിക്കണം",
      send_now: "ഇപ്പോൾ അയയ്ക്കുക", sign_in_send: "അയയ്ക്കാൻ പ്രവേശിക്കുക", q_title: "അയയ്ക്കാത്ത രജിസ്ട്രേഷനുകൾ",
      q_err: "സ്വീകരിച്ചില്ല", q_fix: "തിരുത്തുക", q_drop: "നീക്കം ചെയ്യുക", q_drop_confirm: "ഈ രജിസ്ട്രേഷൻ നീക്കം ചെയ്യണോ? ഇത് സെർവറിൽ എത്തിയിട്ടില്ല.",
      sent: "അയച്ചു", spec_fail: "ചോദ്യാവലി ലോഡ് ചെയ്യാനായില്ല. നെറ്റ്‌വർക്ക് പരിശോധിച്ച് വീണ്ടും ശ്രമിക്കുക.", not_allowed: "നിങ്ങളുടെ റോളിന് വീട് രജിസ്റ്റർ ചെയ്യാനാവില്ല.", need_field: "രജിസ്റ്റർ ചെയ്യാൻ സൈൻ ഔട്ട് ചെയ്ത് ആശാ / ഫീൽഡ് സ്റ്റാഫ് ലോഗിനിൽ കയറുക.",
      outside: "ഈ വീട് നിങ്ങളുടെ വാർഡുകൾക്ക് പുറത്താണ്.", unknown: "ഈ കോഡ് നൽകിയിട്ടില്ല.", sec_of: "/",
      n_selected: "തിരഞ്ഞെടുത്തു", other_lang: "en",
      set_q: "ഏത് സർവേ? വീട്ടുകാർക്കുള്ള സമയം നോക്കി തിരഞ്ഞെടുക്കുക.", tier_essential: "അത്യാവശ്യം (≈5 മിനിറ്റ്)", tier_essential_sub: "വീട്ടുവിവരം, കുടിവെള്ളം, ശൗചാലയവും സെപ്റ്റിക് ടാങ്കും, വെള്ളപ്പൊക്കം, അസുഖം",
      tier_priority: "മുൻഗണനാ സർവേ", tier_priority_sub: "NIO-യുടെ മുൻഗണനാ ചോദ്യങ്ങൾ + അത്യാവശ്യം",
      tier_full: "പൂർണ്ണ സർവേ", tier_full_sub: "എല്ലാ ചോദ്യങ്ങളും (NIO + MAGICS)", tier_addon: "അധിക ചോദ്യങ്ങൾ മാത്രം",
      addon_link: "NIO അവരുടെ ആപ്പിൽ പൂരിപ്പിച്ചു – അധിക ചോദ്യങ്ങൾ മാത്രം", need_set: "മൂന്നിൽ ഒന്ന് തിരഞ്ഞെടുക്കുക.",
      save_exit: "സേവ് ചെയ്ത് പുറത്തുകടക്കുക", save_exit_sub: "ഇതുവരെയുള്ള ഉത്തരങ്ങൾ സേവ് ചെയ്യും. ബാക്കി അടുത്ത സന്ദർശനത്തിനായി നിൽക്കും.",
      prog_line: "സർവേ: {y}-ൽ {x} പൂർത്തിയായി · {z} ബാക്കി", prog_done: "സർവേ പൂർത്തിയായി: {y}-ൽ {y}", prog_last: "അവസാന സന്ദർശനം {d}, {u}",
      prog_partial: "(പാതിവഴിയിൽ സേവ് ചെയ്തു)", prog_none: "സർവേ ഇതുവരെ ഇല്ല.", prog_offline: "സർവേ പുരോഗതി കാണാൻ നെറ്റ്‌വർക്ക് വേണം.",
      cont_all: "സർവേ തുടരുക: ബാക്കിയുള്ളതെല്ലാം ({n})", cont_priority: "മുൻഗണനാ ചോദ്യങ്ങൾ പൂർത്തിയാക്കുക ({n})", add_nio: "NIO ചോദ്യങ്ങൾ ചേർക്കുക",
      review_edit: "ഉത്തരങ്ങൾ കാണുക / തിരുത്തുക", t_continue: "സർവേ തുടരുക", t_edit: "ഉത്തരങ്ങൾ കാണുക / തിരുത്തുക",
      cont_nothing: "ഈ ഭാഗത്ത് ഇപ്പോൾ ചോദിക്കാനൊന്നുമില്ല.", rev_given: "ഈ സന്ദർശനത്തിലെ ഉത്തരങ്ങൾ", rev_changed: "മാറ്റിയ ഉത്തരങ്ങൾ",
      done_left: "സേവ് ചെയ്തു. പിന്നീടുള്ള സന്ദർശനത്തിന് {z} ചോദ്യങ്ങൾ ബാക്കി.", done_complete: "ഈ വീടിന്റെ സർവേ പൂർത്തിയായി.",
      s_cont_basic: "വീട്ടുവിവരം", s_cont_addon: "ആരോഗ്യവും വെള്ളവും (MAGICS)",
    },
  };
  const L = () => H.lang();
  const t = (k) => (T[L()][k] != null ? T[L()][k] : T.en[k] != null ? T.en[k] : k);
  const tf = (k, vars) => t(k).replace(/\{(\w+)\}/g, (_, n) => (vars[n] == null ? "" : vars[n]));
  const tAlt = (k) => { const o = T[t("other_lang")]; return o[k] != null ? o[k] : ""; };
  const pick = (o, base) => (L() === "ml" ? o[(base || "") + "ml"] || o[(base || "") + "en"] : o[(base || "") + "en"]);
  const alt = (o, base) => (L() === "ml" ? o[(base || "") + "en"] : o[(base || "") + "ml"]);

  // ------------------------------------------------------------ XPath subset (twin of app/nio_schema.evaluate)
  function tokens(expr) {
    const re = /\s*(?:(\$\{[A-Za-z0-9_]+\})|('[^']*')|(\d+(?:\.\d+)?)|(!=|<=|>=|=|<|>|\+|-|\(|\)|,)|([A-Za-z_][A-Za-z0-9_-]*)|(\.))/y;
    const out = []; let pos = 0; expr = expr || "";
    while (pos < expr.length) {
      if (!expr.slice(pos).trim()) break;
      re.lastIndex = pos; const m = re.exec(expr);
      if (!m || re.lastIndex === pos) throw new Error("cannot parse " + expr.slice(pos));
      pos = re.lastIndex;
      if (m[1]) out.push(["ref", m[1].slice(2, -1)]); else if (m[2] != null) out.push(["str", m[2].slice(1, -1)]);
      else if (m[3]) out.push(["num", m[3]]); else if (m[4]) out.push(["op", m[4]]);
      else if (m[5]) out.push(m[5] === "and" || m[5] === "or" ? ["op", m[5]] : ["name", m[5]]); else out.push(["dot", "."]);
    }
    return out;
  }
  const valueOf = (v) => (v == null ? "" : Array.isArray(v) ? v.join(" ") : typeof v === "boolean" ? (v ? "yes" : "no") : String(v));
  const numOf = (v) => (typeof v === "boolean" ? (v ? 1 : 0) : typeof v === "number" ? v : String(v).trim() === "" ? NaN : Number(String(v).trim()));
  const truthy = (v) => (typeof v === "boolean" ? v : typeof v === "number" ? !(v === 0 || isNaN(v)) : v !== "");
  function evaluate(expr, data, dot) {
    const tk = tokens(expr); let i = 0;
    const peek = () => tk[i] || ["end", ""];
    const is = (k, v) => peek()[0] === k && peek()[1] === v;
    const take = (k, v) => { const x = peek(); if ((k && x[0] !== k) || (v && x[1] !== v)) throw new Error("expected " + (v || k)); i++; return x; };
    function pOr() { let v = pAnd(); while (is("op", "or")) { take(); const r = pAnd(); v = truthy(v) || truthy(r); } return v; }
    function pAnd() { let v = pCmp(); while (is("op", "and")) { take(); const r = pCmp(); v = truthy(v) && truthy(r); } return v; }
    function pCmp() {
      const a = pAdd(), x = peek();
      if (x[0] === "op" && ["=", "!=", "<", "<=", ">", ">="].includes(x[1])) {
        take(); const b = pAdd(), op = x[1];
        const numeric = !(op === "=" || op === "!=") || typeof a === "number" || typeof b === "number";
        if (numeric) {
          const p = numOf(a), q = numOf(b);
          if (isNaN(p) || isNaN(q)) return op === "!=";
          return { "=": p === q, "!=": p !== q, "<": p < q, "<=": p <= q, ">": p > q, ">=": p >= q }[op];
        }
        const p = typeof a === "boolean" ? a : valueOf(a), q = typeof b === "boolean" ? b : valueOf(b);
        return op === "=" ? p === q : p !== q;
      }
      return a;
    }
    function pAdd() { let v = pPrim(); while (is("op", "+") || is("op", "-")) { const op = take()[1]; const r = pPrim(); v = op === "+" ? numOf(v) + numOf(r) : numOf(v) - numOf(r); } return v; }
    function pPrim() {
      const x = take();
      if (x[0] === "ref") return valueOf(data[x[1]]);
      if (x[0] === "dot") return valueOf(dot);
      if (x[0] === "str") return x[1];
      if (x[0] === "num") return Number(x[1]);
      if (x[0] === "op" && x[1] === "(") { const v = pOr(); take("op", ")"); return v; }
      if (x[0] === "name") {
        take("op", "("); const args = [];
        if (!is("op", ")")) { args.push(pOr()); while (is("op", ",")) { take(); args.push(pOr()); } }
        take("op", ")");
        const f = x[1];
        if (f === "not") return !truthy(args[0]);
        if (f === "selected") return valueOf(args[0]).split(/\s+/).filter(Boolean).includes(valueOf(args[1]));
        if (f === "count-selected") return valueOf(args[0]).split(/\s+/).filter(Boolean).length;
        if (f === "number") return numOf(args[0]);
        if (f === "string-length") return valueOf(args[0]).length;
        if (f === "regex") return new RegExp(valueOf(args[1])).test(valueOf(args[0]));
        throw new Error("unsupported " + f);
      }
      throw new Error("unexpected " + x[1]);
    }
    const v = pOr(); if (i !== tk.length) throw new Error("trailing text"); return v;
  }

  // ------------------------------------------------------------ state
  let SPEC = null, D = null, gpsWatch = null, gpsTimer = null, scanStream = null, scanTimer = null, sending = false;
  const store = {
    get(k, sess) { try { const v = (sess ? sessionStorage : localStorage).getItem(k); return v ? JSON.parse(v) : null; } catch (e) { return null; } },
    set(k, v, sess) { try { (sess ? sessionStorage : localStorage).setItem(k, JSON.stringify(v)); } catch (e) { /* full or blocked */ } },
    del(k, sess) { try { (sess ? sessionStorage : localStorage).removeItem(k); } catch (e) { /* blocked */ } },
  };
  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, "");
    const a = new Uint8Array(16); (window.crypto || {}).getRandomValues ? crypto.getRandomValues(a) : a.forEach((_, i) => { a[i] = Math.random() * 256; });
    return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
  }
  function saveDraft() { if (D && D.step !== "done") { D.saved_at = new Date().toISOString(); store.set(DKEY(D.code), D, true); } }
  function clearDraft(code) { store.del(DKEY(code), true); }

  async function loadSpec() {
    try { SPEC = await H.api("/api/survey/spec"); store.set(SPEC_KEY, SPEC); }
    catch (e) { SPEC = SPEC || store.get(SPEC_KEY); if (!SPEC) throw e; }
    SPEC.byField = {};
    [].concat(SPEC.basic, SPEC.addon, SPEC.nio).forEach((q) => { SPEC.byField[q.field] = q; });
    SPEC.nio.forEach((q) => { q._fam = "nio"; });
    return SPEC;
  }

  // ------------------------------------------------------------ GPS (background, best reading in ~20 s)
  function gpsStart() {
    gpsStop();
    D.gps = Object.assign(D.gps || {}, { status: "running", tries: ((D.gps && D.gps.tries) || 0) + 1, watch_s: GPS_WINDOW_MS / 1000 });
    if (!navigator.geolocation) { D.gps.status = "unsupported"; gpsUpdate(); return; }
    gpsUpdate();
    gpsWatch = navigator.geolocation.watchPosition((pos) => {
      const c = pos.coords;
      if (!D.loc || c.accuracy < D.loc.accuracy_m) {
        D.loc = { lat: c.latitude, lon: c.longitude, accuracy_m: Math.round(c.accuracy * 10) / 10, captured_at: new Date(pos.timestamp || Date.now()).toISOString() };
        D.gps.best_m = D.loc.accuracy_m;
      }
      if (D.loc.accuracy_m <= 5) gpsEnd();
      gpsUpdate(); saveDraft();
    }, (err) => {
      if (err && err.code === 1) { D.gps.status = "denied"; gpsStop(); }
      else if (err && err.code === 2 && !D.loc) D.gps.last_error = "unavailable";
      gpsUpdate(); saveDraft();
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: GPS_WINDOW_MS });
    gpsTimer = setTimeout(gpsEnd, GPS_WINDOW_MS);
  }
  function gpsEnd() {
    gpsStop();
    if (D.gps.status === "running") {
      D.gps.status = D.loc ? (D.loc.accuracy_m <= GOOD_M ? "ok" : "poor") : (D.gps.last_error === "unavailable" ? "unavailable" : "timeout");
    }
    gpsUpdate(); saveDraft();
    if (D.step === "location" || D.step === "review") render();
  }
  function gpsStop() {
    if (gpsWatch != null && navigator.geolocation) navigator.geolocation.clearWatch(gpsWatch);
    gpsWatch = null; if (gpsTimer) clearTimeout(gpsTimer); gpsTimer = null;
  }
  const gpsGood = () => !!(D && D.loc && D.loc.accuracy_m <= GOOD_M);
  function gpsChip() {
    if (!isFirst()) return `<span id="gps-chip"></span>`;
    const g = D.gps || {}, l = D.loc;
    if (g.status === "running" && !(l && l.accuracy_m <= GOOD_M)) return `<span class="gps-chip" id="gps-chip">${esc(t("gps_wait"))}${l ? " " + Math.round(l.accuracy_m) + " " + t("m") : ""}</span>`;
    if (l) return `<span class="gps-chip ${l.accuracy_m <= GOOD_M ? "good" : "poor"}" id="gps-chip">${esc(l.accuracy_m <= GOOD_M ? t("gps_good") : t("gps_poor"))} ±${Math.round(l.accuracy_m)} ${esc(t("m"))}</span>`;
    return `<span class="gps-chip bad" id="gps-chip">${esc(g.status === "denied" ? t("gps_denied") : t("gps_none"))}</span>`;
  }
  function gpsUpdate() { const el = $("#gps-chip"); if (el) el.outerHTML = gpsChip(); if (D && D.step === "location") renderLocInfo(); }

  // ------------------------------------------------------------ steps
  // D.kind: "first" (registration) | "continue" (pending questions; D.scope "all" | "priority") | "edit" (every answer)
  const isFirst = () => !D.kind || D.kind === "first";
  const nioOn = () => (isFirst() ? ["essential", "priority", "full"].includes(D.mode) : !!(D.nio || D.add_nio));
  function steps() {
    if (isFirst()) {
      if (D.a.consent === "no") return ["consent", "refusal"];     // unanswered: counted as yes, for the progress bar
      const s = ["consent", "mode", "basic", "bottle"];
      if (nioOn()) SPEC.sections.forEach((x) => { if (sectionQs(x.key).some(shown)) s.push("nio:" + x.key); });
      if (stepQs("addon").some(shown)) s.push("addon");
      if (!gpsGood() || D.step === "location") s.push("location");
      s.push("review");
      return s;
    }
    const s = [];
    if (stepQs("basic").some(shown)) s.push("basic");
    if (nioOn()) SPEC.sections.forEach((x) => { if (sectionQs(x.key).some(shown)) s.push("nio:" + x.key); });
    if (stepQs("addon").some(shown)) s.push("addon");
    s.push("review");
    return s;
  }
  const sectionQs = (key) => SPEC.nio.filter((q) => q.section === key);
  const REFS = /\$\{([A-Za-z0-9_]+)\}/g;
  const refsOf = (q) => (q.rel ? Array.from(q.rel.matchAll(REFS), (m) => m[1]).filter((f) => f !== q.field) : []);
  const included = (q) => q._fam !== "nio" || nioOn();                         // MAGICS always; NIO when on
  // relevance, with the same rule as the server's pending count: a follow-up waits until its parent is answered
  function visible(q, stack) {
    if (!included(q)) return false;
    stack = stack || [];
    for (const r of refsOf(q)) {
      const p = SPEC.byField[r];
      if (!p || stack.includes(r) || !isEmpty(D.a[r])) continue;
      if (visible(p, stack.concat([q.field]))) return false;
    }
    try { return !q.rel || truthy(evaluate(q.rel, D.a)); } catch (e) { return true; }
  }
  const tierHas = (name, f) => !!(SPEC.tiers && SPEC.tiers[name] && SPEC.tiers[name].includes(f));
  // the question is asked in this visit (set, continue scope) and applies now
  function shown(q) {
    if (!visible(q)) return false;
    if (isFirst()) return D.mode === "full" || D.mode === "addon" || tierHas(D.mode, q.field);
    if (D.kind === "edit") return true;
    if (D.before && D.before.includes(q.field)) return false;
    if (D.scope === "priority" && !tierHas("priority", q.field)) return false;
    return !!q.required || refsOf(q).some((r) => D.given && D.given.includes(r));
  }
  function stepQs(step) {
    if (step === "basic") return SPEC.basic.concat(SPEC.addon.filter((q) => q.step === "basic"));
    if (step === "addon") return SPEC.addon.filter((q) => q.step === "addon");
    if (step.startsWith("nio:")) return sectionQs(step.slice(4));
    return [];
  }
  function stepTitle(step) {
    if (step.startsWith("nio:")) { const s = SPEC.sections.find((x) => x.key === step.slice(4)); return "NIO · " + pick(s); }
    if (step === "mode") return t("s_mode");
    return t("s_" + step);
  }

  // ------------------------------------------------------------ questions
  const isEmpty = (v) => v == null || v === "" || (Array.isArray(v) && !v.length);
  function qError(q, soft) {
    const v = D.a[q.field];
    if (isEmpty(v)) return q.required && !soft ? t("required") : "";
    try { if (q.constraint && !truthy(evaluate(q.constraint, D.a, v))) return pick(q, "cmsg_") || t("check"); }
    catch (e) { return ""; }
    return "";
  }
  function optRow(q, o, type, on) {
    return `<label class="opt${on ? " on" : ""}"><input type="${type}" name="q-${esc(q.field)}" value="${esc(o.name)}"${on ? " checked" : ""} data-q="${esc(q.field)}">` +
      `<span>${esc(pick(o))}<span class="alt">${esc(alt(o))}</span></span></label>`;
  }
  function qHtml(q) {
    const v = D.a[q.field], opts = q.options && q.options.length ? q.options : (SPEC.lists[q.list] || []);
    let input = "";
    if (q.kind === "select_one") {
      const row = opts.length <= 2 && opts.every((o) => (o.en || "").length < 12);
      input = `<div class="opts${row ? " row" : ""}" role="radiogroup">${opts.map((o) => optRow(q, o, "radio", v === o.name)).join("")}</div>`;
    } else if (q.kind === "select_multiple") {
      const cur = Array.isArray(v) ? v : [];
      input = `<div class="opts" role="group">${opts.map((o) => optRow(q, o, "checkbox", cur.includes(o.name))).join("")}</div>`;
    } else if (q.kind === "integer") {
      input = `<div class="num"><button type="button" class="btn" data-step="-1" data-q="${esc(q.field)}" aria-label="minus">−</button>` +
        `<input type="number" inputmode="numeric" pattern="[0-9]*" data-q="${esc(q.field)}" value="${esc(v == null ? "" : v)}" min="${q.lo != null ? q.lo : 0}"${q.hi != null ? ` max="${q.hi}"` : ""}>` +
        `<button type="button" class="btn" data-step="1" data-q="${esc(q.field)}" aria-label="plus">+</button></div>`;
    } else {
      const tel = q.field === "phone";
      input = `<input type="${tel ? "tel" : "text"}"${tel ? ' inputmode="numeric" maxlength="10"' : ""} data-q="${esc(q.field)}" value="${esc(v == null ? "" : v)}" autocomplete="off">`;
    }
    const hint = pick(q, "hint_");
    return `<div class="qbox" id="qb-${esc(q.field)}"><p class="qlabel">${esc(pick(q))}<span class="alt">${esc(alt(q))}</span></p>` +
      (hint ? `<p class="qhint">${esc(hint)}</p>` : "") + input + `<p class="qerr" id="qe-${esc(q.field)}" hidden></p></div>`;
  }
  function setAnswer(field, value) {
    if (isEmpty(value)) delete D.a[field]; else D.a[field] = value;
    if (!isFirst()) { D.given = D.given || []; if (!D.given.includes(field)) D.given.push(field); }
    saveDraft();
  }
  function refreshVisibility() {
    stepQs(D.step).forEach((q) => { const el = document.getElementById("qb-" + q.field); if (el) el.hidden = !shown(q); });
    updateProgress();
  }

  // ------------------------------------------------------------ rendering
  function root() { return $("#reg"); }
  function updateProgress() {
    const s = steps(), i = Math.max(0, s.indexOf(D.step));
    const bar = $("#reg-bar"); if (bar) bar.style.width = Math.round(((D.step === "done" ? s.length : i) / s.length) * 100) + "%";
    const n = $("#reg-n"); if (n) n.textContent = D.step === "done" ? "" : (i + 1) + " " + t("sec_of") + " " + s.length;
  }
  function shell(body, nav) {
    const el = root();
    el.innerHTML = `<div class="reg-head"><div class="reg-head-row"><span class="reg-code">${esc(H.display(D.code))}</span>${gpsChip()}</div>
      <div class="progress" aria-hidden="true"><span id="reg-bar"></span></div>
      ${isFirst() ? "" : `<p class="step-sub reg-kind">${esc(t(D.kind === "edit" ? "t_edit" : "t_continue"))}${D.scope === "priority" ? " · " + esc(t("tier_priority")) : ""}</p>`}
      <div class="reg-head-row"><h2 class="step-title">${esc(D.step === "done" ? t("done") : stepTitle(D.step))}</h2><span class="step-sub" id="reg-n"></span></div></div>
      <div class="reg-body">${body}${canSaveExit() ? `<div class="save-exit"><button type="button" class="btn" data-r="save-exit">💾 ${esc(t("save_exit"))}<span class="alt">${esc(tAlt("save_exit"))}</span></button><p class="qhint">${esc(t("save_exit_sub"))}</p></div>` : ""}</div>${nav ? `<div class="reg-nav">${nav}</div>` : ""}`;
    updateProgress();
    window.scrollTo(0, 0);
  }
  const navStd = (nextLabel) => `<button type="button" class="btn back" data-r="back">‹ ${esc(t("back"))}</button><button type="button" class="btn primary" data-r="next">${esc(nextLabel || t("next"))} ›</button>`;

  function render() {
    if (!D) return;
    stopScan();
    const st = D.step;
    if (st === "consent") {
      shell(`<div class="qbox"><p class="qlabel">${esc(t("consent_q"))}<span class="alt">${esc(T[t("other_lang")].consent_q)}</span></p>
        <div class="choice-big">${["yes", "no"].map((x) => `<label class="opt${D.a.consent === x ? " on" : ""}"><input type="radio" name="consent" value="${x}"${D.a.consent === x ? " checked" : ""} data-consent="1"><span>${esc(t(x))}<span class="alt">${esc(T[t("other_lang")][x])}</span></span></label>`).join("")}</div></div>
        <button type="button" class="btn small" data-r="pause">${esc(t("cancel_reg"))}</button>`, navStd());
    } else if (st === "refusal") {
      shell(`<div class="qbox"><p class="qlabel">${esc(t("s_refusal"))}</p><p>${esc(t("refused_note"))}</p></div>`, navStd(t("save_refusal")));
    } else if (st === "bottle") {
      renderBottle();
    } else if (st === "mode") {
      shell(`<div class="qbox"><p class="qlabel">${esc(t("set_q"))}<span class="alt">${esc(tAlt("set_q"))}</span></p><div class="tier-btns">
        ${["essential", "priority", "full"].map((v) => `<button type="button" class="btn tier${D.mode === v ? " on" : ""}" data-tier="${v}" aria-pressed="${D.mode === v}"><b>${esc(t("tier_" + v))}</b><span class="alt">${esc(tAlt("tier_" + v))}</span><span class="sub">${esc(t("tier_" + v + "_sub"))}</span></button>`).join("")}</div>
        <button type="button" class="btn small link${D.mode === "addon" ? " on" : ""}" data-tier="addon">${D.mode === "addon" ? "✓ " : ""}${esc(t("addon_link"))}</button>
        <p class="qerr" id="qe-mode" hidden></p></div>`, navStd());
    } else if (st === "location") {
      shell(`<div class="qbox"><p class="qlabel">${esc(t("loc_help"))}</p><p class="qhint">${esc(t("loc_only_here"))}</p><div id="loc-info"></div>
        <button type="button" class="btn primary big" data-r="gps">${esc(t("loc_btn"))}</button></div>`, navStd());
      renderLocInfo();
    } else if (st === "review") {
      renderReview();
    } else if (st === "done") {
      renderDone();
    } else {
      const qs = stepQs(st);
      shell(qs.map(qHtml).join(""), navStd());
      refreshVisibility();
    }
  }

  function renderLocInfo() {
    const el = $("#loc-info"); if (!el) return;
    const g = D.gps || {}, l = D.loc;
    let h = "";
    if (g.status === "running") h = `<p>${esc(t("loc_trying"))}</p>`;
    if (l) h += `<p class="loc-big ${l.accuracy_m <= GOOD_M ? "good-t" : "error"}">±${Math.round(l.accuracy_m)} ${esc(t("m"))}</p><p>${esc(l.accuracy_m <= GOOD_M ? t("loc_good") : t("loc_poor"))}</p>`;
    else if (g.status === "denied") h += `<p class="error">${esc(t("loc_denied"))}</p>`;
    else if (g.status && g.status !== "running") h += `<p class="error">${esc(t("loc_none"))}</p>`;
    if (!gpsGood() && g.status !== "running") h += `<p class="qhint">${esc(t("loc_skip_note"))}</p>`;
    el.innerHTML = h;
    const nx = $('[data-r="next"]');
    if (nx) nx.textContent = (gpsGood() ? t("next") : t("loc_skip")) + " ›";
  }

  // ------------------------------------------------------------ bottle
  function renderBottle() {
    const b = D.bottle;
    let body = `<p class="step-sub">${esc(t("bottle_help"))}</p>`;
    if (b) {
      body += `<div class="qbox"><p class="qlabel">${esc(t("bottle_ok"))}</p><p class="bottle-ok">${esc(H.displayBottle(b.code))}</p>
        <div class="opts">${[["this_house", "this_house"], ["shared", "shared"]].map(([v, k]) => `<label class="opt${b.scope === v ? " on" : ""}"><input type="radio" name="scope" value="${v}"${b.scope === v ? " checked" : ""} data-scope="1"><span>${esc(t(k))}</span></label>`).join("")}</div>
        <button type="button" class="btn" data-r="bottle-clear">${esc(t("change"))}</button></div>`;
    } else {
      body += `<div class="qbox"><button type="button" class="btn primary big" data-r="scan">📷 ${esc(t("scan"))}</button>
        <div id="scanbox" class="scanbox" hidden><video id="reg-video" playsinline muted></video><button type="button" class="btn small" data-r="scan-stop">${esc(t("stop"))}</button></div>
        <label class="btn big filebtn" style="justify-content:center">🖼 ${esc(t("photo"))}<input type="file" accept="image/*" capture="environment" id="reg-photo" hidden></label>
        <label class="qlabel" style="font-size:14px">${esc(t("type_code"))}<input id="reg-bcode" autocapitalize="characters" autocomplete="off" placeholder="W26-000123-5" value="${esc(D.typed || "")}"></label>
        <p id="reg-bcheck" class="qhint" aria-live="polite"></p></div>
        <label class="opt${D.no_sample ? " on" : ""}"><input type="checkbox" id="reg-nosample"${D.no_sample ? " checked" : ""}><span>${esc(t("no_sample"))}</span></label>`;
    }
    body += `<p class="qerr" id="qe-bottle" hidden></p>`;
    shell(body, navStd());
    if (!b) checkTyped();
  }
  function checkTyped() {
    const inp = $("#reg-bcode"), el = $("#reg-bcheck"); if (!inp) return;
    const v = inp.value.trim(); D.typed = v;
    if (!v) { el.textContent = ""; return; }
    const k = H.bottleKind(v);
    el.className = k === "invalid" ? "qerr" : "qhint good-t";
    el.textContent = k === "invalid" ? t("bottle_bad") : "✓ " + H.displayBottle(v);
  }
  function setBottle(raw, method) {
    stopScan();
    D.bottle = { code: H.normalise(raw), method, scope: "this_house" }; D.no_sample = false; D.typed = "";
    saveDraft(); renderBottle();
  }
  async function startScan(formats, onValue) {
    if (!("BarcodeDetector" in window)) { H.flash(t(formats.includes("qr_code") && formats.length === 1 ? "qr_fallback" : "no_scanner"), true); return false; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { H.flash(t("cam_fail"), true); return false; }
    let det;
    try { det = new window.BarcodeDetector({ formats }); } catch (e) { det = new window.BarcodeDetector(); }
    try { scanStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false }); }
    catch (e) { H.flash(t("cam_fail"), true); return false; }
    const v = $("#reg-video"); v.srcObject = scanStream; await v.play().catch(() => {});
    $("#scanbox").hidden = false;
    scanTimer = setInterval(async () => {
      if (v.readyState < 2) return;
      try { for (const f of await det.detect(v)) { if (onValue(f.rawValue)) return; } } catch (e) { /* frame not ready */ }
    }, 300);
    return true;
  }
  function stopScan() {
    if (scanTimer) { clearInterval(scanTimer); scanTimer = null; }
    if (scanStream) { scanStream.getTracks().forEach((x) => x.stop()); scanStream = null; }
  }
  async function photoScan(file) {
    if (!file) return;
    H.flash(t("decoding"));
    if ("BarcodeDetector" in window) {
      try {
        const det = new window.BarcodeDetector({ formats: ["code_128", "qr_code", "ean_13", "code_39"] });
        for (const f of await det.detect(await createImageBitmap(file))) if (H.bottleKind(f.rawValue) !== "invalid") { H.flash(""); setBottle(f.rawValue, "photo"); return; }
      } catch (e) { /* server next */ }
    }
    try {
      const fd = new FormData(); fd.append("photo", file);
      const r = await H.api("/api/bottles/decode", { method: "POST", body: fd });
      if (r && r.code && H.bottleKind(r.code) !== "invalid") { H.flash(""); setBottle(r.code, "photo"); return; }
    } catch (e) { /* type instead */ }
    H.flash(t("decode_none"), true);
    const inp = $("#reg-bcode"); if (inp) inp.focus();
  }

  // ------------------------------------------------------------ review, payload, save
  function label(field, v) {
    const q = SPEC.byField[field]; if (!q) return v;
    const opts = q.options && q.options.length ? q.options : SPEC.lists[q.list] || [];
    const one = (x) => { const o = opts.find((y) => y.name === x); return o ? pick(o) : x; };
    return Array.isArray(v) ? v.map(one).join(", ") : one(v);
  }
  const setName = (m) => t("tier_" + (m || "full"));
  function changedFields() {
    return Object.keys(SPEC.byField).filter((f) => {
      const q = SPEC.byField[f];
      return !isEmpty(D.a[f]) && included(q) && visible(q) && JSON.stringify(D.a[f]) !== JSON.stringify((D.orig || {})[f]);
    });
  }
  function renderReviewContinue() {
    const ch = changedFields();
    const body = `<p class="qlabel">${esc(t(D.kind === "edit" ? "rev_changed" : "rev_given"))}: ${ch.length}</p>
      <dl class="rev">${ch.map((f) => { const q = SPEC.byField[f]; return `<dt>${esc(pick(q))}</dt><dd>${esc(label(f, D.a[f]))}</dd>`; }).join("") || `<dd>${esc(t("cont_nothing"))}</dd>`}</dl>`;
    shell(body, navStd("✓ " + t("save")));
  }
  function renderReview() {
    if (!isFirst()) { renderReviewContinue(); return; }
    const a = D.a, s = steps(), row = (k, v, step) => `<dt>${esc(t(k))}</dt><dd>${esc(v == null || v === "" ? "–" : v)}${step ? ` <button type="button" class="btn small" data-goto="${esc(step)}">${esc(t("edit"))}</button>` : ""}</dd>`;
    const nio = SPEC.nio.filter((q) => !isEmpty(a[q.field])).length;
    const l = D.loc;
    let body = `<dl class="rev">${row("rev_consent", t("yes"), "consent")}${row("rev_head", a.head_name, "basic")}${row("rev_phone", a.phone)}
      ${row("rev_people", [a.members_total, a.n_under5, a.n_over60].join(" / ").replace(/^ \/ /, ""))}
      ${row("rev_bottle", D.bottle ? H.displayBottle(D.bottle.code) + " · " + t(D.bottle.scope) : t("no_sample"), "bottle")}
      ${row("rev_mode", setName(D.mode), "mode")}
      ${nioOn() ? row("rev_answers", nio + " ✓", s.find((x) => x.startsWith("nio:"))) : ""}
      ${row("rev_ill", a.ill_2wk ? label("ill_2wk", a.ill_2wk) + (a.ill_2wk === "yes" ? " · " + (a.ill_count || "?") + " · " + label("ill_symptoms", a.ill_symptoms || []) : "") : "", "addon")}
      ${row("rev_loc", l ? "±" + Math.round(l.accuracy_m) + " " + t("m") + (l.accuracy_m > GOOD_M ? " (" + t("gps_poor") + ")" : "") : t("pending"), gpsGood() ? null : "location")}</dl>`;
    if (D.a.consent === "yes" && window.HousePhoto) {         // photo now (optional) or on the Saved screen
      const P = window.HousePhoto;
      body += `<div class="done-photo">${D.photos ? `<p class="small"><b>✓ ${esc(P.t("sent"))}</b></p>` : ""}<button type="button" class="btn" data-r="house-photo">${esc(P.t(D.photos ? "done_more" : "done_btn"))}</button>
        <p class="mut small" style="margin:4px 0 0">${esc(P.t("tip"))}</p></div>`;
    }
    shell(body, navStd("✓ " + t("save")));
  }
  function payload(partial) {
    const pickF = (list) => { const o = {}; list.forEach((q) => { if (!isEmpty(D.a[q.field]) && visible(q)) o[q.field] = D.a[q.field]; }); return o; };
    if (!isFirst()) {                       // continue / edit: only the answers given or changed in this visit
      const ch = changedFields(), only = (list) => { const o = {}; list.forEach((q) => { if (ch.includes(q.field)) o[q.field] = D.a[q.field]; }); return o; };
      return { submission_id: D.sid, started_at: D.started_at, started_server: D.started_server || null, spec_version: SPEC.version,
        mode: "continue", partial: !!partial, add_nio: !!D.add_nio, basic: only(stepQs("basic")), addon: only(stepQs("addon")), nio: only(SPEC.nio) };
    }
    const body = { submission_id: D.sid, started_at: D.started_at, started_server: D.started_server || null, spec_version: SPEC.version,
      consent: D.a.consent === "yes", mode: D.mode || "full", partial: !!partial, gps: { status: D.gps && D.gps.status !== "running" ? D.gps.status : (gpsGood() ? "ok" : "timeout"), best_m: D.loc ? D.loc.accuracy_m : null, tries: (D.gps || {}).tries || 0, watch_s: GPS_WINDOW_MS / 1000 } };
    if (!body.consent) return body;
    body.basic = pickF(stepQs("basic")); body.addon = pickF(stepQs("addon"));
    if (nioOn()) body.nio = pickF(SPEC.nio);
    if (D.loc) body.location = D.loc;
    if (D.bottle) body.bottle = D.bottle; else if (D.no_sample || !partial) body.no_sample = true;
    return body;
  }

  // the queue: every save goes here first, so nothing is lost when the network drops
  const queue = () => store.get(QKEY) || [];
  const setQueue = (q) => { store.set(QKEY, q); badge(); };
  function enqueue(item) { const q = queue().filter((x) => x.sid !== item.sid); q.push(item); setQueue(q); }
  async function sendOne(item) {
    const r = await fetch("/api/hh/" + encodeURIComponent(item.code) + "/register", { method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + (H.token() || "") }, body: JSON.stringify(item.body) });
    let body = null; try { body = await r.json(); } catch (e) { /* not JSON */ }
    return { status: r.status, body };
  }
  async function flush() {
    if (sending) return; sending = true;
    try {
      for (const item of queue()) {
        if (item.state === "error") continue;
        let res;
        try { res = await sendOne(item); } catch (e) { break; }                      // offline: try again later
        if (res.status >= 200 && res.status < 300) {
          setQueue(queue().filter((x) => x.sid !== item.sid));
          if (D && D.sid === item.sid && D.step === "done") { D.result = res.body; D.queued = false; render(); }
          continue;
        }
        if (res.status === 401 || res.status === 408 || res.status === 429 || res.status >= 500) {
          item.last_error = res.status === 401 ? t("sign_in_send") : "HTTP " + res.status;
          setQueue(queue().map((x) => (x.sid === item.sid ? Object.assign(x, { tries: (x.tries || 0) + 1, last_error: item.last_error }) : x)));
          break;
        }
        const msg = (res.body && (res.body.detail === "unknown" ? t("unknown") : res.body.detail)) || "HTTP " + res.status;
        setQueue(queue().map((x) => (x.sid === item.sid ? Object.assign(x, { state: "error", last_error: msg, status: res.status }) : x)));
        if (D && D.sid === item.sid) H.flash(t("q_err") + ": " + msg, true);
      }
    } finally { sending = false; }
  }
  function badge() {
    const el = $("#q-badge"); if (!el) return;
    const q = queue(), err = q.filter((x) => x.state === "error").length, wait = q.length - err;
    el.hidden = !q.length;
    el.className = "q-badge" + (err ? " err" : "");
    el.textContent = !q.length ? "" : (wait ? (wait === 1 ? t("wait_one") : wait + t("wait_n")) : "") + (wait && err ? " · " : "") + (err ? err + t("errors_n") : "");
  }
  function showQueue() {
    const el = $("#q-panel"); if (!el) return;
    const q = queue();
    if (el.dataset.open === "1" || !q.length) { el.hidden = true; el.dataset.open = "0"; return; }
    el.dataset.open = "1"; el.hidden = false;
    el.innerHTML = `<p class="lbl">${esc(t("q_title"))}</p><ul class="q-list">${q.map((x) => `<li><b class="mono">${esc(x.display)}</b> <span class="mut small">${esc((x.queued_at || "").slice(0, 16).replace("T", " "))}</span><br>
      ${x.state === "error" ? `<span class="error">${esc(t("q_err"))}: ${esc(x.last_error)}</span><br><button type="button" class="btn small" data-qfix="${esc(x.sid)}">${esc(t("q_fix"))}</button> ` : `<span class="mut small">${esc(t("waiting"))}${x.last_error ? " · " + esc(x.last_error) : ""}</span><br>`}
      <button type="button" class="btn small" data-qdrop="${esc(x.sid)}">${esc(t("q_drop"))}</button></li>`).join("")}</ul>
      <button type="button" class="btn small primary" data-r="flush">${esc(t("send_now"))}</button>`;
  }

  async function save(partial) {
    const body = payload(partial);
    gpsStop();
    D.step = "done"; D.queued = true; D.result = null; D.sent_body = body; D.partial = !!partial;
    enqueue({ sid: D.sid, code: D.code, display: H.display(D.code), body, draft: Object.assign({}, D, { step: "review" }), queued_at: new Date().toISOString(), tries: 0, state: "waiting" });
    clearDraft(D.code);
    render();
    await flush();
    if (D && D.step === "done") render();
    H.reload().catch(() => {});
  }

  function renderDone() {
    const r = D.result, refused = D.a.consent === "no", err = queue().find((x) => x.sid === D.sid && x.state === "error");
    let body = `<div class="done-box"><p class="tick">${err ? "⚠" : "✓"}</p>`;
    if (err) body += `<p class="error">${esc(t("q_err"))}: ${esc(err.last_error)}</p><button type="button" class="btn" data-qfix="${esc(D.sid)}">${esc(t("q_fix"))}</button>`;
    else if (!r) body += `<p><b>${esc(t("done_q"))}</b></p>`;
    else if (refused) body += `<p><b>${esc(t("done_refused"))}</b></p>`;
    else {
      const pg = r.progress || {};
      body += pg.registered ? `<p class="done-prog"><b>${esc(pg.pending_n ? tf("done_left", { z: pg.pending_n }) : t("done_complete"))}</b><br>
        <span class="mut small">${esc(progLine(pg))}</span></p>` : "";
      if (isFirst()) {
        body += `<dl class="rev"><dt>${esc(t("rev_bottle"))}</dt><dd>${esc(r.bottle ? r.bottle.display : t("no_sample"))}</dd>
          <dt>${esc(t("rev_mode"))}</dt><dd>${esc(setName(D.mode === "addon" ? "addon" : D.mode))}</dd>
          <dt>${esc(t("rev_loc"))}</dt><dd>${esc(r.location_pending ? t("pending") : "±" + Math.round(r.location.accuracy_m) + " " + t("m"))}</dd></dl>`;
        if (r.location_pending) body += `<p class="remind" style="background:var(--tint);color:var(--ink)">${esc(t("loc_pending_note"))}</p>`;
      }
    }
    if (!refused && isFirst()) body += `<p class="remind">📌 ${esc(t("remind"))}</p>`;
    if (!refused && window.HousePhoto) {        // a photo of the house helps anyone visiting later to find it
      const n = (D.photos || 0) + window.HousePhoto.waiting(D.code);
      body += `<div class="done-photo">${D.photos ? `<p class="small"><b>✓ ${esc(window.HousePhoto.t("sent"))}</b></p>` : ""}
        <button type="button" class="btn ${n ? "" : "ok"} big" data-r="house-photo">${esc(window.HousePhoto.t(D.photos ? "done_more" : "done_btn"))}</button>
        <p class="mut small" style="margin:4px 0 0">${esc(window.HousePhoto.t("tip"))}</p></div>`;
    }
    body += `<button type="button" class="btn primary big" data-r="next-house">📷 ${esc(t("next_house"))}</button>
      <div id="scanbox" class="scanbox" hidden><p>${esc(t("scan_qr"))}</p><video id="reg-video" playsinline muted></video><button type="button" class="btn small" data-r="scan-stop">${esc(t("stop"))}</button></div>
      <form id="next-form" class="form-row"><input id="next-code" autocapitalize="characters" autocomplete="off" placeholder="KL-07-045-012-0234-4"><button class="btn" type="submit">${esc(t("open"))}</button></form>
      <button type="button" class="btn" data-r="close">${esc(t("back_house"))}</button></div>`;
    shell(body, "");
  }
  function openCode(raw) {
    const c = H.normalise(raw);
    if (!H.hhValid(c)) return false;
    stopScan(); location.href = "/staff/hh/" + encodeURIComponent(c);
    return true;
  }

  // ------------------------------------------------------------ navigation
  // soft: "Save and exit", and continue / edit visits: only answers given are checked (nothing is forced; the
  // unanswered questions stay pending)
  function validateStep(soft) {
    soft = soft || !isFirst();
    let first = null;
    stepQs(D.step).forEach((q) => {
      const box = document.getElementById("qb-" + q.field), e = document.getElementById("qe-" + q.field);
      if (!box) return;
      const msg = shown(q) ? qError(q, soft) : "";
      box.classList.toggle("err", !!msg); e.hidden = !msg; e.textContent = msg;
      if (msg && !first) first = box;
    });
    if (D.step === "consent" && !D.a.consent) first = $(".qbox");
    if (D.step === "mode" && !D.mode && !soft) { const e = $("#qe-mode"); if (e) { e.hidden = false; e.textContent = t("need_set"); first = e; } }
    if (D.step === "bottle" && !D.bottle && !D.no_sample) {
      const inp = $("#reg-bcode"), v = inp ? inp.value.trim() : "";
      if (v && H.bottleKind(v) !== "invalid") { D.bottle = { code: H.normalise(v), method: "manual", scope: "this_house" }; D.typed = ""; saveDraft(); return true; }
      if (!soft || v) { const e = $("#qe-bottle"); e.hidden = false; e.textContent = v ? t("bottle_bad") : t("need_bottle"); first = e; }
    }
    if (first) { first.scrollIntoView({ behavior: "smooth", block: "center" }); return false; }
    return true;
  }
  function go(delta) {
    const s = steps(), i = s.indexOf(D.step);
    if (delta > 0 && !validateStep()) return;
    if (delta > 0 && (D.step === "review" || D.step === "refusal")) { save(); return; }
    const j = Math.min(s.length - 1, Math.max(0, i + delta));
    if (delta < 0 && i === 0) { pause(); return; }
    D.step = steps()[j] || s[j]; saveDraft(); render();
  }
  // "Save and exit": what is answered so far goes through the same save (and offline queue); the rest stays pending
  function saveExit() {
    if (!validateStep(true)) return;
    save(true);
  }
  const canSaveExit = () => D && D.step !== "done" && D.step !== "review" && D.step !== "refusal" &&
    (isFirst() ? D.a.consent === "yes" && D.step !== "consent" : true);
  function pause() { stopScan(); gpsStop(); if (D && D.gps && D.gps.status === "running") D.gps.status = D.loc ? (gpsGood() ? "ok" : "poor") : "timeout"; saveDraft(); D = null; root().hidden = true; H.showMain(true); onRender(); }

  // ------------------------------------------------------------ start
  async function begin(resume) {
    const code = H.code();
    try { await loadSpec(); } catch (e) { H.flash(t("spec_fail"), true); return; }
    D = resume || { kind: "first", sid: uuid(), code, started_at: new Date().toISOString(), started_server: null, a: {}, step: "consent", mode: null, bottle: null, no_sample: false, loc: null, gps: {} };
    if (!resume) {
      const def = SPEC.basic.find((q) => q.field === "sticker_status"); if (def && def.default) D.a.sticker_status = def.default;
      H.api("/api/time").then((r) => { if (D && D.sid) { D.started_server = r.now; saveDraft(); } }).catch(() => {});
    }
    H.showMain(false); root().hidden = false;
    if (isFirst() && !gpsGood()) gpsStart();   // a resumed draft is resumed at this house: read the GPS again
    if (D.step === "done") D.step = "review";
    saveDraft(); render();
  }

  // "Continue survey" / "Complete Priority set" / "Add NIO questions" / "Review / edit answers": the stepper over the
  // household's merged answers (GET /api/hh/{code}/survey), asking only what is pending (or everything, for edits)
  async function beginContinue(kind, scope, addNio) {
    const code = H.code();
    try { await loadSpec(); } catch (e) { H.flash(t("spec_fail"), true); return; }
    let pg = PROG[code];
    try { pg = await H.api("/api/hh/" + encodeURIComponent(code) + "/survey"); PROG[code] = pg; store.set(PKEY(code), pg); }
    catch (e) { pg = pg || store.get(PKEY(code)); if (!pg) { H.flash(t("prog_offline"), true); return; } }
    const a = Object.assign({}, pg.answers || {});
    D = { kind, scope, sid: uuid(), code, started_at: new Date().toISOString(), started_server: null, a, orig: JSON.parse(JSON.stringify(a)),
      before: Object.keys(a).filter((f) => !isEmpty(a[f])), given: [], mode: pg.mode, nio: !!pg.nio, add_nio: !!addNio, bottle: null, loc: null, gps: {} };
    H.api("/api/time").then((r) => { if (D && D.sid) { D.started_server = r.now; saveDraft(); } }).catch(() => {});
    H.showMain(false); root().hidden = false;
    D.step = steps()[0]; saveDraft(); render();
  }
  const PROG = {}, PKEY = (code) => "obs_survey_progress:" + code;
  function progLine(pg) {
    if (!pg || !pg.registered) return t("prog_none");
    const lv = pg.last_visit || {}, d = lv.at ? new Date(lv.at + (/[zZ+]/.test(lv.at.slice(10)) ? "" : "Z")).toLocaleDateString() : "";
    const head = pg.pending_n ? tf("prog_line", { x: pg.done, y: pg.total, z: pg.pending_n }) : tf("prog_done", { y: pg.total });
    return head + (d ? " · " + tf("prog_last", { d, u: lv.by || "" }) : "") + (lv.partial ? " " + t("prog_partial") : "");
  }
  function renderProgress(pg) {
    const el = $("#reg-progress"); if (!el) return;
    if (!pg) { el.innerHTML = ""; return; }
    if (!pg.registered || pg.consent !== "yes") { el.innerHTML = pg.registered ? "" : `<p class="mut small" style="margin:8px 0 0">${esc(t("prog_none"))}</p>`; return; }
    const prio = (pg.pending_tiers || {}).priority || 0;
    el.innerHTML = `<p class="prog-line" id="prog-line">${esc(progLine(pg))}</p>
      ${pg.pending_n ? `<button type="button" class="btn primary big" data-r="cont-all">▶ ${esc(tf("cont_all", { n: pg.pending_n }))}<span class="alt">${esc(tAlt("cont_all").replace("{n}", pg.pending_n))}</span></button>` : ""}
      ${prio && prio < pg.pending_n ? `<button type="button" class="btn big" data-r="cont-priority">${esc(tf("cont_priority", { n: prio }))}<span class="alt">${esc(tAlt("cont_priority").replace("{n}", prio))}</span></button>` : ""}
      ${!pg.nio ? `<button type="button" class="btn" data-r="add-nio">+ ${esc(t("add_nio"))}</button>` : ""}
      <p style="margin:8px 0 0"><a href="#" data-r="edit-answers">${esc(t("review_edit"))}</a></p>`;
  }
  let progBusy = null;
  function loadProgress(code) {
    if (PROG[code]) renderProgress(PROG[code]);
    if (progBusy === code) return;
    progBusy = code;
    H.api("/api/hh/" + encodeURIComponent(code) + "/survey")
      .then((pg) => { PROG[code] = pg; store.set(PKEY(code), pg); if (H.code() === code) renderProgress(pg); })
      .catch(() => { const pg = PROG[code] || store.get(PKEY(code)); renderProgress(pg); if (!pg) { const el = $("#reg-progress"); if (el) el.innerHTML = `<p class="mut small">${esc(t("prog_offline"))}</p>`; } })
      .finally(() => { progBusy = null; });
  }

  // the "Register this house" card on the household page
  function onRender() {
    const sec = $("#sec-register"); if (!sec) return;
    const hh = H.hh(), user = H.user();
    const ok = hh && user && FIELD_ROLES.includes(user.role) && !D;
    if (hh && user && !FIELD_ROLES.includes(user.role)) {      // say why there is no button (e.g. NIO / scientist login)
      sec.hidden = false;
      sec.innerHTML = `<p class="mut small" style="margin:0">${esc(t("not_allowed"))} ${esc(t("need_field"))}</p>`;
      return;
    }
    sec.hidden = !ok;
    badge();
    if (!ok) return;
    const draft = store.get(DKEY(hh.code), true);
    const active = hh.status && hh.status !== "issued";
    sec.innerHTML = `<div class="reg-start"><button type="button" class="btn primary huge" data-r="start">${esc(active ? t("reg_again") : t("reg_btn"))}<span class="sub">${esc(active ? "" : t("reg_btn_alt"))}</span></button>
      <p class="mut small" style="margin:8px 0 0">${esc(t("reg_help"))}</p>
      ${draft ? `<p style="margin:10px 0 0"><button type="button" class="btn" data-r="resume">${esc(t("resume"))}</button> <span class="mut small">${esc(t("started"))} ${esc(new Date(draft.started_at).toLocaleTimeString())}</span> <button type="button" class="btn small" data-r="discard">${esc(t("discard"))}</button></p>` : ""}</div>
      <div id="reg-progress" class="reg-progress" aria-live="polite"></div>`;
    if (active) loadProgress(hh.code); else renderProgress(null);
  }

  // ------------------------------------------------------------ events
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-r],[data-goto],[data-qfix],[data-qdrop],[data-step],[data-tier]");
    if (!b) return;
    if (b.dataset.step && D) {
      const f = b.dataset.q, q = SPEC.byField[f], inp = document.querySelector(`input[type=number][data-q="${f}"]`);
      const lo = q.lo != null ? q.lo : 0;
      let v = inp.value === "" ? lo : Number(inp.value) + Number(b.dataset.step);
      v = Math.max(lo, v); if (q.hi != null) v = Math.min(q.hi, v);
      inp.value = v; setAnswer(f, String(v)); refreshVisibility(); return;
    }
    if (b.dataset.goto && D) { D.step = b.dataset.goto; saveDraft(); render(); return; }
    if (b.dataset.tier && D) { D.mode = b.dataset.tier; saveDraft(); go(1); return; }
    if (b.dataset.qdrop) { if (window.confirm(t("q_drop_confirm"))) setQueue(queue().filter((x) => x.sid !== b.dataset.qdrop)); showQueue(); showQueue(); return; }
    if (b.dataset.qfix) {
      const item = queue().find((x) => x.sid === b.dataset.qfix);
      if (!item) return;
      if (item.code !== H.code()) { store.set(DKEY(item.code), Object.assign({}, item.draft, { sid: uuid() }), true); setQueue(queue().filter((x) => x.sid !== item.sid)); location.href = "/staff/hh/" + encodeURIComponent(item.code); return; }
      setQueue(queue().filter((x) => x.sid !== item.sid));
      const $p = $("#q-panel"); if ($p) $p.hidden = true;
      begin(Object.assign({}, item.draft, { sid: uuid() }));
      return;
    }
    const r = b.dataset.r;
    if (r === "house-photo" && D && window.HousePhoto) {
      window.HousePhoto.take(D.code).then((ok) => { if (ok && D) { D.photos = (D.photos || 0) + 1; render(); } });
      return;
    }
    if (r === "start") begin(null);
    else if (r === "cont-all") beginContinue("continue", "all", false);
    else if (r === "cont-priority") beginContinue("continue", "priority", false);
    else if (r === "add-nio") beginContinue("continue", "all", true);
    else if (r === "edit-answers") { e.preventDefault(); beginContinue("edit", "all", false); }
    else if (r === "resume") begin(store.get(DKEY(H.code()), true));
    else if (r === "discard") { clearDraft(H.code()); onRender(); }
    else if (!D && r === "flush") flush().then(showQueue);
    else if (r === "flush") flush();
    else if (!D) return;
    else if (r === "next") go(1);
    else if (r === "back") go(-1);
    else if (r === "pause") pause();
    else if (r === "save-exit") saveExit();
    else if (r === "gps") { gpsStart(); renderLocInfo(); }
    else if (r === "scan") startScan(["code_128", "qr_code", "ean_13", "code_39"], (raw) => { if (H.bottleKind(raw) === "invalid") return false; setBottle(raw, "scan"); return true; }).then((ok) => { if (ok) H.flash(t("scanning")); });
    else if (r === "scan-stop") { stopScan(); const sb = $("#scanbox"); if (sb) sb.hidden = true; H.flash(""); }
    else if (r === "bottle-clear") { D.bottle = null; saveDraft(); renderBottle(); }
    else if (r === "next-house") startScan(["qr_code"], (raw) => openCode(raw)).then((ok) => { if (!ok) { const n = $("#next-code"); if (n) n.focus(); } });
    else if (r === "close") { const code = D.code; D = null; root().hidden = true; H.showMain(true); clearDraft(code); H.reload().then(onRender).catch(onRender); }
  });
  document.addEventListener("change", (e) => {
    const el = e.target;
    if (!D) { if (el.id === "q-badge") showQueue(); return; }
    if (el.dataset.consent) { D.a.consent = el.value; saveDraft(); render(); return; }
    if (el.dataset.mode) { D.mode = el.value; saveDraft(); render(); return; }
    if (el.dataset.scope) { D.bottle.scope = el.value; saveDraft(); renderBottle(); return; }
    if (el.id === "reg-nosample") { D.no_sample = el.checked; saveDraft(); el.closest(".opt").classList.toggle("on", el.checked); return; }
    if (el.id === "reg-photo") { photoScan(el.files[0]); el.value = ""; return; }
    const f = el.dataset.q; if (!f) return;
    const q = SPEC.byField[f];
    if (q.kind === "select_one") {
      setAnswer(f, el.value);
      document.querySelectorAll(`input[name="q-${f}"]`).forEach((x) => x.closest(".opt").classList.toggle("on", x.checked));
    } else if (q.kind === "select_multiple") {
      let cur = Array.from(document.querySelectorAll(`input[name="q-${f}"]:checked`)).map((x) => x.value);
      if (q.exclusive && cur.includes(q.exclusive) && cur.length > 1) {
        cur = el.value === q.exclusive && el.checked ? [q.exclusive] : cur.filter((x) => x !== q.exclusive);
        document.querySelectorAll(`input[name="q-${f}"]`).forEach((x) => { x.checked = cur.includes(x.value); });
      }
      const order = q.options.map((o) => o.name);
      setAnswer(f, cur.sort((a, b) => order.indexOf(a) - order.indexOf(b)));
      document.querySelectorAll(`input[name="q-${f}"]`).forEach((x) => x.closest(".opt").classList.toggle("on", x.checked));
    }
    refreshVisibility();
  });
  document.addEventListener("input", (e) => {
    const el = e.target;
    if (!D) return;
    if (el.id === "reg-bcode") { checkTyped(); saveDraft(); return; }
    const f = el.dataset.q; if (!f || el.type === "radio" || el.type === "checkbox") return;
    let v = el.value;
    if (f === "phone") { v = v.replace(/\D/g, "").slice(0, 10); if (v !== el.value) el.value = v; }
    setAnswer(f, SPEC.byField[f].kind === "integer" ? v.replace(/[^0-9]/g, "") : v);
    refreshVisibility();
  });
  document.addEventListener("submit", (e) => {
    if (e.target.id !== "next-form") return;
    e.preventDefault(); if (!openCode($("#next-code").value)) H.flash(t("unknown"), true);
  });
  document.addEventListener("click", (e) => { if (e.target.closest("#q-badge")) showQueue(); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") saveDraft(); else flush(); });
  window.addEventListener("pagehide", () => { saveDraft(); stopScan(); });
  window.addEventListener("online", () => flush());
  setInterval(() => { if (queue().length && navigator.onLine !== false) flush(); }, 30000);

  window.Register = { onRender, flush, evaluate, queue, steps: () => (D ? steps() : []), state: () => D, lang: () => { if (D) render(); else onRender(); badge(); } };
  badge();
  setTimeout(flush, 1500);
})();
