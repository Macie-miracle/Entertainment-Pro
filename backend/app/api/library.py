"""Projects and media files."""

import re
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import audio, storage
from ..config import get_settings
from ..deps import DB, CurrentUser, check_project, owned
from ..models import Job, MediaAsset, Project, Transcript, new_id
from .schemas import MediaOut, Name, Out

router = APIRouter()


class ProjectIn(BaseModel):
    name: Name
    description: str = Field("", max_length=2000)


class ProjectOut(Out):
    id: str
    name: str
    description: str
    created_at: datetime
    updated_at: datetime
    media_count: int = 0
    transcript_count: int = 0


def _with_counts(db: DB, projects: list[Project]) -> list[ProjectOut]:
    ids = [p.id for p in projects]

    def counts(model):
        return dict(
            db.execute(
                select(model.project_id, func.count()).where(model.project_id.in_(ids)).group_by(model.project_id)
            ).all()
        )

    media, transcripts = counts(MediaAsset), counts(Transcript)
    return [
        ProjectOut.model_validate(p).model_copy(
            update={"media_count": media.get(p.id, 0), "transcript_count": transcripts.get(p.id, 0)}
        )
        for p in projects
    ]


@router.get("/projects", tags=["Projects"])
def list_projects(user: CurrentUser, db: DB) -> list[ProjectOut]:
    return _with_counts(
        db, list(db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.updated_at.desc())))
    )


@router.post("/projects", status_code=201, tags=["Projects"])
def create_project(body: ProjectIn, user: CurrentUser, db: DB) -> ProjectOut:
    p = Project(user_id=user.id, **body.model_dump())
    db.add(p)
    db.commit()
    return _with_counts(db, [p])[0]


@router.get("/projects/{project_id}", tags=["Projects"])
def get_project(project_id: str, user: CurrentUser, db: DB) -> ProjectOut:
    return _with_counts(db, [owned(db, Project, project_id, user)])[0]


@router.put("/projects/{project_id}", tags=["Projects"])
def update_project(project_id: str, body: ProjectIn, user: CurrentUser, db: DB) -> ProjectOut:
    p = owned(db, Project, project_id, user)
    p.name, p.description = body.name, body.description
    db.commit()
    return _with_counts(db, [p])[0]


@router.delete("/projects/{project_id}", status_code=204, tags=["Projects"])
def delete_project(project_id: str, user: CurrentUser, db: DB) -> None:
    """Files and transcripts stay in the library, outside any project."""
    db.delete(owned(db, Project, project_id, user))
    db.commit()


# -- media ----------------------------------------------------------------------------------------------------


class MediaPage(BaseModel):
    items: list[MediaOut]
    total: int
    used_bytes: int
    quota_bytes: int | None = Field(description="None when only the disk sets the limit.")


class MediaUpdate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=255)] | None = None
    project_id: str | None = None


@router.get("/media", tags=["Media"])
def list_media(
    user: CurrentUser, db: DB, q: str = "", source: Literal["upload", "recording", "tts", "enhance", "change", "design", "video"] | None = None,
    project_id: str | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> MediaPage:  # fmt: skip
    query = select(MediaAsset).where(MediaAsset.user_id == user.id)
    if q:
        query = query.where(MediaAsset.name.icontains(q, autoescape=True))
    if source:
        query = query.where(MediaAsset.source == source)
    if project_id:
        query = query.where(MediaAsset.project_id == project_id)
    items = db.scalars(query.order_by(MediaAsset.created_at.desc()).limit(limit).offset(offset))
    return MediaPage(
        items=[MediaOut.model_validate(m) for m in items],
        total=db.scalar(select(func.count()).select_from(query.subquery())),
        used_bytes=storage.used_bytes(db, user.id), quota_bytes=storage.quota_bytes(),
    )  # fmt: skip


@router.post("/media", status_code=201, tags=["Media"])
def upload(
    user: CurrentUser, db: DB, file: Annotated[UploadFile, File()], project_id: Annotated[str | None, Form()] = None,
    source: Annotated[Literal["upload", "recording", "tts"], Form(description="tts marks it as AI-generated.")] = "upload",
) -> MediaOut:  # fmt: skip
    check_project(db, project_id, user)
    limit = get_settings().max_upload_mb * 1024 * 1024
    tmp = get_settings().work_root / f"upload-{new_id()}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        size = 0
        with tmp.open("wb") as out:
            while block := file.file.read(1024 * 1024):
                size += len(block)
                if size > limit:
                    raise HTTPException(413, f"This file is larger than {get_settings().max_upload_mb} MB.")
                out.write(block)
        info = audio.probe(tmp)
        if info.duration > get_settings().max_audio_minutes * 60:
            raise HTTPException(413, f"This file is longer than {get_settings().max_audio_minutes} minutes.")
        name = re.sub(r"[\x00-\x1f/\\]", " ", file.filename or "").strip() or "Untitled"
        asset = storage.add_file(db, tmp, user_id=user.id, name=name, source=source, project_id=project_id,
                                 ai_generated=source == "tts")  # fmt: skip
        db.commit()
    except audio.AudioError as e:
        raise HTTPException(422, str(e)) from None
    finally:
        tmp.unlink(missing_ok=True)
    return MediaOut.model_validate(asset)


@router.get("/media/{media_id}", tags=["Media"])
def get_media(media_id: str, user: CurrentUser, db: DB) -> MediaOut:
    return MediaOut.model_validate(owned(db, MediaAsset, media_id, user))


@router.patch("/media/{media_id}", tags=["Media"])
def update_media(media_id: str, body: MediaUpdate, user: CurrentUser, db: DB) -> MediaOut:
    m = owned(db, MediaAsset, media_id, user)
    if body.name is not None:
        m.name = body.name
    if "project_id" in body.model_fields_set:
        check_project(db, body.project_id, user)
        m.project_id = body.project_id
    db.commit()
    return MediaOut.model_validate(m)


@router.delete("/media/{media_id}", status_code=204, tags=["Media"])
def delete_media(media_id: str, user: CurrentUser, db: DB) -> None:
    m = owned(db, MediaAsset, media_id, user)
    busy = db.scalars(select(Job).where(Job.user_id == user.id, Job.status.in_(("queued", "running"))))
    if any(
        m.id in (j.params.get("media_id"), j.params.get("consent_id"), *j.params.get("sample_ids", ())) for j in busy
    ):
        raise HTTPException(409, "A job is using this file. Wait for it to finish or cancel it first.")
    db.delete(m)
    db.commit()
    storage.delete_files(m)


# Uploaded files are served from the app's own address, so nothing in them may run as a page.
_SAFE = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'",
         "Cache-Control": "private, max-age=3600"}  # fmt: skip


@router.get("/media/{media_id}/stream", tags=["Media"], response_class=FileResponse)
def stream_media(media_id: str, user: CurrentUser, db: DB) -> FileResponse:
    """The audio for playback, as MP3. Supports range requests."""
    m = owned(db, MediaAsset, media_id, user)
    return FileResponse(_convert(m, "mp3"), media_type="audio/mpeg", headers=_SAFE)


@router.get("/media/{media_id}/video", tags=["Media"], response_class=FileResponse)
def watch_media(media_id: str, user: CurrentUser, db: DB) -> FileResponse:
    """A video made in this app, for playback. Supports range requests."""
    m = owned(db, MediaAsset, media_id, user)
    if m.source != "video":
        raise HTTPException(404, "Not found.")
    return FileResponse(storage.path_for(m.storage_key), media_type="video/mp4", headers=_SAFE)


@router.get("/media/{media_id}/peaks", tags=["Media"])
def media_peaks(media_id: str, user: CurrentUser, db: DB) -> list[float]:
    """Loudness over time, from 0 to 1, for drawing a waveform."""
    try:
        return storage.peaks(owned(db, MediaAsset, media_id, user))
    except audio.AudioError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/media/{media_id}/download", tags=["Media"], response_class=FileResponse)
def download_media(
    media_id: str,
    user: CurrentUser,
    db: DB,
    format: Literal["original", "mp3", "wav", "aac", "flac", "ogg"] = "original",
) -> FileResponse:
    m = owned(db, MediaAsset, media_id, user)
    if format == "original":
        return FileResponse(
            storage.path_for(m.storage_key), media_type="application/octet-stream", filename=m.name, headers=_SAFE
        )
    stem = m.name.rsplit(".", 1)[0] or m.name
    return FileResponse(
        _convert(m, format), media_type=audio.FORMATS[format]["mime"], filename=f"{stem}.{format}", headers=_SAFE
    )


def _convert(m: MediaAsset, fmt: str):
    try:
        return storage.converted(m, fmt)
    except audio.AudioError as e:
        raise HTTPException(422, str(e)) from None
