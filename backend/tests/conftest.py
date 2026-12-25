import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

BACKEND = Path(__file__).resolve().parent.parent
# Read before the app is imported, so tests never touch real data. VE_TEST_DATABASE_URL runs them on PostgreSQL.
MODELS = Path(os.environ.get("VE_MODELS_DIR") or BACKEND / "data" / "models")


@pytest.fixture(scope="session", autouse=True)
def _environment(tmp_path_factory):
    root = tmp_path_factory.mktemp("data")
    os.environ["VE_DATA_DIR"] = str(root)
    os.environ["VE_MODELS_DIR"] = str(root / "no-models")
    os.environ["VE_SECRET_KEY"] = "test-secret-" + "x" * 40
    if url := os.environ.get("VE_TEST_DATABASE_URL"):
        os.environ["VE_DATABASE_URL"] = url
    else:
        os.environ.pop("VE_DATABASE_URL", None)
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")


@pytest.fixture
def db():
    from app.db import new_session

    with new_session() as s:
        yield s


@pytest.fixture(autouse=True)
def clean(_environment):
    from app.config import get_settings
    from app.db import Base, new_session
    from app.security import limiter

    yield
    limiter.clear()
    with new_session() as s:
        for table in reversed(Base.metadata.sorted_tables):
            s.execute(table.delete())
        s.commit()
    s = get_settings()
    for d in (s.media_root, s.work_root, s.voices_root, s.listening_root):
        shutil.rmtree(d, ignore_errors=True)


def make_client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app, headers={"X-Requested-With": "vocal-expert"})


def sign_up(email="sokha@example.com"):
    c = make_client()
    r = c.post("/api/v1/auth/register", json={"email": email, "name": "Sokha", "password": "correct horse"})
    assert r.status_code == 201, r.text
    return c


@pytest.fixture
def client():
    return sign_up()


@pytest.fixture
def other():
    return sign_up("dara@example.com")


@pytest.fixture
def fake_voices(monkeypatch):
    """Stands in for the local models: a tone whose length follows the text, so results stay checkable."""
    from app.engines import local
    from app.engines.base import SAMPLE_RATE, Segment, Transcription, Voice

    def voice(name, lang, **kw):
        base = {"provider": "local", "gender": "female", "status": "supported", "license": "Test"}
        return Voice(id=f"local:test:{name}", name=name, languages=(lang,), locale=lang, **(base | kw))

    spoken = []

    def synthesize(text, voice, language, style):
        spoken.append((voice.name, text))
        t = np.arange(int(SAMPLE_RATE * 0.05 * len(text))) / SAMPLE_RATE
        return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)

    def transcribe(path, language, vocabulary, on_progress):
        on_progress(0.5, "Transcribing")
        return Transcription(language or "en", [Segment(0, 1, "Hello there."), Segment(1.2, 2, "សួស្តី")])

    monkeypatch.setattr(
        local, "voices", lambda: [voice("Ana", "en"), voice("Ben", "en", gender="male"), voice("Chloe", "fr")]
    )
    monkeypatch.setattr(local, "synthesize", synthesize)
    monkeypatch.setattr(local, "transcribe", transcribe)
    monkeypatch.setattr(type(local), "stt_languages", property(lambda _: {"en": "supported", "th": "experimental"}))
    return spoken


def tone(path: Path, seconds=2.0, source="sine=frequency=220", extra=()):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{source}:duration={seconds}", *extra, str(path)],
        check=True,
    )
    return path


@pytest.fixture
def upload(tmp_path):
    def go(client, path=None, name="tone.wav", **data):
        path = path or tone(tmp_path / "tone.wav")
        with open(path, "rb") as f:
            return client.post("/api/v1/media", files={"file": (name, f)}, data=data)

    return go


def drain():
    from app.worker import run_one

    while run_one():
        pass
