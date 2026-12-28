"""What the worker does for each type of job."""

import hashlib
import json
import re
import shutil

import numpy as np
from sqlalchemy import update

from .. import audio, storage
from ..config import get_settings
from ..engines import CLOUD, as_voice, local, user_engines
from ..engines.base import SAMPLE_RATE, Engine, EngineError, Segment, Voice
from ..engines.catalog import WHISPER
from ..engines.elevenlabs import USD_PER_CHANGED_MINUTE
from ..engines.local import installed
from ..jobs import JobContext
from ..models import CustomVoice, ListeningTest, MediaAsset, Project, Transcript, User, now
from . import video, voicefx, voices
from .enhance import EnhanceOptions, enhance, measure
from .khmer import spell_out
from .khmer_test_set import SENTENCES
from .script import parse_turns, split_text
from .voices import is_usable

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
    if not is_usable(ctx.db, voice):
        raise EngineError(f"{voice.name} can no longer be used: the voice was deleted or its consent was withdrawn.")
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


# -- cloned and designed voices, voice changer, listening test -------------------------------------------------

SAMPLE_LINE = {
    "en": "Thank you for listening. This is how my new voice sounds when it reads a sentence.",
    "km": "សូមអរគុណសម្រាប់ការស្តាប់។ នេះជាសំឡេងថ្មីរបស់ខ្ញុំ នៅពេលអានប្រយោគមួយ។",
}
DESIGN_PREVIEWS = 3
# ElevenLabs takes a limited length for each call, so long recordings are cut at their quietest moments.
_CHANGE_SECONDS = 270


def _sample_language(provider: str, language: str) -> str:
    """The model on this server only speaks English, whatever language the statement was read in."""
    return "en" if provider == "local" else language


def clone_cost(provider: str, transcriber: str, statement_seconds: float, language: str) -> float:
    line = SAMPLE_LINE[_sample_language(provider, language)]
    return round(stt_cost(transcriber, statement_seconds) + tts_cost(provider, len(line)), 6)


def design_cost(text: str) -> float:
    """ElevenLabs doesn't publish a price for this, so it is counted as speaking the text once for each preview."""
    return round(tts_cost("elevenlabs", len(text)) * DESIGN_PREVIEWS, 6)


def change_cost(seconds: float) -> float:
    return round(seconds / 60 * USD_PER_CHANGED_MINUTE, 6)


def _named(file, params: dict, path) -> str:
    """What the person calls a recording, for messages about it."""
    for media_id in (*params["sample_ids"], params["consent_id"]):
        asset, where = file(media_id)
        if where == path:
            return f"“{asset.name}”"
    return "A recording"


def run_clone(ctx: JobContext) -> dict:
    """params: voice_id, sample_ids, consent_id, transcriber

    Nothing is cloned until the speaker's statement has passed every check."""
    p = ctx.job.params
    v = ctx.db.get(CustomVoice, p["voice_id"])
    if v is not None and v.status == "ready":  # a worker stopped after the voice was made
        return {"voice_id": v.id, **v.checks}
    if v is None or v.status != "draft":
        raise EngineError("This voice was deleted.")
    owner = ctx.db.get(User, v.user_id).name
    language = v.statement_language
    engines = user_engines(ctx.db, v.user_id)
    if v.provider not in engines or p["transcriber"] not in engines:
        raise EngineError("The chosen provider is no longer connected.")

    def file(media_id: str):
        asset = ctx.db.get(MediaAsset, media_id)
        if asset is None or asset.user_id != v.user_id:
            raise EngineError("One of the recordings was deleted.")
        return asset, storage.path_for(asset.storage_key)

    ctx.progress(0.05, "Listening to the statement")
    asset, path = file(p["consent_id"])
    with ctx.heartbeat():
        recording = audio.decode_mono(path, voices.RATE)
        if sum(len(r) for _, r in local.speech_regions(recording)) < voices.RATE:
            raise EngineError("No speech was found in step 1. Check that your microphone picks up sound, or upload an "
                              "audio or video file of the speaker reading the statement.")  # fmt: skip
    engine = engines[p["transcriber"]]
    heard_file = ctx.workdir / "heard.json"
    if not heard_file.exists():
        src = ctx.workdir / "statement"
        if not src.exists():
            src.symlink_to(path.resolve())
        with ctx.heartbeat():
            heard = [s.as_dict() for s in engine.transcribe(src, language, [], lambda *_: None).segments]
        ctx.usage(engine.id, audio_seconds=asset.duration_seconds, cost=stt_cost(engine.id, asset.duration_seconds))
        heard_file.write_text(json.dumps(heard))
    try:
        with ctx.heartbeat():
            statement = voices.find_statement(
                v, owner, [Segment(**s) for s in json.loads(heard_file.read_text())],
                (lambda a, b: local.listen(recording[int(a * voices.RATE) : int(b * voices.RATE)], language))
                if engine is local else None,
            )  # fmt: skip
    except voices.StatementMissing as e:
        with ctx.heartbeat():
            other = language == "en" and installed(WHISPER) and local.sounds_like(recording) != "en"
        raise EngineError(f"{e} The speech in it doesn't sound like English. The statement can also be read in Khmer."
                          if other else str(e)) from None  # fmt: skip

    ctx.progress(0.3, "Finding the speaker's voice")
    with ctx.heartbeat():
        read = recording[int(statement.start * voices.RATE) : int(statement.end * voices.RATE)]
        spoken = [r for _, r in local.speech_regions(read)]
        speaker = voices.one_speaker(np.concatenate(spoken) if spoken else read)
        found: list[voices.Speech] = []
        for extra in voices.different_files([path, *(file(i)[1] for i in p["sample_ids"])]):
            speech = voices.speech_of(speaker, extra)
            # The pieces can only add up to the speaker's voice. This is the same check on all of them together.
            same = float(speaker @ voices.speaker_print(speech.samples())) if speech.pieces else 0.0
            if same < voices.SAME_SPEAKER:
                raise EngineError(f"{_named(file, p, extra)} doesn't sound like the same person as the statement. Only the "
                                  "speaker can agree. Remove this file, or let the person in it read the "
                                  "statement.")  # fmt: skip
            found.append(speech)
        # Free speech sounds livelier than reading, so the extra recordings come first.
        found = [*found[1:], found[0]]
        speech = np.concatenate([f.samples() for f in found])
        seconds = len(speech) / voices.RATE
        if seconds < voices.MIN_SPEECH_SECONDS:
            raise EngineError(f"Only {seconds:.0f} seconds of {v.speaker_name}'s speech were found. At least "
                              f"{voices.MIN_SPEECH_SECONDS} are needed, better 30. Add another recording in "
                              "step 2.")  # fmt: skip
        samples_wav = ctx.workdir / "speech.wav"
        audio.write_raw_wav(speech, voices.RATE, samples_wav)
        quality = measure(samples_wav)
        if quality.clipped_samples > 1000:
            raise EngineError("The recordings are distorted because they were recorded too loud. Record them again.")
        same = float(speaker @ voices.speaker_print(speech[: 60 * voices.RATE]))

    ctx.progress(0.55, "Making the voice")
    folder = get_settings().voices_root / v.id
    folder.mkdir(parents=True, exist_ok=True)
    external = None
    if v.provider == "local":
        # Cut from the original at full quality. The model works best with about 20 seconds.
        _reference(found, folder / "reference.wav")
        key = f"local:clone:{v.id}"
    else:
        upload = ctx.workdir / "upload.mp3"
        _reference(found, ctx.workdir / "upload.wav", 120)
        audio.convert(ctx.workdir / "upload.wav", upload, "mp3")
        with ctx.heartbeat():
            external = engines[v.provider].clone(v.name, upload, "Made in Vocal Expert AI with the speaker's consent")
        key = f"{v.provider}:{external}"
    checks = {"samples_seconds": round(seconds, 1), "signal_to_noise_db": quality.signal_to_noise_db,
              "statement_match": statement.match, "speaker_match": round(same, 2), "similarity": None,
              "left_out_seconds": round(sum(f.left_out for f in found), 1),
              "cleaned": any(f.cleaned for f in found)}  # fmt: skip
    # The voice may have been deleted while this ran, and then it must not come back.
    ready = ctx.db.execute(
        update(CustomVoice).where(CustomVoice.id == v.id, CustomVoice.status == "draft")
        .values(status="ready", voice_key=key, external_id=external, consented_at=now(), checks=checks)
        .execution_options(synchronize_session=False)
    )  # fmt: skip
    ctx.db.commit()
    if ready.rowcount == 0:
        shutil.rmtree(folder, ignore_errors=True)
        if external:
            engines[v.provider].delete_voice(external)
        raise EngineError("This voice was deleted.")
    ctx.db.refresh(v)

    ctx.progress(0.75, "Comparing the copy with the speaker")
    result = {"voice_id": v.id, **checks}
    try:
        speaks = _sample_language(v.provider, language)
        line = _speak(ctx, engines[v.provider], as_voice(v), SAMPLE_LINE[speaks], speaks, None)
        with ctx.heartbeat():
            copy = voices.speaker_print(audio.resample(line, SAMPLE_RATE, voices.RATE))
        result["similarity"] = round(float(speaker @ copy), 2)
        ctx.db.execute(
            update(CustomVoice).where(CustomVoice.id == v.id)
            .values(checks=checks | {"similarity": result["similarity"]})
        )  # fmt: skip
        ctx.db.commit()
    except EngineError:
        pass  # the voice itself is fine, only this measurement is missing
    return result


def _reference(found: list[voices.Speech], dest, limit: float = 20) -> None:
    parts, room = [], int(limit * SAMPLE_RATE)
    for speech in found:
        if room <= 0:
            break
        for piece in speech.full_quality():
            piece = piece[:room]
            parts += [piece, np.zeros(SAMPLE_RATE // 5, np.float32)]
            room -= len(piece)
            if room <= 0:
                break
    speech = np.concatenate(parts)
    audio.write_raw_wav(speech * (0.8 / max(float(np.abs(speech).max()), 1e-6)), SAMPLE_RATE, dest)


def run_design(ctx: JobContext) -> dict:
    """params: description, text, title"""
    p = ctx.job.params
    ctx.progress(0.1, "Designing the voice")
    engine = user_engines(ctx.db, ctx.job.user_id).get("elevenlabs")
    if engine is None:
        raise EngineError("ElevenLabs is no longer connected.")
    with ctx.heartbeat():
        previews = engine.design(p["description"], p["text"])
    if not previews:
        raise EngineError("ElevenLabs returned no previews. Try a different description.")
    ctx.usage("elevenlabs", characters=len(p["text"]) * len(previews),
              cost=round(tts_cost("elevenlabs", len(p["text"])) * len(previews), 6))  # fmt: skip
    ids = []
    for n, (generated_id, data) in enumerate(previews, 1):
        tmp = ctx.workdir / f"preview-{n}.mp3"
        audio.write_samples(audio.decode_bytes(data, SAMPLE_RATE), SAMPLE_RATE, tmp, "mp3")
        asset = storage.add_file(
            ctx.db, tmp, user_id=ctx.job.user_id, name=f"{_filename(p['title'])}, preview {n}.mp3", source="design",
            ai_generated=True, details={"generated_voice_id": generated_id, "description": p["description"]},
        )  # fmt: skip
        ids.append(asset.id)
    ctx.db.commit()
    return {"previews": ids}


def _pieces(samples: np.ndarray, rate: int) -> list[np.ndarray]:
    """Cut a long recording at the quietest moment in the last 30 seconds of each piece."""
    limit, look, frame = _CHANGE_SECONDS * rate, 30 * rate, rate // 20
    out = []
    while len(samples) > limit:
        window = samples[limit - look : limit]
        level = np.abs(window[: len(window) // frame * frame]).reshape(-1, frame).mean(axis=1)
        cut = limit - look + int(level.argmin()) * frame + frame // 2
        out.append(samples[:cut])
        samples = samples[cut:]
    return [*out, samples]


def run_change(ctx: JobContext) -> dict:
    """params: media_id, format, and either voice, accent, remove_noise or effect, pitch"""
    p = ctx.job.params
    ctx.progress(0.02, "Opening the file")
    asset = _source(ctx)
    src = storage.path_for(asset.storage_key)
    tmp = ctx.workdir / f"out.{p['format']}"
    details: dict = {"original_id": asset.id}
    if voice_data := p.get("voice"):
        voice = Voice(**voice_data)
        engine = user_engines(ctx.db, ctx.job.user_id).get("elevenlabs")
        if engine is None:
            raise EngineError("ElevenLabs is no longer connected.")
        rate = 44_100
        with ctx.heartbeat():
            pieces = _pieces(audio.decode_mono(src, rate), rate)
        done = []
        for n, piece in enumerate(pieces, 1):
            ctx.progress(0.05 + 0.85 * (n - 1) / len(pieces), f"Changing part {n} of {len(pieces)}")
            cache = ctx.workdir / f"part-{n}.npy"
            if not cache.exists():
                if not is_usable(ctx.db, voice):
                    raise EngineError(f"{voice.name} can no longer be used.")
                raw, flac = ctx.workdir / "piece.wav", ctx.workdir / "piece.flac"
                audio.write_raw_wav(piece, rate, raw)
                audio.convert(raw, flac, "flac")
                with ctx.heartbeat():
                    changed = engine.change_voice(
                        flac, voice.id.split(":", 1)[1], accent=p["accent"], noise=p["remove_noise"]
                    )
                seconds = len(piece) / rate
                ctx.usage("elevenlabs", audio_seconds=round(seconds, 3), cost=change_cost(seconds))
                part = cache.with_suffix(".tmp.npy")
                np.save(part, changed)
                part.replace(cache)
            done.append(np.load(cache))
        audio.write_samples(np.concatenate(done), SAMPLE_RATE, tmp, p["format"])
        label = voice.name
        details["voices"] = [{"id": voice.id, "name": voice.name, "provider": voice.provider, "license": voice.license}]
    else:
        ctx.progress(0.2, "Changing the voice")
        with ctx.heartbeat():
            audio.convert(src, tmp, p["format"], filters=voicefx.build_filters(p["effect"], p["pitch"]),
                          sample_rate=48_000, ai_generated=asset.ai_generated)  # fmt: skip
        ctx.usage("local", audio_seconds=asset.duration_seconds)
        label = p["effect"] or f"{p['pitch']:+g} semitones"
        details |= {"effect": p["effect"], "pitch": p["pitch"]}
    ctx.progress(0.94, "Saving the audio")
    out = storage.add_file(
        ctx.db, tmp, user_id=ctx.job.user_id, name=f"{_filename(asset.name.rsplit('.', 1)[0])} ({label}).{p['format']}",
        source="change", project_id=_own_project(ctx), ai_generated=asset.ai_generated or bool(p.get("voice")),
        details=details,
    )  # fmt: skip
    ctx.db.commit()
    return {"media_id": out.id, "duration_seconds": out.duration_seconds}


def run_listen(ctx: JobContext) -> dict:
    """params: test_id, voice"""
    p = ctx.job.params
    voice = Voice(**p["voice"])
    test = ctx.db.get(ListeningTest, p["test_id"])
    engine = user_engines(ctx.db, ctx.job.user_id).get(voice.provider)
    if test is None or engine is None:
        raise EngineError("The test was deleted or its provider is no longer connected.")
    folder = get_settings().listening_root / test.id
    for n, sentence in enumerate(SENTENCES):
        ctx.progress(0.02 + 0.95 * n / len(SENTENCES), f"Speaking sentence {n + 1} of {len(SENTENCES)}")
        dest = folder / f"{n}.mp3"
        if not dest.exists():
            samples = _speak(ctx, engine, voice, spell_out(sentence.text), "km", None)
            tmp = folder / f"{n}.tmp.mp3"
            audio.write_samples(samples, SAMPLE_RATE, tmp, "mp3")
            tmp.replace(dest)
    test.ready = True
    ctx.db.commit()
    return {"test_id": test.id}


def run_video(ctx: JobContext) -> dict:
    """params: media_id, shape, waveform. The still picture was prepared when the job was made."""
    frame = storage.frame_path(ctx.job.user_id, ctx.job.id)
    try:
        ctx.progress(0.01, "Opening the file")
        asset = _source(ctx)
        if not frame.exists():
            raise EngineError("The picture for this video is gone. Make the video again.")
        tmp = ctx.workdir / "out.mp4"
        video.render(
            storage.path_for(asset.storage_key), frame, tmp, shape=ctx.job.params["shape"], seconds=asset.duration_seconds,
            waveform=ctx.job.params["waveform"], ai_generated=asset.ai_generated,
            on_progress=lambda done: ctx.progress(0.02 + 0.95 * done, "Making the video"),
        )  # fmt: skip
        out = storage.add_file(
            ctx.db, tmp, user_id=ctx.job.user_id, name=f"{_filename(asset.name.rsplit('.', 1)[0])}.mp4", source="video",
            project_id=_own_project(ctx), ai_generated=asset.ai_generated, details={"original_id": asset.id},
        )  # fmt: skip
        ctx.usage("local", audio_seconds=asset.duration_seconds)
        ctx.db.commit()
    finally:
        frame.unlink(missing_ok=True)
    return {"media_id": out.id, "duration_seconds": out.duration_seconds}


RUNNERS = {"tts": run_tts, "stt": run_stt, "enhance": run_enhance, "clone": run_clone, "design": run_design,
           "change": run_change, "listen": run_listen, "video": run_video}  # fmt: skip
