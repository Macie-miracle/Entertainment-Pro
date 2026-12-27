"""Voices, text-to-speech, speech-to-text, enhancement, and the jobs that run them."""

from dataclasses import asdict
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import AfterValidator, BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .. import audio, storage
from ..config import get_settings
from ..deps import DB, CurrentUser, check_project, owned
from ..engines import Preference, list_voices, rank_transcribers, rank_voices, user_engines
from ..engines.base import Voice
from ..engines.catalog import DENOISER
from ..engines.local import installed
from ..jobs import LimitError, enqueue
from ..languages import LANGUAGES
from ..models import FavoriteVoice, Job, MediaAsset, PronunciationRule, Transcript, new_id, now
from ..services import khmer, transcript_export, video
from ..services.enhance import EnhanceOptions
from ..services.runners import stt_cost, tts_cost
from ..services.script import apply_pronunciations, map_spoken, parse_turns, speakers_in
from .schemas import JobOut, Name, Out, SegmentIO, TranscriptOut, TranscriptSummary

router = APIRouter()
Format = Literal["mp3", "wav", "aac", "flac", "ogg"]


def _language(value: str) -> str:
    if value not in LANGUAGES:
        raise ValueError(f"must be one of: {', '.join(LANGUAGES)}")
    return value


Language = Annotated[str, AfterValidator(_language)]


# -- voices ---------------------------------------------------------------------------------------------------


class VoiceOut(Out):
    id: str
    provider: str
    name: str
    languages: list[str]
    locale: str
    gender: str
    status: str
    license: str
    styles: list[str]
    note: str
    custom: bool
    favorite: bool = False


class VoiceList(BaseModel):
    voices: list[VoiceOut]
    provider_errors: dict[str, str]


@router.get("/voices", tags=["Voices"])
def voices(user: CurrentUser, db: DB) -> VoiceList:
    found, errors = list_voices(db, user.id)
    liked = set(db.scalars(select(FavoriteVoice.voice_id).where(FavoriteVoice.user_id == user.id)))
    return VoiceList(voices=[VoiceOut(**asdict(v), favorite=v.id in liked) for v in found], provider_errors=errors)


@router.put("/voices/{voice_id}/favorite", status_code=204, tags=["Voices"])
def add_favorite(voice_id: str, user: CurrentUser, db: DB) -> None:
    if voice_id not in {v.id for v in list_voices(db, user.id)[0]}:
        raise HTTPException(404, "Not found.")
    db.add(FavoriteVoice(user_id=user.id, voice_id=voice_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # already a favorite


@router.delete("/voices/{voice_id}/favorite", status_code=204, tags=["Voices"])
def remove_favorite(voice_id: str, user: CurrentUser, db: DB) -> None:
    if f := db.get(FavoriteVoice, (user.id, voice_id)):
        db.delete(f)
        db.commit()


# -- pronunciation dictionary ---------------------------------------------------------------------------------


class RuleIn(BaseModel):
    language: Language | Literal["*"] = "*"
    term: Annotated[str, Field(min_length=1, max_length=120)]
    replacement: Annotated[str, Field(min_length=1, max_length=240)]


class RuleOut(Out):
    id: str
    language: str
    term: str
    replacement: str


@router.get("/pronunciations", tags=["Pronunciation"])
def list_rules(user: CurrentUser, db: DB) -> list[RuleOut]:
    rules = db.scalars(
        select(PronunciationRule).where(PronunciationRule.user_id == user.id).order_by(PronunciationRule.term)
    )
    return [RuleOut.model_validate(r) for r in rules]


@router.post("/pronunciations", status_code=201, tags=["Pronunciation"])
def add_rule(body: RuleIn, user: CurrentUser, db: DB) -> RuleOut:
    r = PronunciationRule(
        user_id=user.id, language=body.language, term=body.term.strip(), replacement=body.replacement.strip()
    )
    if not r.term or not r.replacement:
        raise HTTPException(422, "Fill in both the word and how to say it.")
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "There is already a rule for this word.") from None
    return RuleOut.model_validate(r)


@router.delete("/pronunciations/{rule_id}", status_code=204, tags=["Pronunciation"])
def delete_rule(rule_id: str, user: CurrentUser, db: DB) -> None:
    db.delete(owned(db, PronunciationRule, rule_id, user))
    db.commit()


# -- text-to-speech -------------------------------------------------------------------------------------------


class SpeechPlan(BaseModel):
    """What to say and who says it. Leave voice_id out to have one picked for the language."""

    text: Annotated[str, Field(min_length=1)]
    language: Language
    voice_id: str | None = None
    speaker_voices: dict[str, str] = Field({}, max_length=20, description="Voice for each [Name] in the script.")
    preference: Preference = "balanced"
    gender: Literal["female", "male"] | None = None

    @model_validator(mode="after")
    def _length(self):
        self.text = self.text.strip()
        if not any(c.isalnum() for c in self.text):
            raise ValueError("The text has nothing to read aloud.")
        limit = get_settings().max_tts_characters
        if len(self.text) > limit:
            raise ValueError(f"The text is longer than {limit:,} characters.")
        return self


class SpeechIn(SpeechPlan):
    title: Name | None = None
    project_id: str | None = None
    speed: Annotated[float, Field(ge=0.5, le=2)] = 1
    pitch: Annotated[float, Field(ge=-12, le=12, description="Semitones")] = 0
    pause: Annotated[float, Field(ge=0, le=3, description="Seconds between passages")] = 0.25
    style: str | None = Field(None, max_length=60)
    format: Format = "mp3"
    approved_cost_usd: Annotated[float, Field(ge=0)] = 0


class Estimate(BaseModel):
    characters: int
    cost_usd: float
    voice: VoiceOut
    speakers: list[str] = Field(description="Names in square brackets found in the script.")
    reading: str | None = Field(None, description="How numbers, dates and abbreviations will be said, in Khmer.")


def _plan(body: SpeechPlan, user: CurrentUser, db: DB) -> tuple[str, dict[str, list[Voice]], float]:
    """The final text, the voices for each speaker (best first), and the most it can cost."""
    known, errors = list_voices(db, user.id)
    by_id = {v.id: v for v in known}
    cast: dict[str, list[Voice]] = {}
    wanted = {"": body.voice_id} | {k.strip(): v for k, v in body.speaker_voices.items() if k.strip()}
    for role, voice_id in wanted.items():
        if voice_id:
            voice = by_id.get(voice_id)
            if voice is None:
                raise HTTPException(422, "; ".join(errors.values()) or "That voice is not available.")
            if body.language not in voice.languages:
                raise HTTPException(422, f"{voice.name} does not speak {LANGUAGES[body.language]}.")
            cast[role] = [voice]
        else:
            cast[role] = rank_voices(known, body.language, body.preference, body.gender)
    if not cast[""]:
        extra = " " + " ".join(errors.values()) if errors else ""
        raise HTTPException(
            422, f"No {LANGUAGES[body.language]} voice is available yet. Connect Azure AI Speech or ElevenLabs in the "
            f"Model center to add one.{extra}",
        )  # fmt: skip
    rules = db.execute(
        select(PronunciationRule.term, PronunciationRule.replacement).where(
            PronunciationRule.user_id == user.id, PronunciationRule.language.in_(("*", body.language))
        ).order_by(PronunciationRule.language)  # "*" sorts first, so a language's own rule replaces it
    )  # fmt: skip
    text = apply_pronunciations(body.text, [(t, r) for t, r in rules])
    if body.language == "km":
        text = map_spoken(text, [r for r in cast if r], khmer.spell_out)
    cost = 0.0
    turns = parse_turns(text, [r for r in cast if r])
    if not turns:
        raise HTTPException(422, "The text has nothing to read aloud.")
    for turn in turns:
        cost += tts_cost(cast.get(turn.speaker or "", cast[""])[0].provider, len(turn.text))
    # A fallback may only be used when it costs no more than what the user sees and approves.
    for role, options in cast.items():
        cast[role] = [v for v in options if tts_cost(v.provider, 1000) <= tts_cost(options[0].provider, 1000)]
    return text, cast, round(cost, 4)


@router.post("/tts/estimate", tags=["Text-to-speech"])
def estimate_speech(body: SpeechPlan, user: CurrentUser, db: DB) -> Estimate:
    text, cast, cost = _plan(body, user, db)
    return Estimate(
        characters=len(text), cost_usd=cost, voice=VoiceOut(**asdict(cast[""][0])), speakers=speakers_in(body.text),
        reading=text if body.language == "km" and text != khmer.clean(body.text) else None,
    )  # fmt: skip


def _approve(cost: float, approved: float) -> None:
    if cost > approved + 0.00005:
        raise HTTPException(
            409, f"This will cost about ${cost:.4f} on your cloud account. Send approved_cost_usd to confirm."
        )


def _enqueue(db: DB, user: CurrentUser, job: Job) -> JobOut:
    try:
        return JobOut.model_validate(enqueue(db, user, job))
    except LimitError as e:
        db.rollback()
        raise HTTPException(429 if job.estimated_cost_usd == 0 else 402, str(e)) from None


@router.post("/tts", status_code=202, tags=["Text-to-speech"])
def create_speech(body: SpeechIn, user: CurrentUser, db: DB) -> JobOut:
    check_project(db, body.project_id, user)
    text, cast, cost = _plan(body, user, db)
    _approve(cost, body.approved_cost_usd)
    title = body.title or " ".join(body.text.split())[:60]
    params = {
        "text": text, "language": body.language, "cast": {k: [asdict(v) for v in vs] for k, vs in cast.items()},
        "speed": body.speed, "pitch": body.pitch, "pause": body.pause, "style": body.style, "format": body.format,
        "title": title,
    }  # fmt: skip
    return _enqueue(db, user, Job(user_id=user.id, project_id=body.project_id, type="tts", title=title, params=params,
                                  estimated_cost_usd=cost))  # fmt: skip


# -- speech-to-text -------------------------------------------------------------------------------------------


class TranscribeIn(BaseModel):
    media_id: str
    language: Language | None = Field(None, description="Leave out to detect it.")
    provider: Literal["auto", "local", "azure", "elevenlabs"] = "auto"
    preference: Preference = "balanced"
    vocabulary: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field([], max_length=100)
    title: Name | None = None
    project_id: str | None = None
    approved_cost_usd: Annotated[float, Field(ge=0)] = 0


class TranscribeEstimate(BaseModel):
    provider: str
    status: str
    cost_usd: float


def _plan_transcription(
    body: TranscribeIn, media: MediaAsset, user: CurrentUser, db: DB
) -> tuple[list[str], str, float]:
    engines = user_engines(db, user.id)
    if body.provider != "auto":
        if body.provider not in engines:
            raise HTTPException(422, "Connect this provider in the Model center first.")
        engines = {body.provider: engines[body.provider]}
    ranked = rank_transcribers(engines, body.language, body.preference)
    if not ranked:
        name = LANGUAGES[body.language] if body.language else "Speech"
        raise HTTPException(
            422, f"{name} transcription is not available on this server. Connect Azure AI Speech or ElevenLabs in the "
            "Model center to use it.",
        )  # fmt: skip
    first = ranked[0]
    cost = stt_cost(first.id, media.duration_seconds)
    status = first.stt_languages[body.language] if body.language else "supported"
    return [e.id for e in ranked if e.usd_per_audio_hour <= first.usd_per_audio_hour], status, cost


@router.post("/stt/estimate", tags=["Speech-to-text"])
def estimate_transcription(body: TranscribeIn, user: CurrentUser, db: DB) -> TranscribeEstimate:
    providers, status, cost = _plan_transcription(body, owned(db, MediaAsset, body.media_id, user), user, db)
    return TranscribeEstimate(provider=providers[0], status=status, cost_usd=cost)


@router.post("/stt", status_code=202, tags=["Speech-to-text"])
def create_transcription(body: TranscribeIn, user: CurrentUser, db: DB) -> JobOut:
    media = owned(db, MediaAsset, body.media_id, user)
    check_project(db, body.project_id, user)
    providers, _, cost = _plan_transcription(body, media, user, db)
    _approve(cost, body.approved_cost_usd)
    title = body.title or media.name.rsplit(".", 1)[0]
    params = {
        "media_id": media.id,
        "language": body.language,
        "providers": providers,
        "vocabulary": body.vocabulary,
        "title": title,
    }
    return _enqueue(db, user, Job(user_id=user.id, project_id=body.project_id or media.project_id, type="stt", title=title,
                                  params=params, estimated_cost_usd=cost))  # fmt: skip


class TranscriptUpdate(BaseModel):
    title: Name | None = None
    segments: Annotated[list[SegmentIO], Field(max_length=20_000)] | None = None

    @model_validator(mode="after")
    def _times(self):
        for s in self.segments or []:
            if not 0 <= s.start <= s.end:
                raise ValueError("Each segment must end after it starts.")
        return self


@router.get("/transcripts", tags=["Transcripts"])
def list_transcripts(user: CurrentUser, db: DB, project_id: str | None = None) -> list[TranscriptSummary]:
    q = select(Transcript).where(Transcript.user_id == user.id).order_by(Transcript.created_at.desc()).limit(200)
    if project_id:
        q = q.where(Transcript.project_id == project_id)
    return [TranscriptSummary.model_validate(t) for t in db.scalars(q)]


@router.get("/transcripts/{transcript_id}", tags=["Transcripts"])
def get_transcript(transcript_id: str, user: CurrentUser, db: DB) -> TranscriptOut:
    return TranscriptOut.model_validate(owned(db, Transcript, transcript_id, user))


@router.patch("/transcripts/{transcript_id}", tags=["Transcripts"])
def update_transcript(transcript_id: str, body: TranscriptUpdate, user: CurrentUser, db: DB) -> TranscriptOut:
    t = owned(db, Transcript, transcript_id, user)
    if body.title is not None:
        t.title = body.title
    if body.segments is not None:
        t.segments = [s.model_dump(exclude_none=True) for s in body.segments]
    db.commit()
    return TranscriptOut.model_validate(t)


@router.delete("/transcripts/{transcript_id}", status_code=204, tags=["Transcripts"])
def delete_transcript(transcript_id: str, user: CurrentUser, db: DB) -> None:
    db.delete(owned(db, Transcript, transcript_id, user))
    db.commit()


@router.get("/transcripts/{transcript_id}/export", tags=["Transcripts"], response_class=Response)
def export_transcript(
    transcript_id: str, user: CurrentUser, db: DB, format: Literal["txt", "srt", "vtt", "json", "csv", "docx"] = "txt"
) -> Response:
    t = owned(db, Transcript, transcript_id, user)
    return Response(
        transcript_export.export(t, format), media_type=transcript_export.MIME[format],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(t.title, safe='')}.{format}",
                 "X-Content-Type-Options": "nosniff"},
    )  # fmt: skip


# -- enhancement ----------------------------------------------------------------------------------------------


class EnhanceIn(BaseModel):
    media_id: str
    options: EnhanceOptions = EnhanceOptions()
    format: Format = "wav"
    project_id: str | None = None


@router.post("/enhance", status_code=202, tags=["Audio enhancement"])
def create_enhancement(body: EnhanceIn, user: CurrentUser, db: DB) -> JobOut:
    media = owned(db, MediaAsset, body.media_id, user)
    check_project(db, body.project_id, user)
    if body.options.noise_reduction == "voice" and not installed(DENOISER):
        raise HTTPException(422, "Voice isolation is not installed on this server yet. Use gentle noise reduction.")
    params = {"media_id": media.id, "options": body.options.model_dump(), "format": body.format}
    return _enqueue(db, user, Job(user_id=user.id, project_id=body.project_id or media.project_id, type="enhance",
                                  title=media.name, params=params, estimated_cost_usd=0))  # fmt: skip


# -- video ----------------------------------------------------------------------------------------------------

_MAX_PICTURE = 30 * 1024 * 1024


@router.post("/video", status_code=202, tags=["Video"])
def create_video(
    user: CurrentUser, db: DB, media_id: Annotated[str, Form()], picture: Annotated[UploadFile | None, File()] = None,
    shape: Annotated[Literal["landscape", "portrait", "square"], Form()] = "landscape",
    color: Annotated[str, Form(pattern="^#[0-9a-fA-F]{6}$", description="Behind and around the picture.")] = "#1b1b1f",
    waveform: Annotated[bool, Form()] = True, project_id: Annotated[str | None, Form()] = None,
) -> JobOut:  # fmt: skip
    """An MP4 as long as the sound, with a picture or a plain color. It is made on this server and costs nothing."""
    media = owned(db, MediaAsset, media_id, user)
    check_project(db, project_id, user)
    data = picture.file.read(_MAX_PICTURE + 1) if picture else None
    if data and len(data) > _MAX_PICTURE:
        raise HTTPException(413, "This picture is larger than 30 MB.")
    job = Job(id=new_id(), user_id=user.id, project_id=project_id or media.project_id, type="video", title=media.name,
              params={"media_id": media.id, "shape": shape, "waveform": waveform}, estimated_cost_usd=0)  # fmt: skip
    frame = storage.frame_path(user.id, job.id)
    try:
        video.make_frame(frame, shape, color[1:], data)
        return _enqueue(db, user, job)
    except audio.AudioError as e:
        frame.unlink(missing_ok=True)
        raise HTTPException(422, str(e)) from None
    except HTTPException:
        frame.unlink(missing_ok=True)
        raise


# -- jobs -----------------------------------------------------------------------------------------------------


@router.get("/jobs", tags=["Jobs"])
def list_jobs(
    user: CurrentUser, db: DB, type: Literal["tts", "stt", "enhance", "clone", "design", "change", "listen", "video"] | None = None, active: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[JobOut]:  # fmt: skip
    q = select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc()).limit(limit)
    if type:
        q = q.where(Job.type == type)
    if active:
        q = q.where(Job.status.in_(("queued", "running")))
    return [JobOut.model_validate(j) for j in db.scalars(q)]


@router.get("/jobs/{job_id}", tags=["Jobs"])
def get_job(job_id: str, user: CurrentUser, db: DB) -> JobOut:
    return JobOut.model_validate(owned(db, Job, job_id, user))


@router.post("/jobs/{job_id}/cancel", tags=["Jobs"])
def cancel_job(job_id: str, user: CurrentUser, db: DB) -> JobOut:
    """A waiting job stops at once. A running one stops after its current step."""
    job = owned(db, Job, job_id, user)
    db.execute(
        update(Job).where(Job.id == job.id, Job.status == "queued")
        .values(status="canceled", stage="Canceled", cancel_requested=True, finished_at=now())
        .execution_options(synchronize_session=False)
    )  # fmt: skip
    db.execute(
        update(Job).where(Job.id == job.id, Job.status == "running").values(cancel_requested=True, stage="Stopping")
        .execution_options(synchronize_session=False)
    )  # fmt: skip
    db.commit()
    db.refresh(job)
    if job.status == "canceled":
        storage.frame_path(user.id, job.id).unlink(missing_ok=True)
    return JobOut.model_validate(job)
