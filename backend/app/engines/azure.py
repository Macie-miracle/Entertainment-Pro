"""Azure AI Speech. https://learn.microsoft.com/azure/ai-services/speech-service/rest-text-to-speech"""

import json
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import numpy as np

from .. import audio
from ..languages import LANGUAGES
from .base import SAMPLE_RATE, EngineError, Progress, Segment, Transcription, Voice
from .http import request

# Used for speech-to-text, which needs a full locale.
_LOCALES = {
    "km": "km-KH", "en": "en-US", "zh": "zh-CN", "th": "th-TH", "vi": "vi-VN", "ja": "ja-JP", "ko": "ko-KR",
    "fr": "fr-FR", "de": "de-DE", "es": "es-ES", "id": "id-ID", "ms": "ms-MY", "hi": "hi-IN", "ar": "ar-EG",
    "ru": "ru-RU",
}  # fmt: skip


class AzureEngine:
    id = "azure"
    name = "Azure AI Speech"
    is_cloud = True
    # Estimates for standard neural voices and fast transcription; Azure's own price varies by region.
    usd_per_1k_chars = 0.016
    usd_per_audio_hour = 0.36
    stt_languages = dict.fromkeys(_LOCALES, "supported")

    def __init__(self, key: str, region: str):
        self._headers = {"Ocp-Apim-Subscription-Key": key, "User-Agent": "vocal-expert-ai"}
        self._tts = f"https://{region}.tts.speech.microsoft.com/cognitiveservices"
        self._stt = f"https://{region}.api.cognitive.microsoft.com/speechtotext/transcriptions:transcribe"

    def voices(self) -> list[Voice]:
        data = request(self.name, "GET", f"{self._tts}/voices/list", headers=self._headers, timeout=20).json()
        return [
            Voice(
                id=f"azure:{v['ShortName']}", provider="azure", name=v["DisplayName"], locale=v["Locale"],
                languages=(v["Locale"].split("-")[0],), gender=v["Gender"].lower()
                if v["Gender"] in ("Female", "Male") else "unspecified",
                status="supported" if v.get("Status") == "GA" else "experimental",
                license="Azure service terms", styles=tuple(v.get("StyleList") or ()),
            )
            for v in data
            if v["Locale"].split("-")[0] in LANGUAGES and v.get("VoiceType") == "Neural"
            and v.get("Status") in ("GA", "Preview")
        ]  # fmt: skip

    def synthesize(self, text: str, voice: Voice, language: str, style: str | None) -> np.ndarray:
        body = escape(text)
        if style and style in voice.styles:
            body = f"<mstts:express-as style={quoteattr(style)}>{body}</mstts:express-as>"
        ssml = (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            f'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang={quoteattr(voice.locale)}>'
            f"<voice name={quoteattr(voice.id.split(':', 1)[1])}>{body}</voice></speak>"
        )
        r = request(
            self.name, "POST", f"{self._tts}/v1", content=ssml.encode(),
            headers=self._headers | {
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": f"raw-{SAMPLE_RATE // 1000}khz-16bit-mono-pcm",
            },
        )  # fmt: skip
        if not r.content:
            raise EngineError(f"{voice.name} returned no audio. Check that the text matches the voice's language.")
        return np.frombuffer(r.content[: len(r.content) // 2 * 2], dtype="<i2").astype(np.float32) / 32768

    def transcribe(
        self, path: Path, language: str | None, vocabulary: list[str], on_progress: Progress
    ) -> Transcription:
        on_progress(0.1, "Preparing the audio")
        tmp = path.with_suffix(".azure.flac")
        definition: dict = {"diarization": {"enabled": True, "maxSpeakers": 8}, "profanityFilterMode": "None"}
        if language:
            definition["locales"] = [_LOCALES[language]]
        if vocabulary:
            definition["phraseList"] = {"phrases": vocabulary}
        try:
            audio.convert(path, tmp, "flac", filters="aformat=channel_layouts=mono", sample_rate=16_000)
            on_progress(0.3, "Transcribing with Azure")
            with tmp.open("rb") as f:
                r = request(
                    self.name, "POST", self._stt, params={"api-version": "2025-10-15"}, headers=self._headers,
                    files={"audio": ("audio.flac", f, "audio/flac")}, data={"definition": json.dumps(definition)},
                )  # fmt: skip
        finally:
            tmp.unlink(missing_ok=True)
        phrases = r.json().get("phrases", [])
        if not phrases:
            raise EngineError("No speech was found in this file.")
        many = len({p.get("speaker") for p in phrases}) > 1
        return Transcription(
            language or phrases[0].get("locale", "en").split("-")[0],
            [
                Segment(
                    p["offsetMilliseconds"] / 1000,
                    (p["offsetMilliseconds"] + p["durationMilliseconds"]) / 1000,
                    p["text"],
                    f"Speaker {p['speaker']}" if many and p.get("speaker") is not None else None,
                )
                for p in phrases
            ],
        )
