"""Which engines a user can use, and how one is picked for them."""

import threading
import time
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..languages import LANGUAGES
from ..models import CustomVoice, ProviderCredential
from ..security import decrypt
from .azure import AzureEngine
from .base import Engine, EngineError, Voice
from .catalog import POCKET
from .elevenlabs import ElevenLabsEngine
from .local import LocalEngine, installed

Preference = Literal["balanced", "cost", "privacy"]
CLOUD: dict[str, type[AzureEngine] | type[ElevenLabsEngine]] = {
    "azure": AzureEngine,
    "elevenlabs": ElevenLabsEngine,
}
local = LocalEngine()

_VOICE_TTL = 600
_voice_cache: dict[tuple[str, str, str], tuple[float, list[Voice]]] = {}
_lock = threading.Lock()


def user_engines(db: Session, user_id: str) -> dict[str, Engine]:
    engines: dict[str, Engine] = {"local": local}
    for c in db.scalars(select(ProviderCredential).where(ProviderCredential.user_id == user_id)):
        key = decrypt(c.encrypted_key)
        if key and c.provider in CLOUD:
            engines[c.provider] = CLOUD[c.provider](key, c.region)
    return engines


def list_voices(db: Session, user_id: str) -> tuple[list[Voice], dict[str, str]]:
    """Every voice the user can use right now, and the error for each provider that didn't answer."""
    voices, errors = [], {}
    stamps = {
        c.provider: c.updated_at.isoformat()
        for c in db.scalars(select(ProviderCredential).where(ProviderCredential.user_id == user_id))
    }
    for provider, engine in user_engines(db, user_id).items():
        if not engine.is_cloud:
            voices += engine.voices()
            continue
        # The timestamp is part of the key, so saving a new key never serves the old account's voices.
        cache_key = (user_id, provider, stamps[provider])
        with _lock:
            hit = _voice_cache.get(cache_key)
        if hit is None or hit[0] < time.monotonic():
            try:
                hit = (time.monotonic() + _VOICE_TTL, engine.voices())
            except EngineError as e:
                errors[provider] = str(e)
                continue
            with _lock:
                if len(_voice_cache) > 500:
                    _voice_cache.clear()
                _voice_cache[cache_key] = hit
        voices += hit[1]
    connected = {"local", *stamps}
    mine = [
        as_voice(v) for v in db.scalars(select(CustomVoice).where(
            CustomVoice.user_id == user_id, CustomVoice.status == "ready", CustomVoice.provider.in_(connected)
        ).order_by(CustomVoice.created_at.desc()))
        if v.provider != "local" or installed(POCKET)
    ]  # fmt: skip
    # ElevenLabs also lists the voices designed here, including for a while after they are deleted.
    known = set(db.scalars(select(CustomVoice.voice_key).where(CustomVoice.user_id == user_id)))
    return mine + [v for v in voices if v.id not in known], errors


def as_voice(v: CustomVoice) -> Voice:
    local_clone = v.provider == "local"
    return Voice(
        id=v.voice_key or "", provider=v.provider, name=v.name, languages=("en",) if local_clone else tuple(LANGUAGES),
        locale="en" if local_clone else "multilingual", gender=v.gender, custom=True,
        # What the built-in cloning model gets right varies from speaker to speaker.
        status="experimental" if local_clone else "supported",
        license="Speaker's consent" if v.kind == "clone" else "ElevenLabs service terms",
    )  # fmt: skip


# Lower comes first. Cloud voices rank by what the user pays for them.
_ORDER = {"local": 0, "azure": 1, "elevenlabs": 2}


def rank_voices(
    voices: list[Voice], language: str, preference: Preference = "balanced", gender: str | None = None
) -> list[Voice]:
    """The best voice from each provider for a language, best first."""
    # A person's cloned voice is only ever used when someone chooses it.
    fitting = [
        v for v in voices
        if language in v.languages and not v.custom and (preference != "privacy" or v.provider == "local")
    ]  # fmt: skip
    if gender:
        fitting = [v for v in fitting if v.gender == gender] or fitting

    def score(v: Voice):
        verified = v.status == "supported"
        license_ok = not v.note
        # "balanced" would rather pay for a verified voice than use an experimental free one.
        quality = (0, 0) if preference == "cost" else (not verified, not license_ok)
        return (*quality, _ORDER[v.provider], not verified)

    best: dict[str, Voice] = {}
    for v in sorted(fitting, key=score):
        best.setdefault(v.provider, v)
    return list(best.values())


def rank_transcribers(
    engines: dict[str, Engine], language: str | None, preference: Preference = "balanced"
) -> list[Engine]:
    fitting = [
        e for e in engines.values()
        if (preference != "privacy" or not e.is_cloud) and (e.stt_languages if language is None else language in e.stt_languages)
    ]  # fmt: skip

    def score(e: Engine):
        experimental = language is not None and e.stt_languages[language] == "experimental"
        return (experimental and preference != "cost", e.usd_per_audio_hour)

    return sorted(fitting, key=score)
