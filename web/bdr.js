/* Digital Biodiversity Register: public library, "Is this in my area?", contribute, acknowledgements, track. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); }, esc = BDR.esc, bi = BDR.bi, api = BDR.api;
  var meta, body = $("bdr-body"), st = { q: "", group: "", page: 1, oh: false }, files = [], checkPhoto = null, U = BDR.u;
  var area = (function () { try { return localStorage.getItem("bdr_area") || ""; } catch (e) { return ""; } })();
  var KINDS = { photo: "Photo", scan: "Scanned page or drawing", herbarium_sheet: "Herbarium sheet", drawing: "Drawing", document: "Document (PDF)" };
  var LIC = { "CC-BY-4.0": "CC BY 4.0: anyone may reuse with credit (recommended)", "CC-BY-NC-4.0": "CC BY-NC 4.0: reuse with credit, not for sale", "CC0-1.0": "CC0: no rights reserved", "all-rights-reserved": "All rights reserved: shown here only" };

  function setTab(t) { Array.prototype.forEach.call(document.querySelectorAll("#bdr-tabs button"), function (b) { b.setAttribute("aria-selected", b.getAttribute("data-tab") === t ? "true" : "false"); }); }
  function fail(e) { body.innerHTML = '<div class="oh-panel"><p class="oh-err">' + esc(e.message) + "</p></div>"; }
  function aq() { return area ? "area=" + encodeURIComponent(area) : ""; }
  function bindCards(root) { Array.prototype.forEach.call((root || body).querySelectorAll("[data-sp]"), function (b) { b.addEventListener("click", function () { location.hash = "sp/" + b.getAttribute("data-sp"); }); }); }

  // ------------------------------------------------------------------ library
  function library() {
    setTab("library");
    var q = new URLSearchParams(); if (st.q) q.set("q", st.q); if (st.group) q.set("group", st.group); if (area) q.set("area", area); if (st.oh) q.set("one_health", "1"); q.set("page", st.page);
    Promise.all([api("/api/bdr/stats?" + aq()), api("/api/bdr/species?" + q)]).then(function (r) {
      var s = r[0], l = r[1], where = area ? BDR.areaName(area) : "all areas";
      body.innerHTML = '<section class="bdr-hero"><div class="bdr-big">' + s.species + " species recorded in " + esc(where) + "</div>" +
        "<p>A living register of the plants, animals and fungi around us, kept with schools, naturalists and experts. Browse it like a library or herbarium, check whether something you found is already known here, and add what is missing. Every entry is checked by an expert, and every contributor is acknowledged.</p>" +
        (BDR.field() === "ml" ? '<p lang="ml">നമുക്ക് ചുറ്റുമുള്ള ജൈവവൈവിധ്യത്തിന്റെ ഡിജിറ്റൽ രജിസ്റ്റർ. വിദഗ്ധർ പരിശോധിച്ച ശേഷമാണ് വിവരങ്ങൾ ചേർക്കുന്നത്.</p>' : "") +
        "<p>It is also part of One Health: the same register shows which mosquitoes, rats, bats, snails and algal blooms around us can affect people's and animals' health, and links them to the observatory's vector, zoonosis, wildlife and water modules.</p>" +
        (BDR.demo() ? "" : '<p><a style="color:#fff;font-weight:600" href="/biodiversity?demo=1">See a demo register filled with sample data</a></p>') + "</section>" +
        '<div class="oh-cards" id="bdr-cards"></div>' +
        '<div class="oh-filters"><label>Search names<input id="bdr-q" type="search" value="' + esc(st.q) + '" placeholder="Common, local or scientific name"></label>' +
        '<label>Group<select id="bdr-g">' + BDR.groupOptions(true) + '</select></label><label><span><input type="checkbox" id="bdr-oh"' + (st.oh ? " checked" : "") + '> One Health relevant only</span></label>' +
        '<button type="button" class="oh-btn primary" id="bdr-go">Search</button></div>' +
        '<p class="oh-ml">' + l.total + " entr" + (l.total === 1 ? "y" : "ies") + (l.pages > 1 ? ", page " + l.page + " of " + l.pages : "") + "</p>" +
        '<div class="bdr-grid">' + (l.rows.length ? l.rows.map(function (c) { return BDR.card(c); }).join("") : '<div class="oh-panel"><p>Nothing in the register here yet. Be the first: <a href="#add">add what you have seen</a>.</p></div>') + "</div>" +
        '<div class="bdr-row oh-noprint">' + (l.page > 1 ? '<button type="button" class="oh-btn small" id="bdr-prev">Previous</button>' : "") + (l.page < l.pages ? '<button type="button" class="oh-btn small" id="bdr-next">Next</button>' : "") + "</div>";
      OH.cards($("bdr-cards"), [{ label: "Species", label_ml: "ജീവജാതികൾ", value: s.species }, { label: "Records and specimens", value: s.records },
        { label: "Acknowledged contributors", value: s.contributors }, { label: "Plants", value: s.by_category.plants || 0 }, { label: "Insects", value: s.by_category.insects || 0 },
        { label: "One Health relevant", label_ml: "ഏകാരോഗ്യം", value: s.one_health || 0 }]);
      $("bdr-g").value = st.group;
      var go = function () { st.q = $("bdr-q").value.trim(); st.group = $("bdr-g").value; st.oh = $("bdr-oh").checked; st.page = 1; library(); };
      $("bdr-oh").addEventListener("change", go);
      $("bdr-go").addEventListener("click", go);
      $("bdr-q").addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
      $("bdr-g").addEventListener("change", go);
      if ($("bdr-prev")) $("bdr-prev").addEventListener("click", function () { st.page--; library(); });
      if ($("bdr-next")) $("bdr-next").addEventListener("click", function () { st.page++; library(); });
      bindCards();
    }).catch(fail);
  }

  // ------------------------------------------------------------------ one entry
  function gallery(list) {
    return list.length ? '<div class="bdr-gallery">' + list.map(function (m) {
      if (m.mime === "application/pdf") return '<figure><a class="oh-btn small" href="' + esc(U(m.url)) + '">Open document</a><figcaption>' + esc(m.caption || "") + "</figcaption></figure>";
      return '<figure><a href="' + esc(U(m.url)) + '" target="_blank" rel="noopener"><img alt="' + esc(m.caption || "") + '" loading="lazy" src="' + esc(U(m.thumb || m.url)) + '"></a><figcaption>' +
        esc(m.caption || KINDS[m.kind] || "") + (m.credit ? " · " + esc(m.credit) : "") + " · " + esc(m.licence) + "</figcaption></figure>";
    }).join("") + "</div>" : "<p class='oh-ml'>No pictures yet.</p>";
  }
  function detail(id) {
    setTab("library");
    api("/api/bdr/species/" + id).then(function (d) {
      var s = d.species, g = BDR.group(s.taxon_group), pics = d.media.slice();
      d.records.forEach(function (r) { pics = pics.concat(r.media); });
      var inArea = !area || d.records.some(function (r) { return r.area_code === area; });
      body.innerHTML = '<p class="oh-noprint"><a href="#library">Back to the library</a></p>' +
        '<div class="oh-panel"><h2 style="font-size:22px">' + esc(s.common_name_en || s.scientific_name) + (BDR.field() === "ml" && s.common_name_ml ? ' <span lang="ml">· ' + esc(s.common_name_ml) + "</span>" : "") + "</h2>" +
        '<p><span class="bdr-sci">' + esc(s.scientific_name) + "</span> " + esc(s.authority || "") + (s.family ? " · " + esc(s.family) : "") + "</p>" +
        '<p><span class="bdr-chip">' + bi(g.en, g.ml) + "</span>" + (s.iucn_status ? '<span class="bdr-chip">IUCN ' + esc(s.iucn_status) + "</span>" : "") +
        (s.origin && s.origin !== "unknown" ? '<span class="bdr-chip' + (s.origin === "invasive" ? " warn" : "") + '">' + esc(s.origin) + "</span>" : "") +
        (area ? '<span class="bdr-chip ' + (inArea ? "ok" : "warn") + '">' + (inArea ? "Recorded in " : "Not yet recorded in ") + esc(BDR.areaName(area)) + "</span>" : "") + "</p>" +
        (s.local_names ? "<p><b>Local names:</b> " + esc(s.local_names) + "</p>" : "") +
        (s.description_en ? "<p>" + esc(s.description_en) + "</p>" : "") + (BDR.field() === "ml" && s.description_ml ? '<p lang="ml">' + esc(s.description_ml) + "</p>" : "") +
        (s.uses_en ? "<p><b>Uses and local knowledge:</b> " + esc(s.uses_en) + "</p>" : "") + gallery(pics) + "</div>" +
        (s.one_health ? '<div class="oh-panel bdr-oh"><h2>One Health relevance: ' + bi(s.one_health.label_en, s.one_health.label_ml) + "</h2><p>" + esc(s.one_health.note_en) + "</p>" +
          (s.one_health.href ? '<p><a class="oh-btn small" style="display:inline-flex;align-items:center" href="' + esc(s.one_health.href) + '">Open the related One Health module (' + esc(s.one_health.code) + ")</a> <span class='oh-ml'>Staff sign-in needed</span></p>" : "") + "</div>" : "") +
        '<div class="oh-panel"><h2>Records and specimens</h2><div id="bdr-recs"></div>' + (s.sensitive ? '<p class="oh-src">Sensitive species: exact locations are not shown.</p>' : "") + "</div>" +
        '<div class="oh-grid2"><div class="oh-panel"><h2>Acknowledged contributors</h2>' + (d.contributors.length ? "<ul>" + d.contributors.map(function (c) { return "<li>" + esc(c) + "</li>"; }).join("") + "</ul>" : "<p class='oh-ml'>Entered by the observatory team.</p>") + "</div>" +
        '<div class="oh-panel"><h2>History of this entry</h2><div id="bdr-hist"></div></div></div>' +
        '<div class="oh-panel oh-noprint"><h2>Help improve this entry</h2><div class="bdr-row">' +
        '<button type="button" class="oh-btn" data-k="new_record">I saw this in my area</button><button type="button" class="oh-btn" data-k="add_media">Add a photo or scanned page</button>' +
        '<button type="button" class="oh-btn" data-k="edit_species">Suggest a correction or more information</button>' + (d.can_edit || BDR.demo() ? '<a class="oh-btn" style="display:inline-flex;align-items:center" href="' + BDR.page("/biodiversity/review#register/" + s.id) + '">' + (BDR.demo() ? "See this entry in the expert desk (demo)" : "Edit in the expert desk") + "</a>" : "") + "</div></div>";
      OH.table($("bdr-recs"), [{ key: "area_name_en", label: "Area" }, { key: "observed_on", label: "Date" }, { key: "locality", label: "Place" }, { key: "habitat", label: "Habitat" },
        { key: "basis", label: "Basis" }, { key: "accession_no", label: "Voucher" }, { key: "collector_credit", label: "Observer or collector" }, { key: "determined_by", label: "Identified by" }],
      d.records, { empty: "No records yet." });
      OH.table($("bdr-hist"), [{ key: "at", label: "When", fmt: function (v) { return esc(v.slice(0, 10)); } }, { key: "action", label: "Change" }, { key: "fields", label: "What", fmt: function (v) { return esc((v || []).join(", ")); } },
        { key: "credit", label: "Source", fmt: function (v, r) { return esc(v || (r.source === "contribution" ? "Contribution" : "Expert")); } }], d.history, { empty: "No changes recorded." });
      Array.prototype.forEach.call(body.querySelectorAll("[data-k]"), function (b) { b.addEventListener("click", function () { contribute(b.getAttribute("data-k"), s); }); });
    }).catch(fail);
  }

  // ------------------------------------------------------------------ is this in my area?
  function check() {
    setTab("check");
    if (!area) { body.innerHTML = '<div class="oh-panel"><p>First choose your area at the top of the page (your panchayat or your school).</p></div>'; return; }
    body.innerHTML = '<div class="oh-panel"><h2>Is this in my area? · ' + esc(BDR.areaName(area)) + "</h2>" +
      '<p class="bdr-note">Take or choose a photo of the insect, plant or animal. Type a name if you know one, pick the group, and compare with what is already recorded here. If you cannot find it, send it to an expert: they will identify it and, if it is new for your area, add it to the register with your name.</p>' +
      '<div class="oh-form"><label>Photo<input id="ck-file" type="file" accept="image/*" capture="environment"></label>' +
      '<label>Group<select id="ck-g">' + BDR.groupOptions(true) + "</select></label>" +
      '<label>Name, if you know one<input id="ck-q" type="search" maxlength="80" placeholder="for example: dragonfly, thumbi"></label></div>' +
      '<div class="bdr-preview" id="ck-prev"></div><p><button type="button" class="oh-btn primary" id="ck-go">Check the register</button></p><p id="ck-msg" role="status"></p></div><div id="ck-out"></div>';
    $("ck-g").value = "insects";
    $("ck-file").addEventListener("change", function (e) {
      BDR.readFile(e.target.files[0]).then(function (f) { checkPhoto = f; $("ck-prev").innerHTML = f.preview ? '<img alt="Your photo" src="' + f.preview + '">' : ""; }).catch(function (er) { $("ck-msg").textContent = er.message; });
    });
    $("ck-go").addEventListener("click", function () {
      var q = new URLSearchParams({ area: area }); if ($("ck-q").value.trim()) q.set("q", $("ck-q").value.trim()); if ($("ck-g").value) q.set("group", $("ck-g").value);
      api("/api/bdr/lookup?" + q).then(function (r) {
        var h = "";
        if (r.in_area.length) h += '<div class="oh-panel"><h2>Yes: recorded in ' + esc(r.area.name_en) + '</h2><div class="bdr-grid">' + r.in_area.map(function (c) { return BDR.card(c, '<span class="bdr-chip ok">In your area</span>'); }).join("") + "</div></div>";
        if (r.elsewhere.length) h += '<div class="oh-panel"><h2>In the register, but not yet recorded in ' + esc(r.area.name_en) + '</h2><p class="oh-ml">If you saw one of these here, open it and press "I saw this in my area".</p><div class="bdr-grid">' + r.elsewhere.map(function (c) { return BDR.card(c); }).join("") + "</div></div>";
        if (r.query && !r.in_area.length && !r.elsewhere.length) h += '<div class="oh-panel"><p>No entry matches "' + esc(r.query) + '".</p></div>';
        h += '<div class="oh-panel"><h2>Does your photo look like one of these? (' + r.gallery_total + " recorded in " + esc(r.area.name_en) + ")</h2>" +
          (r.gallery.length ? '<div class="bdr-grid">' + r.gallery.map(function (c) { return BDR.card(c); }).join("") + "</div>" : "<p class='oh-ml'>Nothing of this group is recorded here yet.</p>") + "</div>" +
          '<div class="oh-panel"><h2>Not found?</h2><p>Send your photo to an expert. You will get a code to follow what happens.</p><button type="button" class="oh-btn primary" id="ck-ask">Ask an expert to identify and add it</button></div>';
        $("ck-out").innerHTML = h;
        bindCards($("ck-out"));
        $("ck-ask").addEventListener("click", function () { contribute("identify", null, { group: $("ck-g").value, message: $("ck-q").value.trim() }); });
      }).catch(function (e) { $("ck-msg").textContent = e.message; });
    });
  }

  // ------------------------------------------------------------------ contribute
  var TITLES = { new_species: "Add a plant, animal or fungus to the register", new_record: "I saw this in my area", add_media: "Add a photo or scanned page",
    edit_species: "Suggest a correction or more information", identify: "Ask an expert to identify and add it" };
  function contribute(kind, sp, pre) {
    kind = kind || "new_species"; pre = pre || {}; files = kind === "identify" && checkPhoto ? [checkPhoto] : [];
    setTab("add");
    if (!meta.public_contributions && !meta.me.signed_in) { body.innerHTML = '<div class="oh-panel"><p>Please <a href="/">sign in</a> to contribute.</p></div>'; return; }
    var needArea = kind !== "edit_species" && kind !== "add_media";
    var who = '<h2>About you</h2><div class="oh-form">' + BDR.inp("c-name", "Your name, as it should be acknowledged (students: first name only)", "", 'maxlength="80" autocomplete="name"') +
      BDR.sel("c-kind", "You are", meta.contributor_kinds.map(function (k) { return '<option value="' + k + '">' + esc({ public: "Member of the public", student: "School or college student", teacher: "Teacher", hobbyist: "Naturalist or hobbyist", researcher: "Researcher", staff: "Observatory staff" }[k]) + "</option>"; }).join("")) +
      BDR.inp("c-aff", "School, club or organisation (optional)", "", 'maxlength="120"') + BDR.inp("c-email", "Email, only if you want the expert to contact you (optional)", "", 'type="email" maxlength="120"') +
      '<label><span><input id="c-ack" type="checkbox" checked> Show my name in the acknowledgements</span></label></div>';
    var what = "";
    if (kind === "new_species" || kind === "edit_species") what = '<h2>' + (kind === "edit_species" ? "What should change" : "What did you find?") + '</h2><div class="oh-form">' + BDR.speciesBlock("s-", kind === "edit_species" ? {} : { taxon_group: pre.group }, false) + "</div>";
    if (kind === "identify") what = '<h2>Group (if you can tell)</h2><div class="oh-form">' + BDR.sel("s-taxon_group", "Group", BDR.groupOptions(false)) + "</div>";
    var rec = needArea ? '<h2>Where and when</h2><div class="oh-form">' + BDR.sel("c-area", "Area", meta.areas.map(function (a) { return '<option value="' + esc(a.code) + '"' + (a.code === area ? " selected" : "") + ">" + esc(a.name_en) + "</option>"; }).join("")) +
      BDR.recordBlock("r-", {}, false) + '</div><p><button type="button" class="oh-btn small" id="c-loc">Use my location</button> <span id="c-locmsg" class="oh-ml"></span></p>' : "";
    body.innerHTML = '<div class="oh-panel bdr-form"><h2 style="font-size:20px">' + esc(TITLES[kind]) + "</h2>" + (sp ? '<p>About: <b>' + esc(sp.common_name_en || sp.scientific_name) + '</b> <span class="bdr-sci">' + esc(sp.scientific_name) + "</span></p>" : "") +
      (kind === "new_species" && !sp ? '<p class="bdr-note">Not sure what it is? Use <a href="#check">Is this in my area?</a> first.</p>' : "") +
      what + rec + '<h2>Pictures or scanned pages (up to 3)</h2><div class="oh-form"><label>Add a file<input id="c-file" type="file" accept="image/*,application/pdf"></label>' +
      BDR.sel("c-mkind", "What is it", Object.keys(KINDS).map(function (k) { return '<option value="' + k + '">' + esc(KINDS[k]) + "</option>"; }).join("")) +
      BDR.inp("c-cap", "Caption (optional)", "", 'maxlength="300"') + BDR.sel("c-lic", "Licence for your pictures", Object.keys(LIC).map(function (k) { return '<option value="' + k + '">' + esc(LIC[k]) + "</option>"; }).join("")) +
      '</div><div class="bdr-preview" id="c-prev"></div><h2>Message to the expert</h2><div class="oh-form">' + BDR.area("c-msg", "Anything else the expert should know (optional)", pre.message || "", 'maxlength="1000"') + "</div>" + who +
      '<p><label><input id="c-agree" type="checkbox"> I took these pictures or have permission to share them, and I agree that the observatory may publish them and this information under the licence chosen above.</label></p>' +
      '<p><button type="button" class="oh-btn primary" id="c-send"' + (BDR.demo() ? " disabled" : "") + '>Send to the expert</button></p><p id="c-out" role="status">' +
      (BDR.demo() ? "Demo register: sending is switched off. In the real register this goes to the expert's queue and you get a tracking code." : "") + "</p></div>";
    if ($("c-loc")) $("c-loc").addEventListener("click", function () { BDR.locate("r-", $("c-locmsg")); });
    $("c-kind").addEventListener("change", function () { var s = $("c-kind").value === "student"; $("c-email").disabled = s; if (s) $("c-email").value = ""; });
    function showFiles() { $("c-prev").innerHTML = files.map(function (f, i) { return (f.preview ? '<img alt="" src="' + f.preview + '">' : '<span class="bdr-chip">' + esc(f.name || "PDF") + "</span>") + '<button type="button" class="oh-btn small" data-rm="' + i + '">Remove</button>'; }).join(""); }
    $("c-prev").addEventListener("click", function (e) { var i = e.target.getAttribute && e.target.getAttribute("data-rm"); if (i != null) { files.splice(Number(i), 1); showFiles(); } });
    showFiles();
    $("c-file").addEventListener("change", function (e) {
      if (files.length >= 3) { $("c-out").textContent = "Up to 3 files."; return; }
      BDR.readFile(e.target.files[0]).then(function (f) { f.kind = f.kind === "document" ? "document" : $("c-mkind").value === "document" ? "scan" : $("c-mkind").value; f.caption = $("c-cap").value.trim() || null; files.push(f); e.target.value = ""; $("c-cap").value = ""; showFiles(); })
        .catch(function (er) { $("c-out").textContent = er.message; });
    });
    $("c-send").addEventListener("click", function () {
      var b = { kind: kind, species_id: sp ? sp.id : null, area_code: needArea ? $("c-area").value : (area || null), message: $("c-msg").value.trim() || null, agree: $("c-agree").checked,
        contributor: { name: $("c-name").value.trim() || null, kind: $("c-kind").value, affiliation: $("c-aff").value.trim() || null, email: $("c-email").value.trim() || null, acknowledge: $("c-ack").checked },
        media: files.map(function (f) { return { b64: f.b64, kind: f.kind, caption: f.caption, licence: $("c-lic").value }; }) };
      if (kind === "new_species" || kind === "edit_species") b.species = BDR.collect("s-", BDR.SP);
      if (kind === "identify") b.taxon_group = $("s-taxon_group").value || null;
      if (b.species && b.species.taxon_group) b.taxon_group = b.species.taxon_group;
      if (needArea) b.record = BDR.collect("r-", BDR.RC);
      $("c-send").disabled = true; $("c-out").textContent = "Sending...";
      api("/api/bdr/contributions", { method: "POST", body: b }).then(function (r) {
        try { var mine = JSON.parse(localStorage.getItem("bdr_mine") || "[]"); mine.unshift(r.token); localStorage.setItem("bdr_mine", JSON.stringify(mine.slice(0, 30))); } catch (e) {}
        files = []; checkPhoto = null;
        body.innerHTML = '<div class="oh-panel"><h2 style="font-size:20px">Thank you. Your contribution has reached the expert.</h2><p>Your code: <span class="bdr-big">' + esc(r.token) +
          '</span></p><p>Write this code down or keep this link to see the expert\'s answer: <a href="#track/' + esc(r.token) + '">' + esc(location.origin + "/biodiversity#track/" + r.token) + "</a></p>" +
          "<p class='oh-ml'>Nothing changes in the register until an expert has checked it.</p></div>";
      }).catch(function (e) { $("c-send").disabled = false; $("c-out").textContent = "Not sent: " + e.message; });
    });
  }

  // ------------------------------------------------------------------ acknowledgements
  function thanks() {
    setTab("thanks");
    api("/api/bdr/acknowledgements" + (area ? "?" + aq() : "")).then(function (r) {
      body.innerHTML = '<div class="oh-panel"><h2>Thank you to everyone who has added to the register' + (area ? " for " + esc(BDR.areaName(area)) : "") + '</h2><div id="ak-p"></div></div>' +
        '<div class="oh-panel"><h2>Schools and groups</h2><div id="ak-g"></div></div>';
      OH.table($("ak-p"), [{ key: "name", label: "Name" }, { key: "affiliation", label: "School or group" }, { key: "accepted", label: "Accepted contributions" }, { key: "first", label: "First" }, { key: "last", label: "Latest" }], r.people, { empty: "No accepted contributions yet." });
      OH.table($("ak-g"), [{ key: "affiliation", label: "School or group" }, { key: "accepted", label: "Accepted contributions" }], r.groups, { empty: "None yet." });
    }).catch(fail);
  }

  // ------------------------------------------------------------------ track
  var STATUS = { pending: "Waiting for an expert", needs_info: "The expert has a question for you", approved: "Accepted into the register", rejected: "Not accepted", duplicate: "Already in the register" };
  function track(token) {
    setTab("track");
    var mine = []; try { mine = JSON.parse(localStorage.getItem("bdr_mine") || "[]"); } catch (e) {}
    body.innerHTML = '<div class="oh-panel"><h2>Follow your contribution</h2><div class="oh-filters"><label>Your code<input id="tk-code" value="' + esc(token || "") + '" maxlength="24" autocapitalize="characters"></label><button type="button" class="oh-btn primary" id="tk-go">Show</button></div>' +
      (meta.demo ? '<p class="oh-ml">Demo codes to try: ' + meta.demo_tracking_codes.map(function (t) { return '<a href="#track/' + esc(t) + '">' + esc(t) + "</a>"; }).join(" · ") + "</p>" : "") +
      (mine.length ? '<p class="oh-ml">Sent from this device: ' + mine.map(function (t) { return '<a href="#track/' + esc(t) + '">' + esc(t) + "</a>"; }).join(" · ") + "</p>" : "") + '</div><div id="tk-out"></div>';
    $("tk-go").addEventListener("click", function () { location.hash = "track/" + $("tk-code").value.trim().toUpperCase(); });
    if (!token) return;
    api("/api/bdr/track/" + encodeURIComponent(token)).then(function (c) {
      var sp = c.species, h = '<div class="oh-panel"><p class="bdr-big">' + esc(STATUS[c.status] || c.status) + "</p><p>Sent " + esc(c.submitted_at.slice(0, 10)) + (c.area ? " · " + esc(c.area.name_en) : "") + "</p>" +
        (c.decision_note ? '<p class="bdr-note">' + esc(c.decision_note) + "</p>" : "") + (sp ? '<p><a href="#sp/' + sp.id + '">' + esc(sp.common_name_en || sp.scientific_name) + ' <span class="bdr-sci">' + esc(sp.scientific_name) + "</span></a></p>" : "") +
        '<div class="bdr-convo">' + c.conversation.map(function (m) { return '<p class="' + esc(m.from) + '"><b>' + (m.from === "expert" ? "Expert" : "You") + "</b> · " + esc(m.at.slice(0, 10)) + "<br>" + esc(m.text) + "</p>"; }).join("") + "</div>";
      if (c.status === "needs_info" || c.status === "pending") h += '<div class="oh-form"><label>Reply or add more detail<textarea id="tk-txt" maxlength="1000"></textarea></label><label>Add a photo (optional)<input id="tk-file" type="file" accept="image/*"></label></div><p><button type="button" class="oh-btn primary" id="tk-send">Send</button> <span id="tk-msg" role="status"></span></p>';
      h += "</div>";
      if (c.status === "approved" && c.contributor_name) {
        h += '<div class="bdr-cert"><p class="oh-ml">Certificate of contribution</p><h2>' + esc(c.contributor_name) + "</h2>" + (c.affiliation ? "<p>" + esc(c.affiliation) + "</p>" : "") +
          "<p>contributed to the Digital Biodiversity Register" + (c.area ? " of " + esc(c.area.name_en) : "") + (sp ? ": <b>" + esc(sp.common_name_en || "") + '</b> <span class="bdr-sci">' + esc(sp.scientific_name) + "</span>" : "") + "</p>" +
          "<p>Verified by " + esc(c.verified_by || "an observatory expert") + " on " + esc((c.decided_at || "").slice(0, 10)) + ". Reference " + esc(c.token) + "</p>" +
          '<p class="oh-noprint"><button type="button" class="oh-btn" id="tk-print">Print</button></p></div>';
      }
      $("tk-out").innerHTML = h;
      if ($("tk-print")) $("tk-print").addEventListener("click", function () { window.print(); });
      if ($("tk-send")) $("tk-send").addEventListener("click", function () {
        var f = $("tk-file").files[0], send = function (media) {
          return api("/api/bdr/track/" + encodeURIComponent(token) + "/reply", { method: "POST", body: { text: $("tk-txt").value.trim() || "(photo added)", media: media } }).then(function () { track(token); });
        };
        (f ? BDR.readFile(f).then(function (x) { return send([{ b64: x.b64, kind: "photo" }]); }) : send([])).catch(function (e) { $("tk-msg").textContent = "Not sent: " + e.message; });
      });
    }).catch(function (e) { $("tk-out").innerHTML = '<div class="oh-panel"><p class="oh-err">' + esc(e.message) + "</p></div>"; });
  }

  // ------------------------------------------------------------------ routing
  function route() {
    var h = location.hash.replace(/^#/, ""), parts = h.split("/");
    if (parts[0] === "sp" && parts[1]) return detail(Number(parts[1]));
    if (parts[0] === "check") return check();
    if (parts[0] === "add") return contribute("new_species");
    if (parts[0] === "thanks") return thanks();
    if (parts[0] === "track") return track(parts[1] || "");
    return library();
  }

  BDR.boot().then(function (m) {
    meta = m;
    if (BDR.field() === "ml") $("bdr-title-ml").textContent = "ഡിജിറ്റൽ ജൈവവൈവിധ്യ രജിസ്റ്റർ";
    if (!m.public_library && !m.me.signed_in) { body.innerHTML = '<div class="oh-panel"><p>Please <a href="/">sign in</a> to open the register.</p></div>'; return; }
    if (m.me.expert || m.me.manager) { $("bdr-desk").classList.remove("bdr-hide"); $("bdr-desk").href = BDR.page("/biodiversity/review"); if (m.demo) $("bdr-desk").textContent = "Expert desk (demo)"; }
    if (m.demo) {
      $("bdr-demo").hidden = false;
      $("bdr-demo").innerHTML = "<b>Demo register</b> · Sample data for panchayats, schools and funders to see how the register works. All people, schools and experts are invented; pictures are drawn illustrations. Nothing can be saved here. " +
        '<a href="' + BDR.page("/biodiversity/review") + '">Open the expert desk (demo)</a> · <a href="/biodiversity">Go to the real register</a>' +
        (BDR.field() === "ml" ? '<span class="oh-ml" lang="ml">ഡെമോ രജിസ്റ്റർ: മാതൃകാ വിവരങ്ങൾ മാത്രം. ഇവിടെ ഒന്നും സേവ് ചെയ്യില്ല.</span>' : "");
      document.title = "Demo · Digital Biodiversity Register";
    }
    $("bdr-area").innerHTML = '<option value="">All areas</option>' + m.areas.map(function (a) { return '<option value="' + esc(a.code) + '">' + esc(a.name_en) + (BDR.field() === "ml" && a.name_ml ? " · " + esc(a.name_ml) : "") + "</option>"; }).join("");
    if (!m.areas.some(function (a) { return a.code === area; })) area = m.areas.length === 1 ? m.areas[0].code : "";
    $("bdr-area").value = area;
    $("bdr-area").addEventListener("change", function () { area = $("bdr-area").value; try { localStorage.setItem("bdr_area", area); } catch (e) {} st.page = 1; route(); });
    $("bdr-tabs").addEventListener("click", function (e) { var t = e.target.getAttribute && e.target.getAttribute("data-tab"); if (t) { if (location.hash === "#" + t) route(); else location.hash = t; } });
    window.addEventListener("hashchange", route);
    route();
  }).catch(fail);
})();
