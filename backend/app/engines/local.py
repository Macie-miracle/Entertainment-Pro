"""Speech models that run on this machine: Kokoro and Piper voices, Whisper transcription."""

from collections import OrderedDict
from pathlib import Path

import numpy as np

from .. import audio
from ..config import get_settings
from . import catalog
from .base import SAMPLE_RATE, EngineError, Progress, Segment, Transcription, Voice
from .khmer_whisper import KhmerWhisper

_STT_RATE = 16_000
_MAX_LOADED_VOICES = 3  # each loaded Kokoro model holds roughly 300 MB


def pack_path(pack: catalog.Pack) -> Path:
    return get_settings().model_root / pack.id


def installed(pack: catalog.Pack) -> bool:
    return pack_path(pack).exists()


_VOICE_RATE = 16_000
_denoiser = None


def isolate_voice(samples: np.ndarray) -> np.ndarray:
    """Keep speech and remove everything else. Mono float32 at 16 kHz, in and out."""
    global _denoiser
    if _denoiser is None:
        import sherpa_onnx as so

        config = so.OfflineSpeechDenoiserConfig()
        config.model.gtcrn.model = str(pack_path(catalog.DENOISER))
        config.model.num_threads = get_settings().model_threads
        _denoiser = so.OfflineSpeechDenoiser(config)
    # One-minute blocks keep memory flat; each starts early so the model settles before its audio is used.
    block, lead = 60 * _VOICE_RATE, _VOICE_RATE
    out = np.zeros_like(samples)
    for start in range(0, len(samples), block):
        begin = max(0, start - lead)
        end = min(len(samples), start + block)
        padded = np.concatenate([samples[begin:end], np.zeros(_VOICE_RATE // 10, np.float32)])
        clean = np.array(_denoiser.run(padded, _VOICE_RATE).samples, dtype=np.float32)[start - begin : end - begin]
        out[start : start + len(clean)] = clean
    return out


def reference_path(voice_id: str) -> Path:
    """The recording a cloned voice speaks from. Without it the voice can't be used at all."""
    return get_settings().voices_root / voice_id / "reference.wav"


_extractor = None


def speaker_print(samples: np.ndarray) -> np.ndarray:
    """What makes a voice recognizable, as a unit vector. Mono float32 at 16 kHz."""
    global _extractor
    if _extractor is None:
        import sherpa_onnx as so

        _extractor = so.SpeakerEmbeddingExtractor(so.SpeakerEmbeddingExtractorConfig(
            model=str(pack_path(catalog.SPEAKER)), num_threads=get_settings().model_threads
        ))  # fmt: skip
    stream = _extractor.create_stream()
    stream.accept_waveform(_VOICE_RATE, samples)
    stream.input_finished()
    v = np.array(_extractor.compute(stream), dtype=np.float32)
    return v / max(float(np.linalg.norm(v)), 1e-9)


class LocalEngine:
    id = "local"
    name = "On this server"
    is_cloud = False
    usd_per_1k_chars = 0.0
    usd_per_audio_hour = 0.0

    def __init__(self) -> None:
        self._tts: OrderedDict[str, object] = OrderedDict()
        self._recognizer = None
        self._khmer = None

    @property
    def hears_khmer(self) -> bool:
        return installed(catalog.WHISPER_KHMER) and installed(catalog.VAD)

    @property
    def stt_languages(self):
        return catalog.LOCAL_STT if installed(catalog.WHISPER) and installed(catalog.VAD) else {}

    def voices(self) -> list[Voice]:
        found = []
        if installed(catalog.KOKORO):
            for name in catalog.KOKORO_SPEAKERS:
                if name[0] not in catalog.KOKORO_LOCALES:
                    continue
                locale, status = catalog.KOKORO_LOCALES[name[0]]
                found.append(Voice(
                    id=f"local:kokoro:{name}", provider="local", name=name[3:].capitalize(), locale=locale,
                    languages=(locale[:2],), gender="female" if name[1] == "f" else "male", status=status,
                    license=catalog.KOKORO.license,
                ))  # fmt: skip
        for v in catalog.PIPER:
            if installed(v.pack):
                unverified = v.pack.commercial_use == "unverified"
                found.append(Voice(
                    id=f"local:piper:{v.pack.id}", provider="local", name=v.name, locale=v.locale,
                    languages=v.pack.languages, gender=v.gender, license=v.pack.license,
                    status="experimental" if v.pack.languages[0] in catalog.LOCAL_TTS_EXPERIMENTAL else "supported",
                    note="License not verified. Check it before commercial use." if unverified else "",
                ))  # fmt: skip
        return found

    # -- text-to-speech -------------------------------------------------------------------------------------

    def _load(self, key: str, build):
        if key in self._tts:
            self._tts.move_to_end(key)
        else:
            while len(self._tts) >= _MAX_LOADED_VOICES:
                self._tts.popitem(last=False)
            self._tts[key] = build()
        return self._tts[key]

    def _build(self, **model):
        import sherpa_onnx as so

        rule_fsts = model.pop("rule_fsts", "")
        config = so.OfflineTtsConfig(
            model=so.OfflineTtsModelConfig(num_threads=get_settings().model_threads, **model), rule_fsts=rule_fsts
        )
        if not config.validate():
            raise EngineError("A speech model on this server is damaged. Run the model download again.")
        return so.OfflineTts(config)

    def _kokoro(self, prefix: str):
        import sherpa_onnx as so

        d = pack_path(catalog.KOKORO)
        lexicon = {"a": "lexicon-us-en.txt", "b": "lexicon-gb-en.txt", "z": "lexicon-us-en.txt,lexicon-zh.txt"}
        files = ",".join(str(d / f) for f in lexicon[prefix].split(",")) if prefix in lexicon else ""
        # The Chinese rules read digits aloud in Chinese, so they are only loaded for Chinese voices.
        fsts = ",".join(str(d / f"{n}-zh.fst") for n in ("date", "phone", "number")) if prefix == "z" else ""
        lang = "" if prefix in lexicon else catalog.KOKORO_LOCALES[prefix][0][:2]
        return self._build(
            kokoro=so.OfflineTtsKokoroModelConfig(
                model=str(d / "model.int8.onnx"), voices=str(d / "voices.bin"), tokens=str(d / "tokens.txt"),
                data_dir=str(d / "espeak-ng-data"), lexicon=files, lang=lang,
            ),
            rule_fsts=fsts,
        )  # fmt: skip

    def _piper(self, pack_id: str):
        import sherpa_onnx as so

        d = get_settings().model_root / pack_id
        model = d / f"{pack_id.removeprefix('vits-piper-')}.onnx"
        return self._build(vits=so.OfflineTtsVitsModelConfig(
            model=str(model), tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data")
        ))  # fmt: skip

    def _pocket(self):
        import sherpa_onnx as so

        d = pack_path(catalog.POCKET)
        return self._build(pocket=so.OfflineTtsPocketModelConfig(
            lm_flow=str(d / "lm_flow.int8.onnx"), lm_main=str(d / "lm_main.int8.onnx"), encoder=str(d / "encoder.onnx"),
            decoder=str(d / "decoder.int8.onnx"), text_conditioner=str(d / "text_conditioner.onnx"),
            vocab_json=str(d / "vocab.json"), token_scores_json=str(d / "token_scores.json"),
        ))  # fmt: skip

    def _speak_as(self, text: str, name: str) -> np.ndarray:
        import sherpa_onnx as so

        reference = reference_path(name)
        if not reference.exists():
            raise EngineError("This cloned voice is no longer available.")
        tts = self._load("pocket", self._pocket)
        config = so.GenerationConfig()
        config.reference_audio = audio.decode_mono(reference, SAMPLE_RATE)
        config.reference_sample_rate = SAMPLE_RATE
        out = tts.generate(text, config)
        samples = np.array(out.samples, dtype=np.float32)
        if samples.size == 0:
            raise EngineError(f"The cloned voice could not read this text: “{text[:60]}”.")
        return audio.resample(samples, out.sample_rate, SAMPLE_RATE)

    def synthesize(self, text: str, voice: Voice, language: str, style: str | None) -> np.ndarray:
        _, family, name = voice.id.split(":", 2)
        if family == "clone":
            return self._speak_as(text, name)
        if family == "kokoro":
            tts = self._load(f"kokoro-{name[0]}", lambda: self._kokoro(name[0]))
            speaker = catalog.KOKORO_SPEAKERS.index(name)
        else:
            tts = self._load(name, lambda: self._piper(name))
            speaker = 0
        out = tts.generate(text, sid=speaker, speed=1.0)
        samples = np.array(out.samples, dtype=np.float32)
        if samples.size == 0:
            raise EngineError(
                f"{voice.name} could not read this text: “{text[:60]}”. Check that it matches the voice's language."
            )
        return audio.resample(samples, out.sample_rate, SAMPLE_RATE)

    # -- speech-to-text -------------------------------------------------------------------------------------

    def _whisper(self):
        if self._recognizer is None:
            import sherpa_onnx as so

            d = pack_path(catalog.WHISPER)
            self._recognizer = so.OfflineRecognizer.from_whisper(
                encoder=str(d / "base-encoder.int8.onnx"), decoder=str(d / "base-decoder.int8.onnx"),
                tokens=str(d / "base-tokens.txt"), language="", num_threads=get_settings().model_threads,
            )  # fmt: skip
        return self._recognizer

    def speech_regions(self, samples: np.ndarray) -> list[tuple[int, np.ndarray]]:
        import sherpa_onnx as so

        config = so.VadModelConfig()
        config.silero_vad.model = str(pack_path(catalog.VAD))
        config.silero_vad.min_silence_duration = 0.35
        config.silero_vad.min_speech_duration = 0.2
        config.silero_vad.max_speech_duration = 12  # keeps each segment short enough for a subtitle
        config.sample_rate = _STT_RATE
        vad = so.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        regions, window = [], config.silero_vad.window_size

        def drain():
            while not vad.empty():
                regions.append((vad.front.start, np.array(vad.front.samples, dtype=np.float32)))
                vad.pop()

        for i in range(0, len(samples) - window + 1, window):
            vad.accept_waveform(samples[i : i + window])
            drain()
        vad.flush()
        drain()
        return regions

    def _decode(self, samples: np.ndarray, language: str | None) -> tuple[str, str]:
        if language == "km":
            if self._khmer is None:
                self._khmer = KhmerWhisper(pack_path(catalog.WHISPER_KHMER), get_settings().model_threads)
            return self._khmer.transcribe(samples), "km"
        recognizer = self._whisper()
        stream = recognizer.create_stream()
        if language:
            stream.set_option("language", language)
        # Without a second of trailing silence Whisper tends to drop the last words.
        stream.accept_waveform(_STT_RATE, np.concatenate([samples, np.zeros(_STT_RATE, np.float32)]))
        recognizer.decode_stream(stream)
        return stream.result.text.strip(), stream.result.lang

    def listen(self, samples: np.ndarray, language: str) -> str:
        """Up to 30 seconds in one go, pauses included. Mono float32 at 16 kHz."""
        return self._decode(samples, language)[0]

    def sounds_like(self, samples: np.ndarray) -> str | None:
        """The language most of the longest passages seem to be in. Mono float32 at 16 kHz."""
        regions = sorted((r for _, r in self.speech_regions(samples)), key=len)[-3:]
        found = [self._decode(r, None)[1] for r in regions]
        return max(found, key=found.count) if found else None

    def transcribe(
        self, path: Path, language: str | None, vocabulary: list[str], on_progress: Progress
    ) -> Transcription:
        on_progress(0.02, "Finding speech")
        samples = audio.decode_mono(path, _STT_RATE)
        regions = self.speech_regions(samples)
        if not regions:
            raise EngineError("No speech was found in this file.")
        if language is None:
            # Short clips are easy to misjudge, so the longest of the first few decides for the whole file.
            language = self._decode(max(regions[:5], key=lambda r: len(r[1]))[1], None)[1]
            if language not in catalog.LOCAL_STT:
                raise EngineError(
                    f"This sounds like a language the built-in model does not handle well (detected “{language}”). "
                    "Choose the language yourself, or connect a cloud provider in the Model center."
                )
        out = Transcription(language)
        for i, (start, region) in enumerate(regions):
            on_progress(0.05 + 0.93 * i / len(regions), f"Transcribing part {i + 1} of {len(regions)}")
            text, _ = self._decode(region, language)
            if text:
                begin = start / _STT_RATE
                out.segments.append(Segment(begin, begin + len(region) / _STT_RATE, text))
        return out
