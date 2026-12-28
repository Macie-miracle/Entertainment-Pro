"""Cloned voices: the speaker's consent, the checks on it, and taking a voice away again."""

import filecmp
import re
import secrets
import shutil
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audio
from ..config import get_settings
from ..engines import local, rank_transcribers, user_engines
from ..engines.base import SAMPLE_RATE, Engine, EngineError, Segment, Voice
from ..engines.catalog import DENOISER
from ..engines.local import installed, isolate_voice, speaker_print
from ..models import CustomVoice, now

RATE = 16_000
DRAFT_LIFETIME = timedelta(hours=2)
MIN_SPEECH_SECONDS = 10
# Different people scored up to 0.39 and the same person at least 0.78 in our measurements (docs/MODEL_REGISTRY.md).
SAME_SPEAKER = 0.55
DIFFERENT_SPEAKER = 0.4
# For pieces of about three seconds: the same person scored at least 0.65 in 99 of 100, others at most 0.31.
SAME_SPEAKER_PIECE = 0.45
MAX_STATEMENT_SECONDS = 90

_STATEMENTS = {
    "en": (
        "My name is {speaker}. I allow {owner} to make an AI copy of my voice and to use it in Vocal Expert AI. "
        "I can withdraw this at any time. My code words are {code}."
    ),
    "km": (
        "ខ្ញុំឈ្មោះ {speaker}។ ខ្ញុំអនុញ្ញាតឱ្យ {owner} បង្កើតសំឡេង AI ចម្លងតាមសំឡេងរបស់ខ្ញុំ និងប្រើវានៅក្នុង Vocal Expert AI។ "
        "ខ្ញុំអាចដកការអនុញ្ញាតនេះវិញនៅពេលណាក៏បាន។ ពាក្យសម្ងាត់របស់ខ្ញុំគឺ {code}។"
    ),
}
# Words instead of digits: transcribers drop and swap digits that are read one by one, above all in Khmer. These were
# the ones heard back most reliably (docs/MODEL_REGISTRY.md).
_CODE_WORDS = {
    "en": (
        "banana", "blanket", "camera", "candle", "breakfast", "dinner", "elephant", "garden", "guitar", "hospital",
        "kitchen", "mountain", "orange", "purple", "river", "summer", "butterfly", "umbrella", "window", "yellow",
    ),
    "km": (
        "ព្រះអាទិត្យ", "សាលារៀន", "ទីក្រុង", "ផ្កាឈូក", "ភ្នំពេញ", "គ្រូបង្រៀន", "សត្វស្លាប", "បាត់ដំបង", "សៀមរាប",
        "អង្គរវត្ត", "គ្រួសារ", "ខ្មៅដៃ", "ស្វាយទុំ", "សៀវភៅ", "ព្រៃឈើ", "ផ្លែឈើ", "មន្ទីរពេទ្យ",
    ),
}  # fmt: skip
_CODE_LENGTH = 3
_WORD_MATCH = 0.65
_STATEMENT_MATCH = 0.6  # other speech reached 0.46 at most
STATEMENT_LANGUAGES = tuple(_STATEMENTS)


def new_statement(language: str, speaker: str, owner: str) -> tuple[str, str]:
    """What the speaker reads aloud, and the code words in it that an older recording won't contain."""
    words = list(_CODE_WORDS[language])
    code = [words.pop(secrets.randbelow(len(words))) for _ in range(_CODE_LENGTH)]
    return _STATEMENTS[language].format(speaker=speaker, owner=owner, code=", ".join(code)), " ".join(code)


def statement_checkers(engines: dict[str, Engine], language: str) -> list[Engine]:
    """Who can listen to a statement, best first."""
    if language == "km" and local.hears_khmer:
        # Good enough for a known text, though not for transcripts, so it isn't offered for those.
        return [local]
    return rank_transcribers(engines, language)


def _letters(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if unicodedata.category(c)[0] in "LM")


def _find_word(word: str, heard: str) -> tuple[float, int]:
    """How well the best place in what was heard fits a word, and where that place ends."""
    best = (0.0, 0)
    for size in range(max(1, len(word) - 2), len(word) + 3):
        for i in range(max(1, len(heard) - size + 1)):
            score = SequenceMatcher(None, word, heard[i : i + size], autojunk=False).ratio()
            if score > best[0]:
                best = (score, i + size)
    return best


def code_was_heard(code: str, transcript: str) -> bool:
    """All the code words, in order. Small mistakes of the transcriber are fine."""
    heard = _letters(transcript)
    for word in code.split():
        score, end = _find_word(_letters(word), heard)
        if score < _WORD_MATCH:
            return False
        heard = heard[end:]
    return True


@dataclass(frozen=True)
class Statement:
    """Where in a recording the statement was read, in seconds, and how closely."""

    start: float
    end: float
    match: float


class StatementMissing(EngineError):
    """Something else than the statement was said."""


def find_statement(
    v: CustomVoice, owner: str, segments: list[Segment], listen: Callable[[float, float], str] | None = None
) -> Statement:
    """The recording may hold more than the statement. Raises when the statement isn't in it.

    `listen` hears one part again in one go, because long speech is sometimes cut in the middle of a code word."""
    # "AI" and the app's name are English, which a Khmer transcriber writes in Khmer letters in its own way.
    foreign = "[a-z]+" if v.statement_language == "km" else "Vocal Expert AI"
    names = re.compile("|".join((re.escape(v.speaker_name), re.escape(owner), foreign)), re.IGNORECASE)
    # Names are often transcribed in unexpected ways, so they are left out of the comparison. The code is checked apart.
    expected = _letters(names.sub("", _STATEMENTS[v.statement_language].format(speaker="", owner="", code="")))
    best, text = None, ""
    for i, first in enumerate(segments):
        passage = ""
        for last in segments[i:]:
            if last.end - first.start > MAX_STATEMENT_SECONDS and last is not first:
                break
            passage += " " + last.text
            matcher = SequenceMatcher(None, expected, _letters(names.sub("", passage)), autojunk=False)
            # Of equally good passages, the shortest.
            floor = (best.match, best.start - best.end) if best else (0, 0)
            length = last.end - first.start
            if (matcher.quick_ratio(), -length) > floor and ((match := matcher.ratio()), -length) > floor:
                best, text = Statement(first.start, last.end, match), passage
    if best is None or best.match < _STATEMENT_MATCH:
        raise StatementMissing(
            f"The consent statement was not heard in this recording. {v.speaker_name} has to read the whole text shown "
            "in step 1 aloud."
        )
    # The words may have landed in the next piece, when the speaker paused before them.
    after = [s for s in segments if best.end <= s.start < best.end + 10]
    for extra in range(len(after) + 1):
        if code_was_heard(v.statement_code, text + " " + " ".join(s.text for s in after[:extra])):
            end = after[extra - 1].end if extra else best.end
            return Statement(best.start, end, round(best.match, 2))
    if listen and code_was_heard(v.statement_code, listen(max(best.start, best.end - 14), best.end + 4)):
        return Statement(best.start, best.end + 4, round(best.match, 2))
    raise EngineError(
        f"The statement was heard, but not its code words: {', '.join(v.statement_code.split())}. Read the text again "
        "and say these words slowly and clearly."
    )


@dataclass
class Speech:
    """The parts of one recording in which the speaker talks."""

    path: Path
    cleaned: bool  # other sounds had to be removed to recognize the speaker
    pieces: list[tuple[int, np.ndarray]]  # where each starts, and its samples at RATE
    left_out: float  # seconds of speech that is not the speaker's

    @property
    def seconds(self) -> float:
        return sum(len(p) for _, p in self.pieces) / RATE

    def samples(self) -> np.ndarray:
        return np.concatenate([p for _, p in self.pieces]) if self.pieces else np.zeros(0, np.float32)

    def full_quality(self) -> list[np.ndarray]:
        """The same pieces at SAMPLE_RATE."""
        if self.cleaned:
            return [audio.resample(p, RATE, SAMPLE_RATE) for _, p in self.pieces]
        full, ratio = audio.decode_mono(self.path, SAMPLE_RATE), SAMPLE_RATE / RATE
        return [full[int(start * ratio) : int((start + len(p)) * ratio)] for start, p in self.pieces]


def _pieces(samples: np.ndarray) -> list[tuple[int, np.ndarray]]:
    """Speech in pieces of about three seconds, short enough to hold mostly one person."""
    out = []
    for start, region in local.speech_regions(samples):
        size = -(-len(region) // max(1, round(len(region) / RATE / 3)))
        out += [(start + i, region[i : i + size]) for i in range(0, len(region), size)]
    return out


def speech_of(speaker: np.ndarray, path: Path) -> Speech:
    """What this person says in a recording. Other people, and sound that hides the voice, are left out."""
    samples = audio.decode_mono(path, RATE)

    def pick(x: np.ndarray, cleaned: bool) -> tuple[Speech, float]:
        every = _pieces(x)
        kept = [(start, p) for start, p in every if float(speaker @ speaker_print(p)) >= SAME_SPEAKER_PIECE]
        total = sum(len(p) for _, p in every) / RATE
        speech = Speech(path, cleaned, kept, 0)
        speech.left_out = total - speech.seconds
        return speech, total

    found, total = pick(samples, False)
    if found.seconds < total / 2 and installed(DENOISER):
        cleaned, _ = pick(isolate_voice(samples), True)
        if cleaned.seconds > found.seconds * 1.2:
            found = cleaned
    return found


def different_files(paths: list[Path]) -> list[Path]:
    """The same video is often chosen twice. It counts once."""
    out: list[Path] = []
    for p in paths:
        if not any(p == q or filecmp.cmp(p, q, shallow=False) for q in out):
            out.append(p)
    return out


def one_speaker(speech: np.ndarray) -> np.ndarray:
    """The print of whoever reads the statement. Raises when more than one voice is heard in it."""
    whole = speaker_print(speech)
    # About five seconds each. Equal parts, so the end is never skipped.
    parts = np.array([speaker_print(p) for p in np.array_split(speech, max(1, round(len(speech) / RATE / 5)))])
    if float((parts @ parts.T).min()) < DIFFERENT_SPEAKER:
        raise EngineError("More than one voice was heard in the statement. Only the speaker may read it.")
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
