"""後台帳號管理（僅管理員）。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import clear_totp, hash_password, is_env_admin, require_admin, revoke_tokens, user_dict
from ..db import get_db
from ..models import AdminUser
from ..schemas import UserCreateIn, UserPasswordIn, UserUpdateIn

router = APIRouter(prefix="/api/admin/users", tags=["admin-users"])


def _get(db: Session, user_id: int) -> AdminUser:
    user = db.get(AdminUser, user_id)
    if user is None:
        raise HTTPException(404, "帳號不存在")
    return user


def _not_self(user: AdminUser, me: AdminUser, message: str) -> None:
    if user.id == me.id:
        raise HTTPException(400, message)


def _not_env_admin(user: AdminUser, message: str) -> None:
    if is_env_admin(user):
        raise HTTPException(400, message)


def _other_active_admins(db: Session, user: AdminUser) -> int:
    return db.scalar(
        select(func.count(AdminUser.id)).where(
            AdminUser.role == "admin", AdminUser.is_active.is_(True), AdminUser.id != user.id
        )
    )


@router.get("")
def list_users(_: AdminUser = Depends(require_admin), db: Session = Depends(get_db)):
    return [user_dict(u) for u in db.scalars(select(AdminUser).order_by(AdminUser.id))]


@router.post("", status_code=201)
def create_user(body: UserCreateIn, _: AdminUser = Depends(require_admin), db: Session = Depends(get_db)):
    user = AdminUser(
        username=body.username, password_hash=hash_password(body.password), role=body.role, is_active=True
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "帳號名稱已存在") from None
    return user_dict(user)


@router.patch("/{user_id}")
def update_user(
    user_id: int, body: UserUpdateIn, me: AdminUser = Depends(require_admin), db: Session = Depends(get_db)
):
    user = _get(db, user_id)
    demote = body.role is not None and body.role != "admin"
    disable = body.is_active is False
    if demote or disable:
        _not_self(user, me, "不能變更自己的角色或停用自己")
        _not_env_admin(user, "此帳號由環境變數 ADMIN_USERNAME 設定，必須是啟用中的管理員")
        if user.role == "admin" and user.is_active and _other_active_admins(db, user) == 0:
            raise HTTPException(400, "至少要保留一個啟用中的管理員")
    changed = False
    if body.role is not None and body.role != user.role:
        user.role = body.role
        changed = True
    if body.is_active is not None and body.is_active != user.is_active:
        user.is_active = body.is_active
        changed = True
    if changed:
        revoke_tokens(user)
    db.commit()
    return user_dict(user)


@router.post("/{user_id}/password")
def reset_password(
    user_id: int, body: UserPasswordIn, me: AdminUser = Depends(require_admin), db: Session = Depends(get_db)
):
    user = _get(db, user_id)
    _not_self(user, me, "請到「我的帳號」修改自己的密碼")
    _not_env_admin(user, "此帳號的密碼由環境變數 ADMIN_PASSWORD 管理，無法在後台修改")
    user.password_hash = hash_password(body.password)
    revoke_tokens(user)
    db.commit()
    return user_dict(user)


@router.delete("/{user_id}/totp")
def reset_totp(user_id: int, me: AdminUser = Depends(require_admin), db: Session = Depends(get_db)):
    user = _get(db, user_id)
    _not_self(user, me, "請到「我的帳號」停用自己的 TOTP")
    clear_totp(user)
    revoke_tokens(user)
    db.commit()
    return user_dict(user)


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, me: AdminUser = Depends(require_admin), db: Session = Depends(get_db)):
    user = _get(db, user_id)
    _not_self(user, me, "不能刪除自己")
    _not_env_admin(user, "此帳號由環境變數 ADMIN_USERNAME 設定，無法刪除")
    if user.role == "admin" and user.is_active and _other_active_admins(db, user) == 0:
        raise HTTPException(400, "至少要保留一個啟用中的管理員")
    db.delete(user)
    db.commit()
