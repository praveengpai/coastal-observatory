/* Scale-up page (X15 and Wave 2 rollout). Uses the shared OH kit; no inline script. */
(function () {
  "use strict";
  var S = null;

  function pct(v) { return v == null ? "n/a" : v + "%"; }
  function prog(p) { return p.target ? OH.esc(p.actual == null ? "<5" : p.actual) + " / " + OH.esc(p.target) + " (" + pct(p.pct) + ")" : OH.esc(p.actual == null ? "<5" : p.actual); }
  function stageLabel(k) { var l = (S.stage_labels || {})[k]; return l ? OH.t(l[0], l[1]) : k; }

  function renderChecklist() {
    var code = document.getElementById("unit").value, items = (S.checklists || {})[code] || [];
    var el = document.getElementById("checklist");
    el.innerHTML = '<ul class="oh-list">' + items.map(function (i) {
      return "<li><label><input type=\"checkbox\" data-item=\"" + OH.esc(i.item) + "\"" + (i.done ? " checked" : "") + (S.can_edit ? "" : " disabled") + "> " +
        OH.bi(i.en, i.ml) + "</label>" + (i.done_by ? ' <span class="oh-src">' + OH.esc(i.done_by + " " + String(i.done_at || "").slice(0, 10)) + "</span>" : "") + "</li>";
    }).join("") + "</ul>";
    Array.prototype.forEach.call(el.querySelectorAll("input[data-item]"), function (cb) {
      cb.addEventListener("change", function () {
        OH.api("/api/w2/scale/units/" + encodeURIComponent(code) + "/checklist/" + cb.getAttribute("data-item"), { method: "PUT", body: { done: cb.checked } })
          .then(load).catch(function (e) { alert("Could not save: " + e.message); cb.checked = !cb.checked; });
      });
    });
  }

  function render() {
    OH.headline(document.getElementById("headline"), OH.t(S.headline, S.headline_ml), "onehealth");
    document.getElementById("tbc").hidden = !S.placeholder;
    var live = S.units.filter(function (u) { return u.stage === "modules_live"; }).length;
    var wait = S.handoffs.filter(function (h) { return h.status === "draft" || h.status === "ready"; }).length;
    OH.cards(document.getElementById("cards"), [
      { label: "Units live", label_ml: "പ്രവർത്തനത്തിലുള്ള യൂണിറ്റുകൾ", value: live, sub: "of " + S.units.length },
      { label: "Behind plan", label_ml: "പദ്ധതിയെക്കാൾ പിന്നിൽ", value: S.units.filter(function (u) { return u.overdue; }).length },
      { label: "Hand-offs waiting", label_ml: "കൈമാറ്റം കാത്തിരിക്കുന്നു", value: wait },
      { label: "NIO move steps done", label_ml: "NIO മാറ്റം പൂർത്തിയായ ഘട്ടങ്ങൾ", value: S.nio.counts.done, sub: "of " + S.nio.steps.length }
    ]);
    OH.table(document.getElementById("board"), [
      { key: "name", label: "Unit", fmt: function (v, r) { return OH.bi(v, r.name_ml) + (r.placeholder ? ' <span class="oh-badge tbc">To be confirmed</span>' : ""); } },
      { key: "stage", label: "Stage", fmt: function (v, r) { return OH.esc(stageLabel(v)) + " (" + (r.stage_index + 1) + "/" + r.stages_total + ")" + (r.overdue ? " " + OH.risk("watch") : ""); } },
      { key: "planned_date", label: "Planned" },
      { key: "progress", label: "Households", fmt: function (p) { return prog(p.households); } },
      { key: "progress", label: "Wards", fmt: function (p) { return prog(p.wards); } },
      { key: "progress", label: "ASHAs", fmt: function (p) { return prog(p.ashas); } },
      { key: "progress", label: "Sentinel facilities", fmt: function (p) { return prog(p.sentinel_facilities); } },
      { key: "progress", label: "Sampling sites", fmt: function (p) { return prog(p.sampling_sites); } },
      { key: "readiness", label: "Readiness", fmt: function (v) { return OH.esc(v.done + "/" + v.total); } },
      { key: "modules_live", label: "Modules live", fmt: function (v) { return OH.esc((v || []).join(", ") || "none"); } }
    ], S.units, { csv: "rollout_board.csv", empty: "No rollout units yet." });
    OH.table(document.getElementById("coverage"), [
      { key: "name", label: "District", fmt: function (v, r) { return OH.bi(v, r.name_ml); } },
      { key: "stage", label: "Stage", fmt: function (v) { return OH.esc(stageLabel(v)); } },
      { key: "pct_wards_enrolled", label: "% wards with enrolled households", fmt: function (v, r) { return OH.esc(pct(v) + " (" + r.wards_with_enrolled + "/" + r.wards + ")"); } },
      { key: "pct_households_sampled", label: "% households with water sample", fmt: function (v) { return OH.esc(pct(v)); } },
      { key: "modules_active", label: "Modules active", fmt: function (v) { return OH.esc((v || []).join(", ") || "none"); } }
    ], S.coverage, { csv: "coverage_by_district.csv", empty: "No district units yet." });
    var sel = document.getElementById("unit"), prev = sel.value;
    sel.innerHTML = S.units.map(function (u) { return '<option value="' + OH.esc(u.code) + '">' + OH.esc(u.name) + "</option>"; }).join("");
    if (prev) sel.value = prev;
    renderChecklist();
    OH.table(document.getElementById("clusters"), [
      { key: "code", label: "Code" }, { key: "name", label: "Name", fmt: function (v, r) { return OH.bi(v, r.name_ml); } },
      { key: "kind", label: "Type" }, { key: "lsgi_no", label: "LSGI no" },
      { key: "division_nos", label: "Divisions", fmt: function (v) { return OH.esc((v || []).join(", ")); } },
      { key: "wards_resolved", label: "Divisions found" }, { key: "households_est", label: "Households (est.)" },
      { key: "enrolled", label: "Enrolled", fmt: function (v) { return OH.esc(v == null ? "<5" : v); } }
    ], S.clusters, { csv: "kochi_clusters.csv", empty: "No clusters yet." });
    document.getElementById("hubnote").textContent = "Project Hub export is " + (S.hub.enabled ? "enabled" : "disabled") + " (base URL " + S.hub.base_url + "). Nothing is sent from this page; a person downloads the JSON.";
    OH.table(document.getElementById("outbox"), [
      { key: "ref", label: "Ref" }, { key: "sop_id", label: "SOP" }, { key: "title", label: "Action" }, { key: "team", label: "Team" },
      { key: "due_date", label: "Due" }, { key: "source_kind", label: "Source" }, { key: "status", label: "Outbox" },
      { key: "hub_status", label: "Hub status", fmt: function (v) { return OH.esc(v || ""); } }
    ], S.handoffs, { csv: "hub_outbox.csv", empty: "No hand-offs yet." });
    document.getElementById("hub-actions").hidden = !S.can_edit;
    OH.table(document.getElementById("nio"), [
      { key: "seq", label: "#" }, { key: "phase", label: "Phase" }, { key: "title", label: "Step", fmt: function (v, r) { return OH.bi(v, r.title_ml); } },
      { key: "status", label: "Status" }, { key: "owner", label: "Owner", fmt: function (v) { return OH.esc(v || ""); } },
      { key: "due", label: "Due", fmt: function (v) { return OH.esc(v || ""); } }
    ], S.nio.steps, { csv: "nio_move_register.csv", empty: "No steps." });
  }

  function load() {
    return OH.api("/api/w2/scale/summary").then(function (s) { S = s; render(); })
      .catch(function (e) { document.getElementById("headline").textContent = e.status === 403 ? "Your role cannot see this page." : "Could not load: " + e.message; });
  }

  function download(obj) {
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }));
    a.download = "project_hub_export.json"; document.body.appendChild(a); a.click(); a.remove();
  }

  OH.boot({ title: "Scale-up and Project Hub link", title_ml: "വ്യാപനവും പ്രോജക്ട് ഹബ് ബന്ധവും", pillar: "onehealth", filters: false,
    onReady: function () {
      load();
      document.getElementById("unit").addEventListener("change", function () { if (S) renderChecklist(); });
      document.getElementById("b-export").addEventListener("click", function () {
        OH.api("/api/w2/scale/hub/export").then(function (j) { download(j); document.getElementById("hubmsg").textContent = j.items.length + " ready items downloaded. They stay in the outbox until marked as exported."; });
      });
      document.getElementById("b-mark").addEventListener("click", function () {
        if (!confirm("Mark all ready items as exported? Do this only after you have sent the file to Project Hub.")) return;
        OH.api("/api/w2/scale/hub/export?mark=true").then(function (j) { download(j); document.getElementById("hubmsg").textContent = j.items.length + " items marked as exported in batch " + (j.batch || ""); load(); })
          .catch(function (e) { document.getElementById("hubmsg").textContent = "Failed: " + e.message; });
      });
    } });
})();
