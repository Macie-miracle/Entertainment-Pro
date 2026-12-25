"""Model center, API keys, usage and administration."""

import re
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import func, select

from ..config import get_settings
from ..deps import DB, AdminUser, CurrentUser, WebUser, audit, owned
from ..engines import CLOUD, local
from ..engines.base import EngineError
from ..engines.catalog import LOCAL_STT, PACKS
from ..engines.local import installed
from ..jobs import cloud_spend, month_start
from ..languages import LANGUAGES
from ..models import ApiKey, AuditLog, Job, MediaAsset, ProviderCredential, UsageEvent, User, now
from ..security import decrypt, encrypt, hash_token, limiter, new_token
from .schemas import Out, UserOut

router = APIRouter()
Provider = Literal["azure", "elevenlabs"]


class ProviderOut(BaseModel):
    id: str
    name: str
    is_cloud: bool
    connected: bool
    region: str | None = None
    usd_per_1k_chars: float
    usd_per_audio_hour: float


class PackOut(BaseModel):
    id: str
    purpose: str
    license: str
    commercial_use: str
    languages: list[str]
    size_mb: int
    installed: bool


class LanguageOut(BaseModel):
    code: str
    name: str
    local_stt: str | None


class ModelCenter(BaseModel):
    providers: list[ProviderOut]
    packs: list[PackOut]
    languages: list[LanguageOut]


class CredentialIn(BaseModel):
    key: Annotated[SecretStr, Field(min_length=8, max_length=400)]
    region: str | None = None


@router.get("/models", tags=["Models"])
def model_center(user: CurrentUser, db: DB) -> ModelCenter:
    saved = {c.provider: c for c in db.scalars(select(ProviderCredential).where(ProviderCredential.user_id == user.id))}
    providers = [
        ProviderOut(
            id=e.id, name=e.name, is_cloud=e.is_cloud, connected=not e.is_cloud or e.id in saved,
            region=saved[e.id].region if e.id in saved else None,
            usd_per_1k_chars=e.usd_per_1k_chars, usd_per_audio_hour=e.usd_per_audio_hour,
        )
        for e in (local, *CLOUD.values())
    ]  # fmt: skip
    return ModelCenter(
        providers=providers,
        packs=[
            PackOut(id=p.id, purpose=p.purpose, license=p.license, commercial_use=p.commercial_use,
                    languages=list(p.languages), size_mb=p.size_mb, installed=installed(p))
            for p in PACKS
        ],
        languages=[LanguageOut(code=c, name=n, local_stt=LOCAL_STT.get(c)) for c, n in LANGUAGES.items()],
    )  # fmt: skip


def _voice_count(provider: str, key: str, region: str | None) -> int:
    try:
        return len(CLOUD[provider](key, region).voices())
    except EngineError as e:
        raise HTTPException(422, str(e)) from None


class CheckOut(BaseModel):
    voices: int


@router.put("/models/providers/{provider}", tags=["Models"])
def connect_provider(provider: Provider, body: CredentialIn, request: Request, user: WebUser, db: DB) -> CheckOut:
    """Checks the key against the provider, then stores it encrypted. It is never shown again."""
    if not limiter.allow(f"provider:{user.id}", 20, 600):
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    key = body.key.get_secret_value().strip()
    if not key.isascii() or not key.isprintable():
        raise HTTPException(422, "That does not look like a key. Copy it again from the provider.")
    region = (body.region or "").strip().lower().replace(" ", "") or None
    # The region becomes part of the address we call, so nothing but a plain name may pass.
    if provider == "azure" and not re.fullmatch(r"[a-z0-9]{3,30}", region or ""):
        raise HTTPException(422, "Enter the resource's region, for example southeastasia.")
    if provider != "azure":
        region = None
    count = _voice_count(provider, key, region)
    db.merge(
        ProviderCredential(
            user_id=user.id, provider=provider, encrypted_key=encrypt(key), region=region, updated_at=now()
        )
    )
    audit(db, request, "provider.connected", user.id, provider)
    db.commit()
    return CheckOut(voices=count)


@router.post("/models/providers/{provider}/check", tags=["Models"])
def check_provider(provider: Provider, user: WebUser, db: DB) -> CheckOut:
    c = db.get(ProviderCredential, (user.id, provider))
    if c is None:
        raise HTTPException(404, "Not found.")
    key = decrypt(c.encrypted_key)
    if key is None:
        raise HTTPException(422, "The saved key can no longer be read. Enter it again.")
    return CheckOut(voices=_voice_count(provider, key, c.region))


@router.delete("/models/providers/{provider}", status_code=204, tags=["Models"])
def disconnect_provider(provider: Provider, request: Request, user: WebUser, db: DB) -> None:
    if c := db.get(ProviderCredential, (user.id, provider)):
        db.delete(c)
        audit(db, request, "provider.removed", user.id, provider)
        db.commit()


# -- API keys -------------------------------------------------------------------------------------------------


class KeyIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]


class KeyOut(Out):
    id: str
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None


class NewKeyOut(KeyOut):
    key: str = Field(description="Shown once.")


@router.get("/api-keys", tags=["API keys"])
def list_keys(user: WebUser, db: DB) -> list[KeyOut]:
    keys = db.scalars(select(ApiKey).where(ApiKey.user_id == user.id).order_by(ApiKey.created_at.desc()))
    return [KeyOut.model_validate(k) for k in keys]


@router.post("/api-keys", status_code=201, tags=["API keys"])
def create_key(body: KeyIn, request: Request, user: WebUser, db: DB) -> NewKeyOut:
    if db.scalar(select(func.count()).select_from(ApiKey).where(ApiKey.user_id == user.id)) >= 25:
        raise HTTPException(422, "You can have up to 25 keys. Delete one first.")
    token = new_token("ve_")
    k = ApiKey(user_id=user.id, name=body.name, prefix=token[:9], key_hash=hash_token(token))
    db.add(k)
    audit(db, request, "api_key.created", user.id, body.name)
    db.commit()
    return NewKeyOut(**KeyOut.model_validate(k).model_dump(), key=token)


@router.delete("/api-keys/{key_id}", status_code=204, tags=["API keys"])
def delete_key(key_id: str, request: Request, user: WebUser, db: DB) -> None:
    k = owned(db, ApiKey, key_id, user)
    audit(db, request, "api_key.deleted", user.id, k.name)
    db.delete(k)
    db.commit()


# -- usage ----------------------------------------------------------------------------------------------------


class UsageRow(BaseModel):
    kind: str
    provider: str
    requests: int
    characters: int
    audio_seconds: float
    cost_usd: float


class UsageOut(BaseModel):
    since: datetime
    rows: list[UsageRow]
    cloud_spend_usd: float
    cloud_budget_usd: float


def _usage_rows(db: DB, *where) -> list[UsageRow]:
    q = (
        select(UsageEvent.kind, UsageEvent.provider, func.count(func.distinct(UsageEvent.job_id)),
               func.sum(UsageEvent.characters), func.sum(UsageEvent.audio_seconds), func.sum(UsageEvent.cost_usd))
        .where(*where).group_by(UsageEvent.kind, UsageEvent.provider).order_by(UsageEvent.kind, UsageEvent.provider)
    )  # fmt: skip
    return [
        UsageRow(kind=k, provider=p, requests=n, characters=c, audio_seconds=round(s, 1), cost_usd=round(u, 4))
        for k, p, n, c, s, u in db.execute(q)
    ]


@router.get("/usage", tags=["Usage"])
def usage(user: CurrentUser, db: DB) -> UsageOut:
    """This calendar month, UTC."""
    since = month_start()
    return UsageOut(
        since=since, rows=_usage_rows(db, UsageEvent.user_id == user.id, UsageEvent.created_at >= since),
        cloud_spend_usd=round(cloud_spend(db, user.id), 4), cloud_budget_usd=user.cloud_budget_usd,
    )  # fmt: skip


# -- administration -------------------------------------------------------------------------------------------


class Overview(BaseModel):
    users: int
    active_users_30d: int
    queued: int
    running: int
    succeeded_30d: int
    failed_30d: int
    average_job_seconds: float | None
    storage_bytes: int
    usage_30d: list[UsageRow]
    signup_open: bool


class AdminUserPatch(BaseModel):
    is_active: bool | None = None
    role: Literal["user", "admin"] | None = None


class AuditOut(Out):
    id: str
    user_id: str | None
    action: str
    detail: str
    ip: str
    created_at: datetime


@router.get("/admin/overview", tags=["Administration"])
def overview(_: AdminUser, db: DB) -> Overview:
    since = now() - timedelta(days=30)
    counts = dict(
        db.execute(
            select(Job.status, func.count()).where(Job.status.in_(("queued", "running"))).group_by(Job.status)
        ).all()
    )
    ended = dict(
        db.execute(select(Job.status, func.count()).where(Job.finished_at >= since).group_by(Job.status)).all()
    )
    times = db.execute(
        select(Job.started_at, Job.finished_at).where(Job.status == "succeeded", Job.finished_at >= since)
        .order_by(Job.finished_at.desc()).limit(200)
    ).all()  # fmt: skip
    return Overview(
        users=db.scalar(select(func.count()).select_from(User)),
        active_users_30d=db.scalar(select(func.count(func.distinct(Job.user_id))).where(Job.created_at >= since)),
        queued=counts.get("queued", 0), running=counts.get("running", 0),
        succeeded_30d=ended.get("succeeded", 0), failed_30d=ended.get("failed", 0),
        average_job_seconds=round(sum((f - s).total_seconds() for s, f in times) / len(times), 1) if times else None,
        storage_bytes=db.scalar(select(func.coalesce(func.sum(MediaAsset.size_bytes), 0))),
        usage_30d=_usage_rows(db, UsageEvent.created_at >= since), signup_open=get_settings().allow_signup,
    )  # fmt: skip


@router.get("/admin/users", tags=["Administration"])
def admin_users(_: AdminUser, db: DB, q: str = "", limit: Annotated[int, Query(ge=1, le=200)] = 100) -> list[UserOut]:
    query = select(User).order_by(User.created_at.desc()).limit(limit)
    if q:
        query = query.where(User.email.icontains(q, autoescape=True) | User.name.icontains(q, autoescape=True))
    return [UserOut.model_validate(u) for u in db.scalars(query)]


@router.patch("/admin/users/{user_id}", tags=["Administration"])
def admin_update_user(user_id: str, body: AdminUserPatch, request: Request, admin: AdminUser, db: DB) -> UserOut:
    if user_id == admin.id:
        raise HTTPException(422, "You can't change your own role or deactivate yourself.")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Not found.")
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(user, field, value)
    audit(db, request, "admin.user_updated", admin.id, f"{user.id}: {changes}")
    db.commit()
    return UserOut.model_validate(user)


@router.get("/admin/audit", tags=["Administration"])
def audit_log(_: AdminUser, db: DB, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> list[AuditOut]:
    return [
        AuditOut.model_validate(a)
        for a in db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    ]
