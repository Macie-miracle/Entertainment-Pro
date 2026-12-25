from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserOut(Out):
    id: str
    email: str
    name: str
    role: str
    is_active: bool
    cloud_budget_usd: float
    created_at: datetime


class MediaOut(Out):
    id: str
    project_id: str | None
    name: str
    kind: str
    source: str
    format: str
    size_bytes: int
    duration_seconds: float
    sample_rate: int
    channels: int
    ai_generated: bool
    details: dict
    created_at: datetime


class JobOut(Out):
    id: str
    project_id: str | None
    type: str
    title: str
    status: str
    stage: str
    progress: float
    result: dict | None
    error: str | None
    estimated_cost_usd: float
    created_at: datetime
    finished_at: datetime | None


class TranscriptSummary(Out):
    id: str
    project_id: str | None
    media_id: str | None
    title: str
    language: str
    provider: str
    duration_seconds: float
    created_at: datetime
    updated_at: datetime


class SegmentIO(BaseModel):
    start: float
    end: float
    text: str
    speaker: str | None = None


class TranscriptOut(TranscriptSummary):
    segments: list[SegmentIO]
