from .conftest import make_client, sign_up


def test_sign_up_sign_in_sign_out(client):
    assert client.get("/api/v1/me").json()["email"] == "sokha@example.com"
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/me").status_code == 401
    bad = client.post("/api/v1/auth/login", json={"email": "sokha@example.com", "password": "wrong password"})
    assert bad.status_code == 401
    ok = client.post("/api/v1/auth/login", json={"email": "SOKHA@example.com", "password": "correct horse"})
    assert ok.status_code == 200
    assert client.get("/api/v1/me").status_code == 200


def test_signed_out_session_cannot_be_reused(client):
    token = client.cookies["ve_session"]
    client.post("/api/v1/auth/logout")
    c = make_client()
    c.cookies.set("ve_session", token)
    assert c.get("/api/v1/me").status_code == 401


def test_duplicate_email_and_weak_password(client):
    c = make_client()
    body = {"email": "Sokha@example.com", "name": "X", "password": "correct horse"}
    assert c.post("/api/v1/auth/register", json=body).status_code == 409
    r = c.post("/api/v1/auth/register", json=body | {"email": "new@example.com", "password": "short"})
    assert r.status_code == 422
    assert "short" not in r.text.replace("shorter", "")


def test_cookie_requests_need_the_app_header(client):
    r = client.post("/api/v1/projects", json={"name": "P"}, headers={"X-Requested-With": "other"})
    assert r.status_code == 403


def test_repeated_wrong_passwords_are_blocked(client):
    c = make_client()
    codes = [
        c.post("/api/v1/auth/login", json={"email": "sokha@example.com", "password": "nope"}).status_code
        for _ in range(12)
    ]
    assert codes[0] == 401 and codes[-1] == 429


def test_password_change_signs_out_other_devices(client):
    phone = make_client()
    phone.post("/api/v1/auth/login", json={"email": "sokha@example.com", "password": "correct horse"})
    body = {"current_password": "correct horse", "new_password": "battery staple"}
    assert client.post("/api/v1/me/password", json=body).status_code == 204
    assert client.get("/api/v1/me").status_code == 200
    assert phone.get("/api/v1/me").status_code == 401


def test_api_key_works_but_cannot_manage_the_account(client):
    key = client.post("/api/v1/api-keys", json={"name": "CI"}).json()
    assert key["key"] not in client.get("/api/v1/api-keys").text
    c = make_client()
    h = {"Authorization": f"Bearer {key['key']}"}
    assert c.get("/api/v1/projects", headers=h).status_code == 200
    for method, path in [("GET", "/api-keys"), ("GET", "/me"), ("GET", "/admin/users")]:
        assert c.request(method, "/api/v1" + path, headers=h).status_code == 401
    client.delete(f"/api/v1/api-keys/{key['id']}")
    assert c.get("/api/v1/projects", headers=h).status_code == 401


def test_deleting_the_account_removes_data_and_files(client, upload, db):
    from app.config import get_settings
    from app.models import MediaAsset, User

    assert upload(client).status_code == 201
    assert any(p.is_file() for p in get_settings().media_root.rglob("*"))
    assert client.post("/api/v1/me/delete", json={"password": "wrong"}).status_code == 400
    assert client.post("/api/v1/me/delete", json={"password": "correct horse"}).status_code == 204
    assert db.query(User).count() == 0 and db.query(MediaAsset).count() == 0
    assert not any(p.is_file() for p in get_settings().media_root.rglob("*"))


def test_admin_area(client, other, db):
    from app.cli import make_admin

    assert client.get("/api/v1/admin/overview").status_code == 403
    assert make_admin("sokha@example.com") == 0
    assert client.get("/api/v1/admin/overview").json()["users"] == 2
    dara = next(u for u in client.get("/api/v1/admin/users").json() if u["email"].startswith("dara"))
    assert client.patch(f"/api/v1/admin/users/{dara['id']}", json={"is_active": False}).status_code == 200
    assert other.get("/api/v1/me").status_code == 403
    me = client.get("/api/v1/me").json()["id"]
    assert client.patch(f"/api/v1/admin/users/{me}", json={"role": "user"}).status_code == 422
    assert any(a["action"] == "admin.user_updated" for a in client.get("/api/v1/admin/audit").json())


def test_sign_up_can_be_closed(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "allow_signup", False)
    c = make_client()
    r = c.post("/api/v1/auth/register", json={"email": "a@example.com", "name": "A", "password": "correct horse"})
    assert r.status_code == 403


def test_users_cannot_reach_each_others_records(client, other, upload, fake_voices):
    from .conftest import drain

    media = upload(client).json()["id"]
    project = client.post("/api/v1/projects", json={"name": "Mine"}).json()["id"]
    job = client.post("/api/v1/stt", json={"media_id": media, "language": "en"}).json()["id"]
    drain()
    transcript = client.get(f"/api/v1/jobs/{job}").json()["result"]["transcript_id"]
    for path in [
        f"media/{media}", f"media/{media}/stream", f"media/{media}/download", f"media/{media}/peaks", f"projects/{project}", f"jobs/{job}",
        f"transcripts/{transcript}", f"transcripts/{transcript}/export",
    ]:  # fmt: skip
        assert client.get(f"/api/v1/{path}").status_code == 200, path
        assert other.get(f"/api/v1/{path}").status_code == 404, path
    for path in [f"media/{media}", f"projects/{project}", f"transcripts/{transcript}"]:
        assert other.delete(f"/api/v1/{path}").status_code == 404, path
    assert other.post("/api/v1/stt", json={"media_id": media}).status_code == 404
    assert other.post("/api/v1/enhance", json={"media_id": media}).status_code == 404
    assert other.post("/api/v1/tts", json={"text": "Hi", "language": "en", "project_id": project}).status_code == 404
    assert sign_up("c@example.com").get("/api/v1/media").json()["total"] == 0
