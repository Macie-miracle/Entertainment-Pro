import json

import httpx
import numpy as np
import pytest

from app.engines import rank_transcribers, rank_voices
from app.engines.azure import AzureEngine
from app.engines.base import EngineError, Voice
from app.engines.elevenlabs import ElevenLabsEngine, group_words


@pytest.fixture
def api(monkeypatch):
    """Answers provider calls from a handler and keeps the real requests for checking."""
    seen: list[httpx.Request] = []

    def install(handler):
        def request(method, url, timeout=None, **kw):
            def record(req):
                req.read()
                seen.append(req)
                return handler(req)

            with httpx.Client(transport=httpx.MockTransport(record)) as c:
                return c.request(method, url, **kw)

        monkeypatch.setattr(httpx, "request", request)
        return seen

    return install


AZURE_VOICES = [
    {"ShortName": "km-KH-SreymomNeural", "DisplayName": "Sreymom", "Locale": "km-KH", "Gender": "Female", "VoiceType": "Neural", "Status": "GA"},
    {"ShortName": "en-US-JennyNeural", "DisplayName": "Jenny", "Locale": "en-US", "Gender": "Female", "VoiceType": "Neural", "Status": "GA", "StyleList": ["cheerful"]},
    {"ShortName": "nl-NL-X", "DisplayName": "X", "Locale": "nl-NL", "Gender": "Male", "VoiceType": "Neural", "Status": "GA"},
]  # fmt: skip


def test_azure_voices_and_speech(api):
    pcm = (np.ones(100) * 16384).astype("<i2").tobytes()
    seen = api(
        lambda r: httpx.Response(200, json=AZURE_VOICES) if r.method == "GET" else httpx.Response(200, content=pcm)
    )
    e = AzureEngine("secret", "southeastasia")
    khmer, jenny = e.voices()
    assert khmer.languages == ("km",) and khmer.id == "azure:km-KH-SreymomNeural"
    out = e.synthesize('A & B <break/> "x"', jenny, "en", "cheerful")
    assert out.dtype == np.float32 and out[0] == pytest.approx(0.5)
    req = seen[1]
    assert req.url.host == "southeastasia.tts.speech.microsoft.com"
    body = req.content.decode()
    assert "A &amp; B &lt;break/&gt;" in body and 'style="cheerful"' in body
    e.synthesize("x", jenny, "en", '"><evil')
    assert "evil" not in seen[2].content.decode()


def test_azure_transcription(api, tmp_path):
    from .conftest import tone

    phrases = [
        {"offsetMilliseconds": 500, "durationMilliseconds": 1000, "text": "សួស្តី", "speaker": 1, "locale": "km-KH"},
        {"offsetMilliseconds": 2000, "durationMilliseconds": 500, "text": "បាទ", "speaker": 2, "locale": "km-KH"},
    ]
    seen = api(lambda r: httpx.Response(200, json={"phrases": phrases}))
    src = tone(tmp_path / "a.wav")
    t = AzureEngine("k", "eastus").transcribe(src, None, ["KHQR"], lambda *_: None)
    assert t.language == "km" and t.segments[0].speaker == "Speaker 1" and t.segments[0].end == 1.5
    assert b'"phraseList"' in seen[0].content and b"locales" not in seen[0].content
    assert list(tmp_path.iterdir()) == [src]


def test_elevenlabs_hides_cloned_voices_and_pages(api):
    pages = {
        None: {"voices": [{"voice_id": "a", "name": "A", "category": "premade", "labels": {"gender": "male"}},
                          {"voice_id": "b", "name": "B", "category": "cloned"}], "has_more": True, "next_page_token": "n"},
        "n": {"voices": [{"voice_id": "c", "name": "C", "category": "generated"}], "has_more": False},
    }  # fmt: skip
    api(lambda r: httpx.Response(200, json=pages[r.url.params.get("next_page_token")]))
    voices = ElevenLabsEngine("k").voices()
    assert [(v.name, v.gender) for v in voices] == [("A", "male"), ("C", "unspecified")]
    assert "km" in voices[0].languages


def test_elevenlabs_speech_and_transcription(api, tmp_path):
    from .conftest import tone

    def answer(r):
        if "text-to-speech" in r.url.path:
            return httpx.Response(200, content=b"\x00\x40" * 10)
        words = [{"text": "Hi.", "start": 0, "end": 0.5, "type": "word"}]
        return httpx.Response(200, json={"language_code": "khm", "words": words})

    seen = api(answer)
    e = ElevenLabsEngine("k")
    v = Voice("elevenlabs:abc", "elevenlabs", "A", ("km",), "", "male", "supported", "")
    assert e.synthesize("សួស្តី", v, "km", None)[0] == pytest.approx(0.5)
    assert json.loads(seen[0].content) == {"text": "សួស្តី", "model_id": "eleven_v4", "language_code": "km"}
    assert seen[0].url.params["output_format"] == "pcm_24000"
    assert e.transcribe(tone(tmp_path / "a.wav"), None, ["a", "b"], lambda *_: None).language == "km"


@pytest.mark.parametrize(
    ("code", "retry", "words"),
    [(401, False, "rejected"), (429, True, "limiting"), (503, True, "problems"), (400, False, "400")],
)
def test_provider_errors_become_clear_messages(api, code, retry, words):
    api(lambda r: httpx.Response(code, text="internal secret detail"))
    with pytest.raises(EngineError, match=words) as e:
        AzureEngine("k", "eastus").voices()
    assert e.value.retryable is retry and "secret" not in str(e.value)


def test_words_are_grouped_at_sentences_pauses_and_speakers():
    def w(text, start, end, who="speaker_0"):
        return {"text": text, "start": start, "end": end, "speaker_id": who}

    words = [w("Hello", 0, 0.4), w(" ", 0.4, 0.5), w("there.", 0.5, 1), w(" ", 1, 1.1), w("So", 1.1, 1.3),
             w("yes", 3, 3.3), w("No", 3.4, 3.6, "speaker_1")]  # fmt: skip
    got = [(s.text, s.speaker, s.start, s.end) for s in group_words(words)]
    assert got == [
        ("Hello there.", "Speaker 0", 0, 1),
        ("So", "Speaker 0", 1.1, 1.3),
        ("yes", "Speaker 0", 3, 3.3),
        ("No", "Speaker 1", 3.4, 3.6),
    ]


def test_routing():
    def v(provider, status="supported", note=""):
        return Voice(provider, provider, provider, ("ar",), "ar", "male", status, "", note=note)

    def order(voices, pref="balanced"):
        return [x.provider for x in rank_voices(voices, "ar", pref)]

    cloud = [v("elevenlabs"), v("azure")]
    assert order([*cloud, v("local")]) == ["local", "azure", "elevenlabs"]
    assert order([*cloud, v("local", "experimental")]) == ["azure", "elevenlabs", "local"]
    assert order([*cloud, v("local", "experimental")], "cost")[0] == "local"
    assert order(cloud, "privacy") == []

    class E:
        def __init__(self, id, price, langs):
            self.id, self.usd_per_audio_hour, self.stt_languages, self.is_cloud = id, price, langs, price > 0

    es = {
        e.id: e
        for e in [E("azure", 0.36, {"km": "supported", "th": "supported"}), E("local", 0, {"th": "experimental"})]
    }
    assert [e.id for e in rank_transcribers(es, "km")] == ["azure"]
    assert [e.id for e in rank_transcribers(es, "th")] == ["azure", "local"]
    assert [e.id for e in rank_transcribers(es, "th", "cost")] == ["local", "azure"]


def test_saved_keys_are_encrypted_and_never_returned(client, api, db):
    from app.models import ProviderCredential

    api(lambda r: httpx.Response(200, json=AZURE_VOICES))
    r = client.put("/api/v1/models/providers/azure", json={"key": "super-secret-key", "region": "eastus"})
    assert r.status_code == 200
    assert "super-secret" not in db.query(ProviderCredential).one().encrypted_key
    assert "super-secret" not in client.get("/api/v1/models").text
    assert any(v["languages"] == ["km"] for v in client.get("/api/v1/voices").json()["voices"])
    client.delete("/api/v1/models/providers/azure")
    assert client.get("/api/v1/voices").json()["voices"] == []


@pytest.mark.parametrize("region", ["", "evil.com/", "a@b", "x#"])
def test_region_cannot_redirect_the_request(client, api, region):
    seen = api(lambda r: httpx.Response(200, json=[]))
    r = client.put("/api/v1/models/providers/azure", json={"key": "super-secret-key", "region": region})
    assert r.status_code == 422 and not seen


def test_rejected_key_is_not_saved(client, api, db):
    from app.models import ProviderCredential

    api(lambda r: httpx.Response(401))
    r = client.put("/api/v1/models/providers/elevenlabs", json={"key": "wrong-key-value"})
    assert r.status_code == 422 and "wrong-key-value" not in r.text
    assert db.query(ProviderCredential).count() == 0
