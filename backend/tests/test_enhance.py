from .conftest import drain, tone


def run(client, media_id, **options):
    base = {"noise_reduction": "off", "loudness": "off"}
    r = client.post("/api/v1/enhance", json={"media_id": media_id, "options": base | options})
    drain()
    return client.get(f"/api/v1/jobs/{r.json()['id']}").json()


def test_quiet_noisy_audio_gets_louder_and_cleaner(client, upload, tmp_path):
    # Bursts of tone over steady hiss, all very quiet.
    src = "aevalsrc='0.02*sin(2*PI*300*t)*lt(mod(t,1),0.6)+0.01*(random(0)-0.5)'"
    m = upload(client, tone(tmp_path / "n.wav", 6, src)).json()
    r = run(client, m["id"], noise_reduction="gentle", loudness="-16")["result"]
    found = " ".join(r["before"]["findings"])
    assert "quieter" in found and "background noise" in found, r["before"]
    assert abs(r["after"]["loudness_lufs"] + 16) < 1.5
    gain = r["after"]["loudness_lufs"] - r["before"]["loudness_lufs"]
    assert r["after"]["noise_floor_db"] - r["before"]["noise_floor_db"] < gain - 3  # beyond what turning it up explains


def test_hum_removal(client, upload, tmp_path):
    m = upload(client, tone(tmp_path / "h.wav", 4, "aevalsrc='0.3*sin(2*PI*50*t)'")).json()
    r = run(client, m["id"], hum="50")["result"]
    assert r["after"]["loudness_lufs"] < r["before"]["loudness_lufs"] - 12


def test_silence_is_shortened_but_speech_kept(client, upload, tmp_path):
    src = "aevalsrc='0.3*sin(2*PI*300*t)*(lt(t,1)+gt(t,5))'"
    m = upload(client, tone(tmp_path / "s.wav", 6, src)).json()
    r = run(client, m["id"], trim_silence=True)["result"]
    assert 2 < r["after"]["duration_seconds"] < 3.5


def test_clipping_is_reported(client, upload, tmp_path):
    m = upload(client, tone(tmp_path / "c.wav", 2, "aevalsrc='clip(3*sin(2*PI*200*t),-1,1)'")).json()
    r = run(client, m["id"], loudness="-16")["result"]
    assert r["before"]["clipped_samples"] > 100 and "distorted" in " ".join(r["before"]["findings"])


def test_nothing_chosen_and_silent_files_fail_clearly(client, upload, tmp_path):
    m = upload(client).json()
    assert "at least one" in run(client, m["id"])["error"]
    s = upload(client, tone(tmp_path / "z.wav", 2, "anullsrc=r=44100:cl=mono")).json()
    assert run(client, s["id"], loudness="-16")["status"] == "failed"


def test_voice_isolation_needs_its_model(client, upload):
    m = upload(client).json()
    r = client.post("/api/v1/enhance", json={"media_id": m["id"], "options": {"noise_reduction": "voice"}})
    assert r.status_code == 422 and "not installed" in r.json()["detail"]
