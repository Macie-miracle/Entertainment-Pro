"""Cloned voices and their consent, designed voices, the voice changer and the listening test."""

import json
from datetime import timedelta

import numpy as np
import pytest

from app.engines.base import EngineError, Segment, Transcription, Voice

from .conftest import drain, tone
from .test_speech import finished

SOKHA, DARA = np.array([1.0, 0.0]), np.array([0.0, 1.0])


@pytest.fixture
def cloning(client, monkeypatch, db):
    """Cloning with the models replaced. The test decides what is heard and who seems to be speaking."""
    from app.api import voices as api
    from app.engines import local
    from app.models import CustomVoice
    from app.services import voices as mod

    class Box:
        heard = None  # None means the statement was read perfectly
        speakers: list = []  # one for each voice print taken, Sokha when it runs out
        spoken: list = []

    Box.speakers, Box.spoken = [], []
    monkeypatch.setattr(api, "installed", lambda pack: True)
    monkeypatch.setattr("app.engines.installed", lambda pack: True)
    monkeypatch.setattr(local, "voices", lambda: [])
    monkeypatch.setattr(type(local), "stt_languages", property(lambda _: {"en": "supported"}))
    monkeypatch.setattr(local, "speech_regions", lambda samples: [(0, samples)])

    def transcribe(path, language, vocabulary, on_progress):
        db.expire_all()
        v = db.query(CustomVoice).order_by(CustomVoice.created_at.desc()).first()
        return Transcription(language, [Segment(0, 1, Box.heard if Box.heard is not None else v.statement)])

    def synthesize(text, voice, language, style):
        Box.spoken.append((voice.name, text))
        return np.ones(4800, np.float32) * 0.1

    monkeypatch.setattr(local, "transcribe", transcribe)
    monkeypatch.setattr(local, "synthesize", synthesize)
    monkeypatch.setattr(mod, "speaker_print", lambda samples: Box.speakers.pop(0) if Box.speakers else SOKHA)
    return Box


def draft(client, **kw):
    r = client.post("/api/v1/custom-voices/clones", json={"name": "My voice", "speaker_name": "Sokha Chan"} | kw)
    assert r.status_code == 201, r.text
    return r.json()


def recordings(client, upload, tmp_path, seconds=12):
    sample = upload(client, tone(tmp_path / "s.wav", seconds)).json()["id"]
    return {"sample_ids": [sample], "consent_id": upload(client, source="recording").json()["id"]}


def verify(client, v, body):
    return client.post(f"/api/v1/custom-voices/clones/{v['id']}/verify", json=body)


@pytest.fixture
def clone(client, cloning, upload, tmp_path):
    v = draft(client)
    job = finished(client, verify(client, v, recordings(client, upload, tmp_path)))
    assert job["status"] == "succeeded", job["error"]
    return client.get("/api/v1/custom-voices").json()[0]


def voice_ids(client):
    return [v["id"] for v in client.get("/api/v1/voices").json()["voices"]]


def test_a_verified_clone_can_speak(client, cloning, clone):
    assert clone["status"] == "ready" and clone["consented_at"] and clone["checks"]["speaker_match"] == 1
    assert "Sokha Chan" in clone["statement"]
    assert voice_ids(client) == [clone["voice_key"]]
    r = client.post("/api/v1/tts", json={"text": "Hello", "language": "en", "voice_id": clone["voice_key"]})
    assert finished(client, r)["status"] == "succeeded"
    assert cloning.spoken[-1] == ("My voice", "Hello")


def test_a_clone_is_never_picked_automatically(client, clone):
    r = client.post("/api/v1/tts", json={"text": "Hello", "language": "en"})
    assert r.status_code == 422


def test_nothing_exists_before_consent(client, cloning):
    from app.config import get_settings

    draft(client)
    assert voice_ids(client) == []
    assert not get_settings().voices_root.exists()


@pytest.mark.parametrize(
    ("heard", "why"),
    [
        ("Hello there, this is something else entirely.", "code was not heard"),
        ("My code is {code}", "does not match the statement"),
        ("{other}", "code was not heard"),
    ],
)
def test_a_wrong_statement_is_refused(client, cloning, upload, tmp_path, db, heard, why):
    from app.models import CustomVoice

    v = draft(client)
    code = db.get(CustomVoice, v["id"]).statement_code
    # An older recording of the same person: the right words with another code.
    older = v["statement"].replace(" ".join(code), " ".join(reversed(code)) if code != code[::-1] else "1 1 1 1 3")
    cloning.heard = heard.format(code=code, other=older)
    job = finished(client, verify(client, v, recordings(client, upload, tmp_path)))
    assert job["status"] == "failed" and why in job["error"]
    assert voice_ids(client) == []
    cloning.heard = None  # the same statement can be recorded again
    assert finished(client, verify(client, v, recordings(client, upload, tmp_path)))["status"] == "succeeded"


def test_someone_else_cannot_agree_for_the_speaker(client, cloning, upload, tmp_path):
    v = draft(client)
    cloning.speakers = [SOKHA, SOKHA, SOKHA, DARA]  # whole sample, its two windows, then the statement
    job = finished(client, verify(client, v, recordings(client, upload, tmp_path)))
    assert job["status"] == "failed" and "same person" in job["error"]
    assert voice_ids(client) == []


def test_samples_must_be_one_person_and_long_enough(client, cloning, upload, tmp_path):
    v = draft(client)
    cloning.speakers = [SOKHA, SOKHA, DARA]
    assert "more than one voice" in finished(client, verify(client, v, recordings(client, upload, tmp_path)))["error"]
    assert "5 seconds" in finished(client, verify(client, v, recordings(client, upload, tmp_path, 5)))["error"]


def test_both_parts_can_be_uploaded_as_video(client, cloning, upload, tmp_path):
    v = draft(client)
    picture = ("-f", "lavfi", "-i", "testsrc=d=12:s=64x64:r=5")
    files = [upload(client, tone(tmp_path / f, 12, extra=picture), f).json() for f in ("free.mp4", "statement.mov")]
    assert [m["kind"] for m in files] == ["video", "video"]
    body = {"sample_ids": [files[0]["id"]], "consent_id": files[1]["id"]}
    job = finished(client, verify(client, v, body))
    assert job["status"] == "succeeded", job["error"]


def test_an_uploaded_statement_is_checked_like_a_recorded_one(client, cloning, upload, tmp_path):
    v = draft(client)
    body = recordings(client, upload, tmp_path) | {"consent_id": upload(client).json()["id"]}
    cloning.heard = "My name is Sokha Chan. An old video without the code."
    assert "code was not heard" in finished(client, verify(client, v, body))["error"]
    cloning.heard = None
    cloning.speakers = [SOKHA, SOKHA, SOKHA, DARA]
    assert "same person" in finished(client, verify(client, v, body))["error"]
    assert voice_ids(client) == []


def test_a_silent_statement_says_which_part_is_silent(client, cloning, upload, tmp_path, monkeypatch):
    from app.engines import local

    monkeypatch.setattr(local, "speech_regions", lambda samples: [(0, samples)] if np.abs(samples).max() > 0.01 else [])
    v = draft(client)
    silent = upload(client, tone(tmp_path / "quiet.wav", 5, "aevalsrc=exprs=0"), source="recording").json()["id"]
    job = finished(client, verify(client, v, recordings(client, upload, tmp_path) | {"consent_id": silent}))
    assert "statement (part 2)" in job["error"] and "microphone" in job["error"]


def test_recordings_that_cannot_prove_consent_are_refused(client, other, cloning, upload, tmp_path, db):
    from app.models import CustomVoice, MediaAsset

    early = recordings(client, upload, tmp_path)
    v = draft(client)
    assert verify(client, v, early).status_code == 422  # recorded before the statement existed
    good = recordings(client, upload, tmp_path)
    made = upload(client).json()["id"]
    db.get(MediaAsset, made).source = "enhance"
    db.commit()
    assert "Record the statement" in verify(client, v, good | {"consent_id": made}).json()["detail"]
    assert verify(client, v, good | {"sample_ids": [good["consent_id"]]}).status_code == 422
    theirs = upload(other, source="recording").json()["id"]
    assert verify(client, v, good | {"consent_id": theirs}).status_code == 404
    assert verify(other, v, good).status_code == 404
    db.query(CustomVoice).update({"created_at": CustomVoice.created_at})
    db.get(CustomVoice, v["id"]).created_at -= timedelta(hours=3)
    db.commit()
    assert "expired" in verify(client, v, good).json()["detail"]


def test_generated_speech_cannot_be_a_sample(client, cloning, upload, tmp_path):
    from app import audio

    f = tmp_path / "ai.mp3"
    audio.write_samples(np.ones(24_000 * 12, np.float32) * 0.1, 24_000, f, "mp3")
    v = draft(client)
    body = recordings(client, upload, tmp_path) | {"sample_ids": [upload(client, f, name="me.mp3").json()["id"]]}
    assert "AI-generated" in verify(client, v, body).json()["detail"]


def test_the_speaker_can_withdraw_without_an_account(client, cloning, clone):
    from app.config import get_settings

    from .conftest import make_client

    speaker = make_client()
    page = speaker.get(f"/api/v1/consent/{clone['speaker_token']}").json()
    assert page["speaker_name"] == "Sokha Chan" and page["owner_name"] == "Sokha" and page["status"] == "ready"
    assert speaker.get("/api/v1/consent/wrong").status_code == 404
    waiting = client.post("/api/v1/tts", json={"text": "Hello", "language": "en", "voice_id": clone["voice_key"]})
    spoken = len(cloning.spoken)
    assert speaker.post(f"/api/v1/consent/{clone['speaker_token']}/withdraw").json()["status"] == "withdrawn"
    job = finished(client, waiting)  # accepted before, but it must not speak any more
    assert job["status"] == "failed" and "withdrawn" in job["error"]
    assert len(cloning.spoken) == spoken and voice_ids(client) == []
    assert not (get_settings().voices_root / clone["id"]).exists()
    r = client.post("/api/v1/tts", json={"text": "Hi", "language": "en", "voice_id": clone["voice_key"]})
    assert r.status_code == 422


def test_withdrawing_stops_a_running_job(client, cloning, clone, monkeypatch):
    from app.engines import local

    speak = local.synthesize

    def withdraw_then_speak(*a):
        client.post(f"/api/v1/custom-voices/{clone['id']}/withdraw")
        return speak(*a)

    monkeypatch.setattr(local, "synthesize", withdraw_then_speak)
    before = len(cloning.spoken)
    text = "One more sentence to read. " * 30
    r = client.post("/api/v1/tts", json={"text": text, "language": "en", "voice_id": clone["voice_key"]})
    assert finished(client, r)["status"] == "failed"
    assert len(cloning.spoken) == before + 1


def test_deleting_a_voice_while_it_is_made(client, cloning, upload, tmp_path, monkeypatch):
    from app.services import runners

    v = draft(client)
    original = runners._reference

    def delete_then_cut(*a):
        assert client.delete(f"/api/v1/custom-voices/{v['id']}").status_code == 204
        return original(*a)

    monkeypatch.setattr(runners, "_reference", delete_then_cut)
    assert finished(client, verify(client, v, recordings(client, upload, tmp_path)))["status"] == "failed"
    assert client.get("/api/v1/custom-voices").json() == [] and voice_ids(client) == []


def test_other_people_cannot_see_or_use_a_voice(client, other, clone):
    assert other.get("/api/v1/custom-voices").json() == [] and voice_ids(other) == []
    assert other.post(f"/api/v1/custom-voices/{clone['id']}/withdraw").status_code == 404
    r = other.post("/api/v1/tts", json={"text": "Hi", "language": "en", "voice_id": clone["voice_key"]})
    assert r.status_code == 422


@pytest.mark.parametrize(
    ("language", "text", "code"),
    [
        ("en", "My code is 3 7 1 9 6.", "37196"), ("en", "my code is 37196", "37196"),
        ("en", "Code is three, seven, one, nine, six.", "37196"),
        ("km", "លេខកូដ ៣ ៧ ១ ៩ ៦", "37196"), ("km", "លេខកូដ បី ប្រាំពីរ មួយ ប្រាំបួន ប្រាំមួយ", "37196"),
    ],
)  # fmt: skip
def test_the_code_is_understood_however_it_is_written(language, text, code):
    from app.services.voices import heard_code

    assert code in heard_code(text, language)


@pytest.mark.parametrize("language", ["en", "km"])
def test_statements_pass_their_own_check(language):
    from app.models import CustomVoice
    from app.services.voices import check_statement, new_statement

    text, code = new_statement(language, "Sokha", "Dara")
    v = CustomVoice(statement_language=language, statement_code=code, speaker_name="Sokha")
    assert check_statement(v, "Dara", text) == 1


# -- ElevenLabs -----------------------------------------------------------------------------------------------


@pytest.fixture
def eleven(client, monkeypatch):
    """A connected ElevenLabs account."""
    from app.engines.elevenlabs import ElevenLabsEngine as E

    class Box:
        deleted, changed, fail_delete = [], [], False

    Box.deleted, Box.changed = [], []

    def delete(self, voice_id):
        if Box.fail_delete:
            raise EngineError("Could not reach ElevenLabs.", retryable=True)
        Box.deleted.append(voice_id)

    def change(self, recording, voice_id, **kw):
        from app import audio

        Box.changed.append((voice_id, kw))
        return audio.decode_mono(recording, 24_000)

    stock = Voice("elevenlabs:stock", "elevenlabs", "Stock", ("km", "en"), "multilingual", "male", "supported", "x")
    monkeypatch.setattr(E, "voices", lambda self: [stock])
    monkeypatch.setattr(E, "clone", lambda self, name, sample, description: "ext1")
    monkeypatch.setattr(E, "delete_voice", delete)
    monkeypatch.setattr(E, "design", lambda self, d, t: [("g1", _wav()), ("g2", _wav())])
    monkeypatch.setattr(E, "keep_design", lambda self, name, d, g: f"kept-{g}")
    monkeypatch.setattr(E, "change_voice", change)
    monkeypatch.setattr(E, "synthesize", lambda self, *a: np.ones(4800, np.float32) * 0.1)
    assert client.put("/api/v1/models/providers/elevenlabs", json={"key": "k" * 20}).status_code == 200
    return Box


def _wav():
    import subprocess

    return subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", "-f", "wav", "-"], capture_output=True, check=True
    ).stdout


def test_a_cloud_clone_is_deleted_there_too(client, cloning, eleven, upload, tmp_path):
    v = draft(client, provider="elevenlabs")
    body = recordings(client, upload, tmp_path)
    cost = client.post(f"/api/v1/custom-voices/clones/{v['id']}/estimate", json=body).json()["cost_usd"]
    assert cost > 0 and verify(client, v, body).status_code == 409
    assert finished(client, verify(client, v, body | {"approved_cost_usd": cost}))["status"] == "succeeded"
    assert "elevenlabs:ext1" in voice_ids(client)
    eleven.fail_delete = True
    out = client.post(f"/api/v1/custom-voices/{v['id']}/withdraw").json()
    assert out["status"] == "withdrawn" and out["provider_copy"]
    assert "elevenlabs:ext1" not in voice_ids(client)
    assert client.delete(f"/api/v1/custom-voices/{v['id']}").status_code == 409
    gone = {"password": "correct horse"}
    assert client.post("/api/v1/me/delete", json=gone).status_code == 409
    eleven.fail_delete = False
    assert client.post("/api/v1/me/delete", json=gone).status_code == 204
    assert eleven.deleted == ["ext1"]


def test_designing_and_keeping_a_voice(client, eleven):
    body = {"description": "A confident Cambodian male narrator, about 35, deep voice", "text": "ស" * 120}
    r = client.post("/api/v1/voice-designs", json=body)
    assert r.status_code == 409  # three previews of 120 characters
    job = finished(client, client.post("/api/v1/voice-designs", json=body | {"approved_cost_usd": 0.03}))
    first, second = job["result"]["previews"]
    assert client.get(f"/api/v1/media/{first}").json()["ai_generated"]
    v = client.post("/api/v1/custom-voices/designs", json={"media_id": second, "name": "Narrator"}).json()
    assert v["voice_key"] == "elevenlabs:kept-g2" and v["status"] == "ready"
    found = next(x for x in client.get("/api/v1/voices").json()["voices"] if x["name"] == "Narrator")
    assert "km" in found["languages"] and found["custom"]


def test_changing_to_another_voice(client, eleven, upload):
    m = upload(client).json()
    body = {"media_id": m["id"], "voice_id": "elevenlabs:stock", "remove_noise": True}
    cost = client.post("/api/v1/voice-changer/estimate", json=body).json()["cost_usd"]
    assert cost == pytest.approx(2 / 60 * 0.12, abs=1e-4)
    assert client.post("/api/v1/voice-changer", json=body).status_code == 409
    job = finished(client, client.post("/api/v1/voice-changer", json=body | {"approved_cost_usd": cost}))
    out = client.get(f"/api/v1/media/{job['result']['media_id']}").json()
    assert out["ai_generated"] and out["name"] == "tone (Stock).mp3"
    assert out["duration_seconds"] == pytest.approx(2, abs=0.1)
    assert eleven.changed == [("stock", {"accent": 0, "noise": True})]


def test_long_recordings_are_cut_where_it_is_quiet():
    from app.services.runners import _pieces

    rate = 1000
    x = np.ones(600 * rate, np.float32)
    x[255 * rate : 256 * rate] = 0
    parts = _pieces(x, rate)
    assert sum(map(len, parts)) == len(x) and len(parts) == 3
    assert 255 * rate <= len(parts[0]) <= 256 * rate and all(len(p) <= 270 * rate for p in parts)


@pytest.mark.parametrize("change", [{"effect": e} for e in (
    "deeper", "higher", "giant", "cartoon", "robot", "phone", "hall")] + [{"pitch": -4}])  # fmt: skip
def test_effects_work_on_this_server(client, upload, change):
    m = upload(client).json()
    job = finished(client, client.post("/api/v1/voice-changer", json={"media_id": m["id"], "format": "wav"} | change))
    assert job["status"] == "succeeded", job["error"]
    assert job["result"]["duration_seconds"] == pytest.approx(2, abs=0.4)
    assert not client.get(f"/api/v1/media/{job['result']['media_id']}").json()["ai_generated"]


def test_a_change_must_be_one_thing(client, upload):
    m = upload(client).json()["id"]
    for bad in ({}, {"effect": "x"}, {"effect": "robot", "voice_id": "a"}, {"voice_id": "local:kokoro:af_alloy"}):
        assert client.post("/api/v1/voice-changer", json={"media_id": m} | bad).status_code == 422


def test_requests_to_elevenlabs(monkeypatch, tmp_path):
    """The real requests, checked against the documented fields."""
    import base64

    import httpx

    from app.engines.elevenlabs import ElevenLabsEngine

    seen = []

    def request(method, url, timeout=None, **kw):
        def handler(r):
            r.read()
            seen.append(r)
            path = r.url.path
            if path.endswith("/design"):
                p = {"generated_voice_id": "g", "audio_base_64": base64.b64encode(b"abc").decode()}
                return httpx.Response(200, json={"previews": [p], "text": "t"})
            if "voice-changer" in path:
                return httpx.Response(200, content=b"\x00\x40" * 4)
            if r.method == "DELETE":
                return httpx.Response(404)
            return httpx.Response(200, json={"voice_id": "new", "requires_verification": "bad" in str(r.content)})

        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            return c.request(method, url, **kw)

    monkeypatch.setattr(httpx, "request", request)
    e, f = ElevenLabsEngine("k"), tone(tmp_path / "a.wav")
    assert e.clone("Me", f, "d") == "new" and b'name="files"' in seen[-1].content
    assert seen[-1].url.path == "/v1/voices/add"
    with pytest.raises(EngineError, match="verify"):
        e.clone("bad", f, "d")
    assert seen[-1].method == "DELETE" and seen[-1].url.path == "/v1/voices/new"  # already gone is fine
    assert e.design("d" * 20, "t" * 100) == [("g", b"abc")]
    assert json.loads(seen[-1].content)["model_id"] == "eleven_ttv_v4"
    assert e.keep_design("N", "d" * 20, "g") == "new" and seen[-1].url.path == "/v1/text-to-voice"
    assert e.change_voice(f, "v1", accent=0.5, noise=True)[0] == pytest.approx(0.5)
    assert seen[-1].url.path == "/v1/voice-changer/v1" and b"eleven_voice_changer_v2" in seen[-1].content


# -- Khmer ----------------------------------------------------------------------------------------------------


def test_khmer_is_spelled_out_before_it_is_spoken(client, eleven):
    text = "[Sokha 1]: តម្លៃ $5"
    est = client.post("/api/v1/tts/estimate", json={"text": text, "language": "km"}).json()
    assert est["reading"] == "[Sokha 1]: តម្លៃ ប្រាំដុល្លារ" and est["characters"] == len(est["reading"])
    assert client.post("/api/v1/tts/estimate", json={"text": "សួស្តី", "language": "km"}).json()["reading"] is None
    assert client.post("/api/v1/tts/estimate", json={"text": "$5", "language": "en"}).json()["reading"] is None


def test_listening_test(client, other, eleven, db):
    from app.models import User

    body = {"voice_id": "elevenlabs:stock"}
    assert client.post("/api/v1/listening-tests", json=body).status_code == 403
    db.query(User).filter_by(email="sokha@example.com").update({"role": "admin"})
    db.commit()
    cost = client.post("/api/v1/listening-tests/estimate", json=body).json()["cost_usd"]
    assert client.post("/api/v1/listening-tests", json=body).status_code == 409
    r = client.post("/api/v1/listening-tests", json=body | {"approved_cost_usd": cost})
    assert other.get("/api/v1/listening-tests").json() == []
    test_id = finished(client, r)["result"]["test_id"]
    assert client.get("/api/v1/usage").json()["cloud_spend_usd"] == pytest.approx(cost, abs=2e-3)

    base = f"/api/v1/listening-tests/{test_id}/sentences"
    sentences = other.get(base).json()
    assert len(sentences) == 50
    assert other.get(f"{base}/49/audio").status_code == 200 and other.get(f"{base}/50/audio").status_code == 404
    mine = other.get("/api/v1/listening-tests").json()[0]
    assert mine["voice_name"] is None and mine["results"] is None
    for n in range(50):
        rating = {"read_correctly": n != 0, "naturalness": 4, "native_speaker": True}
        assert other.put(f"{base}/{n}/rating", json=rating).status_code == 204
    assert other.put(f"{base}/0/rating", json=rating | {"naturalness": 6}).status_code == 422
    # Someone who isn't a native speaker can take part, but doesn't count.
    client.put(f"{base}/0/rating", json={"read_correctly": False, "naturalness": 1, "native_speaker": False})
    done = other.get("/api/v1/listening-tests").json()[0]
    assert done["voice_name"] == "Stock"
    res = done["results"]
    assert (res["native_raters"], res["sentences_rated"], res["read_correctly"], res["naturalness"]) == (1, 50, 0.98, 4)
    assert client.delete(f"/api/v1/listening-tests/{test_id}").status_code == 204
    drain()


def test_the_code_never_repeats_a_digit_in_a_row():
    from app.services.voices import new_statement

    for language in ("en", "km"):
        for _ in range(200):
            statement, code = new_statement(language, "Bella", "Sokha")
            assert len(code) == 5 and " ".join(code) in statement
            assert all(a != b for a, b in zip(code, code[1:], strict=False))
