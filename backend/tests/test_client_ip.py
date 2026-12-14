"""填寫者 IP：優先使用 CLIENT_IP_HEADER，否則沿用 X-Real-IP / 連線來源。"""

import pytest

from app.config import get_settings
from app.db import SessionLocal
from app.models import Response


def ip_of(response_id):
    db = SessionLocal()
    try:
        return db.get(Response, response_id).ip
    finally:
        db.close()


def submit(client, sid, headers=None, account=None):
    url = f"/api/public/surveys/{sid}/responses" + (f"?account={account}" if account else "")
    r = client.post(url, json={"answers": {"q1": "否"}}, headers=headers or {})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
def ip_header():
    get_settings().client_ip_header = "X-Client-IP"
    return "X-Client-IP"


@pytest.mark.parametrize(
    "raw, stored",
    [
        ("1.10.2.3", "1.10.2.3"),
        ("  203.0.113.7  ", "203.0.113.7"),
        ("2001::0:1", "2001::1"),  # IPv6 正規化為標準壓縮格式
        ("2001:0db8:0000:0000:0000:0000:0000:0001", "2001:db8::1"),
        ("::1", "::1"),
        ("::ffff:192.0.2.1", "::ffff:192.0.2.1"),
    ],
)
def test_ip_from_configured_header(client, make_survey, ip_header, raw, stored):
    s = make_survey()
    rid = submit(client, s["id"], headers={ip_header: raw, "X-Real-IP": "10.0.0.1"})
    assert ip_of(rid) == stored


def test_header_name_case_insensitive(client, make_survey, ip_header):
    s = make_survey()
    assert ip_of(submit(client, s["id"], headers={"x-client-ip": "1.2.3.4"})) == "1.2.3.4"


def test_missing_header_falls_back_to_x_real_ip(client, make_survey, ip_header):
    s = make_survey()
    assert ip_of(submit(client, s["id"], headers={"X-Real-IP": "10.0.0.1"})) == "10.0.0.1"


def test_missing_header_falls_back_to_connection(client, make_survey, ip_header):
    s = make_survey()
    assert ip_of(submit(client, s["id"])) == "testclient"  # TestClient 的連線來源


@pytest.mark.parametrize("bad", ["", "   ", "not-an-ip", "1.2.3.4, 5.6.7.8", "999.1.1.1", "1.2.3", "<script>"])
def test_invalid_header_value_falls_back(client, make_survey, ip_header, bad):
    s = make_survey()
    assert ip_of(submit(client, s["id"], headers={ip_header: bad, "X-Real-IP": "10.0.0.1"})) == "10.0.0.1"


def test_header_ignored_when_not_configured(client, make_survey):
    get_settings().client_ip_header = ""
    s = make_survey()
    assert ip_of(submit(client, s["id"], headers={"X-Client-IP": "1.2.3.4", "X-Real-IP": "10.0.0.1"})) == "10.0.0.1"


def test_custom_header_name(client, make_survey):
    get_settings().client_ip_header = "CF-Connecting-IP"
    s = make_survey()
    rid = submit(client, s["id"], headers={"X-Client-IP": "9.9.9.9", "CF-Connecting-IP": "8.8.4.4"})
    assert ip_of(rid) == "8.8.4.4"


def test_overwrite_updates_ip(client, make_survey, ip_header):
    s = make_survey(response_policy="overwrite")
    first = submit(client, s["id"], headers={ip_header: "1.1.1.1"}, account="alice")
    second = submit(client, s["id"], headers={ip_header: "2001::0:1"}, account="alice")
    assert first == second and ip_of(second) == "2001::1"


def test_ip_shown_in_admin(admin_client, make_survey, ip_header):
    s = make_survey()
    submit(admin_client, s["id"], headers={ip_header: "198.51.100.23"})
    items = admin_client.get(f"/api/admin/surveys/{s['id']}/responses").json()["items"]
    assert items[0]["ip"] == "198.51.100.23"


def test_env_variable(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("CLIENT_IP_HEADER", "X-Forwarded-Client")
    assert Settings(_env_file=None).client_ip_header == "X-Forwarded-Client"
