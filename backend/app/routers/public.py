from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from ..account import survey_account
from ..client_ip import get_client_ip
from ..config import get_settings
from ..db import get_db
from ..logic import validate_submission
from ..models import Response, utcnow
from ..schemas import SubmissionIn
from ..service import availability_error, definition_dict, latest_response, load_survey, survey_meta

router = APIRouter(prefix="/api/public", tags=["public"])

PUBLIC_FIELDS = (
    "id", "title", "description", "require_account", "require_login", "response_policy", "start_at", "end_at",
)


@router.get("/site")
def site_config():
    """前端啟動時讀取的網站設定（只放可公開的內容）。"""
    return {"title": get_settings().site_title.strip()}


@router.get("/surveys/{survey_id}")
def get_survey(
    survey_id: str, request: Request, account: str | None = Query(None), db: Session = Depends(get_db)
):
    survey = load_survey(db, survey_id)
    err = availability_error(survey)
    if err:
        raise err
    acc = survey_account(request, account, survey)

    meta = survey_meta(survey)
    data = {k: meta[k] for k in PUBLIC_FIELDS}
    data.update(definition_dict(survey))
    data["account"] = acc
    # 只告知「是否已填過」，絕不回傳先前的答案：
    # 帳號來自 ?account= 或 header，未經驗證，任何人都能帶入別人的帳號，回傳答案等於外洩他人回覆。
    data["already_submitted"] = bool(
        acc and survey.response_policy != "multiple" and latest_response(db, survey.id, acc) is not None
    )
    return data


@router.post("/surveys/{survey_id}/responses", status_code=201)
def submit(
    survey_id: str,
    body: SubmissionIn,
    request: Request,
    account: str | None = Query(None),
    db: Session = Depends(get_db),
):
    # 鎖住問卷列，讓同一帳號的「只能填一次 / 覆蓋」判斷不會因併發而重複寫入
    survey = load_survey(db, survey_id, lock=True)
    err = availability_error(survey)
    if err:
        raise err
    acc = survey_account(request, account, survey)

    result = validate_submission(definition_dict(survey), body.answers, body.others)
    if result["errors"]:
        raise HTTPException(
            422, {"code": "validation_error", "message": "部分題目需要修正", "errors": result["errors"]}
        )

    existing = None
    if acc and survey.response_policy in ("once", "overwrite"):
        existing = latest_response(db, survey.id, acc)
        if existing is not None and survey.response_policy == "once":
            raise HTTPException(409, {"code": "already_submitted", "message": "此帳號已填寫過這份問卷"})

    ip = get_client_ip(request)
    ua = (request.headers.get("user-agent") or "")[:512]
    if existing is not None:
        existing.answers = result["answers"]
        existing.others = result["others"]
        existing.ip, existing.user_agent, existing.updated_at = ip, ua, utcnow()
        response, updated = existing, True
    else:
        response = Response(
            survey_id=survey.id,
            account=acc,
            answers=result["answers"],
            others=result["others"],
            ip=ip,
            user_agent=ua,
        )
        db.add(response)
        updated = False
    db.commit()
    return {
        "id": response.id,
        "updated": updated,
        "account": acc,
        # 未自訂時回傳空字串，由前台依使用者語言顯示預設感謝訊息
        "message": survey.submit_message or "",
    }
