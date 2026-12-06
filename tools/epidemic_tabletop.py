"""Phase 1 gate exercise: carry one simulated alert through all six steps of the Epidemic engine.

    python -m tools.epidemic_tabletop                 # fresh temporary database with the demo data
    python -m tools.epidemic_tabletop --db sqlite:///./tabletop.db
    python -m tools.epidemic_tabletop --quiet         # only the timeline and the result

Seeds the Observatory demo data and the IDSP demo diarrhoea cluster in DC2 (tools/seed_demo.py, which runs
tools/seed_idsp_demo.py), then: playbook approval (MO + DSO) -> ranking -> 1 trigger -> 2 draft -> 3 approve
(MO removes one action; DSO approves because the cluster includes a DSO-level alert) -> 4 hand over (ASHA/JPHN
tasks, Project Hub checklist, QR follow-ups and a public report verified first) -> 5 situation report (48 h, DSO
approves) -> 6 learn (close, then before/after at +2 and +4 weeks). Prints the timeline. Refuses production.
"""
import argparse
import os
import sys
import tempfile
import uuid
from datetime import date, datetime, timedelta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="database URL (default: a new temporary SQLite file)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if os.environ.get("OBS_ENVIRONMENT") == "production":
        sys.exit("Refusing to run the tabletop against production.")
    if args.db:
        os.environ["OBS_DATABASE_URL"] = args.db
    elif "app.db" not in sys.modules:
        os.environ["OBS_DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/epidemic_tabletop.db"
    os.environ.setdefault("OBS_ENVIRONMENT", "staging")
    return run(quiet=args.quiet)


def run(quiet=False):
    import contextlib
    import io

    from app import epidemic_response as resp
    from app import epidemic_rules as rules
    from app import idsp
    from app.db import SessionLocal, init_db
    from app.epidemic_models import EpiLog, EpiResponse, EpiTask
    from app.models import IdspAlert, Report, Setting, Site
    from app.security import Principal

    say = (lambda *a: None) if quiet else print
    init_db()
    db = SessionLocal()
    t0 = datetime.utcnow()
    try:
        if not db.query(Site).filter(Site.code == "DC2").first():
            from tools import seed_demo
            with contextlib.redirect_stdout(io.StringIO()):
                seed_demo.main()
            db.expire_all()
        if not db.get(Setting, "idsp.demo_loaded"):
            from tools import seed_idsp_demo
            seed_idsp_demo.add(db)
        mo, dso = Principal("mo", "mo", "*"), Principal("dso", "dso", "*")
        asha = Principal("asha", "asha", "DC2 DMA")
        say("== Tabletop: demo diarrhoea cluster, DC2 ==")

        # gate: playbooks approved by MO and DSO
        resp.load_playbooks(db)
        for key in ("diarrhoea", "jaundice", "leptospirosis"):
            pb = resp.usable_playbook(db, key)
            for p in (mo, dso):
                if not (pb.mo_at if p.role == "mo" else pb.dso_at):
                    resp.approve_playbook(db, pb, p)
        say("Gate: playbooks approved by MO and DSO:", ", ".join(
            f"{k} v{resp.usable_playbook(db, k).version}" for k in ("diarrhoea", "jaundice", "leptospirosis")))

        rank = rules.run_ranking(db, by="coordinator", trigger="tabletop")
        say("Ranking:", rank["levels"])
        dc2 = [r for r in db.query(rules.EpiRisk).filter(rules.EpiRisk.week_start == date.fromisoformat(rank["week_start"]),
                                                          rules.EpiRisk.unit_key == "S:DC2").all() if r.level != "low"]
        for r in sorted(dc2, key=lambda r: -r.score):
            say(f"  DC2 {r.disease}: {r.level.upper()} ({r.score}) - " + "; ".join(f["text"] for f in r.factors[:3]))

        # 1 trigger
        alert = (db.query(IdspAlert).filter(IdspAlert.site_code == "DC2", IdspAlert.kind == "add_cluster",
                                            IdspAlert.status != "closed").order_by(IdspAlert.id.desc()).first())
        if alert is None:
            sys.exit("The demo diarrhoea cluster alert was not found.")
        say(f"\n1 TRIGGER  IDSP alert #{alert.id}: {alert.title} -> {alert.send_to}")
        made = resp.ingest_alerts(db)
        resp.risk_responses(db)
        r = (db.query(EpiResponse).filter(EpiResponse.unit_key == "S:DC2", EpiResponse.playbook_key == "diarrhoea")
             .order_by(EpiResponse.id.desc()).first())
        say(f"   responses created {made['created']}, alerts linked {made['linked']}; DC2 response #{r.id}, "
            f"DSO-level: {r.dso_level}")

        # 2 draft
        plan = r.plan
        say(f"\n2 DRAFT  [{plan['label']}]\n   {plan['summary']}")
        for h in plan["households"][:6]:
            say(f"   visit {h['hh_id']}: {', '.join(h['reasons'] + h['vulnerable'])}")
        say(f"   ... {len(plan['households'])} households ({sum(h['priority'] for h in plan['households'])} prioritised)")
        for s in plan["sources"]:
            say(f"   test: {s['label']} - {s['reason']} (by {s['due'][:16]})")
        for s in plan["stock"]:
            say(f"   stock: {s['quantity']} {s['unit']} {s['item']}")

        # 3 approve: MO removes one action, approves; DSO approves (DSO-level alert)
        drop = next(a["key"] for a in plan["actions"] if a["key"] == "review_7d")
        resp.edit_plan(db, r, {"actions": [a for a in plan["actions"] if a["key"] != drop]}, mo)
        say(f"\n3 APPROVE  MO removed action '{drop}'")
        st = resp.approve(db, r, mo)
        say(f"   MO approved -> {st}")
        if st != "approved":
            st = resp.approve(db, r, dso)
            say(f"   DSO approved -> {st}")

        # 4 hand over
        tasks = db.query(EpiTask).filter(EpiTask.response_id == r.id).all()
        by_role = {}
        for t in tasks:
            by_role[t.owner_role] = by_role.get(t.owner_role, 0) + 1
        hub = r.hub_export
        say(f"\n4 HAND OVER  tasks by role {by_role}; Project Hub checklist items: {len(hub['checklist']['items'])}; "
            f"webhook: {'sent' if (hub.get('webhook') or {}).get('ok') else 'not configured / not sent'}")
        visible = resp.list_tasks(db, asha, kind="visit")
        if visible:
            resp.update_task(db, db.get(EpiTask, visible[0]["id"]), asha, "done", "Visited; ORS given; well water advice")
            say(f"   ASHA sees {len(visible)} visit tasks in her area; marked {visible[0]['hh_id']} done")
        # QR reporting: a public illness report from a DC2 household is verified first, then followed up
        busy = {c.hh_id for c in db.query(idsp.IdspCase).filter(
            idsp.IdspCase.first_reported >= date.today() - timedelta(days=30))}
        pub_hh = next(h.hh_id for h in db.query(idsp.Household).filter(idsp.Household.site_code == "DC2")
                      .order_by(idsp.Household.hh_id) if h.hh_id not in busy)
        db.add(Report(instance_id=f"public-{uuid.uuid4().hex[:24]}", form_id="obs_report_health", site_code="DC2",
                      hh_id=pub_hh, named=False, reporter_role="public", reported_on=date.today(),
                      onset=date.today() - timedelta(days=1), condition="diarrhoea", days_ill=1, work_days=1,
                      data={"source": "public_qr", "ill_count": 1, "symptoms": ["diarrhoea"]}))
        db.commit()
        idsp.capture_signals(db)
        resp.sync_followups(db)
        v = next((t for t in resp.list_tasks(db, asha, kind="verify") if t["hh_id"] == pub_hh), None)
        say(f"   public QR report at {pub_hh}: verification task #{v['id'] if v else '-'} for the ASHA (no follow-up yet)")
        if v:
            resp.complete_verify(db, db.get(EpiTask, v["id"]), asha, "confirmed", "Seen; mild diarrhoea, ORS given")
        fu = [t for t in resp.list_tasks(db, asha, kind="followup") if t["hh_id"] == pub_hh]
        say(f"   after verification: follow-ups day {', '.join(str(t['day']) for t in fu)} due {', '.join(t['due'] for t in fu)}")
        if fu:
            resp.record_followup(db, db.get(EpiTask, fu[0]["id"]), asha, "recovered", days_ill=2, work_days=1,
                                 school_days=0, care="govt")
            say("   day-3 follow-up recorded: recovered (day-7 visit cancelled)")
        due = resp.list_tasks(db, asha, kind="followup")
        say(f"   ASHA 'follow-ups due' list: {len(due)} open")

        # 5 report
        later = datetime.utcnow() + timedelta(hours=48)
        s = resp.draft_sitrep(db, r, "48h", now=later)
        resp.approve_sitrep(db, s, dso)
        say(f"\n5 REPORT  48 h situation report #{s.id} drafted and approved by the DSO")
        for line in s.markdown.splitlines()[:8]:
            say("   | " + line)

        # 6 learn
        resp.close_response(db, r, mo, "Wells chlorinated, households advised, no new cases for 7 days",
                            now=later + timedelta(days=5))
        today = (later + timedelta(days=5)).date()
        resp.evaluate(db, today + timedelta(days=14))
        resp.evaluate(db, today + timedelta(days=28))
        db.refresh(r)
        say("\n6 LEARN  before / after (per week):")
        for k, ev in sorted(r.evaluation.items()):
            b, a = ev["before"], ev["after"]
            say(f"   +{k}: cases {b['cases_per_week']} -> {a['cases_per_week']}; unsafe water "
                f"{b['unsafe_share']} -> {a['unsafe_share']}; workdays {b['workdays_per_week']} -> {a['workdays_per_week']}")

        print("\n== Timeline (UTC) ==")
        for x in db.query(EpiLog).filter(EpiLog.at >= t0 - timedelta(seconds=1)).order_by(EpiLog.id).all():
            if x.entity in ("response", "sitrep", "task", "playbook", "run"):
                print(f"{x.at:%Y-%m-%d %H:%M:%S}  {x.entity:<8} #{x.entity_id or '-':<4} {x.action:<20} "
                      f"{x.username or 'system'} ({x.role or '-'})")
        steps = {"trigger": True, "draft": bool(r.plan), "approve": bool(r.approved_at),
                 "hand_over": bool(r.handed_over_at), "report": s.status == "approved",
                 "learn": set(r.evaluation) == {"2w", "4w"}}
        hours = round((r.approved_at - r.triggered_at).total_seconds() / 3600, 1)
        print(f"\nSix steps complete: {all(steps.values())} {steps}; hours alert -> approved plan: {hours}")
        return 0 if all(steps.values()) else 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
