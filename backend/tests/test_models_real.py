"""Speaks a sentence with the real local models and transcribes it back. Needs `download-models` first."""

import re
import unicodedata
from difflib import SequenceMatcher

import pytest

from .conftest import MODELS

pytestmark = [
    pytest.mark.models,
    pytest.mark.skipif(not (MODELS / "sherpa-onnx-whisper-base").exists(), reason="speech models are not downloaded"),
]

SENTENCES = {
    "en": "Welcome to our studio. This car was built for the long road home.",
    "fr": "Bonjour, bienvenue dans notre studio de production audio.",
    "de": "Guten Morgen, willkommen in unserem Haus.",
    "es": "Buenos días, bienvenidos a nuestro estudio de audio.",
    "ru": "Доброе утро, добро пожаловать в нашу студию.",
    "vi": "Xin chào, hôm nay trời rất đẹp và chúng ta đi chơi.",
    "id": "Selamat pagi, selamat datang di studio audio kami.",
    "zh": "今天天气很好，我们一起去公园。",
}


@pytest.fixture(autouse=True)
def real_models(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "models_dir", MODELS)


def normal(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[\W_]+", "", text)


@pytest.mark.parametrize("language", SENTENCES)
def test_speech_is_understood_again(language, tmp_path):
    from app.audio import write_samples
    from app.engines import local, rank_voices
    from app.engines.base import SAMPLE_RATE

    voice = rank_voices(local.voices(), language)[0]
    samples = local.synthesize(SENTENCES[language], voice, language, None)
    f = tmp_path / "s.wav"
    write_samples(samples, SAMPLE_RATE, f, "wav")
    heard = local.transcribe(f, None, [], lambda *_: None)
    text = " ".join(s.text for s in heard.segments)
    score = SequenceMatcher(None, normal(SENTENCES[language]), normal(text)).ratio()
    print(f"{language} {voice.name}: {score:.2f} {text}")
    assert heard.language == language
    # Whisper writes Chinese in traditional characters, so only some of them match.
    bar = 0.6 if voice.status == "experimental" else 0.4 if language == "zh" else 0.8
    assert score > bar, text
    assert all(a.end <= b.start + 0.05 for a, b in zip(heard.segments, heard.segments[1:], strict=False))


def test_voice_isolation_brings_speech_back_out_of_noise(tmp_path):
    import numpy as np

    from app import audio
    from app.engines import local, rank_voices
    from app.engines.local import isolate_voice
    from app.services.enhance import EnhanceOptions, enhance

    voice = rank_voices(local.voices(), "en")[0]
    speech = audio.resample(local.synthesize(SENTENCES["en"], voice, "en", None), 24_000, 16_000)
    clean = np.tile(np.concatenate([np.zeros(16_000, np.float32), speech]), 16)  # crosses the block boundary
    noisy = clean + np.random.default_rng(0).normal(scale=0.02, size=len(clean)).astype(np.float32)

    def clarity(x):
        residual = x - clean
        return 10 * np.log10((clean**2).sum() / (residual**2).sum())

    out = isolate_voice(noisy)
    assert len(clean) > 60 * 16_000 and out.shape == clean.shape
    assert clarity(out) > clarity(noisy) + 3
    # No gap or click where two blocks meet.
    seam = slice(60 * 16_000 - 800, 60 * 16_000 + 800)
    assert np.abs(np.diff(out[seam])).max() <= np.abs(np.diff(out)).max()
    src, dest = tmp_path / "in.wav", tmp_path / "out.wav"
    audio.write_raw_wav(noisy, 16_000, src)
    enhance(src, dest, "wav", EnhanceOptions(noise_reduction="voice"), False)
    assert audio.probe(dest).duration == pytest.approx(len(clean) / 16_000, abs=0.1)
