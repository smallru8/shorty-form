"""後台登入（含 TOTP 兩步驟）與個人帳號設定。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import totp
from ..auth import (
    authenticate,
    clear_totp,
    create_mfa_ticket,
    create_token,
    get_current_admin,
    hash_password,
    is_env_admin,
    revoke_tokens,
    user_dict,
    user_from_token,
    verify_password,
)
from ..db import get_db
from ..models import AdminUser, utcnow
from ..schemas import ChangePasswordIn, LoginIn, LoginTotpIn, TotpCodeIn, TotpDisableIn

router = APIRouter(prefix="/api/admin", tags=["admin-auth"])

# 同一次登入的 TOTP 驗證碼連續錯誤達此次數，票券作廢，需重新輸入密碼
MAX_TOTP_FAILURES = 5
ENV_ADMIN_MESSAGE = "此帳號的密碼由環境變數 ADMIN_PASSWORD 管理，無法在後台修改"


def _token_response(user: AdminUser) -> dict:
    return {
        "access_token": create_token(user),
        "token_type": "bearer",
        "username": user.username,
        "role": user.role,
    }


def _locked(db: Session, user: AdminUser) -> AdminUser:
    """重新以 SELECT ... FOR UPDATE 讀取，避免同一驗證碼被併發請求重複使用。"""
    db.refresh(user, with_for_update=True)
    return user


def _check_code(user: AdminUser, encrypted: str | None, code: str) -> int:
    secret = totp.decrypt_secret(encrypted) if encrypted else None
    if secret is None:
        raise HTTPException(409, "TOTP 金鑰無法解密（SECRET_KEY 可能已更換），請由管理員重置 TOTP")
    counter = totp.match_counter(secret, code, last_counter=user.totp_last_counter)
    if counter is None:
        raise HTTPException(400, "驗證碼錯誤或已使用過")
    return counter


# ---------------------------------------------------------------- 登入


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = authenticate(db, body.username, body.password)
    if user is None:
        raise HTTPException(401, "帳號或密碼錯誤")
    if not user.is_active:
        raise HTTPException(403, "帳號已停用")
    if user.totp_secret:
        return {"totp_required": True, "ticket": create_mfa_ticket(user)}
    user.last_login_at = utcnow()
    db.commit()
    return _token_response(user)


@router.post("/login/totp")
def login_totp(body: LoginTotpIn, db: Session = Depends(get_db)):
    user = user_from_token(db, body.ticket, "mfa")
    if user is None or not user.totp_secret:
        raise HTTPException(401, "登入驗證已逾時，請重新輸入帳號密碼")
    user = _locked(db, user)
    try:
        counter = _check_code(user, user.totp_secret, body.code)
    except HTTPException as e:
        if e.status_code == 400:
            user.totp_failures = (user.totp_failures or 0) + 1
            if user.totp_failures >= MAX_TOTP_FAILURES:
                user.totp_failures = 0
                revoke_tokens(user)  # 票券作廢
                db.commit()
                raise HTTPException(401, "驗證碼錯誤次數過多，請重新輸入帳號密碼") from None
            db.commit()
            raise HTTPException(401, "驗證碼錯誤") from None
        raise
    user.totp_last_counter = counter
    user.totp_failures = 0
    user.last_login_at = utcnow()
    db.commit()
    return _token_response(user)


# ---------------------------------------------------------------- 個人帳號


@router.get("/me")
def me(user: AdminUser = Depends(get_current_admin)):
    return user_dict(user)


@router.post("/me/password")
def change_password(body: ChangePasswordIn, user: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    if is_env_admin(user):
        raise HTTPException(400, ENV_ADMIN_MESSAGE)
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "舊密碼錯誤")
    user.password_hash = hash_password(body.new_password)
    revoke_tokens(user)  # 其他裝置的登入全部失效，目前裝置改用新權杖
    db.commit()
    return {"ok": True, **_token_response(user)}


@router.post("/me/totp/setup")
def totp_setup(user: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    """產生新金鑰（尚未生效），掃描 QR code 後以 /me/totp/enable 輸入驗證碼才會啟用。"""
    if user.totp_secret:
        raise HTTPException(400, "已啟用 TOTP，如需更換請先停用")
    secret = totp.new_secret()
    user.totp_pending_secret = totp.encrypt_secret(secret)
    db.commit()
    uri = totp.provisioning_uri(secret, user.username)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": totp.qr_svg_data_uri(uri)}


@router.post("/me/totp/enable")
def totp_enable(body: TotpCodeIn, user: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    if user.totp_secret:
        raise HTTPException(400, "已啟用 TOTP")
    if not user.totp_pending_secret:
        raise HTTPException(400, "請先產生 QR code")
    user = _locked(db, user)
    user.totp_last_counter = None
    counter = _check_code(user, user.totp_pending_secret, body.code)
    user.totp_secret = user.totp_pending_secret
    user.totp_pending_secret = None
    user.totp_last_counter = counter
    user.totp_failures = 0
    revoke_tokens(user)
    db.commit()
    return {"ok": True, **_token_response(user)}


@router.post("/me/totp/disable")
def totp_disable(body: TotpDisableIn, user: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    if not user.totp_secret:
        raise HTTPException(400, "尚未啟用 TOTP")
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "密碼錯誤")
    user = _locked(db, user)
    _check_code(user, user.totp_secret, body.code)
    clear_totp(user)
    revoke_tokens(user)
    db.commit()
    return {"ok": True, **_token_response(user)}
