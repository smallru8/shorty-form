"""管理指令

  python -m app.cli create-admin <username> <password>             建立管理員，已存在則重設密碼並恢復管理員角色
  python -m app.cli create-user <username> <password> <viewer|editor|admin>  建立後台帳號
  python -m app.cli reset-totp <username>                          解除帳號的 TOTP 綁定
  python -m app.cli cleanup-uploads [--dry-run]                    立即清除未被問卷引用的圖片（--dry-run 只列出）
  python -m app.cli check-env                                      檢查正式環境必要設定（容器啟動時執行）
  python -m app.cli wait-db [timeout_seconds]                      等待資料庫可連線（預設 60 秒）
"""

import os
import sys
import time

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from .auth import ROLES, clear_totp, ensure_admin, hash_password, revoke_tokens
from .config import get_settings
from .db import SessionLocal, engine
from .models import AdminUser
from .uploads import ensure_upload_dir

INSECURE_SECRETS = {"", "dev-secret-change-me", "CHANGE_ME", "CHANGE_ME_TO_A_LONG_RANDOM_STRING"}


def check_env() -> list[str]:
    s = get_settings()
    problems = []
    if s.secret_key in INSECURE_SECRETS or len(s.secret_key) < 32:
        problems.append("SECRET_KEY 未設定或太短（至少 32 字元，例如 openssl rand -hex 32）")
    if s.database_url.startswith("sqlite"):
        problems.append("未設定資料庫：請提供 DATABASE_URL，或 DB_HOST / DB_USER / DB_PASSWORD / DB_NAME")
    if s.admin_username and (not s.admin_password or s.admin_password == "CHANGE_ME"):
        problems.append("已設定 ADMIN_USERNAME 但 ADMIN_PASSWORD 未設定")
    try:
        root = ensure_upload_dir()
        if not os.access(root, os.W_OK):
            raise OSError("沒有寫入權限")
    except OSError as e:
        problems.append(f"UPLOAD_DIR={s.upload_dir} 無法使用：{e}")
    return problems


def wait_db(timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as e:  # noqa: BLE001
            last_error = e
            time.sleep(2)
    print(f"資料庫連線失敗：{last_error}", file=sys.stderr)
    return False


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "create-admin" and len(argv) >= 3:
        db = SessionLocal()
        try:
            ensure_admin(db, argv[1], argv[2])
        finally:
            db.close()
        print(f"admin '{argv[1]}' ready")
        return 0
    if cmd == "create-user" and len(argv) >= 4 and argv[3] in ROLES:
        if len(argv[2]) < 8:
            print("密碼至少 8 個字元", file=sys.stderr)
            return 1
        with SessionLocal() as db:
            db.add(AdminUser(username=argv[1], password_hash=hash_password(argv[2]), role=argv[3], is_active=True))
            try:
                db.commit()
            except IntegrityError:
                print(f"帳號 '{argv[1]}' 已存在", file=sys.stderr)
                return 1
        print(f"user '{argv[1]}' ({argv[3]}) created")
        return 0
    if cmd == "reset-totp" and len(argv) >= 2:
        with SessionLocal() as db:
            user = db.scalar(select(AdminUser).where(AdminUser.username == argv[1]))
            if user is None:
                print(f"帳號 '{argv[1]}' 不存在", file=sys.stderr)
                return 1
            clear_totp(user)
            revoke_tokens(user)
            db.commit()
        print(f"TOTP of '{argv[1]}' cleared")
        return 0
    if cmd == "cleanup-uploads":
        from .maintenance import cleanup_orphan_images

        dry = "--dry-run" in argv
        with SessionLocal() as db:
            result = cleanup_orphan_images(db, dry_run=dry)
        if result["skipped"]:
            print(f"略過：{result['skipped']}")
            return 0
        for name in result["deleted"]:
            print(("[dry-run] " if dry else "deleted ") + name)
        print(
            f"{'將刪除' if dry else '已刪除'} {len(result['deleted'])} 個（{result['freed_bytes'] / 1024:.1f} KB），"
            f"引用中 {result['kept']} 個、寬限期內 {result['recent']} 個"
        )
        return 0
    if cmd == "check-env":
        problems = check_env()
        for p in problems:
            print(f"[設定錯誤] {p}", file=sys.stderr)
        return 1 if problems else 0
    if cmd == "wait-db":
        return 0 if wait_db(float(argv[1]) if len(argv) > 1 else 60) else 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
