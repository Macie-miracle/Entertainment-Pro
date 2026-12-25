from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from .. import storage
from ..config import get_settings
from ..deps import COOKIE, DB, WebUser, audit, client_ip
from ..models import CustomVoice, ListeningTest, LoginSession, User, now
from ..security import hash_password, hash_token, limiter, new_token, verify_password
from ..services.voices import withdraw
from .schemas import UserOut

router = APIRouter(tags=["Account"])
Password = Annotated[str, StringConstraints(min_length=10, max_length=200)]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Register(BaseModel):
    email: EmailStr
    name: DisplayName
    password: Password


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class ProfileUpdate(BaseModel):
    name: DisplayName | None = None
    cloud_budget_usd: float | None = Field(None, ge=0, le=10_000)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: Password


class AccountDelete(BaseModel):
    password: str = Field(max_length=200)
    leave_provider_copies: bool = Field(False, description="Go ahead although a provider still holds a cloned voice.")


def _throttle(request: Request, email: str = "") -> None:
    ip = client_ip(request)
    if not limiter.allow(f"auth-ip:{ip}", 60, 300) or (email and not limiter.allow(f"auth:{ip}:{email}", 10, 900)):
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.", {"Retry-After": "300"})


def _start_session(db: DB, response: Response, user: User) -> None:
    s = get_settings()
    token = new_token()
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now()))
    db.add(
        LoginSession(token_hash=hash_token(token), user_id=user.id, expires_at=now() + timedelta(days=s.session_days))
    )
    db.commit()
    response.set_cookie(
        COOKIE, token, max_age=s.session_days * 86_400, httponly=True, secure=s.cookie_secure, samesite="lax"
    )


@router.post("/auth/register", status_code=201)
def register(body: Register, request: Request, response: Response, db: DB) -> UserOut:
    _throttle(request)
    if not get_settings().allow_signup:
        raise HTTPException(403, "New accounts are turned off on this server.")
    user = User(email=body.email.lower(), name=body.name, password_hash=hash_password(body.password),
                cloud_budget_usd=get_settings().default_cloud_budget_usd)  # fmt: skip
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email already exists. Sign in instead.") from None
    audit(db, request, "account.created", user.id)
    _start_session(db, response, user)
    return UserOut.model_validate(user)


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db: DB) -> UserOut:
    email = body.email.lower()
    _throttle(request, email)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None):
        audit(db, request, "login.failed", user.id if user else None)
        db.commit()
        raise HTTPException(401, "The email or password is wrong.")
    if not user.is_active:
        raise HTTPException(403, "This account has been deactivated.")
    audit(db, request, "login.succeeded", user.id)
    _start_session(db, response, user)
    return UserOut.model_validate(user)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: DB) -> None:
    if token := request.cookies.get(COOKIE):
        db.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))
        db.commit()
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: WebUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me")
def update_me(body: ProfileUpdate, user: WebUser, db: DB) -> UserOut:
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    return UserOut.model_validate(user)


@router.post("/me/password", status_code=204)
def change_password(body: PasswordChange, request: Request, user: WebUser, db: DB) -> None:
    _throttle(request, user.email)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Your current password is wrong.")
    user.password_hash = hash_password(body.new_password)
    # Signs out every other device.
    keep = hash_token(request.cookies.get(COOKIE, ""))
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id, LoginSession.token_hash != keep))
    audit(db, request, "password.changed", user.id)
    db.commit()


@router.post("/me/delete", status_code=204)
def delete_me(body: AccountDelete, request: Request, response: Response, user: WebUser, db: DB) -> None:
    """Delete the account with all its files, projects, transcripts and keys. This cannot be undone."""
    _throttle(request, user.email)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "The password is wrong.")
    # Copies of people's voices must not stay behind at a provider.
    left = [
        v.name for v in db.scalars(select(CustomVoice).where(CustomVoice.user_id == user.id)) if not withdraw(db, v)
    ]
    if left and not body.leave_provider_copies:
        raise HTTPException(
            409, f"ElevenLabs could not delete these voices yet: {', '.join(left)}. They are switched off here. Check the "
            "connection in the Model center and try again.",
        )  # fmt: skip
    tests = list(db.scalars(select(ListeningTest.id).where(ListeningTest.user_id == user.id)))
    audit(db, request, "account.deleted", user.id)
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    storage.delete_user_files(user.id)
    for t in tests:
        storage.delete_listening(t)
    response.delete_cookie(COOKIE)
