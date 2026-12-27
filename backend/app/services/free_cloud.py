"""Free cloud speech for the Khmer tools: Azure F0, a Gemini project without billing, and the ElevenLabs free plan.

Nothing here may ever cost money. A provider is used only when its free plan is certain, each request is sent once,
and any refusal is passed on so that the browser does the same work on the user's own device instead.
"""

import base64
import io
import re
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from xml.sax.saxutils import escape

import httpx

from ..config import get_settings
from ..engines.base import Segment
from ..engines.elevenlabs import group_words

AZURE_VOICES = {"km-KH-SreymomNeural": ("Sreymom", "female"), "km-KH-PisethNeural": ("Piseth", "male")}
GEMINI_VOICES = {"Kore": ("Kore", "female"), "Aoede": ("Aoede", "female"), "Puck": ("Puck", "male"),
                 "Charon": ("Charon", "male")}  # fmt: skip
_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash-lite-tts:generateContent"
_ELEVEN = "https://api.elevenlabs.io"
_ELEVEN_FREE_CREDITS = 10_000
_ELEVEN_RESERVE = 500  # kept unused, because credits are only counted afterwards


class Unavailable(Exception):
    """The free service can't do this now. The message says why; the caller works locally instead."""


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    company: str
    tts: bool
    stt: bool
    terms: str
    noncommercial: bool = False
    attribution: str = ""


PROVIDERS = {
    p.id: p
    for p in (
        Provider("azure", "Microsoft Azure Speech", "Microsoft", True, True, "Free F0 resource."),
        Provider(
            "gemini", "Google Gemini", "Google", True, False,
            "Free tier. Google may use what you send to improve its products, and people may read it.",
        ),
        Provider(
            "elevenlabs", "ElevenLabs", "ElevenLabs", True, True,
            "Free plan, for noncommercial use only. Put “elevenlabs.io” in the title when you publish the audio.",
            noncommercial=True, attribution="elevenlabs.io",
        ),
    )
}  # fmt: skip

_lock = threading.Lock()
_paused: dict[str, tuple[float, str]] = {}
_credits: tuple[float, int] | None = None  # when to ask again, and what was left
_voices: tuple[float, dict[str, tuple[str, str]]] | None = None


def reset() -> None:
    global _credits, _voices
    with _lock:
        _paused.clear()
        _credits = _voices = None


def _pause(provider: str, seconds: float, why: str) -> None:
    with _lock:
        _paused[provider] = (time.monotonic() + seconds, why)


def blocked(provider: str) -> str | None:
    """Why this provider must not be used, judged without contacting it. None when it may be."""
    s = get_settings()
    if provider == "azure":
        if not s.free_azure_key:
            return "Not set up on this server."
        if s.free_azure_tier.strip().upper() != "F0":
            return "The Azure resource is not confirmed as Free F0."
        if not re.fullmatch(r"[a-z0-9]{3,30}", s.free_azure_region):
            return "The Azure region is missing."
    elif provider == "gemini":
        if not s.free_gemini_key:
            return "Not set up on this server."
        if s.free_gemini_billing.strip().lower() != "none":
            return "The Google project is not confirmed as having no billing account."
    elif not s.free_elevenlabs_key:
        return "Not set up on this server."
    with _lock:
        until, why = _paused.get(provider, (0, ""))
    return why if until > time.monotonic() else None


def _send(provider: str, method: str, url: str, **kwargs) -> httpx.Response:
    """One request, never repeated."""
    name = PROVIDERS[provider].name
    if why := blocked(provider):
        raise Unavailable(why)
    try:
        r = httpx.request(method, url, timeout=kwargs.pop("timeout", 60), **kwargs)
    except httpx.TransportError as e:
        raise Unavailable(f"{name} can't be reached.") from e
    if r.is_success:
        return r
    if r.status_code in (402, 403, 429):
        quota = r.status_code != 429 or "quota" in r.text.lower()
        why = f"The free quota of {name} is used up." if quota else f"{name} is limiting free requests."
        _pause(provider, 600 if quota else 60, why)
        raise Unavailable(why)
    if r.status_code == 401:
        why = f"{name} rejected this server's key."
        _pause(provider, 600, why)
        raise Unavailable(why)
    raise Unavailable(f"{name} did not accept the request (code {r.status_code}).")


def _wav(pcm: bytes, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm[: len(pcm) // 2 * 2])
    return out.getvalue()


# -- Azure ----------------------------------------------------------------------------------------------------


def _azure_headers() -> dict[str, str]:
    return {"Ocp-Apim-Subscription-Key": get_settings().free_azure_key.get_secret_value(), "User-Agent": "speech-app"}


def _azure_speak(text: str, voice: str) -> bytes:
    ssml = (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="km-KH">'
        f'<voice name="{voice}">{escape(text)}</voice></speak>'
    )
    region = get_settings().free_azure_region
    return _send(
        "azure", "POST", f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", content=ssml.encode(),
        headers=_azure_headers()
        | {"Content-Type": "application/ssml+xml", "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm"},
    ).content  # fmt: skip


def _azure_transcribe(wav: bytes) -> list[Segment]:
    # Real-time recognition over HTTP. Fast and batch transcription don't exist on F0.
    region = get_settings().free_azure_region
    data = _send(
        "azure", "POST",
        f"https://{region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1",
        params={"language": "km-KH", "format": "detailed", "profanity": "raw"}, content=wav,
        headers=_azure_headers()
        | {"Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000", "Accept": "application/json"},
    ).json()  # fmt: skip
    status = data.get("RecognitionStatus")
    if status in ("NoMatch", "InitialSilenceTimeout", "BabbleTimeout"):
        return []
    best = data.get("NBest") or []
    if status != "Success" or not best:
        raise Unavailable("Microsoft Azure Speech could not process this recording.")
    start = data["Offset"] / 1e7
    return [Segment(start, start + data["Duration"] / 1e7, best[0]["Display"])] if best[0]["Display"].strip() else []


# -- Gemini ---------------------------------------------------------------------------------------------------


def _gemini_speak(text: str, voice: str) -> bytes:
    data = _send(
        "gemini", "POST", _GEMINI, timeout=120,
        headers={"x-goog-api-key": get_settings().free_gemini_key.get_secret_value()},
        json={
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"voice": voice}},
            },
        },
    ).json()  # fmt: skip
    try:
        part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
        audio = base64.b64decode(part["data"])
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise Unavailable("Google Gemini returned no audio for this text.") from e
    if audio[:4] == b"RIFF":
        return audio
    rate = re.search(r"rate=(\d+)", part.get("mimeType", ""))
    return _wav(audio, int(rate[1]) if rate else 24_000)


# -- ElevenLabs -----------------------------------------------------------------------------------------------


def _eleven_headers() -> dict[str, str]:
    return {"xi-api-key": get_settings().free_elevenlabs_key.get_secret_value()}


def _eleven_credits() -> int:
    """What is left of this month's free credits, after making sure the account really is on the free plan."""
    global _credits
    with _lock:
        known = _credits
    if known and known[0] > time.monotonic():
        return known[1]
    s = _send("elevenlabs", "GET", f"{_ELEVEN}/v1/user/subscription", headers=_eleven_headers(), timeout=20).json()
    # Anything unexpected counts as "could be billed".
    free = (
        s.get("tier") == "free" and s.get("max_credit_limit_extension") == 0
        and s.get("can_extend_character_limit") is False and 0 < s.get("character_limit", 0) <= _ELEVEN_FREE_CREDITS
        and not s.get("has_open_invoices")
    )  # fmt: skip
    if not free:
        why = "This ElevenLabs account is not certainly on the free plan."
        _pause("elevenlabs", 600, why)
        raise Unavailable(why)
    left = s["character_limit"] - s["character_count"]
    with _lock:
        _credits = (time.monotonic() + 60, left)
    return left


def _eleven_spend(credits: int) -> None:
    global _credits
    left = _eleven_credits()
    # Prepaid credits are only touched once the free ones are gone, so stopping before that keeps the bill at zero.
    if left - credits < _ELEVEN_RESERVE:
        raise Unavailable("The free quota of ElevenLabs is used up.")
    with _lock:
        if _credits:
            _credits = (_credits[0], _credits[1] - credits)


def _eleven_voices() -> dict[str, tuple[str, str]]:
    global _voices
    with _lock:
        known = _voices
    if known and known[0] > time.monotonic():
        return known[1]
    data = _send(
        "elevenlabs", "GET", f"{_ELEVEN}/v2/voices", headers=_eleven_headers(), timeout=20,
        params={"page_size": 100, "include_total_count": "false"},
    ).json()  # fmt: skip
    found = {
        v["voice_id"]: (v["name"], (v.get("labels") or {}).get("gender", ""))
        for v in data.get("voices", []) if v.get("category") == "premade"
    }  # fmt: skip
    with _lock:
        _voices = (time.monotonic() + 3600, found)
    return found


def _eleven_speak(text: str, voice: str) -> bytes:
    _eleven_spend(len(text))
    r = _send(
        "elevenlabs", "POST", f"{_ELEVEN}/v1/text-to-speech/{voice}", headers=_eleven_headers(), timeout=120,
        params={"output_format": "pcm_24000"}, json={"text": text, "model_id": "eleven_v4", "language_code": "km"},
    )  # fmt: skip
    return _wav(r.content, 24_000)


def _eleven_transcribe(wav: bytes) -> list[Segment]:
    # A minute costs about 45 credits; this leaves plenty of room.
    _eleven_spend(100)
    data = _send(
        "elevenlabs", "POST", f"{_ELEVEN}/v1/speech-to-text", headers=_eleven_headers(), timeout=120,
        data={"model_id": "scribe_v3", "language_code": "km", "timestamps_granularity": "word"},
        files={"file": ("speech.wav", wav, "audio/wav")},
    ).json()  # fmt: skip
    return group_words(data.get("words") or [])


# -- what the API uses ----------------------------------------------------------------------------------------

_SPEAK: dict[str, Callable[[str, str], bytes]] = {
    "azure": _azure_speak, "gemini": _gemini_speak, "elevenlabs": _eleven_speak,
}  # fmt: skip
_TRANSCRIBE: dict[str, Callable[[bytes], list[Segment]]] = {
    "azure": _azure_transcribe, "elevenlabs": _eleven_transcribe,
}  # fmt: skip


def voices(provider: str) -> dict[str, tuple[str, str]]:
    if provider == "elevenlabs":
        return _eleven_voices()
    return AZURE_VOICES if provider == "azure" else GEMINI_VOICES


def status(provider: str) -> tuple[str | None, dict[str, tuple[str, str]]]:
    """Why it can't be used (None when it can), and its voices."""
    if why := blocked(provider):
        return why, {}
    try:
        if provider == "elevenlabs":
            _eleven_spend(0)
        return None, voices(provider)
    except Unavailable as e:
        return str(e), {}


def speak(provider: str, text: str, voice: str) -> bytes:
    if why := blocked(provider):
        raise Unavailable(why)
    if voice not in voices(provider):
        raise Unavailable("That voice isn't available.")
    audio = _SPEAK[provider](text, voice)
    if len(audio) <= 44:
        raise Unavailable(f"{PROVIDERS[provider].name} returned no audio for this text.")
    return audio


def transcribe(provider: str, wav: bytes) -> list[Segment]:
    if why := blocked(provider):
        raise Unavailable(why)
    return _TRANSCRIBE[provider](wav)
