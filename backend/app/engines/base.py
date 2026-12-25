from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

import numpy as np

SAMPLE_RATE = 24_000
Status = Literal["supported", "experimental"]


class EngineError(Exception):
    """A message that is safe to show to the user. `retryable` marks failures that may pass on their own."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class Voice:
    id: str
    provider: str
    name: str
    languages: tuple[str, ...]
    locale: str
    gender: Literal["female", "male", "unspecified"]
    status: Status
    license: str
    styles: tuple[str, ...] = ()
    note: str = ""
    custom: bool = False  # made in this app, so it only works while its record says it may be used


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: str | None = None

    def as_dict(self) -> dict:
        d = {"start": round(self.start, 3), "end": round(self.end, 3), "text": self.text}
        return d | {"speaker": self.speaker} if self.speaker else d


@dataclass
class Transcription:
    language: str
    segments: list[Segment] = field(default_factory=list)


Progress = Callable[[float, str], None]


class Engine(Protocol):
    id: str
    name: str
    is_cloud: bool
    usd_per_1k_chars: float
    usd_per_audio_hour: float
    stt_languages: dict[str, Status]

    def voices(self) -> list[Voice]: ...

    def synthesize(self, text: str, voice: Voice, language: str, style: str | None) -> np.ndarray:
        """Speech as mono float32 at SAMPLE_RATE."""
        ...

    def transcribe(
        self, path: Path, language: str | None, vocabulary: list[str], on_progress: Progress
    ) -> Transcription: ...  # noqa: E501
