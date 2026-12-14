"""帳號帶入：?account= 與 HTTP header。"""

from app.config import get_settings
from app.db import SessionLocal
from app.models import Response


def account_of(response_id):
    db = SessionLocal()
    try:
        return db.get(Response, response_id).account
    finally:
        db.close()


def submit(client, sid, *, query=None, headers=None):
    url = f"/api/public/surveys/{sid}/responses" + (f"?account={query}" if query is not None else "")
    return client.post(url, json={"answers": {"q1": "否"}}, headers=headers or {})


def test_account_from_query(client, make_survey):
    s = make_survey()
    r = submit(client, s["id"], query="alice")
    assert r.status_code == 201 and r.json()["account"] == "alice"
    assert account_of(r.json()["id"]) == "alice"


def test_account_from_header(client, make_survey):
    s = make_survey()
    r = submit(client, s["id"], headers={"X-Account": "bob"})
    assert account_of(r.json()["id"]) == "bob"


def test_header_has_priority_by_default(client, make_survey):
    s = make_survey()
    r = submit(client, s["id"], query="from-query", headers={"X-Account": "from-header"})
    assert account_of(r.json()["id"]) == "from-header"
    info = client.get(f"/api/public/surveys/{s['id']}?account=from-query", headers={"X-Account": "from-header"})
    assert info.json()["account"] == "from-header"


def test_query_priority_configurable(client, make_survey):
    get_settings().account_priority = "query"
    s = make_survey()
    r = submit(client, s["id"], query="from-query", headers={"X-Account": "from-header"})
    assert account_of(r.json()["id"]) == "from-query"
    # query 為空時退回 header
    r = submit(client, s["id"], query="", headers={"X-Account": "from-header"})
    assert account_of(r.json()["id"]) == "from-header"


def test_header_name_configurable(client, make_survey):
    get_settings().account_header = "X-Remote-User"
    s = make_survey()
    r = submit(client, s["id"], headers={"X-Remote-User": "carol", "X-Account": "ignored"})
    assert account_of(r.json()["id"]) == "carol"


def test_account_trimmed_and_blank_is_none(client, make_survey):
    s = make_survey()
    assert account_of(submit(client, s["id"], query="%20dave%20").json()["id"]) == "dave"
    assert account_of(submit(client, s["id"], query="%20%20").json()["id"]) is None


def test_unicode_account(client, make_survey):
    s = make_survey()
    r = submit(client, s["id"], query="%E7%8E%8B%E5%B0%8F%E6%98%8E")
    assert account_of(r.json()["id"]) == "王小明"
    r = client.post(
        f"/api/public/surveys/{s['id']}/responses",
        json={"answers": {"q1": "否"}},
        headers=[("X-Account", "陳大文".encode("utf-8"))],
    )
    assert account_of(r.json()["id"]) == "陳大文"


def test_account_too_long(client, make_survey):
    s = make_survey()
    r = submit(client, s["id"], query="x" * 256)
    assert r.status_code == 422


def test_require_account(client, make_survey):
    s = make_survey(require_account=True)
    r = client.get(f"/api/public/surveys/{s['id']}")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "account_required"
    assert submit(client, s["id"]).status_code == 403
    assert client.get(f"/api/public/surveys/{s['id']}", headers={"X-Account": "eve"}).status_code == 200
    assert submit(client, s["id"], query="eve").status_code == 201


# ---------------------------------------------------------------- 僅接受登入帳號填寫


def test_require_login_rejects_without_header(client, make_survey):
    s = make_survey(require_login=True)
    assert s["require_login"] is True and s["require_account"] is True  # 勾選後一定需要帳號
    for kwargs in ({}, {"query": "mallory"}, {"query": "mallory", "headers": {"X-Account": "  "}}):
        r = submit(client, s["id"], **kwargs)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "login_required", kwargs
    r = client.get(f"/api/public/surveys/{s['id']}?account=mallory")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "login_required"


def test_require_login_uses_header_and_ignores_query(client, make_survey):
    s = make_survey(require_login=True)
    r = submit(client, s["id"], query="mallory", headers={"X-Account": "alice"})
    assert r.status_code == 201 and account_of(r.json()["id"]) == "alice"
    info = client.get(f"/api/public/surveys/{s['id']}?account=mallory", headers={"X-Account": "alice"}).json()
    assert info["account"] == "alice" and info["require_login"] is True


def test_require_login_ignores_query_even_when_query_has_priority(client, make_survey):
    get_settings().account_priority = "query"
    s = make_survey(require_login=True)
    r = submit(client, s["id"], query="mallory", headers={"X-Account": "alice"})
    assert account_of(r.json()["id"]) == "alice"


def test_require_login_follows_account_header_setting(client, make_survey):
    get_settings().account_header = "X-Employee-Id"
    s = make_survey(require_login=True)
    assert submit(client, s["id"], headers={"X-Account": "alice"}).status_code == 403
    r = submit(client, s["id"], headers={"X-Employee-Id": "E001"})
    assert account_of(r.json()["id"]) == "E001"


def test_require_login_off_keeps_query(client, make_survey):
    s = make_survey(require_login=False)
    assert account_of(submit(client, s["id"], query="bob").json()["id"]) == "bob"


def test_require_login_persisted_and_duplicated(admin_client, make_survey):
    s = make_survey(require_login=True)
    assert admin_client.get(f"/api/admin/surveys/{s['id']}").json()["require_login"] is True
    copy = admin_client.post(f"/api/admin/surveys/{s['id']}/duplicate").json()
    assert copy["require_login"] is True
    listed = {i["id"]: i for i in admin_client.get("/api/admin/surveys").json()}
    assert listed[s["id"]]["require_login"] is True
