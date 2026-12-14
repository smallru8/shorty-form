"""定期清除未被引用的圖片。"""

import asyncio
import os
import time
from datetime import datetime, timedelta

import pytest

from app import cli
from app.config import get_settings
from app.db import SessionLocal
from app.maintenance import (
    CLEANUP_JOB,
    claim_job,
    cleanup_orphan_images,
    cleanup_scheduler,
    referenced_image_ids,
    run_scheduled_cleanup,
)
from app.uploads import upload_root

from .conftest import xuanwu_survey
from .test_uploads import image_bytes, upload

DAY = 24 * 3600


@pytest.fixture(autouse=True)
def empty_upload_dir():
    root = upload_root()
    root.mkdir(parents=True, exist_ok=True)
    for p in root.iterdir():
        if p.is_file():
            p.unlink()
    yield


def age(name: str, seconds: float = 2 * DAY) -> None:
    t = time.time() - seconds
    os.utime(upload_root() / name, (t, t))


def new_image(client) -> str:
    r = upload(client, image_bytes())
    assert r.status_code == 201, r.text
    return r.json()["id"]


def survey_using(client, image_id, title="有圖片"):
    data = xuanwu_survey(title=title)
    data["sections"][0]["questions"][0]["settings"] = {"option_images": {"是": image_id}}
    r = client.post("/api/admin/surveys", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def cleanup(**kw):
    with SessionLocal() as db:
        return cleanup_orphan_images(db, **kw)


def exists(name):
    return (upload_root() / name).exists()


# ---------------------------------------------------------------- 清除規則


def test_deletes_only_old_unreferenced_images(admin_client):
    used, orphan, fresh = new_image(admin_client), new_image(admin_client), new_image(admin_client)
    survey_using(admin_client, used)
    age(used)
    age(orphan)  # fresh 保持剛上傳

    r = cleanup(grace_hours=24)
    assert r["deleted"] == [orphan] and r["freed_bytes"] > 0
    assert (r["kept"], r["recent"]) == (1, 1)
    assert exists(used) and not exists(orphan) and exists(fresh)
    # 被引用的圖片仍可讀取
    assert admin_client.get(f"/api/uploads/{used}").status_code == 200
    assert admin_client.get(f"/api/uploads/{orphan}").status_code == 404


def test_grace_period_protects_unsaved_uploads(admin_client):
    survey_using(admin_client, new_image(admin_client))
    pending = new_image(admin_client)
    age(pending, 23 * 3600)  # 23 小時前上傳、還沒存進問卷
    assert cleanup(grace_hours=24)["deleted"] == []
    age(pending, 25 * 3600)
    assert cleanup(grace_hours=24)["deleted"] == [pending]


def test_deleted_survey_images_are_cleaned_but_shared_copies_kept(admin_client):
    shared, only = new_image(admin_client), new_image(admin_client)
    a = survey_using(admin_client, shared, "甲")
    copy = admin_client.post(f"/api/admin/surveys/{a['id']}/duplicate").json()  # 複本共用 shared
    b = survey_using(admin_client, only, "乙")
    for n in (shared, only):
        age(n)

    admin_client.delete(f"/api/admin/surveys/{a['id']}")
    admin_client.delete(f"/api/admin/surveys/{b['id']}")
    r = cleanup()
    assert r["deleted"] == [only]
    assert exists(shared)  # 複本還在用

    admin_client.delete(f"/api/admin/surveys/{copy['id']}")
    survey_using(admin_client, new_image(admin_client), "丙")  # 保留至少一份問卷
    assert cleanup()["deleted"] == [shared]


def test_removing_option_image_from_survey(admin_client):
    img = new_image(admin_client)
    s = survey_using(admin_client, img)
    age(img)
    assert cleanup()["deleted"] == []
    admin_client.put(f"/api/admin/surveys/{s['id']}", json=xuanwu_survey())  # 編輯時移除圖片
    assert cleanup()["deleted"] == [img]


def test_question_images_count_as_reference(admin_client):
    a, b = new_image(admin_client), new_image(admin_client)
    data = xuanwu_survey(title="題目圖片")
    data["sections"][0]["questions"][3]["settings"] = {"images": [a, b]}
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 201, r.text
    age(a)
    age(b)
    with SessionLocal() as db:
        assert {a, b} <= referenced_image_ids(db)
    assert cleanup()["deleted"] == []
    # 移除其中一張
    data["sections"][0]["questions"][3]["settings"] = {"images": [b]}
    admin_client.put(f"/api/admin/surveys/{r.json()['id']}", json=data)
    assert cleanup()["deleted"] == [a]
    admin_client.put(f"/api/admin/surveys/{r.json()['id']}", json=xuanwu_survey(title="移除題目圖片"))
    assert cleanup()["deleted"] == [b]


def test_unknown_files_are_never_touched(admin_client):
    survey_using(admin_client, new_image(admin_client))
    root = upload_root()
    others = ["readme.txt", "0" * 32 + ".svg", "photo.png", ".hidden"]
    for name in others:
        (root / name).write_text("x")
        age(name)
    (root / "subdir").mkdir(exist_ok=True)
    leftover = f".{'a' * 32}.png.tmp"
    (root / leftover).write_bytes(b"partial")
    age(leftover)

    r = cleanup()
    assert r["deleted"] == [leftover]  # 只清掉殘留的上傳暫存檔
    assert all(exists(n) for n in others) and (root / "subdir").is_dir()
    (root / "subdir").rmdir()


def test_dry_run(admin_client):
    survey_using(admin_client, new_image(admin_client))
    orphan = new_image(admin_client)
    age(orphan)
    r = cleanup(dry_run=True)
    assert r["deleted"] == [orphan] and r["dry_run"] is True
    assert exists(orphan)


def test_skips_when_database_has_no_surveys(admin_client):
    orphan = new_image(admin_client)
    age(orphan)
    r = cleanup()
    assert r["skipped"] and r["deleted"] == []
    assert exists(orphan)


def test_referenced_image_ids_ignores_bad_settings(admin_client):
    img = new_image(admin_client)
    survey_using(admin_client, img)
    with SessionLocal() as db:
        assert referenced_image_ids(db) == {img}


# ---------------------------------------------------------------- 排程


def test_claim_job_once_per_interval():
    now = datetime(2030, 1, 1, 3, 0)
    day = timedelta(hours=24)
    with SessionLocal() as a, SessionLocal() as b:
        assert claim_job(a, "t", day, now) is True
        # 其他 worker / 容器在同一週期內搶不到
        assert claim_job(b, "t", day, now + timedelta(minutes=1)) is False
        assert claim_job(a, "t", day, now + timedelta(hours=23)) is False
        assert claim_job(b, "t", day, now + day) is True
        assert claim_job(a, "t", day, now + day) is False


def test_run_scheduled_cleanup(admin_client):
    survey_using(admin_client, new_image(admin_client))
    orphan = new_image(admin_client)
    age(orphan)
    first = run_scheduled_cleanup()
    assert first is not None and first["deleted"] == [orphan]
    # 剛執行過，未到期
    assert run_scheduled_cleanup() is None
    with SessionLocal() as db:
        from app.models import JobRun

        job = db.get(JobRun, CLEANUP_JOB)
        job.last_run_at -= timedelta(hours=25)
        db.commit()
    assert run_scheduled_cleanup() is not None


def test_scheduler_disabled_when_interval_zero():
    s = get_settings()
    saved = s.upload_cleanup_interval_hours
    try:
        s.upload_cleanup_interval_hours = 0
        asyncio.run(asyncio.wait_for(cleanup_scheduler(), timeout=1))  # 立即結束，不會等待
    finally:
        s.upload_cleanup_interval_hours = saved


def test_cli_cleanup_uploads(admin_client, capsys):
    survey_using(admin_client, new_image(admin_client))
    orphan = new_image(admin_client)
    age(orphan)
    assert cli.main(["cleanup-uploads", "--dry-run"]) == 0
    assert f"[dry-run] {orphan}" in capsys.readouterr().out
    assert exists(orphan)
    assert cli.main(["cleanup-uploads"]) == 0
    assert "已刪除 1 個" in capsys.readouterr().out
    assert not exists(orphan)
