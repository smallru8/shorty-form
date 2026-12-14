"""後台帳號驗證與權限。

角色（由低到高）：
  viewer  只可讀問卷：檢視問卷、回覆、統計、匯出
  editor  可建立問卷：另可新增/編輯/刪除問卷、刪除回覆
  admin   管理員：另可管理後台帳號

權杖：
  access  一般登入權杖
  mfa     密碼正確但需再輸入 TOTP 時發給的短效票券，只能用於 /login/totp，不能當登入權杖
權杖帶有 token_version，帳號改密碼、重置 TOTP、停用或改角色時遞增，舊權杖立即失效。
"""

import logging
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AdminUser

log = logging.getLogger("survey")
_bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"
MFA_TICKET_MINUTES = 5

ROLES = ("viewer", "editor", "admin")
ROLE_RANK = {role: i for i, role in enumerate(ROLES)}
ROLE_LABELS = {"viewer": "只可讀問卷", "editor": "可建立問卷", "admin": "管理員"}

# 帳號不存在時也做一次 bcrypt 比對，避免以回應時間判斷帳號是否存在
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt()).decode("utf-8")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def authenticate(db: Session, username: str, password: str) -> AdminUser | None:
    user = db.scalar(select(AdminUser).where(AdminUser.username == username))
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user.password_hash) else None


def _encode(user: AdminUser, typ: str, minutes: int) -> str:
    payload = {
        "sub": str(user.id),
        "typ": typ,
        "ver": user.token_version or 0,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, get_settings().secret_key, algorithm=ALGORITHM)


def create_token(user: AdminUser) -> str:
    return _encode(user, "access", get_settings().token_expire_minutes)


def create_mfa_ticket(user: AdminUser) -> str:
    return _encode(user, "mfa", MFA_TICKET_MINUTES)


def user_from_token(db: Session, token: str, typ: str) -> AdminUser | None:
    """驗證權杖類型、有效期與 token_version，並確認帳號仍啟用。"""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        if payload.get("typ") != typ:
            return None
        user = db.get(AdminUser, int(payload["sub"]))
        version = int(payload.get("ver", -1))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None
    if user is None or not user.is_active or version != (user.token_version or 0):
        return None
    return user


def revoke_tokens(user: AdminUser) -> None:
    user.token_version = (user.token_version or 0) + 1


def get_current_admin(
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AdminUser:
    user = user_from_token(db, cred.credentials, "access") if cred else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "請先登入", headers={"WWW-Authenticate": "Bearer"})
    return user


def require_role(minimum: str):
    def dependency(user: AdminUser = Depends(get_current_admin)) -> AdminUser:
        if ROLE_RANK.get(user.role, -1) < ROLE_RANK[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "權限不足")
        return user

    return dependency


require_viewer = require_role("viewer")
require_editor = require_role("editor")
require_admin = require_role("admin")


def user_dict(user: AdminUser) -> dict:
    from .service import iso

    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "role_label": ROLE_LABELS.get(user.role, user.role),
        "is_active": user.is_active,
        "totp_enabled": bool(user.totp_secret),
        # ADMIN_USERNAME：密碼由環境變數管理，後台不能修改密碼、停用、降級、刪除
        "managed_by_env": is_env_admin(user),
        "last_login_at": iso(user.last_login_at),
        "created_at": iso(user.created_at),
    }


def clear_totp(user: AdminUser) -> None:
    user.totp_secret = None
    user.totp_pending_secret = None
    user.totp_last_counter = None
    user.totp_failures = 0


def is_env_admin(user: AdminUser) -> bool:
    """ADMIN_USERNAME 指定的帳號：密碼由 ADMIN_PASSWORD 管理，後台不能修改、停用、降級或刪除。"""
    s = get_settings()
    return bool(s.admin_username and s.admin_password and user.username == s.admin_username)


def ensure_admin(
    db: Session,
    username: str,
    password: str | None,
    *,
    reset_totp: bool = False,
) -> AdminUser | None:
    """建立或同步管理員。

    password 有值：帳號不存在就建立；已存在時密碼一律改成 password（不一致才更新），並確保為啟用中的管理員。
    password 為空：不建立、不改密碼，只處理 reset_totp。
    reset_totp=True：解除 TOTP 綁定。
    有任何變更都會讓該帳號既有的登入權杖失效。
    """
    user = db.scalar(select(AdminUser).where(AdminUser.username == username))
    if user is None:
        if not password:
            return None
        user = AdminUser(username=username, password_hash=hash_password(password), role="admin", is_active=True)
        db.add(user)
        log.info("已建立管理員 %s", username)
    else:
        changed = False
        if password:
            if not verify_password(password, user.password_hash):
                user.password_hash = hash_password(password)
                changed = True
                log.warning("管理員 %s 的密碼與 ADMIN_PASSWORD 不一致，已同步為 ADMIN_PASSWORD", username)
            if user.role != "admin" or not user.is_active:
                user.role = "admin"
                user.is_active = True
                changed = True
        if reset_totp and (user.totp_secret or user.totp_pending_secret):
            clear_totp(user)
            changed = True
            log.warning("已依 ADMIN_RESET_TOTP 解除 %s 的 TOTP，完成後請移除此設定", username)
        if changed:
            revoke_tokens(user)
    try:
        db.commit()
    except IntegrityError:
        # 多個 worker 同時啟動時可能同時建立，另一個已建立成功即可
        db.rollback()
        user = db.scalar(select(AdminUser).where(AdminUser.username == username))
    return user
