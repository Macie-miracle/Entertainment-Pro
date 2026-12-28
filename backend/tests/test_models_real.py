"""Speaks a sentence with the real local models and transcribes it back. Needs `download-models` first."""

import re
import unicodedata
from difflib import SequenceMatcher

import numpy as np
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
    from app.engines.base import SAMPLE_RATE, EngineError

    voice = rank_voices(local.voices(), language)[0]
    # Piper varies every reading at random. One in eight Russian ones comes out unclear, so a single reading would fail
    # by chance. The middle of five is what people usually get. Kokoro always sounds the same.
    readings = []
    for _ in range(1 if ":kokoro" in voice.id else 5):
        f = tmp_path / "s.wav"
        write_samples(local.synthesize(SENTENCES[language], voice, language, None), SAMPLE_RATE, f, "wav")
        try:
            heard = local.transcribe(f, None, [], lambda *_: None)
        except EngineError as e:  # taken for a language that isn't offered
            readings.append((0, str(e)))
            continue
        text = " ".join(s.text for s in heard.segments)
        score = SequenceMatcher(None, normal(SENTENCES[language]), normal(text)).ratio()
        readings.append((score if heard.language == language else 0, f"{heard.language}: {text}"))
        assert all(a.end <= b.start + 0.05 for a, b in zip(heard.segments, heard.segments[1:], strict=False))
    print(language, voice.name, readings)
    # Whisper writes Chinese in traditional characters, so only some of them match.
    bar = 0.6 if voice.status == "experimental" else 0.4 if language == "zh" else 0.8
    assert sorted(readings)[len(readings) // 2][0] > bar, readings


def test_voice_isolation_brings_speech_back_out_of_noise(tmp_path):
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


SAMPLE = (
    "The quick brown fox walked slowly along the river while the morning sun was rising. Every day we learn something "
    "new about the people around us, and that makes life interesting. Later we sat down and talked for a while."
)


def test_cloning_needs_the_speaker_and_then_works(client, tmp_path, monkeypatch):
    """Two built-in voices stand in for two people, so no real person's voice is needed."""
    from app import audio
    from app.engines import local
    from app.engines.base import SAMPLE_RATE
    from app.engines.local import reference_path, speaker_print

    from .conftest import drain

    voices = {v.name: v for v in local.voices() if v.languages == ("en",)}
    # The words are random. They are fixed here, so the result doesn't depend on the draw.
    monkeypatch.setattr("app.services.voices.secrets.randbelow", lambda _: 5)

    def record(name, text):
        f = tmp_path / "r.wav"
        names = (name,) if isinstance(name, str) else name
        said = [local.synthesize(text, voices[n], "en", None) for n in names]
        audio.write_raw_wav(np.concatenate(said), SAMPLE_RATE, f)
        with f.open("rb") as h:
            r = client.post("/api/v1/media", files={"file": ("r.wav", h)}, data={"source": "recording"})
        return r.json()["id"]

    body = {"name": "Bella's copy", "speaker_name": "Bella", "gender": "female"}
    v = client.post("/api/v1/custom-voices/clones", json=body).json()

    def verify(samples, consent):
        r = client.post(
            f"/api/v1/custom-voices/clones/{v['id']}/verify", json={"sample_ids": samples, "consent_id": consent}
        )
        assert r.status_code == 202, r.text
        drain()
        return client.get(f"/api/v1/jobs/{r.json()['id']}").json()

    def duration(media_id):
        return client.get(f"/api/v1/media/{media_id}").json()["duration_seconds"]

    bella, michael = record("Bella", SAMPLE), record("Michael", SAMPLE)
    says_yes = record("Bella", v["statement"])
    assert "same person" in verify([michael], says_yes)["error"]
    assert "same person" in verify([bella, michael], says_yes)["error"]
    assert "statement was not heard" in verify([bella], record("Bella", "I agree to everything."))["error"]
    done = verify([record(("Michael", "Bella"), SAMPLE)], says_yes)  # both in one recording
    assert done["status"] == "succeeded", done["error"]
    assert done["result"]["left_out_seconds"] == pytest.approx(duration(michael), abs=3)
    print(done["result"])

    key = client.get("/api/v1/custom-voices").json()[0]["voice_key"]
    line = "This car was built for the long road home."
    r = client.post("/api/v1/tts", json={"text": line, "language": "en", "voice_id": key, "format": "wav"})
    drain()
    media = client.get(f"/api/v1/jobs/{r.json()['id']}").json()["result"]["media_id"]
    out = tmp_path / "out.wav"
    out.write_bytes(client.get(f"/api/v1/media/{media}/download").content)
    heard = " ".join(s.text for s in local.transcribe(out, "en", [], lambda *_: None).segments)
    assert SequenceMatcher(None, normal(line), normal(heard)).ratio() > 0.8, heard
    copy = speaker_print(audio.decode_mono(out, 16_000))

    def alike(media_id):
        (tmp_path / "m").write_bytes(client.get(f"/api/v1/media/{media_id}/download").content)
        return float(copy @ speaker_print(audio.decode_mono(tmp_path / "m", 16_000)))

    print(alike(bella), alike(michael))
    assert alike(bella) > alike(michael) + 0.1
    voice_id = key.split(":")[-1]
    assert reference_path(voice_id).exists()
    client.post(f"/api/v1/custom-voices/{voice_id}/withdraw")
    assert not reference_path(voice_id).exists()


def test_khmer_speech_is_understood():
    """Two native speakers, one sentence each (frontend/e2e/khmer/README.md)."""
    from app.engines import local

    folder = MODELS.parent.parent.parent / "frontend" / "e2e" / "khmer"
    if not local.hears_khmer:
        pytest.skip("the Khmer pack is not downloaded")
    heard = local.transcribe(folder / "recording.ogg", "km", [], lambda *_: None)
    text = normal(" ".join(s.text for s in heard.segments))
    assert SequenceMatcher(None, normal((folder / "recording.txt").read_text(encoding="utf-8")), text).ratio() > 0.7, (
        text
    )
