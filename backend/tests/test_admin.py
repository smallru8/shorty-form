"""後台 API：登入、權限、問卷 CRUD、回覆查詢、統計、匯出。"""

import csv
import io

from openpyxl import load_workbook

from .conftest import ADMIN, xuanwu_survey


def submit(client, sid, answers, account=None, others=None):
    url = f"/api/public/surveys/{sid}/responses" + (f"?account={account}" if account else "")
    r = client.post(url, json={"answers": answers, "others": others or {}})
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- 驗證


def test_admin_requires_login(client):
    assert client.get("/api/admin/surveys").status_code == 401
    assert client.get("/api/admin/surveys", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.post("/api/admin/surveys", json=xuanwu_survey()).status_code == 401


def test_login_wrong_password(admin_client):
    r = admin_client.post("/api/admin/login", json={"username": ADMIN[0], "password": "wrong"})
    assert r.status_code == 401


def test_me_and_change_password(admin_client):
    assert admin_client.get("/api/admin/me").json()["username"] == ADMIN[0]
    bad = admin_client.post("/api/admin/me/password", json={"old_password": "x", "new_password": "newpass123"})
    assert bad.status_code == 400
    ok = admin_client.post("/api/admin/me/password", json={"old_password": ADMIN[1], "new_password": "newpass123"})
    assert ok.status_code == 200
    r = admin_client.post("/api/admin/login", json={"username": ADMIN[0], "password": "newpass123"})
    assert r.status_code == 200


# ---------------------------------------------------------------- 問卷


def test_create_and_get(admin_client, make_survey):
    s = make_survey()
    assert s["id"] and s["status"] == "published"
    got = admin_client.get(f"/api/admin/surveys/{s['id']}").json()
    assert got["sections"][0]["questions"][1]["visible_if"]["conditions"][0]["value"] == "是"
    assert got["response_count"] == 0


def test_list_with_counts_and_search(admin_client, make_survey):
    a = make_survey(title="甲問卷")
    make_survey(title="乙問卷")
    submit(admin_client, a["id"], {"q1": "否"})
    items = admin_client.get("/api/admin/surveys").json()
    assert {i["title"]: i["response_count"] for i in items} == {"甲問卷": 1, "乙問卷": 0}
    assert [i["title"] for i in admin_client.get("/api/admin/surveys?q=甲").json()] == ["甲問卷"]


def test_update_reorder_move_and_delete_questions(admin_client, make_survey):
    s = make_survey()
    data = xuanwu_survey()
    q1, q2, q3, q4 = data["sections"][0]["questions"]
    data["sections"] = [
        {"key": "s1", "title": "第一頁", "questions": [q1, q3]},
        {"key": "s2", "title": "第二頁", "description": "說明", "questions": [q2]},
    ]
    r = admin_client.put(f"/api/admin/surveys/{s['id']}", json=data)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [sec["key"] for sec in body["sections"]] == ["s1", "s2"]
    assert [q["key"] for q in body["sections"][0]["questions"]] == ["q1", "q3"]
    assert [q["key"] for q in body["sections"][1]["questions"]] == ["q2"]

    # 再改回單一區段並調整順序
    data["sections"] = [{"key": "s2", "title": "唯一", "questions": [q1, q2]}]
    body = admin_client.put(f"/api/admin/surveys/{s['id']}", json=data).json()
    assert [sec["key"] for sec in body["sections"]] == ["s2"]
    assert [q["key"] for q in body["sections"][0]["questions"]] == ["q1", "q2"]


def test_add_question_to_existing_section_is_persisted(admin_client):
    """新增問卷後在既有區段加題並儲存，題目要真的寫入資料庫（重新讀取仍在）。"""
    created = admin_client.post(
        "/api/admin/surveys", json={"title": "新問卷", "sections": [{"key": "s1", "title": "", "questions": []}]}
    )
    assert created.status_code == 201, created.text
    sid = created.json()["id"]
    new_q = {"key": "qa", "type": "radio", "title": "新題目", "options": ["甲", "乙"]}
    data = {"title": "新問卷", "sections": [{"key": "s1", "title": "", "questions": [new_q]}]}

    r = admin_client.put(f"/api/admin/surveys/{sid}", json=data)
    assert r.status_code == 200, r.text
    assert [q["key"] for q in r.json()["sections"][0]["questions"]] == ["qa"]
    got = admin_client.get(f"/api/admin/surveys/{sid}").json()
    assert [q["title"] for q in got["sections"][0]["questions"]] == ["新題目"]

    # 在已有題目的區段再加一題
    data["sections"][0]["questions"].append({"key": "qb", "type": "short_text", "title": "第二題"})
    admin_client.put(f"/api/admin/surveys/{sid}", json=data)
    got = admin_client.get(f"/api/admin/surveys/{sid}").json()
    assert [q["key"] for q in got["sections"][0]["questions"]] == ["qa", "qb"]


def test_edit_keeps_existing_answers(admin_client, make_survey):
    s = make_survey()
    submit(admin_client, s["id"], {"q1": "是", "q2": 4, "q3": ["A"]})
    data = xuanwu_survey(title="改名")
    data["sections"][0]["questions"][0]["title"] = "新的題目文字"
    admin_client.put(f"/api/admin/surveys/{s['id']}", json=data)
    items = admin_client.get(f"/api/admin/surveys/{s['id']}/responses").json()["items"]
    assert items[0]["answers"]["q2"] == 4


def test_invalid_definition_rejected(admin_client):
    data = xuanwu_survey()
    data["sections"][0]["questions"][0]["visible_if"] = {
        "logic": "and", "conditions": [{"question": "q4", "operator": "answered"}]
    }
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "invalid_definition"


def test_invalid_time_range(admin_client):
    r = admin_client.post(
        "/api/admin/surveys",
        json=xuanwu_survey(start_at="2030-01-02T00:00:00Z", end_at="2030-01-01T00:00:00Z"),
    )
    assert r.status_code == 422


def test_invalid_question_type_rejected(admin_client):
    data = xuanwu_survey()
    data["sections"][0]["questions"][0]["type"] = "rating"
    assert admin_client.post("/api/admin/surveys", json=data).status_code == 422


def test_status_change(admin_client, make_survey):
    s = make_survey(status="draft")
    assert admin_client.get(f"/api/public/surveys/{s['id']}").status_code == 404
    r = admin_client.patch(f"/api/admin/surveys/{s['id']}/status", json={"status": "published"})
    assert r.json()["status"] == "published"
    assert admin_client.get(f"/api/public/surveys/{s['id']}").status_code == 200


def test_duplicate(admin_client, make_survey):
    s = make_survey()
    r = admin_client.post(f"/api/admin/surveys/{s['id']}/duplicate")
    assert r.status_code == 201
    copy = r.json()
    assert copy["id"] != s["id"] and copy["status"] == "draft" and copy["title"].endswith("（複本）")
    assert len(copy["sections"][0]["questions"]) == 4


def test_delete_survey_cascades(admin_client, make_survey):
    s = make_survey()
    submit(admin_client, s["id"], {"q1": "否"})
    assert admin_client.delete(f"/api/admin/surveys/{s['id']}").status_code == 204
    assert admin_client.get(f"/api/admin/surveys/{s['id']}").status_code == 404


# ---------------------------------------------------------------- 回覆


def test_responses_filter_by_account_and_paging(admin_client, make_survey):
    s = make_survey()
    for acc in ["alice", "bob", "alice2", None]:
        submit(admin_client, s["id"], {"q1": "否"}, account=acc)
    base = f"/api/admin/surveys/{s['id']}/responses"
    assert admin_client.get(base).json()["total"] == 4
    filtered = admin_client.get(f"{base}?account=alice").json()
    assert filtered["total"] == 2
    assert {i["account"] for i in filtered["items"]} == {"alice", "alice2"}
    page = admin_client.get(f"{base}?page=2&page_size=3").json()
    assert len(page["items"]) == 1


def test_response_detail_and_delete(admin_client, make_survey):
    s = make_survey()
    rid = submit(admin_client, s["id"], {"q1": "否"}, account="zed")["id"]
    base = f"/api/admin/surveys/{s['id']}/responses/{rid}"
    assert admin_client.get(base).json()["account"] == "zed"
    other = make_survey()
    assert admin_client.get(f"/api/admin/surveys/{other['id']}/responses/{rid}").status_code == 404
    assert admin_client.delete(base).status_code == 204
    assert admin_client.get(base).status_code == 404


def test_stats(admin_client, make_survey):
    s = make_survey()
    submit(admin_client, s["id"], {"q1": "是", "q2": 5, "q3": ["A", "__other__"]}, others={"q3": "X"})
    submit(admin_client, s["id"], {"q1": "是", "q2": 3, "q3": ["A"]})
    submit(admin_client, s["id"], {"q1": "否"})
    st = admin_client.get(f"/api/admin/surveys/{s['id']}/stats").json()
    assert st["total"] == 3
    by_key = {q["key"]: q for q in st["questions"]}
    assert {o["label"]: o["count"] for o in by_key["q1"]["options"]} == {"是": 2, "否": 1}
    assert by_key["q2"]["average"] == 4
    assert {o["label"]: o["count"] for o in by_key["q3"]["options"]} == {"A": 2, "B": 0, "C": 0, "其他": 1}
    assert by_key["q3"]["other_texts"] == ["X"]


def test_export_csv_and_xlsx(admin_client, make_survey):
    s = make_survey()
    r = admin_client.post(
        f"/api/public/surveys/{s['id']}/responses?account=alice",
        json={"answers": {"q1": "是", "q2": 5, "q3": ["A", "__other__"], "q4": "=HYPERLINK()"}, "others": {"q3": "自訂"}},
        headers={"X-Real-IP": "203.0.113.9"},
    )
    assert r.status_code == 201
    submit(admin_client, s["id"], {"q1": "否"}, account="bob")  # 沒有 X-Real-IP → 連線來源

    r = admin_client.get(f"/api/admin/surveys/{s['id']}/export?format=csv")
    assert r.status_code == 200
    text = r.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][:5] == ["回覆編號", "帳號", "IP", "填寫時間(UTC)", "更新時間(UTC)"]
    assert rows[0][5] == "你用過Discord嗎？"
    assert rows[1][1:3] == ["alice", "203.0.113.9"]
    assert rows[1][7] == "A, 其他：自訂"
    assert rows[1][8] == "'=HYPERLINK()"  # 防公式注入
    assert rows[2][1:3] == ["bob", "testclient"]

    r = admin_client.get(f"/api/admin/surveys/{s['id']}/export?format=xlsx")
    ws = load_workbook(io.BytesIO(r.content)).active
    assert [ws.cell(1, c).value for c in (2, 3)] == ["帳號", "IP"]
    assert [ws.cell(2, c).value for c in (2, 3)] == ["alice", "203.0.113.9"]
    assert admin_client.get(f"/api/admin/surveys/{s['id']}/export?format=pdf").status_code == 422


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_invalid_definition_errors_point_to_question(admin_client):
    data = xuanwu_survey()
    data["sections"][0]["questions"][2]["title"] = "  "  # 第 1 區段第 3 題
    data["sections"][0]["questions"][2]["options"] = ["A", "A"]
    data["sections"].append({"key": "s2", "title": "第二頁", "questions": [
        {"key": "z1", "type": "radio", "title": "ok", "options": []},
    ], "visible_if": {"conditions": [{"question": "nope", "operator": "answered"}]}})
    data["start_at"], data["end_at"] = "2030-01-02T00:00:00Z", "2030-01-01T00:00:00Z"
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["message"] == "問卷設定有誤"
    items = detail["items"]
    assert detail["errors"] == [i["message"] for i in items]
    by = {(i["section_index"], i["question_index"], i["detail"]) for i in items}
    assert (0, 2, "標題不可空白") in by
    assert (0, 2, "選項不可重複") in by
    assert (1, 0, "選項不可空白") in by
    assert (1, None, "條件只能引用前面的題目（nope）") in by
    q3 = next(i for i in items if i["detail"] == "標題不可空白")
    assert q3["question"] == "q3" and q3["section"] == "s1"
    assert q3["message"] == "第 1 區段第 3 題：標題不可空白"
    time_err = next(i for i in items if i.get("field") == "end_at")
    assert time_err["section_index"] is None and time_err["question_index"] is None


# ---------------------------------------------------------------- 段落（純顯示）


def statement_survey():
    data = xuanwu_survey(title="含段落")
    qs = data["sections"][0]["questions"]
    qs.insert(0, {"key": "intro", "type": "statement", "title": "", "description": "第一行\n第二行",
                  "required": True, "options": ["殘留"], "settings": {"images": ["a" * 32 + ".png"], "has_other": True}})
    return data


def test_statement_saved_without_title_and_normalized(admin_client):
    r = admin_client.post("/api/admin/surveys", json=statement_survey())
    assert r.status_code == 201, r.text
    intro = r.json()["sections"][0]["questions"][0]
    assert intro["type"] == "statement" and intro["title"] == ""
    assert intro["description"] == "第一行\n第二行"
    assert intro["required"] is False and intro["options"] == []
    assert intro["settings"] == {"images": ["a" * 32 + ".png"]}


def test_statement_cannot_be_condition_source(admin_client):
    data = statement_survey()
    data["sections"][0]["questions"][1]["visible_if"] = {"conditions": [{"question": "intro", "operator": "answered"}]}
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 422
    assert any("條件不能引用「段落」" in e for e in r.json()["detail"]["errors"])


def test_statement_ignored_in_submit_stats_and_export(admin_client):
    s = admin_client.post("/api/admin/surveys", json=statement_survey()).json()
    r = admin_client.post(f"/api/public/surveys/{s['id']}/responses",
                          json={"answers": {"intro": "偷塞", "q1": "否", "q5": "還沒空"}})
    assert r.status_code == 201, r.text
    items = admin_client.get(f"/api/admin/surveys/{s['id']}/responses").json()["items"]
    assert "intro" not in items[0]["answers"]
    stats = admin_client.get(f"/api/admin/surveys/{s['id']}/stats").json()
    assert "intro" not in [q["key"] for q in stats["questions"]]
    csv_text = admin_client.get(f"/api/admin/surveys/{s['id']}/export?format=csv").content.decode("utf-8-sig")
    header = csv_text.splitlines()[0]
    assert "你用過Discord嗎？" in header and ",," not in header  # 沒有空白標題的段落欄位
