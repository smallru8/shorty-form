"""TOTP：綁定、兩步驟登入、防重放、錯誤次數上限、停用、加密保存、管理員重置。"""

import time

import pyotp
from sqlalchemy import select

from app import totp
from app.config import get_settings
from app.db import SessionLocal
from app.models import AdminUser

from .conftest import ADMIN


def code_at(secret, offset_windows=0):
    return pyotp.TOTP(secret).at(time.time() + offset_windows * 30)


def db_user(username=ADMIN[0]) -> AdminUser:
    with SessionLocal() as db:
        return db.scalar(select(AdminUser).where(AdminUser.username == username))


def enable_totp(client) -> str:
    r = client.post("/api/admin/me/totp/setup")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["otpauth_uri"].startswith("otpauth://totp/")
    assert body["qr_svg"].startswith("data:image/svg+xml")
    secret = body["secret"]
    r = client.post("/api/admin/me/totp/enable", json={"code": code_at(secret)})
    assert r.status_code == 200, r.text
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return secret


def password_step(client, username=ADMIN[0], password=ADMIN[1]):
    r = client.post("/api/admin/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- 單元


def test_match_counter_window_and_replay():
    secret = totp.new_secret()
    now = 1_700_000_000
    t = pyotp.TOTP(secret)
    current = now // 30
    assert totp.match_counter(secret, t.at(now), last_counter=None, now=now) == current
    assert totp.match_counter(secret, t.at(now - 30), last_counter=None, now=now) == current - 1
    assert totp.match_counter(secret, t.at(now + 30), last_counter=None, now=now) == current + 1
    assert totp.match_counter(secret, t.at(now - 90), last_counter=None, now=now) is None
    assert totp.match_counter(secret, t.at(now), last_counter=current, now=now) is None  # 已用過
    assert totp.match_counter(secret, t.at(now + 30), last_counter=current, now=now) == current + 1
    assert totp.match_counter(secret, " " + t.at(now)[:3] + " " + t.at(now)[3:], last_counter=None, now=now)
    for bad in ("", "12345", "abcdef", "1234567", None):
        assert totp.match_counter(secret, bad, last_counter=None, now=now) is None


def test_secret_encryption_roundtrip_and_key_change():
    enc = totp.encrypt_secret("JBSWY3DPEHPK3PXP")
    assert "JBSWY3DPEHPK3PXP" not in enc
    assert totp.decrypt_secret(enc) == "JBSWY3DPEHPK3PXP"
    s = get_settings()
    saved = s.secret_key
    try:
        s.secret_key = "another-secret"
        assert totp.decrypt_secret(enc) is None
    finally:
        s.secret_key = saved
    assert totp.decrypt_secret("garbage") is None


# ---------------------------------------------------------------- 綁定


def test_setup_does_not_enable_until_confirmed(admin_client):
    r = admin_client.post("/api/admin/me/totp/setup").json()
    assert admin_client.get("/api/admin/me").json()["totp_enabled"] is False
    # 未確認前登入仍不需要驗證碼
    assert "access_token" in password_step(admin_client)
    bad = admin_client.post("/api/admin/me/totp/enable", json={"code": "000000"})
    if code_at(r["secret"]) != "000000":
        assert bad.status_code == 400
    assert admin_client.get("/api/admin/me").json()["totp_enabled"] is False


def test_enable_requires_setup_first(admin_client):
    assert admin_client.post("/api/admin/me/totp/enable", json={"code": "123456"}).status_code == 400


def test_secret_stored_encrypted(admin_client):
    secret = enable_totp(admin_client)
    u = db_user()
    assert u.totp_secret and secret not in u.totp_secret
    assert totp.decrypt_secret(u.totp_secret) == secret
    assert u.totp_pending_secret is None
    assert admin_client.get("/api/admin/me").json()["totp_enabled"] is True
    assert admin_client.post("/api/admin/me/totp/setup").status_code == 400  # 已啟用不能重新產生


def test_enable_revokes_other_sessions(admin_client):
    other = {"Authorization": f"Bearer {password_step(admin_client)['access_token']}"}
    enable_totp(admin_client)
    assert admin_client.get("/api/admin/me", headers=other).status_code == 401
    assert admin_client.get("/api/admin/me").status_code == 200


# ---------------------------------------------------------------- 登入


def test_two_step_login(admin_client):
    secret = enable_totp(admin_client)
    step = password_step(admin_client)
    assert step["totp_required"] is True and "access_token" not in step
    # 票券不能直接當登入權杖
    assert admin_client.get("/api/admin/me", headers={"Authorization": f"Bearer {step['ticket']}"}).status_code == 401
    r = admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": code_at(secret, 1)})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    assert admin_client.get("/api/admin/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_code_cannot_be_replayed(admin_client):
    secret = enable_totp(admin_client)  # 啟用時已用掉目前時間窗的驗證碼
    step = password_step(admin_client)
    r = admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": code_at(secret)})
    assert r.status_code == 401
    code = code_at(secret, 1)
    assert admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": code}).status_code == 200
    step = password_step(admin_client)
    assert admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": code}).status_code == 401


def test_wrong_code_and_failure_limit(admin_client):
    secret = enable_totp(admin_client)
    step = password_step(admin_client)
    wrong = "000000" if code_at(secret, 1) != "000000" else "111111"
    for _ in range(4):
        r = admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": wrong})
        assert r.status_code == 401
    r = admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": wrong})
    assert r.status_code == 401 and "過多" in r.json()["detail"]
    # 票券已作廢，即使驗證碼正確也要重新輸入密碼
    r = admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": code_at(secret, 1)})
    assert r.status_code == 401
    step = password_step(admin_client)
    assert admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": code_at(secret, 1)}).status_code == 200
    assert db_user().totp_failures == 0


def test_invalid_ticket(admin_client):
    secret = enable_totp(admin_client)
    for ticket in ("nope", admin_client.headers["Authorization"].split()[1]):  # 一般權杖不能當票券
        r = admin_client.post("/api/admin/login/totp", json={"ticket": ticket, "code": code_at(secret, 1)})
        assert r.status_code == 401


def test_wrong_password_never_reveals_totp(admin_client):
    enable_totp(admin_client)
    r = admin_client.post("/api/admin/login", json={"username": ADMIN[0], "password": "wrong"})
    assert r.status_code == 401 and "ticket" not in r.json()


# ---------------------------------------------------------------- 停用與重置


def test_disable_requires_password_and_code(admin_client):
    secret = enable_totp(admin_client)
    wrong_pw = admin_client.post("/api/admin/me/totp/disable", json={"password": "x", "code": code_at(secret, 1)})
    assert wrong_pw.status_code == 400
    wrong_code = admin_client.post("/api/admin/me/totp/disable", json={"password": ADMIN[1], "code": "abc"})
    assert wrong_code.status_code == 400
    r = admin_client.post("/api/admin/me/totp/disable", json={"password": ADMIN[1], "code": code_at(secret, 1)})
    assert r.status_code == 200
    admin_client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    assert admin_client.get("/api/admin/me").json()["totp_enabled"] is False
    assert db_user().totp_secret is None
    assert "access_token" in password_step(admin_client)


def test_admin_resets_other_users_totp(admin_client):
    admin_client.post("/api/admin/users", json={"username": "ivy", "password": "ivy-pass-123", "role": "editor"})
    ivy = admin_client.__class__(admin_client.app)
    with ivy:
        tok = password_step(ivy, "ivy", "ivy-pass-123")["access_token"]
        ivy.headers["Authorization"] = f"Bearer {tok}"
        enable_totp(ivy)
        assert password_step(ivy, "ivy", "ivy-pass-123")["totp_required"] is True
        uid = db_user("ivy").id
        assert admin_client.get("/api/admin/users").json()[1]["totp_enabled"] is True
        r = admin_client.delete(f"/api/admin/users/{uid}/totp")
        assert r.status_code == 200 and r.json()["totp_enabled"] is False
        assert ivy.get("/api/admin/me").status_code == 401  # 重置後舊登入失效
        assert "access_token" in password_step(ivy, "ivy", "ivy-pass-123")


def test_undecryptable_secret_gives_clear_error(admin_client):
    secret = enable_totp(admin_client)
    step = password_step(admin_client)
    s = get_settings()
    saved = s.secret_key
    try:
        s.secret_key = "rotated-secret-key"
        # 票券以舊 SECRET_KEY 簽發也會失效；重新登入取得新票券
        step = password_step(admin_client)
        r = admin_client.post("/api/admin/login/totp", json={"ticket": step["ticket"], "code": code_at(secret, 1)})
        assert r.status_code == 409
    finally:
        s.secret_key = saved
