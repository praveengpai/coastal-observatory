"""Device sessions: "Keep me signed in on this phone" (owner's requirement, Dec 2026).

An ASHA signs in once on her phone and stays signed in until she signs out or the session is revoked.
- Sign-in with remember on (default for config.REMEMBER_DEFAULT_ROLES: asha, jphn; anyone may tick it) creates a
  `device_session` row and sets an httpOnly cookie `obs_device` (SameSite=Lax, Secure on HTTPS, path /api/auth)
  holding a random token; only its SHA-256 is stored. The sign-in also returns a short access token (JWT, default 60
  minutes) that carries the session id (`sid`).
- `POST /api/auth/refresh` (cookie) checks the session (not revoked, not expired, user active), extends it
  (rolling, default 180 days from last use) and returns a fresh access token. web/auth.js calls it silently when a
  page opens without a token, and once after any 401.
- Every request with a `sid` token is checked against the session row, so revocation takes effect at once.
- `POST /api/auth/logout` ends this device's session. Admin and coordinator can sign a user out of all devices (lost
  phone): `POST /api/admin/users/{username}/devices/revoke-all`. A password change or reset revokes all of the
  user's other sessions; a disabled user is refused at the next request or refresh.
Short sessions (remember off) are the earlier 8-hour token, unchanged.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import config
from .db import Base, get_db
from .models import User
from .security import Principal, current_user, require

router = APIRouter(tags=["devices"])

COOKIE = "obs_device"
COOKIE_PATH = "/api/auth"
MANAGERS = ("admin", "coordinator")


class DeviceSession(Base):
    __tablename__ = "device_session"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(60), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    device_label: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_by: Mapped[str | None] = mapped_column(String(60))
    revoked_why: Mapped[str | None] = mapped_column(String(40))


def _now() -> datetime:
    return datetime.utcnow()


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def device_label(ua: str | None) -> str:
    """A short, human label from the user agent ("Android phone, Chrome"); no full UA is stored."""
    ua = ua or ""
    os_ = ("Android phone" if "Android" in ua else "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else
           "Windows computer" if "Windows" in ua else "Mac" if "Macintosh" in ua else "Linux computer" if "Linux" in ua
           else "Unknown device")
    br = ("Samsung Internet" if "SamsungBrowser" in ua else "Edge" if "Edg/" in ua else "Firefox" if "Firefox" in ua
          else "Chrome" if "Chrome" in ua else "Safari" if "Safari" in ua else "")
    return f"{os_}, {br}" if br else os_


def wants_remember(user: User, remember: bool | None) -> bool:
    return bool(remember) if remember is not None else user.role in config.REMEMBER_DEFAULT_ROLES


def access_token(user: User, sid: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": user.username, "role": user.role, "sites": user.sites, "sid": sid, "iat": now,
               "exp": now + timedelta(minutes=config.DEVICE_ACCESS_MINUTES)}
    return jwt.encode(payload, config.SECRET_KEY, algorithm="HS256")


def _secure(request: Request) -> bool:
    return (config.ENVIRONMENT == "production" or request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https")


def _set_cookie(response: Response, request: Request, raw: str):
    response.set_cookie(COOKIE, raw, max_age=config.DEVICE_SESSION_DAYS * 86400, path=COOKIE_PATH, httponly=True,
                        samesite="lax", secure=_secure(request))


def _clear_cookie(response: Response, request: Request):
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="lax", secure=_secure(request))


def start_session(db: Session, user: User, request: Request, response: Response) -> str:
    """New device session for this sign-in; sets the cookie and returns the first access token."""
    raw = secrets.token_urlsafe(32)
    now = _now()
    s = DeviceSession(username=user.username, token_hash=_hash(raw), device_label=device_label(
        request.headers.get("user-agent")), created_at=now, last_used_at=now,
        expires_at=now + timedelta(days=config.DEVICE_SESSION_DAYS))
    db.add(s)
    db.flush()
    _set_cookie(response, request, raw)
    return access_token(user, s.id)


def session_ok(db: Session, sid) -> bool:
    """Used by security.current_user for tokens that carry a session id."""
    s = db.get(DeviceSession, sid) if isinstance(sid, int) else None
    return bool(s and s.revoked_at is None and s.expires_at > _now())


def revoke_all(db: Session, username: str, by: str, why: str, except_sid: int | None = None) -> int:
    n = 0
    for s in db.query(DeviceSession).filter(DeviceSession.username == username, DeviceSession.revoked_at.is_(None)):
        if s.id != except_sid:
            s.revoked_at, s.revoked_by, s.revoked_why = _now(), by, why
            n += 1
    return n


def _from_cookie(db: Session, request: Request) -> DeviceSession | None:
    raw = request.cookies.get(COOKIE)
    return db.query(DeviceSession).filter_by(token_hash=_hash(raw)).first() if raw else None


def _refused(request: Request, detail: str) -> JSONResponse:
    r = JSONResponse({"detail": detail}, status_code=401)
    _clear_cookie(r, request)
    return r


@router.post("/api/auth/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    s = _from_cookie(db, request)
    if not s or s.revoked_at is not None or s.expires_at <= _now():
        return _refused(request, "Not signed in on this device.")
    user = db.get(User, s.username)
    if not user or not user.active:
        s.revoked_at, s.revoked_by, s.revoked_why = _now(), "system", "user disabled"
        db.commit()
        return _refused(request, "Account disabled.")
    now = _now()
    s.last_used_at = now
    s.expires_at = now + timedelta(days=config.DEVICE_SESSION_DAYS)          # rolling: extended on every use
    db.commit()
    _set_cookie(response, request, request.cookies[COOKIE])
    return {"token": access_token(user, s.id), "remembered": True,
            "user": {"username": user.username, "name": user.full_name, "role": user.role, "sites": user.sites}}


@router.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Ends this device's session (cookie), and the session of the bearer token if it has one. Always 200."""
    sids = set()
    s = _from_cookie(db, request)
    if s:
        sids.add(s.id)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            payload = jwt.decode(auth[7:], config.SECRET_KEY, algorithms=["HS256"], options={"verify_exp": False})
            if isinstance(payload.get("sid"), int):
                sids.add(payload["sid"])
        except jwt.PyJWTError:
            pass
    for sid in sids:
        row = db.get(DeviceSession, sid)
        if row and row.revoked_at is None:
            row.revoked_at, row.revoked_by, row.revoked_why = _now(), row.username, "logout"
    db.commit()
    _clear_cookie(response, request)
    return {"ok": True}


def _rows(db: Session, username: str, current: int | None = None) -> list[dict]:
    q = db.query(DeviceSession).filter(DeviceSession.username == username).order_by(DeviceSession.id.desc())
    return [{"id": s.id, "device": s.device_label, "created_at": s.created_at.isoformat(),
             "last_used_at": s.last_used_at.isoformat() if s.last_used_at else None,
             "expires_at": s.expires_at.isoformat(), "active": s.revoked_at is None and s.expires_at > _now(),
             "revoked_at": s.revoked_at.isoformat() if s.revoked_at else None, "revoked_why": s.revoked_why,
             "this_device": s.id == current} for s in q.limit(50)]


@router.get("/api/auth/devices")
def my_devices(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return {"username": p.username, "devices": _rows(db, p.username, p.sid)}


def _target(db: Session, p: Principal, username: str) -> User:
    u = db.get(User, username)
    if not u:
        raise HTTPException(404, "No such user.")
    if p.role != "admin" and u.role == "admin":
        raise HTTPException(403, "Only an admin can sign out an admin.")
    return u


@router.get("/api/admin/users/{username}/devices")
def user_devices(username: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    _target(db, p, username)
    return {"username": username, "devices": _rows(db, username)}


@router.post("/api/admin/users/{username}/devices/revoke-all")
def revoke_user_devices(username: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    """Lost or changed phone: sign the user out everywhere. Their next request asks for the password again."""
    _target(db, p, username)
    n = revoke_all(db, username, p.username, "signed out by " + p.role)
    db.commit()
    return {"ok": True, "revoked": n}
