"""Cloned voices: the speaker's consent, the checks on it, and taking a voice away again."""

import re
import secrets
import shutil
import unicodedata
from datetime import timedelta
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audio
from ..config import get_settings
from ..engines import local, user_engines
from ..engines.base import EngineError, Voice
from ..engines.local import speaker_print
from ..models import CustomVoice, now

RATE = 16_000
DRAFT_LIFETIME = timedelta(hours=2)
MIN_SPEECH_SECONDS = 10
# Different people scored up to 0.39 and the same person at least 0.78 in our measurements (docs/MODEL_REGISTRY.md).
SAME_SPEAKER = 0.55
DIFFERENT_SPEAKER = 0.4

_STATEMENTS = {
    "en": (
        "My name is {speaker}. I allow {owner} to make an AI copy of my voice and to use it in Vocal Expert AI. "
        "I can withdraw this at any time. My code is {code}."
    ),
    "km": (
        "ខ្ញុំឈ្មោះ {speaker}។ ខ្ញុំអនុញ្ញាតឱ្យ {owner} បង្កើតសំឡេង AI ចម្លងតាមសំឡេងរបស់ខ្ញុំ និងប្រើវានៅក្នុង Vocal Expert AI។ "
        "ខ្ញុំអាចដកការអនុញ្ញាតនេះវិញនៅពេលណាក៏បាន។ លេខកូដរបស់ខ្ញុំគឺ {code}។"
    ),
}
_SPOKEN_DIGITS = {
    "en": {"one": "1", "three": "3", "five": "5", "six": "6", "seven": "7", "nine": "9"},
    # Longest first: ប្រាំមួយ is six, not five and one. Five is never asked for, for the same reason.
    "km": {"ប្រាំមួយ": "6", "ប្រាំពីរ": "7", "ប្រាំបី": "8", "ប្រាំបួន": "9", "មួយ": "1", "ពីរ": "2", "បី": "3", "បួន": "4"},
}
STATEMENT_LANGUAGES = tuple(_STATEMENTS)


def new_statement(language: str, speaker: str, owner: str) -> tuple[str, str]:
    """What the speaker reads aloud, and the code in it that no older recording can contain."""
    code = ""
    while len(code) < 5:
        # Never the same digit twice in a row: transcribers tend to write "3 3" as a single 3.
        code += secrets.choice(sorted(set(_SPOKEN_DIGITS[language].values()) - set(code[-1:])))
    return _STATEMENTS[language].format(speaker=speaker, owner=owner, code=" ".join(code)), code


def heard_code(text: str, language: str) -> str:
    """The digits in a transcript, however the transcriber wrote them."""
    text = unicodedata.normalize("NFKC", text).lower()
    for word, digit in _SPOKEN_DIGITS[language].items():
        text = re.sub(rf"\b{word}\b" if word.isascii() else word, digit, text)
    return "".join(str(unicodedata.digit(c)) for c in text if c.isdigit())


def _letters(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if unicodedata.category(c)[0] in "LM")


def check_statement(v: CustomVoice, owner: str, transcript: str) -> float:
    """How closely the recording follows the statement. Raises when it isn't the statement."""
    language = v.statement_language
    if v.statement_code not in heard_code(transcript, language):
        raise EngineError("The code was not heard in the statement. Record it again and say each digit clearly.")
    # Names are often transcribed in unexpected ways, so they are left out of the comparison.
    expected = _letters(_STATEMENTS[language].format(speaker="", owner="", code=""))
    heard = _letters(re.sub(r"|".join(map(re.escape, (v.speaker_name, owner))), "", transcript, flags=re.IGNORECASE))
    match = SequenceMatcher(None, expected, heard, autojunk=False).ratio()
    if match < 0.7:
        raise EngineError("The recording does not match the statement. Read the whole text aloud, word for word.")
    return round(match, 2)


def speech_only(paths: list[Path]) -> np.ndarray:
    parts = [r for p in paths for _, r in local.speech_regions(audio.decode_mono(p, RATE))]
    return np.concatenate(parts) if parts else np.zeros(0, np.float32)


def one_speaker(speech: np.ndarray) -> np.ndarray:
    """The speaker's print. Raises when the samples hold more than one voice."""
    whole = speaker_print(speech)
    size = 5 * RATE
    parts = np.array([speaker_print(speech[i : i + size]) for i in range(0, len(speech) - size + 1, size)])
    if len(parts) and float((parts @ parts.T).min()) < DIFFERENT_SPEAKER:
        raise EngineError("The samples seem to hold more than one voice. Use recordings of only this speaker.")
    return whole


def is_usable(db: Session, voice: Voice) -> bool:
    """Read again before every piece of work, so withdrawing consent also stops jobs that are already running."""
    if not voice.custom:
        return True
    return db.scalar(select(CustomVoice.status).where(CustomVoice.voice_key == voice.id)) == "ready"


def withdraw(db: Session, v: CustomVoice) -> bool:
    """Stop a voice for good. True when no copy is left, False when the provider could not be told yet."""
    if v.status != "withdrawn":
        v.status, v.withdrawn_at = "withdrawn", now()
        db.commit()  # first, so the voice is off whatever happens next
    shutil.rmtree(get_settings().voices_root / v.id, ignore_errors=True)
    if v.external_id is None:
        return True
    engine = user_engines(db, v.user_id).get(v.provider)
    if engine is None:
        return False
    try:
        engine.delete_voice(v.external_id)
    except EngineError:
        return False
    v.external_id = None
    db.commit()
    return True
