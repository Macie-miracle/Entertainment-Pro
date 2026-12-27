"""Media files on local disk. Keys are generated here and never come from a user."""

import json
import shutil
from pathlib import Path

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audio
from .config import get_settings
from .models import MediaAsset, new_id

_KEEP_FREE = 500 * 1024 * 1024  # a completely full disk would also stop the database


def path_for(key: str) -> Path:
    return get_settings().media_root / key


def used_bytes(db: Session, user_id: str) -> int:
    return db.scalar(select(func.coalesce(func.sum(MediaAsset.size_bytes), 0)).where(MediaAsset.user_id == user_id))


def quota_bytes() -> int | None:
    """What each person may store. None when only the disk sets the limit."""
    return get_settings().storage_quota_mb * 1024 * 1024 or None


def frame_path(user_id: str, job_id: str) -> Path:
    """The still picture for a video that is waiting to be made. Beside the person's media, so it is deleted with it."""
    return get_settings().media_root / user_id / "frames" / f"{job_id}.png"


def add_file(db: Session, tmp: Path, *, user_id: str, name: str, source: str, project_id: str | None = None,
             ai_generated: bool = False, details: dict | None = None) -> MediaAsset:  # fmt: skip
    """Move a finished file into the library. Raises AudioError when it isn't playable media."""
    info = audio.probe(tmp)
    quota = quota_bytes()
    if quota is not None and used_bytes(db, user_id) + tmp.stat().st_size > quota:
        raise audio.AudioError("Your storage is full. Delete some files from the media library and try again.")
    if shutil.disk_usage(get_settings().data_dir).free < _KEEP_FREE:
        raise audio.AudioError("The disk this app runs on is almost full. Free up some space and try again.")
    asset_id = new_id()
    key = f"{user_id}/{asset_id}/original"
    dest = path_for(key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = tmp.stat().st_size
    shutil.move(tmp, dest)
    asset = MediaAsset(
        id=asset_id, user_id=user_id, project_id=project_id, name=name[:255], kind=info.kind, source=source,
        storage_key=key, format=info.format, size_bytes=size, duration_seconds=round(info.duration, 3),
        sample_rate=info.sample_rate, channels=info.channels, ai_generated=ai_generated, details=details or {},
    )  # fmt: skip
    db.add(asset)
    return asset


def delete_files(asset: MediaAsset) -> None:
    shutil.rmtree(path_for(asset.storage_key).parent, ignore_errors=True)


def delete_user_files(user_id: str) -> None:
    shutil.rmtree(get_settings().media_root / user_id, ignore_errors=True)


def delete_listening(test_id: str) -> None:
    shutil.rmtree(get_settings().listening_root / test_id, ignore_errors=True)


def converted(asset: MediaAsset, fmt: str) -> Path:
    """The asset in another audio format, converted once and kept beside the original."""
    dest = path_for(asset.storage_key).parent / f"export.{fmt}"
    if not dest.exists():
        tmp = dest.with_name(f"{new_id()}.tmp.{fmt}")
        try:
            audio.convert(path_for(asset.storage_key), tmp, fmt, ai_generated=asset.ai_generated)
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)
    return dest


def peaks(asset: MediaAsset, count: int = 800) -> list[float]:
    """The waveform's outline, worked out once so browsers don't have to decode the whole file."""
    dest = path_for(asset.storage_key).parent / "peaks.json"
    if not dest.exists():
        samples = np.abs(audio.decode_mono(path_for(asset.storage_key), 8_000))
        values = [round(float(part.max()), 3) for part in np.array_split(samples, min(count, len(samples)))]
        tmp = dest.with_name(f"{new_id()}.tmp.json")
        tmp.write_text(json.dumps(values))
        tmp.replace(dest)
    return json.loads(dest.read_text())
