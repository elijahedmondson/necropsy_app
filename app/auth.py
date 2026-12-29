"""Authentication, roles and the audit trail.

Session cookies are signed with HMAC-SHA256 from the standard library rather
than a third-party token library, and passwords are hashed with bcrypt
directly. That keeps the dependency list short, which matters on a managed
institutional machine where every install needs approval.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import SECRET_KEY, SESSION_COOKIE, SESSION_MAX_AGE
from .database import get_db
from .models import AuditLog, User

ROLES = {
    "admin": "Administrator - full access including user management",
    "pathologist": "Pathologist - may enter diagnoses and sign out cases",
    "technician": "Technician - may enter animals, necropsies and samples",
    "viewer": "Viewer - read only",
}

_BCRYPT_ROUNDS = 12
# bcrypt silently truncates at 72 bytes, so refuse anything longer rather than
# accepting a password whose tail is ignored.
_MAX_PASSWORD_BYTES = 72


# --------------------------------------------------------------------------
# Passwords
# --------------------------------------------------------------------------


def hash_password(raw: str) -> str:
    data = raw.encode("utf-8")
    if len(data) > _MAX_PASSWORD_BYTES:
        raise ValueError(
            "Password is too long. bcrypt ignores anything past 72 bytes, so "
            "please choose a shorter one."
        )
    return bcrypt.hashpw(data, bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)).decode("ascii")


def verify_password(raw: str, hashed: str) -> bool:
    if not raw or not hashed:
        return False
    data = raw.encode("utf-8")
    if len(data) > _MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(data, hashed.encode("ascii"))
    except (ValueError, TypeError):
        return False


# --------------------------------------------------------------------------
# Signed session cookies
# --------------------------------------------------------------------------


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(payload: str) -> str:
    digest = hmac.new(
        SECRET_KEY.encode("utf-8"), payload.encode("ascii"), hashlib.sha256
    ).digest()
    return _b64encode(digest)


def issue_session(user: User) -> str:
    body = {"uid": user.id, "u": user.username, "t": int(time.time())}
    payload = _b64encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    return f"{payload}.{_sign(payload)}"


def read_session(token: str) -> dict | None:
    if not token or "." not in token:
        return None
    payload, _, signature = token.rpartition(".")
    if not hmac.compare_digest(signature, _sign(payload)):
        return None
    try:
        body = json.loads(_b64decode(payload))
    except (ValueError, json.JSONDecodeError):
        return None
    issued = body.get("t")
    if not isinstance(issued, int):
        return None
    if time.time() - issued > SESSION_MAX_AGE:
        return None
    return body


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    if not user or not user.is_active:
        # Spend roughly the same time either way so a missing username is not
        # distinguishable from a wrong password by timing alone.
        bcrypt.checkpw(b"timing", bcrypt.hashpw(b"timing", bcrypt.gensalt(rounds=4)))
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------


class NotAuthenticated(Exception):
    """Raised so the app can redirect browsers to the login page."""


def current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    data = read_session(token)
    if not data:
        return None
    user = db.get(User, data.get("uid"))
    if not user or not user.is_active:
        return None
    return user


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = current_user_optional(request, db)
    if user is None:
        raise NotAuthenticated()
    return user


def require_edit(user: User = Depends(current_user)) -> User:
    if not user.can_edit():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your account has read-only access. Ask an administrator for an "
            "editing role if you need to enter data.",
        )
    return user


def require_pathologist(user: User = Depends(current_user)) -> User:
    if not user.can_diagnose():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only a pathologist or administrator may enter or change diagnoses.",
        )
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required.")
    return user


# --------------------------------------------------------------------------
# Audit trail
# --------------------------------------------------------------------------


def log(
    db: Session,
    user: User | None,
    action: str,
    entity: str,
    entity_id: str | int = "",
    summary: str = "",
) -> None:
    """Record a change. Never raises: an audit failure must not lose data."""
    try:
        db.add(
            AuditLog(
                timestamp=datetime.now(timezone.utc),
                user_id=user.id if user else None,
                username=user.username if user else "system",
                action=action,
                entity=entity,
                entity_id=str(entity_id),
                summary=summary[:4000],
            )
        )
    except Exception:  # pragma: no cover - defensive
        pass


def generate_password(length: int = 14) -> str:
    return secrets.token_urlsafe(length)[:length]


def login_redirect(next_url: str = "/") -> RedirectResponse:
    target = f"/login?next={next_url}" if next_url and next_url != "/" else "/login"
    return RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)
