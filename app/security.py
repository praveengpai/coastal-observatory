"""Passwords, tokens and role checks. Standard library hashing (PBKDF2-SHA256) and PyJWT."""
import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import config
from .db import get_db
from .models import User

ITERATIONS = 310_000
ROLES = ("admin", "coordinator", "scientist", "doctor", "asha", "ward",
         "jphn", "mo", "dso", "lab",          # IDSP: JPHN / JHI, PHC medical officer, District Surveillance Officer, lab
         "medcol",                            # medical college Family Adoption Programme: camps and follow-up
         "surveyor",                          # field data collector (e.g. NIO field staff): scan, register, link bottles
         "vet",                               # Wave 1 One Health: veterinarian at the partner vet hospital (vet portal)
         "citizen")                           # Wave 1 One Health: trained citizen-science volunteer (own samples only)
PII_ROLES = {"admin", "coordinator", "doctor", "asha", "jphn", "mo", "medcol", "surveyor"}
MAX_FAILED = 50 if config.DEMO_MODE else 5     # demo: shared training logins, many people typing at once
LOCK_MINUTES = 15


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters.")
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(digest))
    except Exception:
        return False


def make_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": user.username, "role": user.role, "sites": user.sites,
               "iat": now, "exp": now + timedelta(hours=config.TOKEN_HOURS)}
    return jwt.encode(payload, config.SECRET_KEY, algorithm="HS256")


def authenticate(db: Session, username: str, password: str) -> User | None:
    # usernames are lower case; phone keyboards often capitalise the first letter ("Asha.demo")
    user = db.get(User, username) or db.get(User, (username or "").strip().lower())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not user or not user.active:
        return None
    if user.locked_until and user.locked_until > now:
        raise HTTPException(423, "Account locked after repeated failed logins. Try again in 15 minutes.")
    if verify_password(password, user.password_hash):
        user.failed_logins, user.locked_until = 0, None
        db.commit()
        return user
    user.failed_logins += 1
    if user.failed_logins >= MAX_FAILED:
        user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
        user.failed_logins = 0
    db.commit()
    return None


class Principal:
    def __init__(self, username: str, role: str, sites: str, sid: int | None = None):
        self.username, self.role, self.sid = username, role, sid
        self.sites = None if sites.strip() in ("*", "") else set(sites.split())

    def can_see_site(self, code: str) -> bool:
        return self.sites is None or code in self.sites

    @property
    def pii(self) -> bool:
        return self.role in PII_ROLES


def current_user(request: Request, db: Session = Depends(get_db)) -> Principal:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Not signed in.")
    try:
        payload = jwt.decode(auth[7:], config.SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Session expired. Please sign in again.")
    user = db.get(User, payload["sub"])
    if not user or not user.active:
        raise HTTPException(401, "Account disabled.")
    sid = payload.get("sid")
    if sid is not None:                       # a "keep me signed in" device session: revocable at once
        from .ext_devices import session_ok
        if not session_ok(db, sid):
            raise HTTPException(401, "Signed out on this device. Please sign in again.")
    request.state.username = user.username
    if user.role == "surveyor" and _route_path(request) not in SURVEYOR_PATHS \
            and _route_path(request) not in _surveyor_grants(db, user.username):
        raise HTTPException(403, "Your role cannot open this page.")
    if user.role == "asha" and request.url.path not in PASSWORD_CHANGE_PATHS and _must_change(db, user.username):
        raise HTTPException(403, "Change your one-time password first (Dashboard: first sign-in).")
    return Principal(user.username, user.role, user.sites, sid if isinstance(sid, int) else None)


# The surveyor (field data collector) answers ONLY on these routes, whatever role lists elsewhere say: sign-in
# housekeeping, the staff household page (open, register, activate, location, bottle, members, add-on), the survey
# spec, "my survey work", a house's survey progress and the houses with pending questions. Everything else
# (onboarding, users, queues, epidemic, IDSP, programmes, brain, portals, exports, admin) is 403 for this role. Paths are FastAPI route templates.
SURVEYOR_PATHS = {
    "/api/me", "/api/onboarding/account", "/api/onboarding/password", "/api/auth/devices", "/api/portal/me",
    "/api/hh/{code}", "/api/hh/{code}/register", "/api/hh/{code}/activate", "/api/hh/{code}/location",
    "/api/hh/{code}/samples", "/api/hh/{code}/members", "/api/hh/{code}/addon", "/api/bottles/decode",
    "/api/survey/spec", "/api/time", "/api/my/survey", "/api/hh/{code}/survey", "/api/survey/pending",
    "/api/hh/{code}/photos", "/api/hh/{code}/photos/{photo_id}",
}


def _surveyor_grants(db: Session, username: str) -> set[str]:
    """Extra routes an admin or coordinator granted to this one surveyor (Wave 2 field permissions)."""
    try:
        from .wave2.grants import granted_paths
    except ImportError:          # Wave 2 not installed
        return set()
    return granted_paths(db, username)


def _route_path(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or request.url.path


# A roster-made account signs in with a one-time password; until it is changed only these paths answer.
PASSWORD_CHANGE_PATHS = {"/api/me", "/api/onboarding/account", "/api/onboarding/password"}


def _must_change(db: Session, username: str) -> bool:
    try:
        from .onboarding_models import AshaProfile
    except ImportError:          # onboarding module not installed
        return False
    prof = db.get(AshaProfile, username)
    return bool(prof and prof.must_change_password)


def require(*roles):
    def dep(p: Principal = Depends(current_user)) -> Principal:
        if p.role not in roles:
            raise HTTPException(403, "Your role cannot open this page.")
        return p
    return dep
