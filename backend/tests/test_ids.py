"""問卷對外識別碼 UUIDv7：格式、不可用整數 id 存取。"""

import uuid

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.ids import is_uuid7, new_uuid7
from app.models import Survey


def test_uuid7_format_and_time_order():
    ids = [new_uuid7(1_700_000_000_000 + i) for i in range(50)]
    for v in ids:
        u = uuid.UUID(v)
        assert u.version == 7 and u.variant == uuid.RFC_4122 and is_uuid7(v)
        assert v == str(u)  # 小寫、含連字號的標準格式
    assert ids == sorted(ids)  # 依時間排序
    assert int(ids[0].replace("-", "")[:12], 16) == 1_700_000_000_000


def test_uuid7_random_part_is_unique():
    same_ms = {new_uuid7(1_700_000_000_000) for _ in range(2000)}
    assert len(same_ms) == 2000


@pytest.mark.parametrize(
    "value",
    ["", "1", "123e4567-e89b-12d3-a456-426614174000", "019B7CA9-8C88-7827-8D7D-03A5E4547DE1", "x" * 36, None],
)
def test_is_uuid7_rejects(value):
    assert not is_uuid7(value)


def test_survey_id_is_uuid7_and_integer_id_never_works(admin_client, make_survey):
    s = make_survey()
    assert is_uuid7(s["id"])
    with SessionLocal() as db:
        pk = db.scalar(select(Survey.id).where(Survey.public_id == s["id"]))
    assert isinstance(pk, int)

    # 以 UUID 可以存取
    assert admin_client.get(f"/api/public/surveys/{s['id']}").status_code == 200
    assert admin_client.get(f"/api/admin/surveys/{s['id']}").status_code == 200
    # 以內部整數 id 一律 404（前台、後台都一樣）
    for url in (
        f"/api/public/surveys/{pk}",
        f"/api/admin/surveys/{pk}",
        f"/api/admin/surveys/{pk}/responses",
        f"/api/admin/surveys/{pk}/stats",
        f"/api/admin/surveys/{pk}/export",
    ):
        assert admin_client.get(url).status_code == 404, url
    assert admin_client.post(f"/api/public/surveys/{pk}/responses", json={"answers": {"q1": "否"}}).status_code == 404
    # 格式正確但不存在
    assert admin_client.get(f"/api/public/surveys/{new_uuid7()}").status_code == 404
    # 大寫或其他版本的 UUID 不接受
    assert admin_client.get(f"/api/public/surveys/{s['id'].upper()}").status_code == 404


def test_api_responses_never_expose_internal_id(admin_client, make_survey):
    s = make_survey()
    with SessionLocal() as db:
        pk = db.scalar(select(Survey.id).where(Survey.public_id == s["id"]))
    r = admin_client.post(f"/api/public/surveys/{s['id']}/responses", json={"answers": {"q1": "否"}})
    assert r.status_code == 201
    bodies = [
        admin_client.get(f"/api/public/surveys/{s['id']}").json(),
        admin_client.get(f"/api/admin/surveys/{s['id']}").json(),
        admin_client.get("/api/admin/surveys").json()[0],
        admin_client.get(f"/api/admin/surveys/{s['id']}/responses").json()["items"][0],
    ]
    for body in bodies:
        assert "survey_id" not in body
    for body in bodies[:3]:  # 問卷資料的 id 都是 UUID，不是內部整數
        assert body["id"] != pk and is_uuid7(body["id"])
    assert bodies[0]["id"] == bodies[1]["id"] == bodies[2]["id"] == s["id"]


def test_duplicate_gets_new_uuid(admin_client, make_survey):
    s = make_survey()
    copy = admin_client.post(f"/api/admin/surveys/{s['id']}/duplicate").json()
    assert is_uuid7(copy["id"]) and copy["id"] != s["id"]
