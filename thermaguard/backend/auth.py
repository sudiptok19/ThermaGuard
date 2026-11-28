"""Authentication & authorisation.

- Passwords: Argon2id. Session cookie `tg_session` (HttpOnly, SameSite=Lax); only its SHA-256
  digest is stored. Each session has a CSRF token the client sends as `X-CSRF-Token` on writes.
- API keys `tgk_…` (read-only scope) for machine clients; stored as SHA-256 digests.
- Roles: admin > operator > viewer > rider. Riders only reach their own assigned vehicles
  (checked per request); every staff endpoint needs at least viewer. One organisation each.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, WebSocket
from sqlalchemy import select
from sqlalchemy.orm import Session

from thermaguard.backend.db import ApiKey, Org, SessionRow, User
from thermaguard.contracts import utcnow

COOKIE = "tg_session"
CSRF_HEADER = "x-csrf-token"
SESSION_IDLE = timedelta(hours=8)
SESSION_MAX = timedelta(hours=24)
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=5)
RANK = {"rider": -1, "viewer": 0, "operator": 1, "admin": 2}

_hasher = PasswordHasher()  # Argon2id with library defaults
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-password")


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def verify_password(stored: str, pw: str) -> bool:
    try:
        return _hasher.verify(stored, pw)
    except (VerificationError, InvalidHashError):
        return False


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def generate_password() -> str:
    """Temporary password that satisfies the policy (letters + digits, 16 chars)."""
    while True:
        pw = secrets.token_urlsafe(12)
        if any(c.isdigit() for c in pw) and any(c.isalpha() for c in pw):
            return pw


def password_problem(pw: str) -> str | None:
    if len(pw) < 10:
        return "Use at least 10 characters."
    if not (any(c.isalpha() for c in pw) and any(c.isdigit() for c in pw)):
        return "Use both letters and numbers."
    return None


@dataclass(frozen=True)
class Principal:
    kind: str  # "session" | "api_key"
    org_id: str
    org_name: str
    role: str
    user_id: str  # user id, or key id for API keys
    display_name: str
    email: str
    csrf_token: str = ""
    must_change_password: bool = False

    def at_least(self, role: str) -> bool:
        return RANK[self.role] >= RANK[role]


# ---------------------------------------------------------------- sessions


def create_session(db: Session, user: User) -> tuple[str, str]:
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    now = utcnow()
    db.add(
        SessionRow(
            token_hash=digest(token),
            user_id=user.user_id,
            csrf_token=csrf,
            created_at=now,
            last_seen_at=now,
            expires_at=now + SESSION_MAX,
        )
    )
    return token, csrf


def login(db: Session, email: str, password: str) -> tuple[User, str, str]:
    """Returns (user, session token, csrf). Raises 401 with one generic message for any failure."""
    generic = HTTPException(401, "Incorrect e-mail or password.")
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    now = utcnow()
    if user is None or not user.is_active:
        verify_password(_DUMMY_HASH, password)  # same cost either way (no user enumeration)
        raise generic
    if user.locked_until and user.locked_until > now:
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    if not verify_password(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until, user.failed_logins = now + LOCKOUT, 0
        db.commit()
        raise generic
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
    token, csrf = create_session(db, user)
    db.commit()
    return user, token, csrf


def session_principal(db: Session, token: str | None) -> Principal | None:
    if not token:
        return None
    row = db.get(SessionRow, digest(token))
    now = utcnow()
    if row is None or row.expires_at <= now or now - row.last_seen_at > SESSION_IDLE:
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        return None
    org = db.get(Org, user.org_id)
    if now - row.last_seen_at > timedelta(minutes=1):
        row.last_seen_at = now
        db.commit()
    return Principal(
        "session",
        user.org_id,
        org.name if org else "",
        user.role,
        user.user_id,
        user.display_name,
        user.email,
        row.csrf_token,
        user.must_change_password,
    )


def api_key_principal(db: Session, raw: str) -> Principal | None:
    if not raw.startswith("tgk_"):
        return None
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest(raw)))
    if key is None or key.revoked_at is not None:
        return None
    org = db.get(Org, key.org_id)
    key.last_used_at = utcnow()
    db.commit()
    return Principal("api_key", key.org_id, org.name if org else "", "viewer", key.key_id, key.name, "")


# ---------------------------------------------------------------- FastAPI dependencies


def get_db(request: Request):  # noqa: ANN201
    db = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    p = session_principal(db, request.cookies.get(COOKIE))
    if p is None:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            p = api_key_principal(db, auth[7:].strip())
    if p is None:
        raise HTTPException(401, "Sign in required.")
    if p.kind == "session" and request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get(CSRF_HEADER, "")
        if not secrets.compare_digest(sent, p.csrf_token):
            raise HTTPException(403, "Missing or invalid CSRF token.")
    return p


def _require(role: str, allow_pending: bool = False):  # noqa: ANN202
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.must_change_password and not allow_pending:
            raise HTTPException(403, "Change your temporary password first.")
        if not p.at_least(role):
            raise HTTPException(403, f"Requires the {role} role.")
        if p.kind == "api_key" and role not in ("viewer", "rider"):  # writes check no_api_keys
            raise HTTPException(403, "API keys are read-only.")
        return p

    return dep


require_viewer = _require("viewer")
require_operator = _require("operator")
require_admin = _require("admin")
require_signed_in = _require("rider", allow_pending=True)
require_member = _require("rider")  # any role, including riders; check vehicle access per request


def websocket_principal(ws: WebSocket) -> Principal | None:
    db = ws.app.state.sessionmaker()
    try:
        p = session_principal(db, ws.cookies.get(COOKIE))
        if p is None or p.must_change_password:
            return None
        return p
    finally:
        db.close()


def now() -> datetime:
    return utcnow()
