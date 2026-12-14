"""定期維護：清除未被引用的上傳圖片。

- 服務自己排程（lifespan 啟動背景工作），不需要 cron / systemd timer，Docker 與 systemd 部署行為一致
- 每個 worker 都會定期檢查，但以 job_runs 表的原子更新搶執行權，同一週期只有一個 worker（或容器）執行
- 只刪除：檔名符合系統格式、沒有任何問卷引用、且上傳超過寬限時間的圖片；以及殘留的上傳暫存檔
- 資料庫裡沒有任何問卷時不執行（避免連錯資料庫時把圖片全部刪掉）
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal
from .logic import IMAGE_ID_RE
from .models import JobRun, Question, Survey, utcnow
from .uploads import upload_root

log = logging.getLogger("survey")

CLEANUP_JOB = "cleanup_uploads"
STARTUP_DELAY_SECONDS = 300  # 啟動後先等 5 分鐘，避免影響啟動與部署
MAX_CHECK_SECONDS = 3600  # 最多每小時檢查一次是否到期


def referenced_image_ids(db: Session) -> set[str]:
    ids: set[str] = set()
    for settings in db.scalars(select(Question.settings)):
        if not isinstance(settings, dict):
            continue
        images = settings.get("option_images")
        if isinstance(images, dict):
            ids.update(v for v in images.values() if isinstance(v, str))
        images = settings.get("images")  # 題目圖片（多張）
        if isinstance(images, list):
            ids.update(v for v in images if isinstance(v, str))
        if isinstance(settings.get("image"), str):
            ids.add(settings["image"])  # 舊格式（單張），保險起見仍視為引用
    return ids


def _is_temp_file(name: str) -> bool:
    return name.startswith(".") and name.endswith(".tmp") and IMAGE_ID_RE.fullmatch(name[1:-4]) is not None


def cleanup_orphan_images(
    db: Session, *, grace_hours: float | None = None, dry_run: bool = False, now: float | None = None
) -> dict:
    """刪除未被引用的圖片，回傳統計。dry_run=True 只列出不刪除。"""
    grace = get_settings().upload_cleanup_grace_hours if grace_hours is None else grace_hours
    result = {"deleted": [], "freed_bytes": 0, "kept": 0, "recent": 0, "dry_run": dry_run, "skipped": None}
    root = upload_root()
    if not root.is_dir():
        result["skipped"] = "上傳目錄不存在"
        return result
    if not db.scalar(select(func.count(Survey.id))):
        result["skipped"] = "資料庫沒有任何問卷，為安全起見不清除"
        return result

    # 先取得引用清單再掃描目錄：掃描期間新上傳的檔案都在寬限時間內，不會被刪
    refs = referenced_image_ids(db)
    cutoff = (time.time() if now is None else now) - grace * 3600
    for path in root.iterdir():
        name = path.name
        if IMAGE_ID_RE.fullmatch(name):
            if name in refs:
                result["kept"] += 1
                continue
        elif not _is_temp_file(name):
            continue  # 不是系統產生的檔案，一律不動
        try:
            if not path.is_file():
                continue
            stat = path.stat()
            if stat.st_mtime > cutoff:
                result["recent"] += 1
                continue
            if not dry_run:
                path.unlink(missing_ok=True)
        except OSError as e:
            log.warning("清除圖片 %s 失敗：%s", name, e)
            continue
        result["deleted"].append(name)
        result["freed_bytes"] += stat.st_size
    return result


def claim_job(db: Session, name: str, interval: timedelta, now: datetime | None = None) -> bool:
    """距離上次執行已超過 interval 才回傳 True；多個行程同時呼叫時只有一個會成功。"""
    now = now or utcnow()
    if db.get(JobRun, name) is None:
        db.add(JobRun(name=name, last_run_at=None))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    res = db.execute(
        update(JobRun)
        .where(JobRun.name == name, or_(JobRun.last_run_at.is_(None), JobRun.last_run_at <= now - interval))
        .values(last_run_at=now)
    )
    db.commit()
    return res.rowcount == 1


def run_scheduled_cleanup() -> dict | None:
    """到期才執行，回傳結果；未到期（或其他 worker 已執行）回傳 None。"""
    settings = get_settings()
    interval = timedelta(hours=settings.upload_cleanup_interval_hours)
    with SessionLocal() as db:
        if not claim_job(db, CLEANUP_JOB, interval):
            return None
        result = cleanup_orphan_images(db)
    if result["skipped"]:
        log.info("清除未引用圖片：略過（%s）", result["skipped"])
    else:
        log.info(
            "清除未引用圖片：刪除 %d 個（%.1f KB），保留 %d 個引用中、%d 個寬限期內",
            len(result["deleted"]), result["freed_bytes"] / 1024, result["kept"], result["recent"],
        )
    return result


async def cleanup_scheduler() -> None:
    """背景排程；UPLOAD_CLEANUP_INTERVAL_HOURS <= 0 時停用。"""
    hours = get_settings().upload_cleanup_interval_hours
    if hours <= 0:
        return
    check = min(MAX_CHECK_SECONDS, max(60.0, hours * 3600 / 4))
    await asyncio.sleep(STARTUP_DELAY_SECONDS)
    while True:
        try:
            await run_in_threadpool(run_scheduled_cleanup)
        except Exception:  # noqa: BLE001 - 排程不能因單次錯誤停止
            log.exception("清除未引用圖片失敗")
        await asyncio.sleep(check)
