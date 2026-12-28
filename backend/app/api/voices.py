"""Cloned voices with verified consent, designed voices, the voice changer, and the Khmer listening test."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import func, select

from .. import audio, storage
from ..config import get_settings
from ..deps import DB, AdminUser, CurrentUser, audit, check_project, client_ip, owned
from ..engines import list_voices, user_engines
from ..engines.base import EngineError
from ..engines.catalog import POCKET, SPEAKER, VAD
from ..engines.local import installed
from ..models import CustomVoice, Job, ListeningRating, ListeningTest, MediaAsset, User, now
from ..security import limiter, new_token
from ..services import voices as cloning
from ..services.khmer import spell_out
from ..services.khmer_test_set import SENTENCES
from ..services.runners import change_cost, clone_cost, design_cost, tts_cost
from ..services.voicefx import EFFECTS
from .schemas import JobOut, Out
from .speech import Format, _approve, _enqueue

router = APIRouter()
VoiceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Gender = Literal["female", "male", "unspecified"]
_NO_CHECKER = "Nothing on this server can check a statement in this language yet. Run the model download, or use the other language."


class CustomVoiceOut(Out):
    id: str
    kind: str
    provider: str
    status: str
    voice_key: str | None = Field(description="Use this as voice_id when generating speech.")
    name: str
    gender: str
    description: str
    speaker_name: str | None
    statement: str | None
    statement_language: str | None
    speaker_token: str | None = Field(description="Give the speaker the page /consent/{speaker_token} to withdraw.")
    checks: dict | None
    created_at: datetime
    consented_at: datetime | None
    withdrawn_at: datetime | None
    provider_copy: bool = Field(False, description="Withdrawn, but the provider still has to delete its copy.")


def _out(v: CustomVoice) -> CustomVoiceOut:
    out = CustomVoiceOut.model_validate(v)
    out.provider_copy = v.status == "withdrawn" and v.external_id is not None
    return out


@router.get("/custom-voices", tags=["Cloned and designed voices"])
def list_custom(user: CurrentUser, db: DB) -> list[CustomVoiceOut]:
    q = select(CustomVoice).where(CustomVoice.user_id == user.id).order_by(CustomVoice.created_at.desc())
    return [_out(v) for v in db.scalars(q)]


# -- cloning --------------------------------------------------------------------------------------------------


class CloneIn(BaseModel):
    name: VoiceName
    speaker_name: VoiceName = Field(description="The person whose voice it is.")
    gender: Gender = "unspecified"
    provider: Literal["local", "elevenlabs"] = "local"
    statement_language: Literal["en", "km"] = "en"


class CloneRecordings(BaseModel):
    consent_id: str = Field(
        description="Audio or video of the speaker reading the statement aloud, added after the statement was made. The "
        "speaker may go on talking in it, and then no samples are needed."
    )
    sample_ids: Annotated[list[str], Field(max_length=10)] = Field(
        [], description="More recordings of the speaker. Other people in them are left out."
    )


class VerifyIn(CloneRecordings):
    approved_cost_usd: Annotated[float, Field(ge=0)] = 0


class Cost(BaseModel):
    cost_usd: float


@router.post("/custom-voices/clones", status_code=201, tags=["Cloned and designed voices"])
def start_clone(body: CloneIn, user: CurrentUser, db: DB) -> CustomVoiceOut:
    """Get the statement the speaker has to read aloud. No voice exists until that recording is verified."""
    if not limiter.allow(f"clone:{user.id}", 20, 3600):
        raise HTTPException(429, "Too many new voices. Try again in an hour.")
    if not installed(SPEAKER) or not installed(VAD) or (body.provider == "local" and not installed(POCKET)):
        raise HTTPException(422, "Voice cloning is not installed on this server yet. Run the model download.")
    engines = user_engines(db, user.id)
    if body.provider not in engines:
        raise HTTPException(422, "Connect ElevenLabs in the Model center first.")
    if not cloning.statement_checkers(engines, body.statement_language):
        raise HTTPException(422, _NO_CHECKER)
    statement, code = cloning.new_statement(body.statement_language, body.speaker_name, user.name)
    v = CustomVoice(
        user_id=user.id, kind="clone", provider=body.provider, name=body.name, gender=body.gender,
        speaker_name=body.speaker_name, statement=statement, statement_language=body.statement_language,
        statement_code=code, speaker_token=new_token(""),
    )  # fmt: skip
    db.add(v)
    db.commit()
    return _out(v)


class StatementIn(BaseModel):
    statement_language: Literal["en", "km"]


@router.post("/custom-voices/clones/{voice_id}/statement", tags=["Cloned and designed voices"])
def replace_statement(voice_id: str, body: StatementIn, user: CurrentUser, db: DB) -> CustomVoiceOut:
    """A new statement with new code words, for another language or when the old one expired."""
    v = owned(db, CustomVoice, voice_id, user)
    if v.kind != "clone" or v.status != "draft":
        raise HTTPException(409, "This voice is already finished.")
    if _being_made(db, v):
        raise HTTPException(409, "This voice is already being made.")
    if not limiter.allow(f"clone:{user.id}", 20, 3600):
        raise HTTPException(429, "Too many new statements. Try again in an hour.")
    if not cloning.statement_checkers(user_engines(db, user.id), body.statement_language):
        raise HTTPException(422, _NO_CHECKER)
    v.statement, v.statement_code = cloning.new_statement(body.statement_language, v.speaker_name, user.name)
    v.statement_language, v.created_at = body.statement_language, now()
    db.commit()
    return _out(v)


def _being_made(db: DB, v: CustomVoice) -> bool:
    busy = db.scalars(
        select(Job).where(Job.user_id == v.user_id, Job.type == "clone", Job.status.in_(("queued", "running")))
    )
    return any(j.params["voice_id"] == v.id for j in busy)


def _clone_plan(voice_id: str, body: CloneRecordings, user: CurrentUser, db: DB) -> tuple[CustomVoice, str, float]:
    v = owned(db, CustomVoice, voice_id, user)
    if v.kind != "clone" or v.status != "draft":
        raise HTTPException(409, "This voice is already finished.")
    if v.created_at + cloning.DRAFT_LIFETIME < now():
        raise HTTPException(409, "This statement has expired. Start again to get a new one.")
    consent = owned(db, MediaAsset, body.consent_id, user)
    samples = [owned(db, MediaAsset, i, user) for i in dict.fromkeys(body.sample_ids)]
    # The code words in the statement, checked by the job, are what shows that a file was not made earlier.
    if consent.source not in ("recording", "upload") or consent.created_at < v.created_at:
        raise HTTPException(
            422, "Record the statement now, or upload a new audio or video file of the speaker reading it."
        )
    if consent.duration_seconds > 600:
        raise HTTPException(422, "The recording with the statement can be at most 10 minutes long.")
    if sum(m.duration_seconds for m in samples) > 1800:
        raise HTTPException(422, "Use at most 30 minutes of samples.")
    for m in (*samples, consent):
        if m.ai_generated or audio.is_labelled_ai(storage.path_for(m.storage_key)):
            raise HTTPException(422, f"“{m.name}” is AI-generated. Use recordings of a real person.")
    ranked = cloning.statement_checkers(user_engines(db, user.id), v.statement_language)
    if not ranked:
        raise HTTPException(422, _NO_CHECKER)
    cost = clone_cost(v.provider, ranked[0].id, consent.duration_seconds, v.statement_language)
    return v, ranked[0].id, round(cost, 4)


@router.post("/custom-voices/clones/{voice_id}/estimate", tags=["Cloned and designed voices"])
def estimate_clone(voice_id: str, body: CloneRecordings, user: CurrentUser, db: DB) -> Cost:
    return Cost(cost_usd=_clone_plan(voice_id, body, user, db)[2])


@router.post("/custom-voices/clones/{voice_id}/verify", status_code=202, tags=["Cloned and designed voices"])
def verify_clone(voice_id: str, body: VerifyIn, user: CurrentUser, db: DB) -> JobOut:
    """Check the consent and make the voice. The job fails with a reason when a check does not pass."""
    v, transcriber, cost = _clone_plan(voice_id, body, user, db)
    _approve(cost, body.approved_cost_usd)
    if _being_made(db, v):
        raise HTTPException(409, "This voice is already being made.")
    params = {"voice_id": v.id, "sample_ids": list(dict.fromkeys(body.sample_ids)), "consent_id": body.consent_id,
              "transcriber": transcriber}  # fmt: skip
    return _enqueue(db, user, Job(user_id=user.id, type="clone", title=v.name, params=params, estimated_cost_usd=cost))


@router.post("/custom-voices/{voice_id}/withdraw", tags=["Cloned and designed voices"])
def withdraw_voice(voice_id: str, request: Request, user: CurrentUser, db: DB) -> CustomVoiceOut:
    """Turn a voice off for good. Call it again if the provider could not be reached the first time."""
    v = owned(db, CustomVoice, voice_id, user)
    audit(db, request, "voice.withdrawn", user.id, v.name)
    cloning.withdraw(db, v)
    db.commit()
    return _out(v)


@router.delete("/custom-voices/{voice_id}", status_code=204, tags=["Cloned and designed voices"])
def delete_voice(voice_id: str, request: Request, user: CurrentUser, db: DB) -> None:
    v = owned(db, CustomVoice, voice_id, user)
    if not cloning.withdraw(db, v):
        raise HTTPException(
            409, "The voice is off, but ElevenLabs could not delete its copy yet. Check the connection and try again."
        )
    audit(db, request, "voice.deleted", user.id, v.name)
    db.delete(v)
    db.commit()


class SpeakerPage(BaseModel):
    voice_name: str
    speaker_name: str
    owner_name: str
    status: str
    consented_at: datetime | None
    withdrawn_at: datetime | None


def _by_token(token: str, request: Request, db: DB) -> CustomVoice:
    if not limiter.allow(f"consent:{client_ip(request)}", 30, 60):
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    v = db.scalar(select(CustomVoice).where(CustomVoice.speaker_token == token))
    if v is None:
        raise HTTPException(404, "This link is not valid, or the voice has been deleted.")
    return v


def _speaker_page(v: CustomVoice, db: DB) -> SpeakerPage:
    return SpeakerPage(
        voice_name=v.name, speaker_name=v.speaker_name or "", owner_name=db.get(User, v.user_id).name, status=v.status,
        consented_at=v.consented_at, withdrawn_at=v.withdrawn_at,
    )  # fmt: skip


@router.get("/consent/{token}", tags=["Cloned and designed voices"])
def speaker_page(token: str, request: Request, db: DB) -> SpeakerPage:
    """For the speaker, who needs no account."""
    return _speaker_page(_by_token(token, request, db), db)


@router.post("/consent/{token}/withdraw", tags=["Cloned and designed voices"])
def speaker_withdraws(token: str, request: Request, db: DB) -> SpeakerPage:
    v = _by_token(token, request, db)
    audit(db, request, "voice.withdrawn_by_speaker", v.user_id, v.name)
    cloning.withdraw(db, v)
    db.commit()
    return _speaker_page(v, db)


# -- voice design ---------------------------------------------------------------------------------------------


class DesignIn(BaseModel):
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=1000)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=100, max_length=1000)] = Field(
        description="What the previews say. Use the language the voice is for."
    )
    approved_cost_usd: Annotated[float, Field(ge=0)] = 0


class KeepIn(BaseModel):
    media_id: str = Field(description="The preview to keep.")
    name: VoiceName
    gender: Gender = "unspecified"


def _elevenlabs(db: DB, user: CurrentUser):
    engine = user_engines(db, user.id).get("elevenlabs")
    if engine is None:
        raise HTTPException(422, "This needs ElevenLabs. Connect it in the Model center first.")
    return engine


@router.post("/voice-designs", status_code=202, tags=["Cloned and designed voices"])
def design_voice(body: DesignIn, user: CurrentUser, db: DB) -> JobOut:
    _elevenlabs(db, user)
    cost = round(design_cost(body.text), 4)
    _approve(cost, body.approved_cost_usd)
    params = {"description": body.description, "text": body.text, "title": body.description[:50]}
    return _enqueue(
        db, user, Job(user_id=user.id, type="design", title=body.description[:80], params=params, estimated_cost_usd=cost)
    )  # fmt: skip


@router.post("/custom-voices/designs", status_code=201, tags=["Cloned and designed voices"])
def keep_design(body: KeepIn, user: CurrentUser, db: DB) -> CustomVoiceOut:
    m = owned(db, MediaAsset, body.media_id, user)
    if m.source != "design":
        raise HTTPException(422, "Choose one of the previews.")
    engine = _elevenlabs(db, user)
    try:
        external = engine.keep_design(body.name, m.details["description"], m.details["generated_voice_id"])
    except EngineError as e:
        raise HTTPException(422, f"{e} Previews can only be kept for a limited time after they are made.") from None
    v = CustomVoice(
        user_id=user.id, kind="design", provider="elevenlabs", status="ready", voice_key=f"elevenlabs:{external}",
        external_id=external, name=body.name, gender=body.gender, description=m.details["description"],
    )  # fmt: skip
    db.add(v)
    db.commit()
    return _out(v)


# -- voice changer --------------------------------------------------------------------------------------------


class ChangePlan(BaseModel):
    """Give voice_id for another voice (ElevenLabs), or effect and pitch for a change made on this server."""

    media_id: str
    voice_id: str | None = None
    accent_strength: Annotated[float, Field(ge=0, le=1, description="0 keeps the speaker's own accent.")] = 0
    remove_noise: bool = False
    effect: str | None = None
    pitch: Annotated[float, Field(ge=-12, le=12, description="Semitones, keeping the speaker's character.")] = 0

    @model_validator(mode="after")
    def _one_way(self):
        if self.effect is not None and self.effect not in EFFECTS:
            raise ValueError(f"effect must be one of: {', '.join(EFFECTS)}")
        if not self.voice_id and not self.effect and not self.pitch:
            raise ValueError("Choose a voice, an effect or a pitch.")
        if self.voice_id and (self.effect or self.pitch):
            raise ValueError("Choose either a voice or an effect, not both.")
        return self


class ChangeIn(ChangePlan):
    format: Format = "mp3"
    project_id: str | None = None
    approved_cost_usd: Annotated[float, Field(ge=0)] = 0


def _change_plan(body: ChangePlan, user: CurrentUser, db: DB) -> tuple[MediaAsset, dict | None, float]:
    media = owned(db, MediaAsset, body.media_id, user)
    if not body.voice_id:
        return media, None, 0.0
    voice = next((v for v in list_voices(db, user.id)[0] if v.id == body.voice_id), None)
    if voice is None or voice.provider != "elevenlabs":
        raise HTTPException(422, "Only ElevenLabs voices can be used here. Choose another voice.")
    return media, asdict(voice), round(change_cost(media.duration_seconds), 4)


@router.post("/voice-changer/estimate", tags=["Voice changer"])
def estimate_change(body: ChangePlan, user: CurrentUser, db: DB) -> Cost:
    return Cost(cost_usd=_change_plan(body, user, db)[2])


@router.post("/voice-changer", status_code=202, tags=["Voice changer"])
def change_voice(body: ChangeIn, user: CurrentUser, db: DB) -> JobOut:
    check_project(db, body.project_id, user)
    media, voice, cost = _change_plan(body, user, db)
    _approve(cost, body.approved_cost_usd)
    params = {"media_id": media.id, "format": body.format, "voice": voice, "accent": body.accent_strength,
              "remove_noise": body.remove_noise, "effect": body.effect, "pitch": body.pitch}  # fmt: skip
    return _enqueue(db, user, Job(user_id=user.id, project_id=body.project_id or media.project_id, type="change",
                                  title=media.name, params=params, estimated_cost_usd=cost))  # fmt: skip


# -- Khmer listening test -------------------------------------------------------------------------------------


class ListeningIn(BaseModel):
    voice_id: str
    approved_cost_usd: Annotated[float, Field(ge=0)] = 0


class TopicResult(BaseModel):
    topic: str
    ratings: int
    read_correctly: float


class ListeningResults(BaseModel):
    native_raters: int
    sentences_rated: int = Field(description="Sentences rated by at least one native speaker.")
    read_correctly: float | None = Field(description="Share of ratings, from 0 to 1. Native speakers only.")
    naturalness: float | None = Field(description="Average from 1 to 5. Native speakers only.")
    topics: list[TopicResult]


class ListeningOut(BaseModel):
    id: str
    created_at: datetime
    ready: bool
    total: int
    rated_by_me: int
    voice_name: str | None = Field(description="Hidden until you have rated every sentence, so it can't sway you.")
    provider: str | None
    results: ListeningResults | None


class SentenceOut(BaseModel):
    number: int
    topic: str
    text: str
    reading: str
    read_correctly: bool | None = None
    naturalness: int | None = None


class RatingIn(BaseModel):
    read_correctly: bool
    naturalness: Annotated[int, Field(ge=1, le=5)]
    native_speaker: bool


def _results(db: DB, test_id: str) -> ListeningResults:
    rows = db.scalars(
        select(ListeningRating).where(ListeningRating.test_id == test_id, ListeningRating.native_speaker.is_(True))
    ).all()
    topics = []
    for topic in dict.fromkeys(s.topic for s in SENTENCES):
        some = [r for r in rows if SENTENCES[r.sentence].topic == topic]
        if some:
            share = sum(r.read_correctly for r in some) / len(some)
            topics.append(TopicResult(topic=topic, ratings=len(some), read_correctly=round(share, 3)))
    return ListeningResults(
        native_raters=len({r.user_id for r in rows}), sentences_rated=len({r.sentence for r in rows}),
        read_correctly=round(sum(r.read_correctly for r in rows) / len(rows), 3) if rows else None,
        naturalness=round(sum(r.naturalness for r in rows) / len(rows), 2) if rows else None, topics=topics,
    )  # fmt: skip


@router.get("/listening-tests", tags=["Khmer listening test"])
def listening_tests(user: CurrentUser, db: DB) -> list[ListeningOut]:
    """Shared by everyone on this server. Administrators see results at once, others after rating every sentence."""
    mine = dict(db.execute(
        select(ListeningRating.test_id, func.count()).where(ListeningRating.user_id == user.id)
        .group_by(ListeningRating.test_id)
    ).all())  # fmt: skip
    out = []
    for t in db.scalars(select(ListeningTest).order_by(ListeningTest.created_at.desc()).limit(50)):
        if not t.ready and user.role != "admin":
            continue
        done = mine.get(t.id, 0)
        shown = done == len(SENTENCES) or user.role == "admin"
        out.append(ListeningOut(
            id=t.id, created_at=t.created_at, ready=t.ready, total=len(SENTENCES), rated_by_me=done,
            voice_name=t.voice_name if shown else None, provider=t.provider if shown else None,
            results=_results(db, t.id) if shown else None,
        ))  # fmt: skip
    return out


def _listening_plan(voice_id: str, user: CurrentUser, db: DB) -> tuple[dict, float]:
    voice = next((v for v in list_voices(db, user.id)[0] if v.id == voice_id), None)
    if voice is None or "km" not in voice.languages:
        raise HTTPException(422, "Choose a voice that speaks Khmer. They come from Azure AI Speech or ElevenLabs.")
    return asdict(voice), round(tts_cost(voice.provider, sum(len(spell_out(s.text)) for s in SENTENCES)), 4)


@router.post("/listening-tests/estimate", tags=["Khmer listening test"])
def estimate_listening(body: ListeningIn, user: AdminUser, db: DB) -> Cost:
    return Cost(cost_usd=_listening_plan(body.voice_id, user, db)[1])


@router.post("/listening-tests", status_code=202, tags=["Khmer listening test"])
def start_listening(body: ListeningIn, request: Request, user: AdminUser, db: DB) -> JobOut:
    voice, cost = _listening_plan(body.voice_id, user, db)
    _approve(cost, body.approved_cost_usd)
    t = ListeningTest(user_id=user.id, voice_id=voice["id"], voice_name=voice["name"], provider=voice["provider"])
    db.add(t)
    db.flush()
    audit(db, request, "listening_test.started", user.id, voice["name"])
    return _enqueue(db, user, Job(user_id=user.id, type="listen", title=f"Listening test: {voice['name']}",
                                  params={"test_id": t.id, "voice": voice}, estimated_cost_usd=cost))  # fmt: skip


def _ready_test(db: DB, test_id: str) -> ListeningTest:
    t = db.get(ListeningTest, test_id)
    if t is None or not t.ready:
        raise HTTPException(404, "Not found.")
    return t


@router.get("/listening-tests/{test_id}/sentences", tags=["Khmer listening test"])
def listening_sentences(test_id: str, user: CurrentUser, db: DB) -> list[SentenceOut]:
    _ready_test(db, test_id)
    mine = {r.sentence: r for r in db.scalars(
        select(ListeningRating).where(ListeningRating.test_id == test_id, ListeningRating.user_id == user.id)
    )}  # fmt: skip
    return [
        SentenceOut(
            number=n, topic=s.topic, text=s.text, reading=spell_out(s.text),
            read_correctly=mine[n].read_correctly if n in mine else None,
            naturalness=mine[n].naturalness if n in mine else None,
        )
        for n, s in enumerate(SENTENCES)
    ]  # fmt: skip


@router.get("/listening-tests/{test_id}/sentences/{number}/audio", tags=["Khmer listening test"],
            response_class=FileResponse)  # fmt: skip
def listening_audio(test_id: str, number: int, user: CurrentUser, db: DB) -> FileResponse:
    path = get_settings().listening_root / _ready_test(db, test_id).id / f"{number}.mp3"
    if not 0 <= number < len(SENTENCES) or not path.exists():
        raise HTTPException(404, "Not found.")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.put("/listening-tests/{test_id}/sentences/{number}/rating", status_code=204, tags=["Khmer listening test"])
def rate_sentence(test_id: str, number: int, body: RatingIn, user: CurrentUser, db: DB) -> None:
    _ready_test(db, test_id)
    if not 0 <= number < len(SENTENCES):
        raise HTTPException(404, "Not found.")
    db.merge(ListeningRating(test_id=test_id, user_id=user.id, sentence=number, created_at=now(), **body.model_dump()))
    db.commit()


@router.delete("/listening-tests/{test_id}", status_code=204, tags=["Khmer listening test"])
def delete_listening(test_id: str, user: AdminUser, db: DB) -> None:
    t = db.get(ListeningTest, test_id)
    if t is None:
        raise HTTPException(404, "Not found.")
    storage.delete_listening(t.id)
    db.delete(t)
    db.commit()
