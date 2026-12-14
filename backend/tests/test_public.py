"""前台填寫 API：條件邏輯、必填、開放狀態、填寫政策。"""

from datetime import datetime, timedelta, timezone

from app.db import SessionLocal
from app.models import Response


def stored(response_id):
    db = SessionLocal()
    try:
        return db.get(Response, response_id)
    finally:
        db.close()


def test_get_published_survey(client, make_survey):
    s = make_survey()
    r = client.get(f"/api/public/surveys/{s['id']}")
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Discord使用調查"
    assert [q["key"] for q in body["sections"][0]["questions"]] == ["q1", "q2", "q3", "q4"]
    assert body["account"] is None
    assert "status" not in body  # 不洩漏後台欄位


def test_xuanwu_yes_requires_followups(client, make_survey):
    s = make_survey()
    r = client.post(f"/api/public/surveys/{s['id']}/responses", json={"answers": {"q1": "是"}})
    assert r.status_code == 422
    assert set(r.json()["detail"]["errors"]) == {"q2", "q3"}


def test_xuanwu_yes_full(client, make_survey):
    s = make_survey()
    r = client.post(
        f"/api/public/surveys/{s['id']}/responses",
        json={"answers": {"q1": "是", "q2": 5, "q3": ["A", "__other__"], "q4": "讚"}, "others": {"q3": "自訂"}},
    )
    assert r.status_code == 201, r.text
    saved = stored(r.json()["id"])
    assert saved.answers == {"q1": "是", "q2": 5, "q3": ["A", "__other__"], "q4": "讚"}
    assert saved.others == {"q3": "自訂"}


def test_xuanwu_no_skips_hidden_required_and_drops_hidden_answers(client, make_survey):
    s = make_survey()
    r = client.post(
        f"/api/public/surveys/{s['id']}/responses",
        json={"answers": {"q1": "否", "q2": 3, "q3": ["A"], "q4": "不該存"}},
    )
    assert r.status_code == 201, r.text
    assert stored(r.json()["id"]).answers == {"q1": "否"}


def test_draft_survey_not_visible(client, make_survey):
    s = make_survey(status="draft")
    assert client.get(f"/api/public/surveys/{s['id']}").status_code == 404
    r = client.post(f"/api/public/surveys/{s['id']}/responses", json={"answers": {"q1": "否"}})
    assert r.status_code == 404


def test_closed_survey(client, make_survey):
    s = make_survey(status="closed")
    r = client.get(f"/api/public/surveys/{s['id']}")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "closed"


def test_time_window(client, make_survey):
    now = datetime.now(timezone.utc)
    future = make_survey(start_at=(now + timedelta(days=1)).isoformat())
    r = client.get(f"/api/public/surveys/{future['id']}")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_started"

    past = make_survey(start_at=(now - timedelta(days=2)).isoformat(), end_at=(now - timedelta(days=1)).isoformat())
    r = client.post(f"/api/public/surveys/{past['id']}/responses", json={"answers": {"q1": "否"}})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "ended"

    open_ = make_survey(start_at=(now - timedelta(days=1)).isoformat(), end_at=(now + timedelta(days=1)).isoformat())
    assert client.get(f"/api/public/surveys/{open_['id']}").status_code == 200


def test_unknown_survey(client):
    assert client.get("/api/public/surveys/99999").status_code == 404


def test_policy_once(client, make_survey):
    s = make_survey(response_policy="once")
    url = f"/api/public/surveys/{s['id']}/responses?account=alice"
    assert client.post(url, json={"answers": {"q1": "否"}}).status_code == 201
    r = client.post(url, json={"answers": {"q1": "否"}})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_submitted"
    # 其他帳號不受影響
    other = client.post(f"/api/public/surveys/{s['id']}/responses?account=bob", json={"answers": {"q1": "否"}})
    assert other.status_code == 201
    info = client.get(f"/api/public/surveys/{s['id']}?account=alice").json()
    assert info["already_submitted"] is True
    assert "previous" not in info


def test_policy_overwrite(client, make_survey):
    s = make_survey(response_policy="overwrite")
    url = f"/api/public/surveys/{s['id']}/responses?account=alice"
    first = client.post(url, json={"answers": {"q1": "否"}}).json()
    assert first["updated"] is False
    second = client.post(url, json={"answers": {"q1": "是", "q2": 2, "q3": ["B"]}}).json()
    assert second["updated"] is True and second["id"] == first["id"]
    assert stored(first["id"]).answers == {"q1": "是", "q2": 2, "q3": ["B"]}
    info = client.get(f"/api/public/surveys/{s['id']}?account=alice").json()
    assert info["already_submitted"] is True


def test_public_api_never_returns_previous_answers(client, make_survey):
    """安全回歸：帳號未經驗證，前台 API 不可回傳任何人先前的答案。"""
    secret = "只有 alice 知道的內容"
    for policy in ("multiple", "once", "overwrite"):
        s = make_survey(response_policy=policy)
        client.post(
            f"/api/public/surveys/{s['id']}/responses?account=alice",
            json={"answers": {"q1": "是", "q2": 3, "q3": ["__other__"], "q4": secret}, "others": {"q3": secret}},
        )
        for kwargs in ({"params": {"account": "alice"}}, {"headers": {"X-Account": "alice"}}):
            r = client.get(f"/api/public/surveys/{s['id']}", **kwargs)
            assert r.status_code == 200
            assert secret not in r.text
            assert "previous" not in r.json() and "answers" not in r.json()


def test_policy_multiple(client, make_survey):
    s = make_survey()
    url = f"/api/public/surveys/{s['id']}/responses?account=alice"
    a = client.post(url, json={"answers": {"q1": "否"}}).json()
    b = client.post(url, json={"answers": {"q1": "否"}}).json()
    assert a["id"] != b["id"]


def test_submit_message(client, make_survey):
    s = make_survey(submit_message="收到囉")
    r = client.post(f"/api/public/surveys/{s['id']}/responses", json={"answers": {"q1": "否"}})
    assert r.json()["message"] == "收到囉"
    # 未自訂時回傳空字串，由前台依語言顯示預設訊息
    plain = make_survey()
    r = client.post(f"/api/public/surveys/{plain['id']}/responses", json={"answers": {"q1": "否"}})
    assert r.json()["message"] == ""


def test_records_ip_and_user_agent(client, make_survey):
    s = make_survey()
    r = client.post(
        f"/api/public/surveys/{s['id']}/responses",
        json={"answers": {"q1": "否"}},
        headers={"User-Agent": "pytest-agent", "X-Real-IP": "1.2.3.4"},
    )
    saved = stored(r.json()["id"])
    assert saved.user_agent == "pytest-agent" and saved.ip == "1.2.3.4"


def test_site_config_title(client):
    from app.config import get_settings

    s = get_settings()
    saved = s.site_title
    try:
        s.site_title = ""
        assert client.get("/api/public/site").json() == {"title": ""}
        s.site_title = "  Discord滿意度調查  "
        assert client.get("/api/public/site").json() == {"title": "Discord滿意度調查"}
    finally:
        s.site_title = saved


def test_exclusive_option_cannot_combine_with_others(client, make_survey):
    sections = [{"key": "s1", "title": "", "questions": [
        {"key": "q1", "type": "checkbox", "title": "用過哪些功能", "required": True,
         "options": ["報表", "排程", "以上功能我都沒有印象"],
         "settings": {"has_other": True, "min_select": 2, "exclusive_options": ["以上功能我都沒有印象"]}},
    ]}]
    s = make_survey(sections=sections)
    url = f"/api/public/surveys/{s['id']}/responses"
    pub = client.get(f"/api/public/surveys/{s['id']}").json()
    assert pub["sections"][0]["questions"][0]["settings"]["exclusive_options"] == ["以上功能我都沒有印象"]

    r = client.post(url, json={"answers": {"q1": ["報表", "以上功能我都沒有印象"]}})
    assert r.status_code == 422
    assert "不能與其他選項同時選擇" in r.json()["detail"]["errors"]["q1"]
    r = client.post(url, json={"answers": {"q1": ["以上功能我都沒有印象", "__other__"]}, "others": {"q1": "x"}})
    assert r.status_code == 422

    # 單獨選互斥選項：不受「至少選 2 項」限制
    r = client.post(url, json={"answers": {"q1": ["以上功能我都沒有印象"]}})
    assert r.status_code == 201, r.text
    assert stored(r.json()["id"]).answers == {"q1": ["以上功能我都沒有印象"]}


def test_carry_from_only_asks_selected_features(client, make_survey):
    features = ["匯入", "匯出", "存檔", "刪除"]
    sections = [{"key": "s1", "title": "", "questions": [
        {"key": "used", "type": "checkbox", "title": "請問您使用過以下哪些功能", "required": True, "options": features},
        {"key": "rating", "type": "grid_radio", "title": "對這些功能的滿意度", "required": True,
         "settings": {"carry_from": "used", "rows": features, "columns": ["1", "2", "3", "4", "5"]}},
        {"key": "keep", "type": "grid_radio", "title": "是否需要保留這些功能", "required": True,
         "settings": {"carry_from": "used", "rows": features, "columns": ["是", "否"]}},
    ]}]
    s = make_survey(sections=sections)
    url = f"/api/public/surveys/{s['id']}/responses"

    # 只需回答選了的「匯入」、「刪除」
    r = client.post(url, json={"answers": {"used": ["匯入", "刪除"], "rating": {"匯入": "5"}, "keep": {"匯入": "是", "刪除": "否"}}})
    assert r.status_code == 422
    assert set(r.json()["detail"]["errors"]) == {"rating"}

    r = client.post(url, json={"answers": {
        "used": ["匯入", "刪除"],
        "rating": {"匯入": "5", "刪除": "2", "匯出": "1"},  # 沒選的「匯出」不保存
        "keep": {"匯入": "是", "刪除": "否"},
    }})
    assert r.status_code == 201, r.text
    assert stored(r.json()["id"]).answers == {
        "used": ["匯入", "刪除"], "rating": {"匯入": "5", "刪除": "2"}, "keep": {"匯入": "是", "刪除": "否"},
    }


def test_carry_from_must_reference_earlier_choice(admin_client):
    from tests.conftest import xuanwu_survey

    data = xuanwu_survey(sections=[{"key": "s1", "title": "", "questions": [
        {"key": "rating", "type": "grid_radio", "title": "滿意度",
         "settings": {"carry_from": "used", "rows": ["匯入"], "columns": ["1"]}},
        {"key": "used", "type": "checkbox", "title": "用過", "options": ["匯入"]},
    ]}])
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 422
    assert any("帶入選項只能引用前面的題目" in m for m in r.json()["detail"]["errors"])
