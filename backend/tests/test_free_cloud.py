"""The free cloud route of the Khmer tools must never be able to cost money."""

import base64
import io
import wave

import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.services import free_cloud

from .test_engines import api  # noqa: F401

FREE_PLAN = {
    "tier": "free", "status": "free", "character_count": 0, "character_limit": 10_000, "max_credit_limit_extension": 0,
    "can_extend_character_limit": False, "has_open_invoices": False,
}  # fmt: skip
PREMADE = {"voices": [
    {"voice_id": "v1", "name": "Rachel", "category": "premade", "labels": {"gender": "female"}},
    {"voice_id": "v2", "name": "Someone", "category": "cloned"},
]}  # fmt: skip


def wav(seconds=1.0, rate=16_000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\1\0" * int(seconds * rate))
    return out.getvalue()


@pytest.fixture(autouse=True)
def fresh():
    free_cloud.reset()
    yield
    free_cloud.reset()


@pytest.fixture
def setup(monkeypatch):
    def go(**values):
        s = get_settings()
        for k, v in values.items():
            monkeypatch.setattr(s, k, SecretStr(v) if k.endswith("_key") else v)

    return go


def azure(setup, tier="F0"):
    setup(free_azure_key="azure-secret", free_azure_region="southeastasia", free_azure_tier=tier)


def speak(client, provider="azure", voice="km-KH-SreymomNeural", text="សួស្តី", **kw):
    return client.post("/api/v1/khmer/speak", json={"provider": provider, "voice": voice, "text": text, **kw})


def state(client, provider):
    return next(p for p in client.get("/api/v1/khmer/cloud").json() if p["id"] == provider)


def test_nothing_is_sent_without_a_key(client, api):  # noqa: F811
    seen = api(lambda r: httpx.Response(200))
    assert [p["ready"] for p in client.get("/api/v1/khmer/cloud").json()] == [False] * 3
    assert speak(client).status_code == 503
    assert speak(client, "gemini", "Kore").status_code == 503
    assert speak(client, "elevenlabs", "v1", noncommercial=True).status_code == 503
    assert seen == []


@pytest.mark.parametrize("tier", ["", "S0", "free?"])
def test_azure_needs_a_confirmed_free_resource(client, setup, api, tier):  # noqa: F811
    azure(setup, tier)
    seen = api(lambda r: httpx.Response(200, content=wav()))
    assert "F0" in state(client, "azure")["reason"]
    assert speak(client).status_code == 503
    r = client.post("/api/v1/khmer/transcribe?provider=azure", content=wav())
    assert r.status_code == 503 and seen == []


def test_gemini_needs_a_project_without_billing(client, setup, api):  # noqa: F811
    setup(free_gemini_key="gemini-secret")
    seen = api(lambda r: httpx.Response(200))
    assert speak(client, "gemini", "Kore").status_code == 503 and seen == []


def test_azure_speaks_and_listens(client, setup, api):  # noqa: F811
    azure(setup)

    def answer(r):
        if ".tts." in r.url.host:
            return httpx.Response(200, content=wav(rate=24_000))
        return httpx.Response(200, json={
            "RecognitionStatus": "Success", "Offset": 5_000_000, "Duration": 12_000_000,
            "NBest": [{"Display": "សួស្តី។"}],
        })  # fmt: skip

    seen = api(answer)
    assert [v["name"] for v in state(client, "azure")["voices"]] == ["Sreymom", "Piseth"]
    r = speak(client, text="ម៉ោង ៩ <b>")
    assert r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
    body = seen[0].content.decode()
    assert "ម៉ោង ប្រាំបួន &lt;b&gt;" in body and 'name="km-KH-SreymomNeural"' in body
    r = client.post("/api/v1/khmer/transcribe?provider=azure", content=wav())
    assert r.json() == [{"start": 0.5, "end": 1.7, "text": "សួស្តី។"}]
    assert seen[1].url.params["language"] == "km-KH" and "transcriptions:transcribe" not in str(seen[1].url)
    assert "azure-secret" not in client.get("/api/v1/khmer/cloud").text


def test_gemini_speaks(client, setup, api):  # noqa: F811
    setup(free_gemini_key="gemini-secret", free_gemini_billing="none")
    part = {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(b"\1\0" * 2400).decode()}
    seen = api(lambda r: httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": part}]}}]}))
    r = speak(client, "gemini", "Kore")
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getframerate() == 24_000 and w.getnframes() == 2400
    assert "gemini-3.8-flash-lite-tts" in str(seen[0].url) and "gemini-secret" not in str(seen[0].url)


@pytest.mark.parametrize(("code", "text"), [(429, "Quota exceeded"), (403, "Out of call volume quota"), (402, "")])
def test_an_exhausted_quota_is_asked_only_once(client, setup, api, code, text):  # noqa: F811
    azure(setup)
    seen = api(lambda r: httpx.Response(code, text=text))
    for _ in range(3):
        r = speak(client)
        assert r.status_code == 503 and "used up" in r.json()["detail"]
    assert len(seen) == 1
    assert state(client, "azure")["ready"] is False


def test_failures_are_not_repeated(client, setup, api):  # noqa: F811
    azure(setup)
    seen = api(lambda r: httpx.Response(500))
    assert speak(client).status_code == 503
    assert len(seen) == 1


def eleven(plan, seen_audio):
    def answer(r):
        if r.url.path == "/v1/user/subscription":
            return httpx.Response(200, json=FREE_PLAN | plan)
        if r.url.path == "/v2/voices":
            return httpx.Response(200, json=PREMADE)
        seen_audio.append(r)
        if "speech-to-text" in r.url.path:
            return httpx.Response(200, json={"words": [{"text": "បាទ", "start": 0.2, "end": 0.6}]})
        return httpx.Response(200, content=b"\1\0" * 2400)

    return answer


def test_elevenlabs_on_the_free_plan(client, setup, api):  # noqa: F811
    setup(free_elevenlabs_key="eleven-secret")
    used = []
    api(eleven({}, used))
    p = state(client, "elevenlabs")
    assert p["ready"] and [v["id"] for v in p["voices"]] == ["v1"] and p["attribution"] == "elevenlabs.io"
    assert speak(client, "elevenlabs", "v1").status_code == 422 and used == []  # noncommercial use not confirmed
    assert speak(client, "elevenlabs", "v2", noncommercial=True).status_code == 503 and used == []
    assert speak(client, "elevenlabs", "v1", noncommercial=True).content[:4] == b"RIFF"
    r = client.post("/api/v1/khmer/transcribe?provider=elevenlabs&noncommercial=true", content=wav())
    assert r.json() == [{"start": 0.2, "end": 0.6, "text": "បាទ"}]


@pytest.mark.parametrize("plan", [
    {"tier": "starter"}, {"max_credit_limit_extension": "unlimited"}, {"can_extend_character_limit": True},
    {"character_limit": 40_000}, {"character_count": 9_600}, {"has_open_invoices": True}, {"tier": None},
])  # fmt: skip
def test_elevenlabs_accounts_that_could_be_billed_are_not_used(client, setup, api, plan):  # noqa: F811
    setup(free_elevenlabs_key="eleven-secret")
    used = []
    api(eleven(plan, used))
    assert state(client, "elevenlabs")["ready"] is False
    assert speak(client, "elevenlabs", "v1", noncommercial=True).status_code == 503
    assert used == []


def test_only_short_wav_is_taken(client, setup, api):  # noqa: F811
    azure(setup)
    seen = api(lambda r: httpx.Response(200))
    url = "/api/v1/khmer/transcribe?provider=azure"
    assert client.post(url, content=b"not audio").status_code == 422
    assert client.post(url, content=wav(rate=8000)).status_code == 422
    assert client.post(url, content=wav(61)).status_code == 413
    assert seen == []


def test_sign_in_is_required(api):  # noqa: F811
    from .conftest import make_client

    c = make_client()
    assert c.get("/api/v1/khmer/cloud").status_code == 401 and speak(c).status_code == 401
