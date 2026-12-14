from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .ids import is_uuid7
from .logic import normalize_display_question, normalize_question_settings, validate_definition_items
from .models import Question, Response, Section, Survey, utcnow
from .schemas import SurveyIn


def iso(dt: datetime | None) -> str | None:
    """DB 存 naive UTC，輸出時補上時區。"""
    return dt.replace(tzinfo=timezone.utc).isoformat() if dt else None


def to_naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def load_survey(db: Session, public_id: str, *, lock: bool = False) -> Survey:
    """以對外識別碼（UUIDv7）載入問卷；格式不符直接 404，不查資料庫。"""
    if not is_uuid7(public_id):
        raise HTTPException(404, {"code": "not_found", "message": "問卷不存在"})
    stmt = (
        select(Survey)
        .where(Survey.public_id == public_id)
        .options(selectinload(Survey.sections).selectinload(Section.questions))
    )
    if lock:
        stmt = stmt.with_for_update()
    survey = db.scalar(stmt)
    if survey is None:
        raise HTTPException(404, {"code": "not_found", "message": "問卷不存在"})
    return survey


def definition_dict(survey: Survey) -> dict:
    return {
        "sections": [
            {
                "key": s.key,
                "title": s.title,
                "description": s.description or "",
                "visible_if": s.visible_if,
                "questions": [
                    {
                        "key": q.key,
                        "type": q.type,
                        "title": q.title,
                        "description": q.description or "",
                        "required": q.required,
                        "options": q.options or [],
                        "settings": q.settings or {},
                        "visible_if": q.visible_if,
                    }
                    for q in s.questions
                ],
            }
            for s in survey.sections
        ]
    }


def ordered_questions(survey: Survey) -> list[Question]:
    return [q for s in survey.sections for q in s.questions]


def survey_meta(survey: Survey) -> dict:
    return {
        "id": survey.public_id,
        "title": survey.title,
        "description": survey.description or "",
        "status": survey.status,
        "start_at": iso(survey.start_at),
        "end_at": iso(survey.end_at),
        "require_account": survey.require_account,
        "require_login": survey.require_login,
        "response_policy": survey.response_policy,
        "submit_message": survey.submit_message or "",
        "created_at": iso(survey.created_at),
        "updated_at": iso(survey.updated_at),
    }


def survey_full(survey: Survey) -> dict:
    return {**survey_meta(survey), **definition_dict(survey)}


def response_count(db: Session, survey_id: int) -> int:
    return db.scalar(select(func.count(Response.id)).where(Response.survey_id == survey_id)) or 0


def apply_survey(db: Session, survey: Survey, data: SurveyIn) -> Survey:
    """以完整結構覆寫問卷。題目/區段以 key 對應，既有回覆的答案（以 key 存）不受影響。"""
    payload = data.model_dump(mode="json", exclude_none=False)
    for sd in payload["sections"]:
        for qd in sd["questions"]:
            normalize_question_settings(qd["settings"])
            normalize_display_question(qd)
    items = validate_definition_items(payload)
    start_at, end_at = to_naive_utc(data.start_at), to_naive_utc(data.end_at)
    if start_at and end_at and start_at >= end_at:
        msg = "結束時間必須晚於開始時間"
        items.append({"message": msg, "detail": msg, "section_index": None, "question_index": None,
                      "section": None, "question": None, "field": "end_at"})
    if items:
        raise HTTPException(422, {
            "code": "invalid_definition",
            "message": "問卷設定有誤",
            "errors": [i["message"] for i in items],
            "items": items,  # 含位置，後台用來把訊息標在對應的區段／題目旁
        })

    survey.title = data.title
    survey.description = data.description
    survey.status = data.status
    survey.start_at = start_at
    survey.end_at = end_at
    survey.require_account = data.require_account or data.require_login
    survey.require_login = data.require_login
    survey.response_policy = data.response_policy
    survey.submit_message = data.submit_message
    survey.updated_at = utcnow()
    if survey.id is None:
        db.add(survey)
        db.flush()

    old_sections = {s.key: s for s in survey.sections}
    old_questions = {q.key: q for s in survey.sections for q in s.questions}
    new_sections: list[Section] = []

    for si, sd in enumerate(payload["sections"]):
        section = old_sections.pop(sd["key"], None)
        if section is None:
            # SQLAlchemy 2 不再經由 backref 把新物件串進 session，必須明確 add
            section = Section(key=sd["key"], survey_id=survey.id)
            db.add(section)
        section.title = sd["title"]
        section.description = sd["description"]
        section.position = si
        section.visible_if = sd["visible_if"]
        new_sections.append(section)

        for qi, qd in enumerate(sd["questions"]):
            question = old_questions.pop(qd["key"], None)
            if question is None:
                question = Question(key=qd["key"], survey_id=survey.id)
                db.add(question)
            question.section = section
            question.type = qd["type"]
            question.title = qd["title"]
            question.description = qd["description"]
            question.required = qd["required"]
            question.options = qd["options"]
            question.settings = qd["settings"]
            question.visible_if = qd["visible_if"]
            question.position = qi

    for q in old_questions.values():
        if q.section is not None and q in q.section.questions:
            q.section.questions.remove(q)
        db.delete(q)
    survey.sections = new_sections
    for s in old_sections.values():
        db.delete(s)
    db.flush()
    for s in new_sections:
        s.questions.sort(key=lambda q: q.position)
    return survey


def availability_error(survey: Survey) -> HTTPException | None:
    now = utcnow()
    if survey.status == "draft":
        return HTTPException(404, {"code": "not_found", "message": "問卷不存在或尚未開放"})
    if survey.status == "closed":
        return HTTPException(403, {"code": "closed", "message": "此問卷已關閉"})
    if survey.start_at and now < survey.start_at:
        return HTTPException(
            403, {"code": "not_started", "message": "問卷尚未開始", "start_at": iso(survey.start_at)}
        )
    if survey.end_at and now >= survey.end_at:
        return HTTPException(403, {"code": "ended", "message": "問卷已截止"})
    return None


def latest_response(db: Session, survey_id: int, account: str) -> Response | None:
    return db.scalar(
        select(Response)
        .where(Response.survey_id == survey_id, Response.account == account)
        .order_by(Response.id.desc())
        .limit(1)
    )


def response_dict(r: Response) -> dict:
    return {
        "id": r.id,
        "account": r.account,
        "answers": r.answers or {},
        "others": r.others or {},
        "ip": r.ip,
        "user_agent": r.user_agent,
        "created_at": iso(r.created_at),
        "updated_at": iso(r.updated_at),
    }
