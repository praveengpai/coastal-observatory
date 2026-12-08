"""Create or update many staff accounts from a CSV read on standard input (e.g. NIO field surveyors).

    python -m tools.bulk_users < users.csv
    docker compose exec -T app python -m tools.bulk_users <<'EOF'
    username,full_name,role,password,sites
    nio.field01,NIO field staff 01,surveyor,choose-a-long-one,*
    EOF

Columns: username,full_name,role,password[,sites]   (header row required; sites defaults to "*" = all sites)
  username  [a-z0-9._-], 3 to 60 characters (lower case)
  role      one of app.security.ROLES
  password  at least 10 characters
  sites     space-separated site codes, or * for all

A new username is created. An existing one is updated: name, role and sites are set, the account is re-activated,
failed logins and any lockout are cleared, and when the password differs from the current one it is reset and every
"keep me signed in" device session of that user is revoked. Running the same file twice changes nothing the second
time. Nothing is saved if any row is invalid (the problems are listed, without passwords). Passwords are never printed.

Options: --dry-run   check and report, save nothing.
"""
import csv
import re
import sys

from app.db import SessionLocal, init_db
from app.ext_devices import revoke_all
from app.models import User
from app.security import ROLES, hash_password, verify_password

USERNAME = re.compile(r"^[a-z0-9._-]{3,60}$")
SITES = re.compile(r"^(\*|[A-Za-z0-9_-]{1,8}( [A-Za-z0-9_-]{1,8})*)$")
REQUIRED = ("username", "full_name", "role", "password")


def parse(text: str) -> tuple[list[dict], list[str]]:
    """Rows and problems. Problems name the line and field, never the password."""
    rows, problems, seen = [], [], set()
    reader = csv.DictReader(text.lstrip("﻿").splitlines())
    head = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in head]
    if missing:
        return [], [f"header: missing column(s) {', '.join(missing)} (need {','.join(REQUIRED)}[,sites])"]
    for n, raw in enumerate(reader, start=2):
        r = {(k or "").strip().lower(): (v or "").strip() if isinstance(v, str) else "" for k, v in raw.items()}
        if not any(r.get(c) for c in REQUIRED):
            continue                                   # blank line
        u, name, role, pw = r.get("username", "").lower(), r.get("full_name", ""), r.get("role", "").lower(), \
            r.get("password", "")
        sites = " ".join((r.get("sites") or "*").split())
        bad = []
        if not USERNAME.match(u):
            bad.append("username must be 3-60 characters of a-z 0-9 . _ -")
        if u in seen:
            bad.append("username appears twice in the file")
        if not name or len(name) > 120:
            bad.append("full_name is required (at most 120 characters)")
        if role not in ROLES:
            bad.append(f"role must be one of {', '.join(ROLES)}")
        if len(pw) < 10:
            bad.append("password must be at least 10 characters")
        if not SITES.match(sites) or len(sites) > 200:
            bad.append("sites must be * or space-separated site codes")
        seen.add(u)
        if bad:
            problems.append(f"line {n} ({u or 'no username'}): " + "; ".join(bad))
        else:
            rows.append({"username": u, "full_name": name, "role": role, "password": pw, "sites": sites})
    return rows, problems


def apply(db, rows: list[dict], by: str = "bulk_users") -> list[dict]:
    """Create or update each row. Returns one summary line per row (no passwords)."""
    out = []
    for r in rows:
        u = db.get(User, r["username"])
        if u is None:
            db.add(User(username=r["username"], full_name=r["full_name"], role=r["role"], sites=r["sites"],
                        password_hash=hash_password(r["password"]), active=True, failed_logins=0, locked_until=None))
            out.append({"username": r["username"], "role": r["role"], "sites": r["sites"], "action": "created",
                        "sessions_revoked": 0})
            continue
        changed = []
        for k in ("full_name", "role", "sites"):
            if getattr(u, k) != r[k]:
                setattr(u, k, r[k])
                changed.append(k)
        if not u.active:
            u.active = True
            changed.append("reactivated")
        if u.failed_logins or u.locked_until:
            u.failed_logins, u.locked_until = 0, None
            changed.append("unlocked")
        revoked = 0
        if not verify_password(r["password"], u.password_hash):
            u.password_hash = hash_password(r["password"])
            revoked = revoke_all(db, u.username, by, "password reset (bulk_users)")
            changed.append("password")
        out.append({"username": r["username"], "role": r["role"], "sites": r["sites"],
                    "action": "updated: " + ", ".join(changed) if changed else "unchanged",
                    "sessions_revoked": revoked})
    db.commit()
    return out


def main(argv: list[str], stdin=sys.stdin, stdout=sys.stdout) -> int:
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__, file=stdout)
        return 0
    dry = "--dry-run" in argv
    text = stdin.read()
    if not text.strip():
        print("No CSV on standard input. Usage: python -m tools.bulk_users < users.csv", file=stdout)
        return 2
    rows, problems = parse(text)
    if problems:
        print(f"{len(problems)} problem(s); nothing saved:", file=stdout)
        for p in problems:
            print("  " + p, file=stdout)
        return 1
    if not rows:
        print("No user rows found; nothing saved.", file=stdout)
        return 1
    if dry:
        print(f"Dry run: {len(rows)} row(s) valid; nothing saved.", file=stdout)
        for r in rows:
            print(f"  {r['username']:<30} {r['role']:<12} sites={r['sites']}", file=stdout)
        return 0
    init_db()
    db = SessionLocal()
    try:
        res = apply(db, rows)
    finally:
        db.close()
    counts = {"created": 0, "updated": 0, "unchanged": 0}
    for x in res:
        counts["created" if x["action"] == "created" else "unchanged" if x["action"] == "unchanged" else "updated"] += 1
        extra = f" (signed out on {x['sessions_revoked']} device(s))" if x["sessions_revoked"] else ""
        print(f"  {x['username']:<30} {x['role']:<12} sites={x['sites']:<12} {x['action']}{extra}", file=stdout)
    print(f"Done: {counts['created']} created, {counts['updated']} updated, {counts['unchanged']} unchanged. "
          "Passwords are not shown.", file=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
