/* Biodiversity register expert desk: review contributions, edit the main register, areas and experts, history. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); }, esc = BDR.esc, api = BDR.api;
  var meta, me, body, tab = "queue", qs = { status: "open", mine: false }, experts = [];
  var STATUS = { pending: "Waiting", needs_info: "Asked contributor", approved: "Approved", rejected: "Rejected", duplicate: "Duplicate" };
  var KIND = { new_species: "New species", new_record: "Sighting in an area", edit_species: "Correction", add_media: "Pictures or scans", identify: "Please identify" };

  function head(t) { OH.headline($("rv-headline"), t, "environment"); }
  function fail(e) { body.innerHTML = '<div class="oh-panel"><p class="oh-err">' + esc(e.message) + "</p></div>"; }
  function msg(id, t) { var e = $(id); if (e) e.textContent = t; }
  function setTab(t) { tab = t; Array.prototype.forEach.call(document.querySelectorAll("#rv-tabs button"), function (b) { b.setAttribute("aria-selected", b.getAttribute("data-tab") === t ? "true" : "false"); }); }
  function areaOpts(sel, blank) { return (blank ? '<option value="">' + esc(blank) + "</option>" : "") + meta.areas.map(function (a) { return '<option value="' + esc(a.code) + '"' + (a.code === sel ? " selected" : "") + ">" + esc(a.name_en) + "</option>"; }).join(""); }
  function pics(list, withControls) {
    if (!list.length) return "<p class='oh-ml'>No pictures.</p>";
    var h = '<div class="bdr-gallery">' + list.map(function (m) {
      var img = m.mime === "application/pdf" ? '<span class="bdr-chip">PDF document</span>' : '<img alt="" data-auth-src="' + esc(m.thumb || m.url) + '">';
      var ctl = withControls && m.status === "pending" ? '<br><label><input type="checkbox" data-acc="' + m.id + '" checked> Accept</label> <select data-tgt="' + m.id + '"><option value="record">to the record</option><option value="species">to the species</option></select>' +
        '<input data-cap="' + m.id + '" value="' + esc(m.caption || "") + '" placeholder="Caption" maxlength="300">' : "";
      return "<figure>" + img + "<figcaption>" + esc(m.kind) + " · " + esc(m.status) + " · " + esc(m.licence) + (m.caption ? " · " + esc(m.caption) : "") + ctl + "</figcaption></figure>";
    }).join("") + "</div>";
    return h;
  }
  var LABEL = { scientific_name: "Scientific name", common_name_en: "Common name", common_name_ml: "Local-language name", local_names: "Other local names", taxon_group: "Group",
    description_en: "Description", uses_en: "Uses and local knowledge", observed_on: "Date seen", locality: "Place", habitat: "Habitat", lat: "Latitude", lon: "Longitude", abundance: "How many", notes: "Notes" };
  function proposed(sp, rc, message) {
    var rows = [];
    [sp, rc].forEach(function (o) { Object.keys(o || {}).forEach(function (k) { var v = o[k]; if (k === "taxon_group") v = BDR.group(v).en; rows.push("<tr><th>" + esc(LABEL[k] || k.replace(/_/g, " ")) + "</th><td>" + esc(v) + "</td></tr>"); }); });
    if (message) rows.push("<tr><th>Message</th><td>" + esc(message) + "</td></tr>");
    return rows.length ? '<table class="oh-t">' + rows.join("") + "</table>" : "<p class='oh-ml'>Only pictures, no text.</p>";
  }
  function loadImgs(root) { Array.prototype.forEach.call((root || body).querySelectorAll("img[data-auth-src]"), BDR.authImg); }

  // ------------------------------------------------------------------ queue
  function queue() {
    setTab("queue");
    api("/api/bdr/review/queue?status=" + qs.status + (qs.mine ? "&mine=1" : "")).then(function (r) {
      var c = r.counts || {};
      head((c.pending || 0) + " contribution(s) waiting, " + (c.needs_info || 0) + " waiting for the contributor's answer, " + (c.approved || 0) + " approved so far.");
      body.innerHTML = '<div class="oh-filters"><label>Show<select id="q-st"><option value="open">Open (waiting or asked)</option><option value="pending">Waiting</option><option value="needs_info">Asked contributor</option><option value="approved">Approved</option><option value="rejected">Rejected</option><option value="duplicate">Duplicate</option></select></label>' +
        '<label><span><input type="checkbox" id="q-mine"' + (qs.mine ? " checked" : "") + "> Assigned to me</span></label></div><div class=\"oh-panel\" id=\"q-t\"></div><div id=\"q-one\"></div>";
      $("q-st").value = qs.status;
      $("q-st").addEventListener("change", function () { qs.status = $("q-st").value; queue(); });
      $("q-mine").addEventListener("change", function () { qs.mine = $("q-mine").checked; queue(); });
      OH.table($("q-t"), [{ key: "id", label: "No.", fmt: function (v) { return '<a href="#queue/' + v + '">' + v + "</a>"; } }, { key: "submitted_at", label: "Sent" }, { key: "kind", label: "Type", fmt: function (v) { return esc(KIND[v] || v); } },
        { key: "title", label: "What", fmt: function (v, r) { return '<a href="#queue/' + r.id + '">' + esc(v) + "</a>"; } }, { key: "taxon_group", label: "Group", fmt: function (v) { return esc(v ? BDR.group(v).en : "?"); } },
        { key: "area_code", label: "Area" }, { key: "credit", label: "From" }, { key: "media", label: "Files" }, { key: "status", label: "Status", fmt: function (v) { return esc(STATUS[v] || v); } },
        { key: "assigned_to", label: "Expert" }, { key: "can_decide", label: "", fmt: function (v) { return v ? "" : '<span class="bdr-chip warn">outside your groups</span>'; } }], r.rows, { empty: "Nothing to review. Thank you!" });
    }).catch(fail);
  }

  function one(id) {
    setTab("queue");
    api("/api/bdr/review/contributions/" + id).then(function (c) {
      var pl = c.payload, sp = pl.species || {}, rc = pl.record || {}, open = c.status === "pending" || c.status === "needs_info";
      var target = c.target, isNewish = ["new_species", "identify", "new_record"].indexOf(c.kind) >= 0;
      var preSp = c.kind === "edit_species" && target ? Object.assign({}, target, sp) : sp;
      head("Contribution " + c.id + ": " + (KIND[c.kind] || c.kind) + " · " + (STATUS[c.status] || c.status));
      var h = '<p><a href="#queue">Back to the list</a></p><div class="oh-grid2"><div class="oh-panel"><h2>From</h2><p><b>' + esc(c.contributor_name || "No name given") + "</b> · " + esc(c.contributor_kind) +
        (c.affiliation ? " · " + esc(c.affiliation) : "") + "<br>Acknowledge: " + (c.acknowledge ? "yes" : "no") + (c.contact_email ? "<br>Email: " + esc(c.contact_email) : "") + (c.username ? "<br>Signed in as " + esc(c.username) + " (" + esc(c.user_role) + ")" : "") +
        "<br>Area: " + esc(c.area_code ? BDR.areaName(c.area_code) : "-") + " · Sent " + esc(c.submitted_at) + "</p>" +
        '<div class="bdr-convo">' + c.conversation.map(function (m) { return '<p class="' + esc(m.from) + '"><b>' + esc(m.from) + "</b> · " + esc(m.at) + "<br>" + esc(m.text) + "</p>"; }).join("") + "</div>" +
        "<p>Assigned to: <b>" + esc(c.assigned_to || "nobody yet") + '</b> <button type="button" class="oh-btn small" id="d-claim">Take this</button>' +
        (meta.me.manager ? ' <select id="d-who"><option value="">Assign to...</option>' + experts.map(function (e) { return '<option value="' + esc(e.username) + '">' + esc(e.full_name || e.username) + "</option>"; }).join("") + "</select>" : "") + "</p></div>" +
        '<div class="oh-panel"><h2>Pictures and documents</h2>' + pics(c.media, open && c.can_decide) + "</div></div>" +
        (target ? '<div class="oh-panel"><h2>About the register entry</h2><p><a href="' + BDR.page("/biodiversity") + '#sp/' + target.id + '" target="_blank" rel="noopener">' + esc(target.common_name_en || "") + ' <span class="bdr-sci">' + esc(target.scientific_name) + "</span></a> (entry " + target.id + ", version " + target.version + ")</p></div>" : "") +
        '<div class="oh-panel"><h2>What the contributor proposed</h2>' + proposed(sp, rc, pl.message) + "</div>";
      if (open && c.can_decide) {
        h += '<div class="oh-panel bdr-form"><h2>Your decision</h2>';
        if (isNewish) {
          h += '<p><label><input type="radio" name="d-mode" value="new" checked> Create a new register entry</label> <label><input type="radio" name="d-mode" value="link"> It is an existing entry</label></p>' +
            '<div id="d-link" class="bdr-hide"><div class="oh-filters"><label>Find the entry<input id="d-find" type="search"></label><button type="button" class="oh-btn small" id="d-findgo">Search</button><label>Entry number<input id="d-sid" type="number"></label></div><div id="d-found" class="bdr-grid"></div></div>';
        }
        h += '<div id="d-new"><h2>Register entry (edit before approving)</h2><div class="oh-form">' + BDR.speciesBlock("ds-", preSp, true) + "</div></div>";
        if (isNewish && c.area_code) h += '<h2>Record in ' + esc(BDR.areaName(c.area_code)) + '</h2><p><label><input type="checkbox" id="d-addrec" checked> Add this record to the register</label></p><div class="oh-form">' + BDR.recordBlock("dr-", Object.assign({ basis: c.media.length ? "photo" : "observation" }, rc), true) + "</div>";
        h += '<h2>Messages</h2><div class="oh-form">' + BDR.area("d-note", "Message to the contributor (they see this)", "", 'maxlength="1000"') + BDR.area("d-int", "Note for experts only", c.internal_note || "", 'maxlength="1000"') + "</div>" +
          '<p class="bdr-row"><button type="button" class="oh-btn primary" data-act="approve">Approve into the register</button><button type="button" class="oh-btn" data-act="needs_info">Ask the contributor</button>' +
          '<button type="button" class="oh-btn" data-act="reject">Not accepted</button><span><button type="button" class="oh-btn" data-act="duplicate">Duplicate of entry</button> <input id="d-dup" type="number" style="width:90px" placeholder="No."></span></p><p id="d-msg" role="status"></p>';
        if (c.suggestions.length) h += '<h2>Similar entries already in the register</h2><div class="bdr-grid">' + c.suggestions.map(function (x) { return BDR.card(x, '<span class="bdr-chip">No. ' + x.id + "</span>"); }).join("") + "</div>";
        h += "</div>";
      } else if (c.result_species_id) {
        h += '<div class="oh-panel"><p>Result: <a href="' + BDR.page("/biodiversity") + '#sp/' + c.result_species_id + '" target="_blank" rel="noopener">entry ' + c.result_species_id + "</a>" + (c.decision_note ? " · " + esc(c.decision_note) : "") + "</p></div>";
      }
      h += '<div class="oh-panel"><h2>History of this contribution</h2><div id="d-hist"></div></div>';
      body.innerHTML = h;
      loadImgs();
      OH.table($("d-hist"), [{ key: "at", label: "When" }, { key: "action", label: "Action" }, { key: "by_user", label: "By" }, { key: "reason", label: "Note" }], c.history);
      $("d-claim").addEventListener("click", function () { api("/api/bdr/review/contributions/" + id + "/claim", { method: "POST", body: {} }).then(function () { one(id); }).catch(function (e) { alertMsg(e); }); });
      if ($("d-who")) $("d-who").addEventListener("change", function () { if ($("d-who").value) api("/api/bdr/review/contributions/" + id + "/claim", { method: "POST", body: { username: $("d-who").value } }).then(function () { one(id); }).catch(alertMsg); });
      function alertMsg(e) { msg("d-msg", e.message); }
      Array.prototype.forEach.call(document.querySelectorAll("input[name=d-mode]"), function (r) {
        r.addEventListener("change", function () { var link = document.querySelector("input[name=d-mode]:checked").value === "link"; $("d-link").classList.toggle("bdr-hide", !link); $("d-new").classList.toggle("bdr-hide", link); });
      });
      if ($("d-findgo")) $("d-findgo").addEventListener("click", function () {
        api("/api/bdr/species?q=" + encodeURIComponent($("d-find").value.trim())).then(function (r) {
          $("d-found").innerHTML = r.rows.map(function (x) { return BDR.card(x, '<span class="bdr-chip">No. ' + x.id + "</span>"); }).join("") || "<p>No match.</p>";
          Array.prototype.forEach.call($("d-found").querySelectorAll("[data-sp]"), function (b) { b.addEventListener("click", function () { $("d-sid").value = b.getAttribute("data-sp"); }); });
        });
      });
      Array.prototype.forEach.call(document.querySelectorAll("[data-act]"), function (b) {
        b.addEventListener("click", function () {
          var act = b.getAttribute("data-act"), mode = document.querySelector("input[name=d-mode]:checked");
          var d = { action: act, note: $("d-note").value.trim() || null, internal_note: $("d-int").value.trim() || null, media: [] };
          if (act === "duplicate") d.duplicate_of = Number($("d-dup").value) || null;
          if (act === "approve") {
            if (mode && mode.value === "link") { d.species_id = Number($("d-sid").value) || null; if (!d.species_id) return msg("d-msg", "Choose the existing entry first."); }
            else d.species = BDR.collect("ds-", BDR.SP);
            if (c.kind === "edit_species" || c.kind === "add_media") d.species_id = c.species_id;
            if ($("d-addrec")) { d.add_record = $("d-addrec").checked; d.record = BDR.collect("dr-", BDR.RC); } else d.add_record = false;
            Array.prototype.forEach.call(document.querySelectorAll("[data-acc]"), function (x) {
              var mid = x.getAttribute("data-acc");
              d.media.push({ id: Number(mid), accept: x.checked, target: document.querySelector('[data-tgt="' + mid + '"]').value, caption: document.querySelector('[data-cap="' + mid + '"]').value });
            });
          }
          msg("d-msg", "Saving...");
          api("/api/bdr/review/contributions/" + id + "/decide", { method: "POST", body: d }).then(function (r) {
            msg("d-msg", "Done: " + (STATUS[r.status] || r.status) + "."); setTimeout(function () { location.hash = "queue"; }, 700);
          }).catch(alertMsg);
        });
      });
    }).catch(fail);
  }

  // ------------------------------------------------------------------ main register
  function register(id) {
    setTab("register");
    if (id) return entry(id);
    head("The main register. Search, open an entry to edit it, add records and scanned sheets.");
    body.innerHTML = '<div class="oh-filters"><label>Search<input id="g-q" type="search"></label><label>Group<select id="g-g">' + BDR.groupOptions(true) + '</select></label><label>Area<select id="g-a">' + areaOpts("", "All areas") +
      '</select></label><label><span><input type="checkbox" id="g-r"> Include retired</span></label><button type="button" class="oh-btn primary" id="g-go">Search</button><button type="button" class="oh-btn" id="g-dwc">Darwin Core CSV</button></div><div class="oh-panel" id="g-t"></div><p id="g-msg"></p>';
    function load() {
      var q = new URLSearchParams(); if ($("g-q").value.trim()) q.set("q", $("g-q").value.trim()); if ($("g-g").value) q.set("group", $("g-g").value); if ($("g-a").value) q.set("area", $("g-a").value); if ($("g-r").checked) q.set("retired", "1");
      api("/api/bdr/species?" + q).then(function (r) {
        OH.table($("g-t"), [{ key: "id", label: "No.", fmt: function (v) { return '<a href="#register/' + v + '">' + v + "</a>"; } }, { key: "scientific_name", label: "Scientific name", fmt: function (v, x) { return '<a href="#register/' + x.id + '" class="bdr-sci">' + esc(v) + "</a>"; } },
          { key: "common_name_en", label: "Common name" }, { key: "common_name_ml", label: "Local name" }, { key: "group_en", label: "Group" }, { key: "areas", label: "Areas", fmt: function (v) { return esc((v || []).join(", ")); } },
          { key: "media_count", label: "Files" }, { key: "status", label: "Status" }, { key: "version", label: "Version" }], r.rows, { empty: "No entries.", csv: "biodiversity_register.csv" });
      }).catch(function (e) { msg("g-msg", e.message); });
    }
    $("g-go").addEventListener("click", load);
    $("g-dwc").addEventListener("click", function () {
      fetch(BDR.u("/api/bdr/darwincore.csv"), { headers: { Authorization: "Bearer " + sessionStorage.getItem("obs_token") } }).then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.blob(); })
        .then(function (b) { var a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "biodiversity_register_darwincore.csv"; a.click(); }).catch(function (e) { msg("g-msg", e.message); });
    });
    load();
  }

  function entry(id) {
    Promise.all([api("/api/bdr/species/" + id), api("/api/bdr/audit?entity=species&entity_id=" + id)]).then(function (r) {
      var d = r[0], s = d.species;
      head("Entry " + s.id + ": " + s.scientific_name + " (version " + s.version + ", " + s.status + ")");
      var recs = d.records.map(function (x) {
        return '<details class="oh-panel"><summary>Record ' + x.id + " · " + esc(x.area_name_en) + " · " + esc(x.observed_on || "no date") + " · " + esc(x.basis) + " · " + esc(x.status) + "</summary>" + pics(x.media, false) +
          '<div class="oh-form">' + BDR.recordBlock("rr" + x.id + "-", x, true) + BDR.inp("rr" + x.id + "-reason", "Reason for the change (required)", "", 'maxlength="300"') + "</div>" +
          '<p class="bdr-row"><button type="button" class="oh-btn primary" data-rsave="' + x.id + '" data-v="' + x.version + '">Save record</button>' + (x.status === "active" ? '<button type="button" class="oh-btn" data-rret="' + x.id + '">Retire record</button>' : "") + '</p><p id="rr' + x.id + '-msg"></p></details>';
      }).join("");
      body.innerHTML = '<p><a href="#register">Back to the register</a> · <a href="' + BDR.page("/biodiversity") + '#sp/' + s.id + '" target="_blank" rel="noopener">Public view</a></p>' +
        '<div class="oh-panel bdr-form"><h2>Entry</h2>' + pics(d.media, false) + '<div class="oh-form">' + BDR.speciesBlock("e-", s, true) + BDR.inp("e-reason", "Reason for the change (required)", "", 'maxlength="300"') +
        '</div><p><button type="button" class="oh-btn primary" id="e-save">Save entry</button> <span id="e-msg" role="status"></span></p></div>' +
        '<h2>Records and specimens</h2>' + (recs || "<p class='oh-ml'>No records.</p>") +
        '<div class="oh-panel bdr-form"><h2>Add a record</h2><div class="oh-form">' + BDR.sel("n-area", "Area", areaOpts("")) + BDR.recordBlock("n-", {}, true) + BDR.inp("n-reason", "Source or reason", "", 'maxlength="300"') +
        '</div><p><button type="button" class="oh-btn primary" id="n-save">Add record</button> <span id="n-msg"></span></p></div>' +
        '<div class="oh-panel bdr-form"><h2>Add pictures, scanned pages or herbarium sheets</h2><div class="oh-form">' +
        BDR.sel("m-owner", "Attach to", '<option value="species:' + s.id + '">The entry</option>' + d.records.map(function (x) { return '<option value="record:' + x.id + '">Record ' + x.id + " (" + esc(x.area_name_en) + ")</option>"; }).join("")) +
        BDR.sel("m-kind", "Kind", BDR.opts(meta.media_kinds, "herbarium_sheet")) + BDR.inp("m-cap", "Caption", "", 'maxlength="300"') + BDR.inp("m-credit", "Credit", "", 'maxlength="160"') +
        BDR.sel("m-lic", "Licence", BDR.opts(meta.licences, "CC-BY-4.0")) + '<label>File (picture or PDF)<input id="m-file" type="file" accept="image/*,application/pdf" multiple></label></div><p><button type="button" class="oh-btn primary" id="m-save">Upload</button> <span id="m-msg"></span></p>' +
        (d.media.length ? '<h2>Remove a file</h2><div class="oh-filters">' + BDR.sel("x-id", "File", d.media.map(function (m) { return '<option value="' + m.id + '">' + m.id + " " + esc(m.kind) + " " + esc(m.caption || "") + "</option>"; }).join("")) + BDR.inp("x-reason", "Reason", "", 'maxlength="300"') + '<button type="button" class="oh-btn" id="x-go">Remove</button></div>' : "") + "</div>" +
        (s.status === "active" ? '<div class="oh-panel"><h2>Retire this entry</h2><div class="oh-filters">' + BDR.inp("t-into", "Merge into entry No. (for synonyms, optional)", "", 'type="number"') + BDR.inp("t-reason", "Reason", "", 'maxlength="300"') + '<button type="button" class="oh-btn" id="t-go">Retire</button></div><p id="t-msg"></p></div>' : "") +
        '<div class="oh-panel"><h2>Full change history</h2><div id="e-hist"></div></div>';
      loadImgs();
      OH.table($("e-hist"), [{ key: "at", label: "When" }, { key: "entity", label: "What" }, { key: "action", label: "Action" }, { key: "changes", label: "Changes", fmt: function (v) { return esc(Object.keys(v).map(function (k) { return k + ": " + JSON.stringify(v[k][0]) + " → " + JSON.stringify(v[k][1]); }).join("; ")); } },
        { key: "by_user", label: "By" }, { key: "source", label: "Source" }, { key: "credit", label: "Contributor" }, { key: "contribution_id", label: "Contribution", fmt: function (v) { return v ? '<a href="#queue/' + v + '">' + v + "</a>" : ""; } }, { key: "reason", label: "Reason" }], r[1].rows, { csv: "entry_" + s.id + "_history.csv" });
      $("e-save").addEventListener("click", function () {
        var f = BDR.collect("e-", BDR.SP, true); if (!f.taxon_group) delete f.taxon_group; if (!f.scientific_name) delete f.scientific_name;
        api("/api/bdr/register/species/" + s.id, { method: "PATCH", body: { species: f, reason: $("e-reason").value.trim(), version: s.version } })
          .then(function (x) { msg("e-msg", x.changed.length ? "Saved: " + x.changed.join(", ") : "Nothing changed."); entry(id); }).catch(function (e) { msg("e-msg", e.message); });
      });
      Array.prototype.forEach.call(body.querySelectorAll("[data-rsave]"), function (b) {
        b.addEventListener("click", function () {
          var rid = b.getAttribute("data-rsave"), p = "rr" + rid + "-";
          api("/api/bdr/register/records/" + rid, { method: "PATCH", body: { record: BDR.collect(p, BDR.RC, true), reason: $(p + "reason").value.trim(), version: Number(b.getAttribute("data-v")) } })
            .then(function () { entry(id); }).catch(function (e) { msg(p + "msg", e.message); });
        });
      });
      Array.prototype.forEach.call(body.querySelectorAll("[data-rret]"), function (b) {
        b.addEventListener("click", function () {
          var rid = b.getAttribute("data-rret"), p = "rr" + rid + "-";
          api("/api/bdr/register/records/" + rid + "/retire", { method: "POST", body: { reason: $(p + "reason").value.trim() } }).then(function () { entry(id); }).catch(function (e) { msg(p + "msg", e.message); });
        });
      });
      $("n-save").addEventListener("click", function () {
        api("/api/bdr/register/records", { method: "POST", body: { species_id: s.id, area_code: $("n-area").value, record: BDR.collect("n-", BDR.RC), reason: $("n-reason").value.trim() || null } })
          .then(function () { entry(id); }).catch(function (e) { msg("n-msg", e.message); });
      });
      $("m-save").addEventListener("click", function () {
        var fl = Array.prototype.slice.call($("m-file").files), own = $("m-owner").value.split(":");
        if (!fl.length) return msg("m-msg", "Choose a file.");
        var chain = Promise.resolve(), n = 0;
        fl.forEach(function (f) {
          chain = chain.then(function () { return BDR.readFile(f); }).then(function (x) {
            msg("m-msg", "Uploading " + (++n) + " of " + fl.length + "...");
            return api("/api/bdr/register/media", { method: "POST", body: { owner_type: own[0], owner_id: Number(own[1]), b64: x.b64, kind: x.kind === "document" ? "document" : $("m-kind").value,
              caption: $("m-cap").value.trim() || null, credit: $("m-credit").value.trim() || null, licence: $("m-lic").value } });
          });
        });
        chain.then(function () { entry(id); }).catch(function (e) { msg("m-msg", e.message); });
      });
      if ($("x-go")) $("x-go").addEventListener("click", function () {
        api("/api/bdr/register/media/" + $("x-id").value, { method: "DELETE", body: { reason: $("x-reason").value.trim() } }).then(function () { entry(id); }).catch(function (e) { msg("m-msg", e.message); });
      });
      if ($("t-go")) $("t-go").addEventListener("click", function () {
        api("/api/bdr/register/species/" + s.id + "/retire", { method: "POST", body: { reason: $("t-reason").value.trim(), merged_into: Number($("t-into").value) || null } })
          .then(function () { entry(id); }).catch(function (e) { msg("t-msg", e.message); });
      });
    }).catch(fail);
  }

  // ------------------------------------------------------------------ add an entry directly
  function addNew() {
    setTab("new");
    head("Add an entry directly (for experts digitising surveys, herbarium collections or literature).");
    body.innerHTML = '<div class="oh-panel bdr-form"><div class="oh-form">' + BDR.speciesBlock("a-", {}, true) + '</div><h2>First record (optional)</h2><div class="oh-form">' + BDR.sel("a-area", "Area", areaOpts("", "No record now")) +
      BDR.recordBlock("ar-", {}, true) + BDR.inp("a-reason", "Source (survey, herbarium, publication)", "", 'maxlength="300"') + '</div><p><button type="button" class="oh-btn primary" id="a-save">Add to the register</button> <span id="a-msg"></span></p></div>';
    $("a-save").addEventListener("click", function () {
      api("/api/bdr/register/species", { method: "POST", body: { species: BDR.collect("a-", BDR.SP), area_code: $("a-area").value || null, record: BDR.collect("ar-", BDR.RC), reason: $("a-reason").value.trim() || null } })
        .then(function (r) { location.hash = "register/" + r.species_id; }).catch(function (e) { msg("a-msg", e.message); });
    });
  }

  // ------------------------------------------------------------------ areas and experts
  function setup() {
    setTab("setup");
    Promise.all([api("/api/bdr/areas"), api("/api/bdr/experts")]).then(function (r) {
      experts = r[1].rows;
      head(r[0].rows.length + " area(s) and " + experts.filter(function (e) { return e.active; }).length + " active expert(s).");
      var mg = meta.me.manager;
      body.innerHTML = '<div class="oh-grid2"><div class="oh-panel"><h2>Areas (panchayats, wards, schools, wetlands)</h2><div id="s-a"></div>' + (mg ? '<h2>Add or change an area</h2><div class="oh-form">' +
        BDR.inp("ar-code", "Code (letters, digits, -)", "", 'maxlength="24"') + BDR.inp("ar-en", "Name", "", 'maxlength="120"') + BDR.inp("ar-ml", "Local-language name", "", 'maxlength="200"') +
        BDR.sel("ar-kind", "Kind", BDR.opts(meta.area_kinds, "school")) + BDR.sel("ar-parent", "Inside", areaOpts("", "None")) + BDR.inp("ar-notes", "Notes", "", 'maxlength="300"') +
        '</div><p><button type="button" class="oh-btn primary" id="ar-save">Save area</button> <span id="ar-msg"></span></p>' : "") + "</div>" +
        '<div class="oh-panel"><h2>Experts who validate contributions</h2><div id="s-e"></div>' + (mg ? '<h2>Assign an expert</h2><p class="oh-ml">The person needs an account first (role scientist suits most experts). Groups and areas: space-separated keys, or * for all.</p><div class="oh-form">' +
        BDR.inp("ex-user", "Username", "", 'maxlength="60"') + BDR.inp("ex-title", "Shown publicly as (e.g. Dr A. B., botanist)", "", 'maxlength="160"') + BDR.inp("ex-groups", "Groups", "*", 'maxlength="300"') +
        BDR.inp("ex-areas", "Areas", "*", 'maxlength="300"') + BDR.sel("ex-active", "Active", '<option value="1">Yes</option><option value="0">No</option>') +
        '</div><p class="oh-ml">Group keys: ' + esc(meta.groups.map(function (g) { return g.key; }).join(" ")) + '</p><p><button type="button" class="oh-btn primary" id="ex-save">Save expert</button> <span id="ex-msg"></span></p>' : "") + "</div></div>";
      OH.table($("s-a"), [{ key: "code", label: "Code" }, { key: "name_en", label: "Name" }, { key: "name_ml", label: "Local name" }, { key: "kind", label: "Kind" }, { key: "parent_code", label: "Inside" }, { key: "active", label: "Active", fmt: function (v) { return v ? "yes" : "no"; } }], r[0].rows);
      OH.table($("s-e"), [{ key: "username", label: "Username" }, { key: "full_name", label: "Name" }, { key: "display_title", label: "Shown as" }, { key: "groups", label: "Groups" }, { key: "areas", label: "Areas" }, { key: "active", label: "Active", fmt: function (v) { return v ? "yes" : "no"; } }], experts, { empty: "No experts assigned yet." });
      if (!mg) return;
      $("ar-save").addEventListener("click", function () {
        api("/api/bdr/areas", { method: "POST", body: { code: $("ar-code").value.trim(), name_en: $("ar-en").value.trim(), name_ml: $("ar-ml").value.trim() || null, kind: $("ar-kind").value, parent_code: $("ar-parent").value || null, notes: $("ar-notes").value.trim() || null } })
          .then(function () { return BDR.boot(); }).then(function (m) { meta = m; setup(); }).catch(function (e) { msg("ar-msg", e.message); });
      });
      $("ex-save").addEventListener("click", function () {
        api("/api/bdr/experts", { method: "POST", body: { username: $("ex-user").value.trim(), display_title: $("ex-title").value.trim() || null, groups: $("ex-groups").value.trim() || "*", areas: $("ex-areas").value.trim() || "*", active: $("ex-active").value === "1" } })
          .then(function () { setup(); }).catch(function (e) { msg("ex-msg", e.message); });
      });
    }).catch(fail);
  }

  // ------------------------------------------------------------------ history
  function audit() {
    setTab("audit");
    head("Every change to the register, newest first.");
    body.innerHTML = '<div class="oh-filters"><label>What<select id="h-e"><option value="">Everything</option><option>species</option><option>record</option><option>media</option><option>contribution</option><option>area</option><option>expert</option></select></label>' +
      '<label>Number<input id="h-id" type="number"></label><label>Contribution<input id="h-c" type="number"></label><button type="button" class="oh-btn primary" id="h-go">Show</button></div><div class="oh-panel" id="h-t"></div>';
    function load() {
      var q = new URLSearchParams({ limit: "500" }); if ($("h-e").value) q.set("entity", $("h-e").value); if ($("h-id").value) q.set("entity_id", $("h-id").value); if ($("h-c").value) q.set("contribution_id", $("h-c").value);
      api("/api/bdr/audit?" + q).then(function (r) {
        OH.table($("h-t"), [{ key: "at", label: "When" }, { key: "entity", label: "What" }, { key: "entity_id", label: "No." }, { key: "action", label: "Action" },
          { key: "changes", label: "Changes", fmt: function (v) { return esc(Object.keys(v).map(function (k) { return k + ": " + JSON.stringify(v[k][0]) + " → " + JSON.stringify(v[k][1]); }).join("; ").slice(0, 400)); } },
          { key: "by_user", label: "By" }, { key: "by_role", label: "Role" }, { key: "source", label: "Source" }, { key: "credit", label: "Contributor" }, { key: "contribution_id", label: "Contribution" }, { key: "reason", label: "Reason" }], r.rows, { csv: "biodiversity_register_history.csv" });
      }).catch(fail);
    }
    $("h-go").addEventListener("click", load);
    load();
  }

  function route() {
    var p = location.hash.replace(/^#/, "").split("/");
    if (p[0] === "queue" && p[1]) return one(Number(p[1]));
    if (p[0] === "register") return register(p[1] ? Number(p[1]) : null);
    if (p[0] === "new") return addNew();
    if (p[0] === "setup") return setup();
    if (p[0] === "audit") return audit();
    return queue();
  }

  function start(u) {
    me = u; body = $("rv-body");
    if (BDR.demo()) $("rv-public").href = "/biodiversity?demo=1";
    BDR.boot().then(function (m) {
      meta = m;
      if (!m.me.expert && !m.me.manager) { head("This desk is for assigned experts. Ask the observatory coordinator to assign you."); body.innerHTML = ""; return; }
      return api("/api/bdr/experts").then(function (r) { experts = r.rows; }).catch(function () {}).then(function () {
        $("rv-tabs").addEventListener("click", function (e) { var t = e.target.getAttribute && e.target.getAttribute("data-tab"); if (t) { if (location.hash === "#" + t) route(); else location.hash = t; } });
        window.addEventListener("hashchange", route);
        route();
      });
    }).catch(fail);
  }
  if (BDR.demo()) {
    /* Demo expert desk: no account needed, read-only. Everything is sample data. */
    document.body.classList.add("oh");
    var top = document.createElement("header"); top.className = "bdr-top";
    top.innerHTML = '<h1>Biodiversity register: expert desk (demo)</h1><span><a href="/biodiversity?demo=1">Demo library</a></span>';
    var root = $("oh-root"); root.parentNode.insertBefore(top, root);
    var ban = document.createElement("div"); ban.className = "bdr-demo"; ban.setAttribute("role", "note");
    ban.innerHTML = "<b>Demo expert desk</b> · This is how an assigned expert reviews contributions, edits the register and sees the full change history. Sample data only: approving, editing and uploading are switched off here, and those buttons will say so.";
    root.insertBefore(ban, root.firstChild);
    start({ username: "demo.viewer", role: "admin" });
  } else {
    OH.boot({ title: "Biodiversity register: expert desk", title_ml: "ജൈവവൈവിധ്യ രജിസ്റ്റർ: വിദഗ്ധ ഡെസ്ക്", pillar: "environment", filters: false, onReady: start });
  }
})();
