import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from .db import Base


def new_id() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    """Always aware UTC in Python. SQLite drops the timezone, so it is put back on read."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


def _pk() -> Mapped[str]:
    return mapped_column(String(32), primary_key=True, default=new_id)


def _owner() -> Mapped[str]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


def _project() -> Mapped[str | None]:
    return mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = _pk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="user")
    is_active: Mapped[bool] = mapped_column(default=True)
    cloud_budget_usd: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = _owner()
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ProviderCredential(Base):
    __tablename__ = "provider_credentials"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    encrypted_key: Mapped[str] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, onupdate=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, onupdate=now)


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    project_id: Mapped[str | None] = _project()
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16))  # audio | video
    source: Mapped[str] = mapped_column(String(16))  # upload | recording | tts | enhance | change | design | video
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    format: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[float] = mapped_column(Float)
    sample_rate: Mapped[int] = mapped_column(Integer)
    channels: Mapped[int] = mapped_column(Integer)
    ai_generated: Mapped[bool] = mapped_column(default=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, index=True)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_queue", "status", "run_after"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    project_id: Mapped[str | None] = _project()
    type: Mapped[str] = mapped_column(String(16))  # tts | stt | enhance | clone | design | change | listen | video
    title: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    stage: Mapped[str] = mapped_column(String(120), default="Waiting for a worker")
    progress: Mapped[float] = mapped_column(Float, default=0)
    params: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, index=True)
    run_after: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Transcript(Base):
    __tablename__ = "transcripts"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    project_id: Mapped[str | None] = _project()
    media_id: Mapped[str | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(255))
    language: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(32))
    duration_seconds: Mapped[float] = mapped_column(Float)
    segments: Mapped[list] = mapped_column(JSON)  # [{start, end, text, speaker?}]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, onupdate=now)


class FavoriteVoice(Base):
    __tablename__ = "favorite_voices"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    voice_id: Mapped[str] = mapped_column(String(160), primary_key=True)


class PronunciationRule(Base):
    __tablename__ = "pronunciation_rules"
    __table_args__ = (UniqueConstraint("user_id", "language", "term"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    language: Mapped[str] = mapped_column(String(16))  # a language code, or "*" for every language
    term: Mapped[str] = mapped_column(String(120))
    replacement: Mapped[str] = mapped_column(String(240))


class CustomVoice(Base):
    """A cloned or designed voice. A clone only becomes ready once its speaker's recorded consent is verified."""

    __tablename__ = "custom_voices"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    kind: Mapped[str] = mapped_column(String(16))  # clone | design
    provider: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | ready | withdrawn
    voice_key: Mapped[str | None] = mapped_column(String(160), unique=True)  # the voice id used everywhere else
    external_id: Mapped[str | None] = mapped_column(String(80))  # set while the provider still holds the voice
    name: Mapped[str] = mapped_column(String(80))
    gender: Mapped[str] = mapped_column(String(16), default="unspecified")
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)
    # Clones only
    speaker_name: Mapped[str | None] = mapped_column(String(80))
    statement: Mapped[str | None] = mapped_column(Text)
    statement_language: Mapped[str | None] = mapped_column(String(16))
    statement_code: Mapped[str | None] = mapped_column(String(120))  # the words, in order
    speaker_token: Mapped[str | None] = mapped_column(String(80), unique=True)  # lets the speaker withdraw
    checks: Mapped[dict | None] = mapped_column(JSON)
    consented_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    withdrawn_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ListeningTest(Base):
    """The fixed Khmer sentences in one voice, for native speakers to rate."""

    __tablename__ = "listening_tests"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    voice_id: Mapped[str] = mapped_column(String(160))
    voice_name: Mapped[str] = mapped_column(String(120))
    provider: Mapped[str] = mapped_column(String(32))
    ready: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)


class ListeningRating(Base):
    __tablename__ = "listening_ratings"
    test_id: Mapped[str] = mapped_column(ForeignKey("listening_tests.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    sentence: Mapped[int] = mapped_column(Integer, primary_key=True)
    read_correctly: Mapped[bool] = mapped_column()
    naturalness: Mapped[int] = mapped_column(Integer)  # 1 to 5
    native_speaker: Mapped[bool] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)


class UsageEvent(Base):
    __tablename__ = "usage_events"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _owner()
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(32))
    characters: Mapped[int] = mapped_column(Integer, default=0)
    audio_seconds: Mapped[float] = mapped_column(Float, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = _pk()
    # Kept after the account is deleted, so not a foreign key.
    user_id: Mapped[str | None] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(String(255), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now, index=True)
