from datetime import timedelta
from typing import Annotated, TypeVar

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import ApiKey, AuditLog, LoginSession, Project, User, now
from .security import hash_token, limiter

COOKIE = "ve_session"
DB = Annotated[Session, Depends(get_db)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _session_user(request: Request, db: Session) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    # A page on another site can't add this header without the browser asking us first, which we refuse.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-requested-with") != "vocal-expert":
        raise HTTPException(403, "Missing X-Requested-With header.")
    return db.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(LoginSession.token_hash == hash_token(token), LoginSession.expires_at > now())
    )


def _key_user(request: Request, db: Session) -> User | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(token)))
    if key is None:
        raise HTTPException(401, "This API key is not valid.")
    if not limiter.allow(f"key:{key.id}", 120, 60):
        raise HTTPException(429, "Too many requests. The limit is 120 per minute.", {"Retry-After": "60"})
    if key.last_used_at is None or key.last_used_at < now() - timedelta(minutes=1):
        key.last_used_at = now()
        db.commit()
    return db.get(User, key.user_id)


def _check(user: User | None) -> User:
    if user is None:
        raise HTTPException(401, "Sign in to continue.")
    if not user.is_active:
        raise HTTPException(403, "This account has been deactivated.")
    return user


def current_user(request: Request, db: DB) -> User:
    """Signed in on the web, or using an API key."""
    return _check(_key_user(request, db) or _session_user(request, db))


def web_user(request: Request, db: DB) -> User:
    """Signed in on the web. API keys can't manage keys, passwords or the account."""
    return _check(_session_user(request, db))


def admin_user(user: Annotated[User, Depends(web_user)]) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Only administrators can do this.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
WebUser = Annotated[User, Depends(web_user)]
AdminUser = Annotated[User, Depends(admin_user)]

T = TypeVar("T")


def owned(db: Session, model: type[T], id: str, user: User) -> T:
    """The user's own record. Someone else's looks exactly like a missing one."""
    item = db.get(model, id)
    if item is None or item.user_id != user.id:
        raise HTTPException(404, "Not found.")
    return item


def check_project(db: Session, project_id: str | None, user: User) -> None:
    if project_id is not None:
        owned(db, Project, project_id, user)


def audit(db: Session, request: Request, action: str, user_id: str | None, detail: str = "") -> None:
    """Recorded with the caller's next commit."""
    db.add(AuditLog(user_id=user_id, action=action, detail=detail[:255], ip=client_ip(request)))
