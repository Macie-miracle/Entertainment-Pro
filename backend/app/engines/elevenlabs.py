"""ElevenLabs. https://elevenlabs.io/docs/api-reference/text-to-speech/convert"""

from pathlib import Path

import numpy as np

from .. import audio
from ..languages import LANGUAGES
from .base import SAMPLE_RATE, EngineError, Progress, Segment, Transcription, Voice
from .http import request

_API = "https://api.elevenlabs.io"
_TTS_MODEL = "eleven_v4"  # the first ElevenLabs model that lists Khmer
_STT_MODEL = "scribe_v3"
_SENTENCE_END = tuple(".!?។៕。！？؟।")


# Scribe reports ISO 639-3 codes.
_ISO3 = {
    "khm": "km", "eng": "en", "zho": "zh", "cmn": "zh", "tha": "th", "vie": "vi", "jpn": "ja", "kor": "ko",
    "fra": "fr", "deu": "de", "spa": "es", "ind": "id", "msa": "ms", "zsm": "ms", "hin": "hi", "ara": "ar",
    "rus": "ru",
}  # fmt: skip


class ElevenLabsEngine:
    id = "elevenlabs"
    name = "ElevenLabs"
    is_cloud = True
    usd_per_1k_chars = 0.08
    usd_per_audio_hour = 0.20
    stt_languages = dict.fromkeys(LANGUAGES, "supported")

    def __init__(self, key: str, region: str | None = None):
        self._headers = {"xi-api-key": key}

    def voices(self) -> list[Voice]:
        found, token = [], None
        for _ in range(5):
            params = {"page_size": 100, "include_total_count": "false"} | ({"next_page_token": token} if token else {})
            data = request(
                self.name, "GET", f"{_API}/v2/voices", headers=self._headers, params=params, timeout=20
            ).json()
            for v in data["voices"]:
                # Cloned voices stay out until this app can record the speaker's consent.
                if v.get("category") not in ("premade", "generated"):
                    continue
                gender = (v.get("labels") or {}).get("gender")
                found.append(Voice(
                    id=f"elevenlabs:{v['voice_id']}", provider="elevenlabs", name=v["name"], locale="multilingual",
                    languages=tuple(LANGUAGES), gender=gender if gender in ("female", "male") else "unspecified",
                    status="supported", license="ElevenLabs service terms",
                ))  # fmt: skip
            token = data.get("next_page_token")
            if not data.get("has_more") or not token:
                break
        return found

    def synthesize(self, text: str, voice: Voice, language: str, style: str | None) -> np.ndarray:
        r = request(
            self.name, "POST", f"{_API}/v1/text-to-speech/{voice.id.split(':', 1)[1]}", headers=self._headers,
            params={"output_format": f"pcm_{SAMPLE_RATE}"},
            json={"text": text, "model_id": _TTS_MODEL, "language_code": language},
        )  # fmt: skip
        if not r.content:
            raise EngineError(f"{voice.name} returned no audio for this text.")
        return np.frombuffer(r.content[: len(r.content) // 2 * 2], dtype="<i2").astype(np.float32) / 32768

    def transcribe(
        self, path: Path, language: str | None, vocabulary: list[str], on_progress: Progress
    ) -> Transcription:
        on_progress(0.1, "Preparing the audio")
        tmp = path.with_suffix(".eleven.flac")
        form: dict = {"model_id": _STT_MODEL, "diarize": "true", "timestamps_granularity": "word"}
        if language:
            form["language_code"] = language
        if vocabulary:
            form["keyterms"] = [v[:50] for v in vocabulary]
        try:
            audio.convert(path, tmp, "flac", filters="aformat=channel_layouts=mono", sample_rate=16_000)
            on_progress(0.3, "Transcribing with ElevenLabs")
            with tmp.open("rb") as f:
                r = request(
                    self.name, "POST", f"{_API}/v1/speech-to-text", headers=self._headers, data=form,
                    files={"file": ("audio.flac", f, "audio/flac")},
                )  # fmt: skip
        finally:
            tmp.unlink(missing_ok=True)
        data = r.json()
        segments = group_words(data.get("words") or [])
        if not segments:
            raise EngineError("No speech was found in this file.")
        detected = data.get("language_code") or "en"
        return Transcription(language or _ISO3.get(detected, detected), segments)


def group_words(words: list[dict], max_seconds: float = 7, max_gap: float = 0.8) -> list[Segment]:
    """Join words into subtitle-sized segments, breaking at sentences, pauses and speaker changes."""
    many = len({w.get("speaker_id") for w in words if w.get("speaker_id")}) > 1
    out: list[Segment] = []
    current: Segment | None = None
    for w in words:
        if w.get("start") is None or w.get("end") is None:
            continue
        spoken = w["text"].strip()
        speaker = w.get("speaker_id") if many else None
        if current and spoken and (
            w["start"] - current.end > max_gap or w["end"] - current.start > max_seconds
            or speaker != current.speaker or current.text.rstrip().endswith(_SENTENCE_END)
        ):  # fmt: skip
            out.append(current)
            current = None
        if current is None:
            if spoken:
                current = Segment(w["start"], w["end"], w["text"].lstrip(), speaker)
            continue
        current.text += w["text"]
        if spoken:
            current.end = w["end"]
    if current:
        out.append(current)
    for s in out:
        s.text = s.text.strip()
        s.speaker = s.speaker.replace("speaker_", "Speaker ") if s.speaker else None
    return out
