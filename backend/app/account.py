"""填寫者帳號解析。

支援兩種帶入方式：
  1. URL query：/survey/{id}?account=xxx（前端會把它轉帶到 API 的 ?account=）
  2. HTTP header：預設 X-Account（可由 ACCOUNT_HEADER 設定）

兩者同時存在時依 ACCOUNT_PRIORITY 決定，預設 header 優先，
因為 header 通常由上游閘道/SSO 注入，使用者較難竄改。
"""

from fastapi import HTTPException, Request

from .config import get_settings

MAX_ACCOUNT_LENGTH = 255


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _header_value(request: Request, name: str) -> str | None:
    raw = request.headers.get(name)
    if raw is None:
        return None
    # Starlette 以 latin-1 解碼 header；上游若送 UTF-8（例如中文帳號）在此還原
    try:
        return raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return raw


def resolve_account(request: Request, query_account: str | None, *, header_only: bool = False) -> str | None:
    """header_only=True（問卷設定「僅接受登入帳號填寫」）時只採用 header，忽略 ?account=。"""
    settings = get_settings()
    from_header = _clean(_header_value(request, settings.account_header))
    from_query = None if header_only else _clean(query_account)
    if settings.account_priority == "query":
        account = from_query or from_header
    else:
        account = from_header or from_query
    if account and len(account) > MAX_ACCOUNT_LENGTH:
        raise HTTPException(422, {"code": "invalid_account", "message": "帳號長度過長"})
    return account


def survey_account(request: Request, query_account: str | None, survey) -> str | None:
    """依問卷設定取得帳號，未符合要求時直接拒絕。"""
    if survey.require_login:
        account = resolve_account(request, None, header_only=True)
        if not account:
            raise HTTPException(403, {"code": "login_required", "message": "此問卷僅接受登入帳號填寫"})
        return account
    account = resolve_account(request, query_account)
    if survey.require_account and not account:
        raise HTTPException(403, {"code": "account_required", "message": "此問卷需要帳號才能填寫"})
    return account
