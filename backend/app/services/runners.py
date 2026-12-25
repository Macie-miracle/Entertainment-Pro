"""What the worker does for each type of job."""

import hashlib
import re

import numpy as np

from .. import audio, storage
from ..engines import CLOUD, local, user_engines
from ..engines.base import SAMPLE_RATE, Engine, EngineError, Voice
from ..jobs import JobContext
from ..models import MediaAsset, Project, Transcript, now
from .enhance import EnhanceOptions, enhance, measure
from .script import parse_turns, split_text

# Local models sound best on short passages; cloud ones on longer ones, and each call has overhead.
CHUNK_CHARS = {"local": 300, "azure": 2500, "elevenlabs": 2500}


def engine_named(provider: str) -> Engine | type:
    return local if provider == "local" else CLOUD[provider]


def tts_cost(provider: str, characters: int) -> float:
    return round(characters / 1000 * engine_named(provider).usd_per_1k_chars, 6)


def stt_cost(provider: str, seconds: float) -> float:
    return round(seconds / 3600 * engine_named(provider).usd_per_audio_hour, 6)


def _own_project(ctx: JobContext) -> str | None:
    """The project may have been deleted while the job waited."""
    pid = ctx.job.project_id
    return pid if pid and ctx.db.get(Project, pid) else None


def _source(ctx: JobContext) -> MediaAsset:
    asset = ctx.db.get(MediaAsset, ctx.job.params["media_id"])
    if asset is None or asset.user_id != ctx.job.user_id:
        raise EngineError("The source file was deleted.")
    return asset


def run_tts(ctx: JobContext) -> dict:
    """params: text, language, cast {name|"": [voices, best first]}, speed, pitch, pause, format, style, title.

    The cast holds full voice records, so a job doesn't depend on a provider's voice list answering later."""
    p = ctx.job.params
    ctx.progress(0.01, "Preparing the script")
    engines = user_engines(ctx.db, ctx.job.user_id)
    turns = parse_turns(p["text"], [name for name in p["cast"] if name])
    parts: list[np.ndarray] = []
    pause = np.zeros(int(p["pause"] * SAMPLE_RATE), np.float32)
    used: dict[str, Voice] = {}
    chosen: dict[str, Voice] = {}  # once a speaker has been heard, their voice never changes
    total = sum(len(t.text) for t in turns)
    done = 0

    for turn in turns:
        role = turn.speaker if turn.speaker in p["cast"] else ""
        options = [Voice(**v) for v in p["cast"][role] if v["provider"] in engines]
        if role in chosen:
            options = [chosen[role]]
        if not options:
            raise EngineError("The chosen voice is no longer available. Pick another one.")
        for i, voice in enumerate(options):
            try:
                spoken = []
                for chunk in split_text(turn.text, CHUNK_CHARS[voice.provider]):
                    ctx.progress(0.02 + 0.9 * min(done / total, 1), f"Speaking with {voice.name}")
                    spoken.append(_speak(ctx, engines[voice.provider], voice, chunk, p["language"], p.get("style")))
                    done += len(chunk)
                break
            except EngineError:
                # Falls back only in automatic mode, and only to a voice the user's approved cost covers.
                if i + 1 == len(options):
                    raise
        chosen[role] = used[voice.id] = voice
        for s in spoken:
            if parts:
                parts.append(pause)
            parts.append(s)

    if not parts:
        raise EngineError("There is nothing to read in this text.")
    ctx.progress(0.94, "Saving the audio")
    tmp = ctx.workdir / f"out.{p['format']}"
    audio.write_samples(np.concatenate(parts), SAMPLE_RATE, tmp, p["format"], pitch=p["pitch"], tempo=p["speed"])
    voices = [{"id": v.id, "name": v.name, "provider": v.provider, "license": v.license} for v in used.values()]
    asset = storage.add_file(
        ctx.db, tmp, user_id=ctx.job.user_id, name=f"{_filename(p['title'])}.{p['format']}", source="tts",
        project_id=_own_project(ctx), ai_generated=True, details={"voices": voices, "language": p["language"]},
    )  # fmt: skip
    ctx.db.commit()
    return {"media_id": asset.id, "duration_seconds": asset.duration_seconds, "voices": voices}


def _speak(ctx: JobContext, engine: Engine, voice: Voice, text: str, language: str, style: str | None) -> np.ndarray:
    # Finished pieces are kept until the job ends, so a retry never pays for the same text twice.
    digest = hashlib.sha256("\0".join((voice.id, language, style or "", text)).encode()).hexdigest()[:32]
    cache = ctx.workdir / f"{digest}.npy"
    if cache.exists():
        return np.load(cache)
    with ctx.heartbeat():
        samples = engine.synthesize(text, voice, language, style)
    ctx.usage(engine.id, characters=len(text), audio_seconds=round(len(samples) / SAMPLE_RATE, 3),
              cost=tts_cost(engine.id, len(text)))  # fmt: skip
    tmp = cache.with_suffix(".tmp.npy")
    np.save(tmp, samples)
    tmp.replace(cache)
    return samples


def _filename(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title).strip()[:80] or "Speech"


def run_stt(ctx: JobContext) -> dict:
    """params: media_id, language|None, providers [best first], vocabulary, title"""
    p = ctx.job.params
    ctx.progress(0.01, "Opening the file")
    asset = _source(ctx)
    engines = user_engines(ctx.db, ctx.job.user_id)
    options = [engines[x] for x in p["providers"] if x in engines]
    if not options:
        raise EngineError("The chosen provider is no longer connected.")
    # Engines write temporary files beside their input, which must land in the work folder.
    src = ctx.workdir / "source"
    if not src.exists():
        src.symlink_to(storage.path_for(asset.storage_key).resolve())
    for i, engine in enumerate(options):
        try:
            with ctx.heartbeat():
                out = engine.transcribe(src, p["language"], p["vocabulary"], ctx.progress)
            break
        except EngineError:
            if i + 1 == len(options):
                raise
    ctx.usage(engine.id, audio_seconds=asset.duration_seconds, cost=stt_cost(engine.id, asset.duration_seconds))
    t = Transcript(
        user_id=ctx.job.user_id, project_id=_own_project(ctx), media_id=asset.id, title=p["title"],
        language=out.language, provider=engine.id, duration_seconds=asset.duration_seconds,
        segments=[s.as_dict() for s in out.segments],
    )  # fmt: skip
    ctx.db.add(t)
    ctx.db.commit()
    return {"transcript_id": t.id, "language": t.language, "segments": len(t.segments), "provider": engine.id}


def run_enhance(ctx: JobContext) -> dict:
    """params: media_id, options, format"""
    p = ctx.job.params
    asset = _source(ctx)
    src = storage.path_for(asset.storage_key)
    with ctx.heartbeat():
        ctx.progress(0.05, "Measuring the original")
        before = measure(src)
        ctx.progress(0.3, "Improving the audio")
        tmp = ctx.workdir / f"out.{p['format']}"
        enhance(src, tmp, p["format"], EnhanceOptions(**p["options"]), asset.ai_generated)
        ctx.progress(0.8, "Measuring the result")
        after = measure(tmp)
    ctx.usage("local", audio_seconds=asset.duration_seconds)
    stem = asset.name.rsplit(".", 1)[0]
    out = storage.add_file(
        ctx.db, tmp, user_id=ctx.job.user_id, name=f"{_filename(stem)} (enhanced).{p['format']}", source="enhance",
        project_id=_own_project(ctx), ai_generated=asset.ai_generated,
        details={"original_id": asset.id, "enhanced_at": now().isoformat()},
    )  # fmt: skip
    ctx.db.commit()
    return {"media_id": out.id, "before": before.model_dump(), "after": after.model_dump()}


RUNNERS = {"tts": run_tts, "stt": run_stt, "enhance": run_enhance}
