import logging
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response as RawResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import require_editor, require_viewer
from ..db import get_db
from ..config import get_settings
from ..models import AdminUser, Response, Survey, utcnow
from ..package import PackageError, build_package, read_package
from ..reporting import compute_stats, export_rows, to_csv, to_xlsx
from ..schemas import StatusIn, SurveyIn
from ..uploads import write_image
from ..service import (
    apply_survey,
    load_survey,
    ordered_questions,
    response_count,
    response_dict,
    survey_full,
    survey_meta,
    to_naive_utc,
)

# 登入、個人帳號、TOTP 見 routers/account.py；後台帳號管理見 routers/users.py
router = APIRouter(prefix="/api/admin", tags=["admin"])
log = logging.getLogger("survey")


# ---------------------------------------------------------------- 問卷 CRUD


@router.get("/surveys")
def list_surveys(
    q: str | None = None, _: AdminUser = Depends(require_viewer), db: Session = Depends(get_db)
):
    counts = (
        select(Response.survey_id, func.count(Response.id).label("n"))
        .group_by(Response.survey_id)
        .subquery()
    )
    stmt = (
        select(Survey, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.survey_id == Survey.id)
        .order_by(Survey.updated_at.desc(), Survey.id.desc())
    )
    if q:
        stmt = stmt.where(Survey.title.contains(q))
    return [{**survey_meta(s), "response_count": n} for s, n in db.execute(stmt).all()]


@router.post("/surveys", status_code=201)
def create_survey(body: SurveyIn, _: AdminUser = Depends(require_editor), db: Session = Depends(get_db)):
    survey = apply_survey(db, Survey(), body)
    db.commit()
    db.expire_all()
    return {**survey_full(load_survey(db, survey.public_id)), "response_count": 0}


# ---------------------------------------------------------------- 匯出／匯入（.zip，規格見 app/package.py）


@router.post("/surveys/import", status_code=201)
async def import_survey(file: UploadFile, _: AdminUser = Depends(require_editor), db: Session = Depends(get_db)):
    limit = int(get_settings().import_max_mb * 1024 * 1024)
    chunks, total = [], 0
    while chunk := await file.read(64 * 1024):
        total += len(chunk)
        if total > limit:
            raise HTTPException(413, f"匯入檔不可超過 {limit // (1024 * 1024)} MB")
        chunks.append(chunk)
    if not total:
        raise HTTPException(400, "檔案是空的")
    try:
        parsed, images = await run_in_threadpool(read_package, b"".join(chunks))
    except PackageError as e:
        raise HTTPException(422, {"code": "invalid_package", "message": e.message, "errors": e.errors}) from None

    survey = apply_survey(db, Survey(), parsed)  # 問卷規則有誤時回 422（同編輯器儲存）
    try:
        # 問卷驗證通過後才寫入圖片；寫入失敗則整筆不建立
        for image_id, content in images.items():
            await run_in_threadpool(write_image, image_id, content)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.expire_all()
    return {**survey_full(load_survey(db, survey.public_id)), "response_count": 0, "imported_images": len(images)}


@router.get("/surveys/{survey_id}/package")
def export_package(survey_id: str, _: AdminUser = Depends(require_viewer), db: Session = Depends(get_db)):
    survey = load_survey(db, survey_id)
    content, warnings = build_package(survey)
    for w in warnings:
        log.warning("匯出問卷 %s：%s", survey_id, w)
    encoded = quote(f"{survey.title}.zip")
    disposition = f"attachment; filename=survey-{survey_id}.zip; filename*=UTF-8''{encoded}"
    return RawResponse(
        content,
        media_type="application/zip",
        headers={"Content-Disposition": disposition, "X-Package-Warnings": str(len(warnings))},
    )


@router.get("/surveys/{survey_id}")
def get_survey(survey_id: str, _: AdminUser = Depends(require_viewer), db: Session = Depends(get_db)):
    survey = load_survey(db, survey_id)
    return {**survey_full(survey), "response_count": response_count(db, survey.id)}


@router.put("/surveys/{survey_id}")
def update_survey(
    survey_id: str, body: SurveyIn, _: AdminUser = Depends(require_editor), db: Session = Depends(get_db)
):
    survey = load_survey(db, survey_id)
    apply_survey(db, survey, body)
    db.commit()
    db.expire_all()
    return {**survey_full(load_survey(db, survey_id)), "response_count": response_count(db, survey.id)}


@router.patch("/surveys/{survey_id}/status")
def set_status(
    survey_id: str, body: StatusIn, _: AdminUser = Depends(require_editor), db: Session = Depends(get_db)
):
    survey = load_survey(db, survey_id)
    survey.status = body.status
    survey.updated_at = utcnow()
    db.commit()
    return survey_meta(survey)


@router.post("/surveys/{survey_id}/duplicate", status_code=201)
def duplicate_survey(survey_id: str, _: AdminUser = Depends(require_editor), db: Session = Depends(get_db)):
    data = survey_full(load_survey(db, survey_id))
    data.update(title=f"{data['title']}（複本）"[:255], status="draft")
    copy = apply_survey(db, Survey(), SurveyIn.model_validate(data))
    db.commit()
    db.expire_all()
    return {**survey_full(load_survey(db, copy.public_id)), "response_count": 0}


@router.delete("/surveys/{survey_id}", status_code=204)
def delete_survey(survey_id: str, _: AdminUser = Depends(require_editor), db: Session = Depends(get_db)):
    db.delete(load_survey(db, survey_id))
    db.commit()


# ---------------------------------------------------------------- 回覆


def _response_query(survey_pk: int, account: str | None, date_from: datetime | None, date_to: datetime | None):
    stmt = select(Response).where(Response.survey_id == survey_pk)
    if account and account.strip():
        stmt = stmt.where(Response.account.contains(account.strip(), autoescape=True))
    if date_from:
        stmt = stmt.where(Response.created_at >= to_naive_utc(date_from))
    if date_to:
        stmt = stmt.where(Response.created_at < to_naive_utc(date_to))
    return stmt


@router.get("/surveys/{survey_id}/responses")
def list_responses(
    survey_id: str,
    account: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    _: AdminUser = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    survey = load_survey(db, survey_id)
    stmt = _response_query(survey.id, account, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Response.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {"total": total, "page": page, "page_size": page_size, "items": [response_dict(r) for r in items]}


@router.get("/surveys/{survey_id}/responses/{response_id}")
def get_response(
    survey_id: str, response_id: int, _: AdminUser = Depends(require_viewer), db: Session = Depends(get_db)
):
    survey = load_survey(db, survey_id)
    r = db.get(Response, response_id)
    if r is None or r.survey_id != survey.id:
        raise HTTPException(404, "回覆不存在")
    return response_dict(r)


@router.delete("/surveys/{survey_id}/responses/{response_id}", status_code=204)
def delete_response(
    survey_id: str, response_id: int, _: AdminUser = Depends(require_editor), db: Session = Depends(get_db)
):
    survey = load_survey(db, survey_id)
    r = db.get(Response, response_id)
    if r is None or r.survey_id != survey.id:
        raise HTTPException(404, "回覆不存在")
    db.delete(r)
    db.commit()


@router.get("/surveys/{survey_id}/stats")
def stats(
    survey_id: str,
    account: str | None = None,
    _: AdminUser = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    survey = load_survey(db, survey_id)
    responses = db.scalars(_response_query(survey.id, account, None, None)).all()
    return compute_stats(ordered_questions(survey), list(responses))


@router.get("/surveys/{survey_id}/export")
def export(
    survey_id: str,
    format: str = Query("csv", pattern="^(csv|xlsx)$"),
    account: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    _: AdminUser = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    survey = load_survey(db, survey_id)
    stmt = _response_query(survey.id, account, date_from, date_to).order_by(Response.id)
    header, rows = export_rows(ordered_questions(survey), list(db.scalars(stmt).all()))
    if format == "xlsx":
        content = to_xlsx(header, rows)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        content = to_csv(header, rows)
        media = "text/csv; charset=utf-8"
    encoded = quote(f"{survey.title}-回覆.{format}")
    disposition = f"attachment; filename=survey-{survey_id}.{format}; filename*=UTF-8''{encoded}"
    return RawResponse(content, media_type=media, headers={"Content-Disposition": disposition})
