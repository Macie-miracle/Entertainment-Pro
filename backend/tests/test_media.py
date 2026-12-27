import subprocess

import pytest

from .conftest import tone


def test_upload_rename_file_and_delete(client, upload):
    p = client.post("/api/v1/projects", json={"name": "Ad"}).json()
    m = upload(client, project_id=p["id"]).json()
    assert m["kind"] == "audio" and 1.9 < m["duration_seconds"] < 2.1
    assert client.get(f"/api/v1/projects/{p['id']}").json()["media_count"] == 1
    r = client.patch(f"/api/v1/media/{m['id']}", json={"name": "Intro.wav", "project_id": None}).json()
    assert r["name"] == "Intro.wav" and r["project_id"] is None
    page = client.get("/api/v1/media", params={"q": "intro"}).json()
    assert page["total"] == 1 and page["used_bytes"] == m["size_bytes"]
    assert client.delete(f"/api/v1/media/{m['id']}").status_code == 204
    assert client.get("/api/v1/media").json()["total"] == 0


@pytest.mark.parametrize(
    ("fmt", "codec"), [("mp3", "mp3"), ("wav", "pcm_s16le"), ("aac", "aac"), ("flac", "flac"), ("ogg", "vorbis")]
)
def test_every_export_format_is_what_it_says(client, upload, tmp_path, fmt, codec):
    m = upload(client).json()
    r = client.get(f"/api/v1/media/{m['id']}/download", params={"format": fmt})
    assert f"tone.{fmt}" in r.headers["content-disposition"]
    out = tmp_path / f"out.{fmt}"
    out.write_bytes(r.content)
    cmd = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(out)]
    assert subprocess.run(cmd, capture_output=True, text=True).stdout.strip() == codec


def test_streaming_supports_seeking(client, upload):
    m = upload(client).json()
    r = client.get(f"/api/v1/media/{m['id']}/stream", headers={"Range": "bytes=100-199"})
    assert r.status_code == 206 and len(r.content) == 100
    assert "sandbox" in r.headers["content-security-policy"]


def test_video_is_recognised_and_its_audio_exports(client, upload, tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=64x64", "-f", "lavfi", "-i", "sine=d=1", str(video)],
        check=True,
    )  # fmt: skip
    m = upload(client, video, "clip.mp4").json()
    assert m["kind"] == "video"
    assert client.get(f"/api/v1/media/{m['id']}/download", params={"format": "mp3"}).status_code == 200


@pytest.mark.parametrize(
    ("name", "extra"),
    [
        ("a.mp3", ()), ("a.wav", ()), ("a.m4a", ()), ("a.aac", ()), ("a.flac", ()), ("a.ogg", ()), ("a.wma", ()),
        ("a.opus", ("-c:a", "libopus")), ("a.aiff", ()), ("a.caf", ()), ("a.ac3", ()), ("a.eac3", ()), ("a.au", ()),
        ("a.w64", ()), ("a.wv", ()), ("a.tta", ()), ("a.voc", ()), ("a.mp2", ()), ("a.mka", ()),
        ("a.dts", ("-strict", "-2", "-ar", "48000")),
        # FFmpeg reads AMR but can't write it, so the phone format is made by hand below.
        ("a.amr", None),
    ],
)  # fmt: skip
def test_audio_formats(client, upload, tmp_path, name, extra):
    f = tmp_path / name
    if extra is None:
        f.write_bytes(b"#!AMR\n" + (b"\x3c" + bytes(31)) * 100)  # 100 frames of 20 ms
    else:
        tone(f, extra=extra)
    r = upload(client, f, name)
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "audio" and 1.8 < r.json()["duration_seconds"] < 2.3
    assert client.get(f"/api/v1/media/{r.json()['id']}/stream").status_code == 200


@pytest.mark.parametrize(
    "name",
    ["v.mp4", "v.mov", "v.m4v", "v.mkv", "v.webm", "v.avi", "v.wmv", "v.flv", "v.3gp", "v.mpg", "v.vob", "v.ts",
     "v.mts", "v.ogv", "v.mxf"],
)  # fmt: skip
def test_video_formats(client, upload, tmp_path, name):
    f = tmp_path / name
    picture = ("-f", "lavfi", "-i", "testsrc=d=2:s=176x144:r=25")
    sound = {"v.3gp": ("-c:a", "aac"), "v.flv": ("-ar", "44100"), "v.mxf": ("-ar", "48000")}.get(name, ())
    r = upload(client, tone(f, extra=(*picture, *sound)), name)
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "video" and 1.8 < r.json()["duration_seconds"] < 2.8
    assert client.get(f"/api/v1/media/{r.json()['id']}/stream").status_code == 200


def test_files_without_audio_are_refused(client, upload, tmp_path):
    text = tmp_path / "a.mp3"
    text.write_text("not audio")
    silent = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=64x64", str(silent)], check=True)
    assert upload(client, text, "a.mp3").status_code == 422
    assert "no audio track" in upload(client, silent, "v.mp4").json()["detail"]


def test_playlists_cannot_read_server_files(client, upload, tmp_path):
    secret = tone(tmp_path / "secret.wav")
    playlist = tmp_path / "x.m3u8"
    playlist.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nfile://{secret}\n#EXT-X-ENDLIST\n")
    concat = tmp_path / "x.txt"
    concat.write_text(f"ffconcat version 1.0\nfile {secret}\n")
    assert upload(client, playlist, "x.m3u8").status_code == 422
    assert upload(client, concat, "x.mp3").status_code == 422


def test_size_and_quota_limits(client, upload, tmp_path, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "storage_quota_mb", 1)
    r = upload(client, tone(tmp_path / "long.wav", 15))
    assert r.status_code == 422 and "storage is full" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    assert upload(client).status_code == 413
    assert not list(get_settings().work_root.glob("upload-*"))


def test_storage_is_only_limited_by_the_disk(client, upload, monkeypatch):
    from app import storage

    assert upload(client).status_code == 201
    assert client.get("/api/v1/media").json()["quota_bytes"] is None
    monkeypatch.setattr(storage, "_KEEP_FREE", 2**62)
    r = upload(client)
    assert r.status_code == 422 and "almost full" in r.json()["detail"]


def test_speech_made_on_the_device_is_marked_as_ai(client, upload):
    assert upload(client, source="tts").json()["ai_generated"] is True


def test_browser_recording_without_a_duration_header(client, upload, tmp_path):
    f = tmp_path / "rec.webm"
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "sine=d=3",
        "-c:a",
        "libopus",
        "-f",
        "webm",
        "-live",
        "1",
        "pipe:1",
    ]
    f.write_bytes(subprocess.run(cmd, capture_output=True, check=True).stdout)
    m = upload(client, f, "rec.webm", source="recording").json()
    assert 2.9 < m["duration_seconds"] < 3.1 and m["source"] == "recording"


def test_deleting_a_project_keeps_its_files(client, upload):
    p = client.post("/api/v1/projects", json={"name": "Ad"}).json()
    m = upload(client, project_id=p["id"]).json()
    client.delete(f"/api/v1/projects/{p['id']}")
    assert client.get(f"/api/v1/media/{m['id']}").json()["project_id"] is None


def test_waveform_outline(client, upload):
    m = upload(client).json()
    peaks = client.get(f"/api/v1/media/{m['id']}/peaks").json()
    assert len(peaks) == 800 and 0.05 < max(peaks) <= 1
