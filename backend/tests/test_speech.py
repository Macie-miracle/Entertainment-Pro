import io
import json

import pytest
from docx import Document

from .conftest import drain


def say(client, **kw):
    return client.post("/api/v1/tts", json={"text": "Hello there. How are you?", "language": "en"} | kw)


def finished(client, r):
    assert r.status_code == 202, r.text
    drain()
    return client.get(f"/api/v1/jobs/{r.json()['id']}").json()


def test_speech_is_generated_saved_and_labelled(client, fake_voices):
    job = finished(client, say(client, format="flac", title="Greeting"))
    assert job["status"] == "succeeded" and job["progress"] == 1
    m = client.get(f"/api/v1/media/{job['result']['media_id']}").json()
    assert m["name"] == "Greeting.flac" and m["ai_generated"] and m["source"] == "tts"
    assert "AI-generated" in client.get(f"/api/v1/media/{m['id']}/download").content.decode("latin-1")
    row = client.get("/api/v1/usage").json()["rows"][0]
    assert row["characters"] == 25 and row["cost_usd"] == 0 and row["requests"] == 1


def test_speed_changes_length_and_pitch_does_not(client, fake_voices):
    def length(**kw):
        return finished(client, say(client, format="wav", **kw))["result"]["duration_seconds"]

    normal = length()
    assert length(speed=2) == pytest.approx(normal / 2, rel=0.05)
    assert length(pitch=5) == pytest.approx(normal, rel=0.05)


def test_each_speaker_gets_their_voice(client, fake_voices):
    text = "Opening line.\n[Sokha]: Hi.\n[Dara]: Hey."
    job = finished(client, say(client, text=text, voice_id="local:test:Ana", speaker_voices={"Dara": "local:test:Ben"}))
    assert job["status"] == "succeeded"
    # Sokha has no voice of their own, so the line stays with the narrator.
    assert [v for v, _ in fake_voices] == ["Ana", "Ben"]
    assert fake_voices[1] == ("Ben", "Hey.")
    est = client.post("/api/v1/tts/estimate", json={"text": text, "language": "en"}).json()
    assert est["speakers"] == ["Sokha", "Dara"]


def test_pronunciations_apply_with_the_language_rule_winning(client, fake_voices):
    for lang, said in [("*", "everyone"), ("en", "K H Q R"), ("fr", "no")]:
        r = client.post("/api/v1/pronunciations", json={"language": lang, "term": "KHQR", "replacement": said})
        assert r.status_code == 201
    assert client.post("/api/v1/pronunciations", json={"term": "KHQR", "replacement": "x"}).status_code == 409
    finished(client, say(client, text="Pay with KHQR"))
    assert fake_voices[0][1] == "Pay with K H Q R"


def test_bad_requests_say_why(client, fake_voices):
    assert "does not speak" in say(client, voice_id="local:test:Chloe").json()["detail"]
    assert "No Khmer voice" in say(client, language="km").json()["detail"]
    assert "nothing to read" in say(client, text="...").json()["detail"]
    assert say(client, language="xx").status_code == 422
    assert say(client, text="a" * 50_001).status_code == 422
    assert say(client, voice_id="local:test:Nobody").status_code == 422


def test_transcribe_edit_and_export(client, upload, fake_voices):
    m = upload(client).json()
    job = finished(client, client.post("/api/v1/stt", json={"media_id": m["id"], "language": "en"}))
    tid = job["result"]["transcript_id"]
    segs = [
        {"start": 0, "end": 1.5, "text": "=1+1", "speaker": "Speaker 1"},
        {"start": 3661.25, "end": 3662, "text": "សួស្តី\n\n<b>"},
    ]
    r = client.patch(f"/api/v1/transcripts/{tid}", json={"title": "ប្រជុំ", "segments": segs})
    assert r.status_code == 200

    def export(fmt):
        r = client.get(f"/api/v1/transcripts/{tid}/export", params={"format": fmt})
        assert r.status_code == 200
        return r.content

    assert export("txt").decode() == "Speaker 1: =1+1\nសួស្តី <b>"
    assert "2\n01:01:01,250 --> 01:01:02,000\nសួស្តី <b>\n" in export("srt").decode()
    assert export("vtt").decode().startswith("WEBVTT\n\n00:00:00.000") and "&lt;b&gt;" in export("vtt").decode()
    assert json.loads(export("json"))["segments"][1]["start"] == 3661.25
    assert "'=1+1" in export("csv").decode("utf-8-sig")
    assert "សួស្តី" in Document(io.BytesIO(export("docx"))).paragraphs[2].text
    bad = client.patch(f"/api/v1/transcripts/{tid}", json={"segments": [{"start": 2, "end": 1, "text": "x"}]})
    assert bad.status_code == 422


def test_unsupported_transcription_language(client, upload, fake_voices):
    m = upload(client).json()
    r = client.post("/api/v1/stt", json={"media_id": m["id"], "language": "km"})
    assert r.status_code == 422 and "Khmer transcription is not available" in r.json()["detail"]


def test_favorites(client, fake_voices):
    for _ in range(2):
        assert client.put("/api/v1/voices/local:test:Ben/favorite").status_code == 204
    assert [v["name"] for v in client.get("/api/v1/voices").json()["voices"] if v["favorite"]] == ["Ben"]
    client.delete("/api/v1/voices/local:test:Ben/favorite")
    assert not any(v["favorite"] for v in client.get("/api/v1/voices").json()["voices"])
    assert client.put("/api/v1/voices/nope/favorite").status_code == 404
