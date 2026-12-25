from datetime import timedelta

import numpy as np
import pytest

from app.engines.base import EngineError

from .conftest import drain
from .test_speech import say


@pytest.fixture
def azure(client, monkeypatch):
    """A connected Azure account whose answers the test controls. Costs $0.016 per 1,000 characters."""
    from app.engines import azure as mod
    from app.engines.base import Voice

    calls = []
    v = Voice("azure:km-KH-PisethNeural", "azure", "Piseth", ("km",), "km-KH", "male", "supported", "Azure")
    monkeypatch.setattr(mod.AzureEngine, "voices", lambda self: [v])

    def speak(self, text, voice, language, style):
        calls.append(text)
        if behave := getattr(calls_box, "behave", None):
            behave(len(calls))
        return np.ones(2400, np.float32) * 0.1

    class calls_box:
        behave = None

    monkeypatch.setattr(mod.AzureEngine, "synthesize", speak)
    calls_box.calls = calls
    r = client.put("/api/v1/models/providers/azure", json={"key": "k" * 32, "region": "Southeast Asia"})
    assert r.json() == {"voices": 1}
    return calls_box


def status(client, r):
    return client.get(f"/api/v1/jobs/{r.json()['id']}").json()


def test_cancel_before_and_during(client, fake_voices, monkeypatch):
    first = say(client)
    assert client.post(f"/api/v1/jobs/{first.json()['id']}/cancel").json()["status"] == "canceled"
    drain()
    assert not fake_voices

    from app.engines import local

    second = say(client, text="One. " * 200)
    original = local.synthesize

    def cancel_then_speak(*a):
        client.post(f"/api/v1/jobs/{second.json()['id']}/cancel")
        return original(*a)

    monkeypatch.setattr(local, "synthesize", cancel_then_speak)
    drain()
    assert status(client, second)["status"] == "canceled"
    assert len(fake_voices) == 1
    assert client.get("/api/v1/media").json()["total"] == 0


def test_job_is_recovered_when_a_worker_dies(client, fake_voices, db):
    from app.jobs import claim
    from app.models import Job, now

    r = say(client)
    job = claim(db)
    assert claim(db) is None  # held by the first worker
    db.query(Job).filter_by(id=job.id).update({"heartbeat_at": now() - timedelta(minutes=10)})
    db.commit()
    drain()
    assert status(client, r)["status"] == "succeeded"


def test_job_that_keeps_killing_workers_is_given_up(client, fake_voices, db):
    from app.jobs import claim
    from app.models import Job, now

    r = say(client)
    for _ in range(3):
        assert claim(db)
        db.query(Job).update({"heartbeat_at": now() - timedelta(minutes=10)})
        db.commit()
    assert claim(db) is None
    assert status(client, r)["status"] == "failed"


def test_a_worker_that_lost_its_job_cannot_overwrite_the_result(client, fake_voices, db):
    from app.jobs import Canceled, JobContext, claim, finish
    from app.models import Job, now

    r = say(client)
    old = claim(db)
    db.expunge(old)
    db.query(Job).update({"heartbeat_at": now() - timedelta(minutes=10)})
    db.commit()
    drain()
    assert finish(db, old, "failed", error="late") is False
    with pytest.raises(Canceled):
        JobContext(db, old).progress(0.5, "late")
    assert status(client, r)["status"] == "succeeded"


def test_server_errors_are_not_shown_to_users(client, fake_voices, monkeypatch):
    from app.engines import local

    def crash(*a):
        raise RuntimeError("/secret/path")

    monkeypatch.setattr(local, "synthesize", crash)
    r = say(client)
    drain()
    job = status(client, r)
    assert job["status"] == "failed" and "secret" not in job["error"]


def test_too_many_waiting_jobs(client, fake_voices):
    codes = [say(client).status_code for _ in range(21)]
    assert codes[:20] == [202] * 20 and codes[20] == 429


def khmer(client, chars=1000, **kw):
    return say(client, text="".join(chr(0x1780 + (i * i // 7) % 33) for i in range(chars)), language="km", **kw)


def test_paid_jobs_need_approval_and_are_charged(client, azure):
    r = khmer(client)
    assert r.status_code == 409 and "$0.0160" in r.json()["detail"]
    est = client.post("/api/v1/tts/estimate", json={"text": "ក" * 1000, "language": "km"}).json()
    assert est["cost_usd"] == 0.016 and est["voice"]["name"] == "Piseth"
    r = khmer(client, approved_cost_usd=est["cost_usd"])
    drain()
    assert status(client, r)["status"] == "succeeded"
    assert client.get("/api/v1/usage").json()["cloud_spend_usd"] == 0.016


def test_monthly_limit_counts_waiting_jobs(client, azure):
    client.patch("/api/v1/me", json={"cloud_budget_usd": 0.02})
    assert khmer(client, approved_cost_usd=1).status_code == 202
    r = khmer(client, approved_cost_usd=1)
    assert r.status_code == 402 and "monthly cloud limit" in r.json()["detail"]


def test_retry_does_not_pay_twice(client, azure, db):
    from app.models import Job, now

    def fail_second(n):
        if n == 2:
            raise EngineError("Azure is busy.", retryable=True)

    azure.behave = fail_second
    r = khmer(client, 5000, approved_cost_usd=1)
    drain()
    assert status(client, r)["status"] == "queued"
    db.query(Job).update({"run_after": now()})
    db.commit()
    drain()
    assert status(client, r)["status"] == "succeeded"
    assert len(azure.calls) == 3  # two pieces, one of them tried twice
    assert client.get("/api/v1/usage").json()["cloud_spend_usd"] == 0.08


def test_partial_spend_is_recorded_when_a_job_fails(client, azure):
    def fail_second(n):
        if n == 2:
            raise EngineError("Azure rejected the saved key.")

    azure.behave = fail_second
    r = khmer(client, 5000, approved_cost_usd=1)
    drain()
    assert status(client, r)["error"] == "Azure rejected the saved key."
    assert client.get("/api/v1/usage").json()["cloud_spend_usd"] == 0.04


def test_privacy_never_picks_a_cloud_voice(client, azure):
    assert khmer(client, preference="privacy", approved_cost_usd=1).status_code == 422
