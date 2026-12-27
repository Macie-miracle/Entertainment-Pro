import json
import subprocess

import pytest

from .conftest import drain, tone


def picture(path, source="color=red:s=400x200"):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source, "-frames:v", "1", str(path)], check=True
    )
    return path


def make(client, media_id, image=None, **data):
    files = {"picture": (image.name, image.read_bytes())} if image else None
    return client.post("/api/v1/video", data={"media_id": media_id, **data}, files=files)


def finished(client, response):
    assert response.status_code == 202, response.text
    drain()
    job = client.get(f"/api/v1/jobs/{response.json()['id']}").json()
    assert job["status"] == "succeeded", job["error"]
    return job["result"]


def pixel(path, x, y, at=1):
    crop = f"crop=2:2:{x}:{y},scale=1:1"
    cmd = ["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(path), "-frames:v", "1", "-vf", crop, "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-"]  # fmt: skip
    return tuple(subprocess.run(cmd, capture_output=True, check=True).stdout[:3])


def frames_left():
    from app.config import get_settings

    return list(get_settings().media_root.glob("*/frames/*"))


@pytest.mark.parametrize(
    ("shape", "size"), [("landscape", (1920, 1080)), ("portrait", (1080, 1920)), ("square", (1080, 1080))]
)
def test_a_sound_and_a_picture_become_an_mp4(client, upload, tmp_path, shape, size):
    m = upload(client, source="tts").json()
    result = finished(
        client, make(client, m["id"], picture(tmp_path / "p.png"), shape=shape, color="#0000ff", waveform=True)
    )
    r = client.get(f"/api/v1/media/{result['media_id']}/video")
    assert r.headers["content-type"] == "video/mp4"
    out = tmp_path / "out.mp4"
    out.write_bytes(r.content)
    cmd = ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(out)]
    info = json.loads(subprocess.run(cmd, capture_output=True, check=True).stdout)
    v, a = (next(s for s in info["streams"] if s["codec_type"] == t) for t in ("video", "audio"))
    assert (v["codec_name"], v["pix_fmt"], v["width"], v["height"]) == ("h264", "yuv420p", *size)
    assert a["codec_name"] == "aac"
    assert float(info["format"]["duration"]) == pytest.approx(m["duration_seconds"], abs=0.1)
    assert "AI-generated" in info["format"]["tags"]["comment"]
    w, h = size
    middle, corner, wave = pixel(out, w // 2, h // 2), pixel(out, 4, 4), pixel(out, w // 2, h * 7 // 8)
    assert middle[0] > 200 and middle[2] < 60  # the picture, whole and centred
    if shape != "landscape":
        assert corner[2] > 200 and corner[0] < 60  # the color around it
    assert min(wave) > 180  # the waveform
    item = client.get(f"/api/v1/media/{result['media_id']}").json()
    assert item["source"] == item["kind"] == "video" and item["ai_generated"] and item["name"] == "tone.mp4"
    assert client.get(f"/api/v1/media/{result['media_id']}/stream").status_code == 200
    assert not frames_left()


def test_a_plain_color_without_a_waveform(client, upload, tmp_path):
    m = upload(client).json()
    result = finished(client, make(client, m["id"], color="#00ff00", waveform=False))
    out = tmp_path / "out.mp4"
    out.write_bytes(client.get(f"/api/v1/media/{result['media_id']}/video").content)
    assert pixel(out, 960, 945)[1] > 200 and pixel(out, 960, 945)[0] < 60


def test_what_is_refused(client, other, upload, tmp_path):
    m = upload(client).json()
    text = tmp_path / "p.png"
    text.write_text("ffconcat version 1.0\nfile /etc/passwd\n")
    r = make(client, m["id"], text)
    assert r.status_code == 422 and "picture" in r.json()["detail"]
    assert make(client, m["id"], color="red").status_code == 422
    assert make(other, m["id"]).status_code == 404
    assert client.get(f"/api/v1/media/{m['id']}/video").status_code == 404  # only videos made here are served as video
    assert not frames_left()


def test_canceling_removes_the_picture(client, upload, monkeypatch):
    from app.services import video

    m = upload(client).json()
    waiting = make(client, m["id"]).json()
    assert frames_left()
    client.post(f"/api/v1/jobs/{waiting['id']}/cancel")
    assert not frames_left()

    running = make(client, m["id"]).json()
    real = video.render

    def render(*args, on_progress, **kwargs):
        client.post(f"/api/v1/jobs/{running['id']}/cancel")
        real(*args, on_progress=on_progress, **kwargs)

    monkeypatch.setattr(video, "render", render)
    drain()
    assert client.get(f"/api/v1/jobs/{running['id']}").json()["status"] == "canceled"
    assert not frames_left()


def test_ten_minutes(client, upload, tmp_path):
    long = tone(tmp_path / "long.mp3", 605)
    m = upload(client, long, "long.mp3").json()
    result = finished(client, make(client, m["id"], shape="square", waveform=False))
    assert result["duration_seconds"] == pytest.approx(605, abs=0.5)
