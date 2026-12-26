"""Optional free cloud speech for the Khmer tools. The browser falls back to its own models whenever this says no."""

import io
import wave
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ..deps import WebUser
from ..security import limiter
from ..services import free_cloud
from ..services.khmer import spell_out

router = APIRouter(prefix="/khmer", tags=["Khmer"])
_MAX_WAV = 16_000 * 2 * 60 + 1024  # one minute, the most Azure takes at once


class FreeVoice(BaseModel):
    id: str
    name: str
    gender: str


class FreeProvider(BaseModel):
    id: str
    name: str
    company: str
    tts: bool
    stt: bool
    terms: str
    noncommercial: bool
    attribution: str
    ready: bool
    reason: str | None
    voices: list[FreeVoice]


class SpeakIn(BaseModel):
    provider: Literal["azure", "gemini", "elevenlabs"]
    voice: Annotated[str, Field(max_length=100)]
    text: Annotated[str, Field(min_length=1, max_length=2000)]
    noncommercial: bool = False


class HeardSegment(BaseModel):
    start: float
    end: float
    text: str


def _check(user_id: str, provider: str, noncommercial: bool) -> None:
    if free_cloud.PROVIDERS[provider].noncommercial and not noncommercial:
        raise HTTPException(422, "This free plan is for noncommercial use only. Confirm that first.")
    if not limiter.allow(f"free-cloud:{user_id}", 120, 60):
        raise HTTPException(429, "Too many cloud requests in a minute.")


@router.get("/cloud")
def free_cloud_status(_: WebUser) -> list[FreeProvider]:
    out = []
    for p in free_cloud.PROVIDERS.values():
        reason, voices = free_cloud.status(p.id)
        out.append(FreeProvider(
            id=p.id, name=p.name, company=p.company, tts=p.tts, stt=p.stt, terms=p.terms, noncommercial=p.noncommercial,
            attribution=p.attribution, ready=reason is None, reason=reason,
            voices=[FreeVoice(id=k, name=n, gender=g) for k, (n, g) in voices.items()],
        ))  # fmt: skip
    return out


@router.post("/speak", response_class=Response, responses={200: {"content": {"audio/wav": {}}}})
def free_speak(body: SpeakIn, user: WebUser) -> Response:
    """A WAV file, or 503 when the free service can't be used right now."""
    _check(user.id, body.provider, body.noncommercial)
    try:
        audio = free_cloud.speak(body.provider, spell_out(body.text), body.voice)
    except free_cloud.Unavailable as e:
        raise HTTPException(503, str(e)) from None
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post(
    "/transcribe",
    openapi_extra={"requestBody": {"required": True, "content": {"audio/wav": {"schema": {"type": "string"}}}}},
)
async def free_transcribe(
    request: Request, user: WebUser, provider: Annotated[Literal["azure", "elevenlabs"], Query()],
    noncommercial: bool = False,
) -> list[HeardSegment]:  # fmt: skip
    """Takes up to a minute of 16 kHz mono 16-bit WAV as the request body. It is passed on and not stored."""
    _check(user.id, provider, noncommercial)
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > _MAX_WAV:
            raise HTTPException(413, "Send at most one minute at a time.")
    try:
        with wave.open(io.BytesIO(data)) as w:
            fits = (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 16_000)
    except (wave.Error, EOFError):
        fits = False
    if not fits:
        raise HTTPException(422, "Send 16 kHz mono 16-bit WAV.")
    try:
        segments = await run_in_threadpool(free_cloud.transcribe, provider, bytes(data))
    except free_cloud.Unavailable as e:
        raise HTTPException(503, str(e)) from None
    return [HeardSegment(start=s.start, end=s.end, text=s.text) for s in segments]
