"""後台帳號角色、帳號管理、權杖失效、環境變數重置管理員。"""

import pytest
from sqlalchemy import select

from app.auth import create_mfa_ticket, ensure_admin, hash_password
from app.config import get_settings
from app.db import SessionLocal
from app.main import bootstrap_admin
from app.models import AdminUser

from .conftest import ADMIN, xuanwu_survey


def login(client, username, password):
    r = client.post("/api/admin/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def create_user(admin_client, username, role, password="user-pass-123"):
    r = admin_client.post("/api/admin/users", json={"username": username, "password": password, "role": role})
    assert r.status_code == 201, r.text
    return r.json()


def get_user(username) -> AdminUser:
    with SessionLocal() as db:
        return db.scalar(select(AdminUser).where(AdminUser.username == username))


@pytest.fixture
def roles(admin_client, make_survey):
    """回傳 (survey, {role: headers})。"""
    survey = make_survey()
    create_user(admin_client, "viewer1", "viewer")
    create_user(admin_client, "editor1", "editor")
    headers = {
        "viewer": login(admin_client, "viewer1", "user-pass-123"),
        "editor": login(admin_client, "editor1", "user-pass-123"),
        "admin": dict(admin_client.headers),
    }
    return survey, headers


# ---------------------------------------------------------------- 角色權限


def test_role_permission_matrix(admin_client, roles):
    survey, headers = roles
    sid = survey["id"]
    r = admin_client.post(f"/api/public/surveys/{sid}/responses", json={"answers": {"q1": "否"}})
    rid = r.json()["id"]
    reads = [
        ("get", "/api/admin/surveys"),
        ("get", f"/api/admin/surveys/{sid}"),
        ("get", f"/api/admin/surveys/{sid}/responses"),
        ("get", f"/api/admin/surveys/{sid}/responses/{rid}"),
        ("get", f"/api/admin/surveys/{sid}/stats"),
        ("get", f"/api/admin/surveys/{sid}/export?format=csv"),
    ]
    writes = [
        ("post", "/api/admin/surveys", {"json": xuanwu_survey()}),
        ("put", f"/api/admin/surveys/{sid}", {"json": xuanwu_survey(title="改")}),
        ("patch", f"/api/admin/surveys/{sid}/status", {"json": {"status": "closed"}}),
        ("post", f"/api/admin/surveys/{sid}/duplicate", {}),
    ]
    admin_id = get_user(ADMIN[0]).id
    admin_only = [
        ("get", "/api/admin/users"),
        ("post", "/api/admin/users", {"json": {"username": "x1", "password": "12345678"}}),
        ("delete", f"/api/admin/users/{admin_id}/totp"),  # 只有管理員能解除別人的 TOTP
        ("post", f"/api/admin/users/{admin_id}/password", {"json": {"password": "12345678"}}),
    ]

    def call(method, url, headers, kwargs=None):
        return getattr(admin_client, method)(url, headers=headers, **(kwargs or {})).status_code

    for role in ("viewer", "editor", "admin"):
        for method, url in reads:
            assert call(method, url, headers[role]) == 200, (role, url)

    for method, url, kw in writes:
        assert call(method, url, headers["viewer"], kw) == 403, url
        assert call(method, url, headers["editor"], kw) in (200, 201), url

    for method, url, *kw in admin_only:
        assert call(method, url, headers["viewer"], *kw) == 403
        assert call(method, url, headers["editor"], *kw) == 403

    # 刪除回覆、刪除問卷：viewer 不行，editor 可以
    assert admin_client.delete(f"/api/admin/surveys/{sid}/responses/{rid}", headers=headers["viewer"]).status_code == 403
    assert admin_client.delete(f"/api/admin/surveys/{sid}/responses/{rid}", headers=headers["editor"]).status_code == 204
    assert admin_client.delete(f"/api/admin/surveys/{sid}", headers=headers["viewer"]).status_code == 403
    assert admin_client.delete(f"/api/admin/surveys/{sid}", headers=headers["editor"]).status_code == 204


def test_me_reports_role_and_totp(admin_client, roles):
    _, headers = roles
    me = admin_client.get("/api/admin/me", headers=headers["viewer"]).json()
    assert me["username"] == "viewer1" and me["role"] == "viewer" and me["totp_enabled"] is False
    assert me["last_login_at"]
    assert "password_hash" not in me and "totp_secret" not in me
    assert admin_client.get("/api/admin/me").json()["role"] == "admin"


def test_existing_admin_from_ensure_admin_is_admin(admin_client):
    assert get_user(ADMIN[0]).role == "admin"


# ---------------------------------------------------------------- 帳號管理


def test_create_user_validation(admin_client):
    create_user(admin_client, "alice", "editor")
    dup = admin_client.post("/api/admin/users", json={"username": "alice", "password": "12345678", "role": "viewer"})
    assert dup.status_code == 409
    for bad in (
        {"username": "bob", "password": "short", "role": "viewer"},
        {"username": "bob", "password": "12345678", "role": "root"},
        {"username": "a b", "password": "12345678", "role": "viewer"},
        {"username": "ab", "password": "12345678", "role": "viewer"},
    ):
        assert admin_client.post("/api/admin/users", json=bad).status_code == 422, bad
    default = admin_client.post("/api/admin/users", json={"username": "carol", "password": "12345678"}).json()
    assert default["role"] == "viewer"
    users = admin_client.get("/api/admin/users").json()
    assert [u["username"] for u in users] == [ADMIN[0], "alice", "carol"]
    assert all("password_hash" not in u for u in users)


def test_change_role_takes_effect_immediately(admin_client, make_survey):
    u = create_user(admin_client, "dave", "viewer")
    h = login(admin_client, "dave", "user-pass-123")
    assert admin_client.post("/api/admin/surveys", json=xuanwu_survey(), headers=h).status_code == 403
    r = admin_client.patch(f"/api/admin/users/{u['id']}", json={"role": "editor"})
    assert r.json()["role"] == "editor"
    # 變更角色後舊權杖失效，需重新登入
    assert admin_client.get("/api/admin/me", headers=h).status_code == 401
    h = login(admin_client, "dave", "user-pass-123")
    assert admin_client.post("/api/admin/surveys", json=xuanwu_survey(), headers=h).status_code == 201


def test_disable_user_blocks_login_and_tokens(admin_client):
    u = create_user(admin_client, "erin", "editor")
    h = login(admin_client, "erin", "user-pass-123")
    admin_client.patch(f"/api/admin/users/{u['id']}", json={"is_active": False})
    assert admin_client.get("/api/admin/me", headers=h).status_code == 401
    r = admin_client.post("/api/admin/login", json={"username": "erin", "password": "user-pass-123"})
    assert r.status_code == 403
    # 停用帳號密碼錯誤時仍回一般錯誤，不透露帳號狀態
    r = admin_client.post("/api/admin/login", json={"username": "erin", "password": "wrong-pass"})
    assert r.status_code == 401
    admin_client.patch(f"/api/admin/users/{u['id']}", json={"is_active": True})
    login(admin_client, "erin", "user-pass-123")


def test_admin_reset_password_revokes_tokens(admin_client):
    u = create_user(admin_client, "frank", "viewer")
    h = login(admin_client, "frank", "user-pass-123")
    assert admin_client.post(f"/api/admin/users/{u['id']}/password", json={"password": "short"}).status_code == 422
    assert admin_client.post(f"/api/admin/users/{u['id']}/password", json={"password": "brand-new-1"}).status_code == 200
    assert admin_client.get("/api/admin/me", headers=h).status_code == 401
    assert admin_client.post("/api/admin/login", json={"username": "frank", "password": "user-pass-123"}).status_code == 401
    login(admin_client, "frank", "brand-new-1")


def test_self_protection(admin_client):
    me = admin_client.get("/api/admin/me").json()
    uid = me["id"]
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"role": "viewer"}).status_code == 400
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"is_active": False}).status_code == 400
    assert admin_client.delete(f"/api/admin/users/{uid}").status_code == 400
    assert admin_client.post(f"/api/admin/users/{uid}/password", json={"password": "12345678"}).status_code == 400
    assert admin_client.delete(f"/api/admin/users/{uid}/totp").status_code == 400
    # 不影響自己的權杖
    assert admin_client.get("/api/admin/me").status_code == 200


def test_admin_can_manage_other_admins(admin_client):
    other = create_user(admin_client, "grace", "admin")
    h = login(admin_client, "grace", "user-pass-123")
    assert admin_client.get("/api/admin/users", headers=h).status_code == 200
    assert admin_client.patch(f"/api/admin/users/{other['id']}", json={"role": "editor"}).status_code == 200
    assert admin_client.get("/api/admin/users", headers=h).status_code == 401  # 角色變更→權杖失效
    h = login(admin_client, "grace", "user-pass-123")
    assert admin_client.get("/api/admin/users", headers=h).status_code == 403


def test_last_active_admin_count():
    """透過 API 時操作者本身就是啟用中的管理員且不能改自己，此檢查是防呆；直接驗證計數邏輯。"""
    from app.routers.users import _other_active_admins

    with SessionLocal() as db:
        a = ensure_admin(db, "solo", "solo-pass-123")
        b = AdminUser(username="off", password_hash="x", role="admin", is_active=False)
        db.add(b)
        db.commit()
        assert _other_active_admins(db, a) == 0
        assert _other_active_admins(db, b) == 1


def test_delete_user(admin_client):
    u = create_user(admin_client, "henry", "viewer")
    h = login(admin_client, "henry", "user-pass-123")
    assert admin_client.delete(f"/api/admin/users/{u['id']}").status_code == 204
    assert admin_client.get("/api/admin/me", headers=h).status_code == 401
    assert admin_client.delete(f"/api/admin/users/{u['id']}").status_code == 404


def test_change_own_password_returns_new_token_and_revokes_others(admin_client):
    other_session = login(admin_client, *ADMIN)
    r = admin_client.post("/api/admin/me/password", json={"old_password": ADMIN[1], "new_password": "changed-123"})
    assert r.status_code == 200
    new = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert admin_client.get("/api/admin/me", headers=other_session).status_code == 401
    assert admin_client.get("/api/admin/me", headers=new).status_code == 200


def test_mfa_ticket_is_not_an_access_token(admin_client):
    with SessionLocal() as db:
        user = db.scalar(select(AdminUser).where(AdminUser.username == ADMIN[0]))
        ticket = create_mfa_ticket(user)
    assert admin_client.get("/api/admin/me", headers={"Authorization": f"Bearer {ticket}"}).status_code == 401


# ---------------------------------------------------------------- ADMIN_USERNAME / ADMIN_PASSWORD


@pytest.fixture
def admin_env():
    s = get_settings()
    saved = (s.admin_username, s.admin_password, s.admin_reset_totp)

    def set_env(**kw):
        for k, v in kw.items():
            setattr(s, k, v)

    yield set_env
    s.admin_username, s.admin_password, s.admin_reset_totp = saved


def test_bootstrap_creates_admin(client, admin_env):
    admin_env(admin_username="boss", admin_password="first-pass-1")
    bootstrap_admin()
    h = login(client, "boss", "first-pass-1")
    me = client.get("/api/admin/me", headers=h).json()
    assert me["role"] == "admin" and me["managed_by_env"] is True


def test_bootstrap_always_syncs_password_to_env(client, admin_env):
    admin_env(admin_username="boss", admin_password="first-pass-1")
    bootstrap_admin()
    h = login(client, "boss", "first-pass-1")
    # 密碼一致時不會讓既有登入失效
    bootstrap_admin()
    assert client.get("/api/admin/me", headers=h).status_code == 200
    # 改了 ADMIN_PASSWORD 再啟動：密碼同步為新值，舊密碼與舊登入失效
    admin_env(admin_password="second-pass-2")
    bootstrap_admin()
    assert client.get("/api/admin/me", headers=h).status_code == 401
    assert client.post("/api/admin/login", json={"username": "boss", "password": "first-pass-1"}).status_code == 401
    login(client, "boss", "second-pass-2")


def test_bootstrap_restores_db_changes(client, admin_env):
    """即使 DB 內被改了密碼、降級或停用，啟動時都恢復成 env 設定。"""
    admin_env(admin_username="boss", admin_password="first-pass-1")
    bootstrap_admin()
    with SessionLocal() as db:
        u = db.get(AdminUser, get_user("boss").id)
        u.password_hash = hash_password("changed-in-db")
        u.role, u.is_active = "viewer", False
        db.commit()
    bootstrap_admin()
    h = login(client, "boss", "first-pass-1")
    me = client.get("/api/admin/me", headers=h).json()
    assert me["role"] == "admin" and me["is_active"] is True


def test_env_admin_password_cannot_be_changed_in_backoffice(client, admin_env):
    admin_env(admin_username="boss", admin_password="first-pass-1")
    bootstrap_admin()
    h = login(client, "boss", "first-pass-1")
    r = client.post("/api/admin/me/password", json={"old_password": "first-pass-1", "new_password": "other-pass-9"},
                    headers=h)
    assert r.status_code == 400 and "ADMIN_PASSWORD" in r.json()["detail"]
    login(client, "boss", "first-pass-1")


def test_env_admin_protected_from_other_admins(client, admin_env):
    admin_env(admin_username="boss", admin_password="first-pass-1")
    bootstrap_admin()
    boss = login(client, "boss", "first-pass-1")
    client.post("/api/admin/users", json={"username": "other", "password": "other-pass-1", "role": "admin"}, headers=boss)
    other = login(client, "other", "other-pass-1")
    bid = get_user("boss").id
    assert client.post(f"/api/admin/users/{bid}/password", json={"password": "hijack-123"}, headers=other).status_code == 400
    assert client.patch(f"/api/admin/users/{bid}", json={"role": "viewer"}, headers=other).status_code == 400
    assert client.patch(f"/api/admin/users/{bid}", json={"is_active": False}, headers=other).status_code == 400
    assert client.delete(f"/api/admin/users/{bid}", headers=other).status_code == 400
    users = {u["username"]: u for u in client.get("/api/admin/users", headers=other).json()}
    assert users["boss"]["managed_by_env"] is True and users["other"]["managed_by_env"] is False
    # 其他帳號仍可正常改密碼
    r = client.post("/api/admin/me/password", json={"old_password": "other-pass-1", "new_password": "other-pass-2"},
                    headers=other)
    assert r.status_code == 200
    login(client, "boss", "first-pass-1")


def test_bootstrap_reset_totp(client, admin_env):
    admin_env(admin_username="boss", admin_password="first-pass-1")
    bootstrap_admin()
    with SessionLocal() as db:
        u = db.get(AdminUser, get_user("boss").id)
        u.totp_secret = "encrypted"
        db.commit()
    r = client.post("/api/admin/login", json={"username": "boss", "password": "first-pass-1"})
    assert r.json()["totp_required"] is True
    admin_env(admin_reset_totp=True)
    bootstrap_admin()
    assert get_user("boss").totp_secret is None
    login(client, "boss", "first-pass-1")


def test_bootstrap_without_password_does_not_create(client, admin_env):
    admin_env(admin_username="ghost", admin_password=None, admin_reset_totp=True)
    bootstrap_admin()
    assert get_user("ghost") is None
