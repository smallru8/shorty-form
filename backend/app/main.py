import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .auth import ensure_admin
from .config import get_settings
from .db import SessionLocal
from .routers import admin, admin_auth, public, uploads, users
from .maintenance import cleanup_scheduler
from .uploads import ensure_upload_dir, max_bytes

log = logging.getLogger("survey")
# 應用程式 log（管理員同步、圖片清除等）輸出到 stderr，systemd 的 journalctl 與 docker logs 都看得到
if not log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("[%(asctime)s] [%(process)d] [%(levelname)s] %(message)s"))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)
    log.propagate = False


@asynccontextmanager
async def lifespan(_: FastAPI):
    bootstrap_admin()
    try:
        ensure_upload_dir()
    except OSError as e:
        log.error("無法建立上傳目錄 UPLOAD_DIR：%s", e)
    # 定期清除未被引用的圖片（UPLOAD_CLEANUP_INTERVAL_HOURS）
    cleanup_task = asyncio.create_task(cleanup_scheduler())
    yield
    cleanup_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await cleanup_task


def bootstrap_admin() -> None:
    """每次啟動：ADMIN_USERNAME 的密碼一律同步為 ADMIN_PASSWORD（不存在就建立）；ADMIN_RESET_TOTP 解除其 TOTP。"""
    settings = get_settings()
    if not settings.admin_username or not (settings.admin_password or settings.admin_reset_totp):
        return
    db = SessionLocal()
    try:
        ensure_admin(
            db, settings.admin_username, settings.admin_password, reset_totp=settings.admin_reset_totp
        )
    finally:
        db.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="問卷系統 API",
        version="1.0.0",
        lifespan=lifespan,
        # API_DOCS_ENABLED=false（預設）時不提供 Swagger UI 與 OpenAPI 結構描述，相關路徑一律 404
        docs_url="/api/docs" if settings.api_docs_enabled else None,
        openapi_url="/api/openapi.json" if settings.api_docs_enabled else None,
        redoc_url=None,
    )
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["Content-Disposition"],
        )

    @app.middleware("http")
    async def limit_upload_size(request: Request, call_next):
        # 在接收整個 multipart 內容之前，先以 Content-Length 擋下過大的上傳
        if request.method == "POST" and request.url.path.startswith("/api/admin/uploads/"):
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > max_bytes() + 64 * 1024:
                return JSONResponse({"detail": f"圖片不可超過 {get_settings().upload_max_mb:g} MB"}, status_code=413)
        return await call_next(request)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    app.include_router(public.router)
    app.include_router(admin_auth.router)
    app.include_router(admin.router)
    app.include_router(users.router)
    app.include_router(uploads.router)
    if settings.static_dir:
        mount_frontend(app, Path(settings.static_dir))
    return app


def mount_frontend(app: FastAPI, root: Path) -> None:
    """提供 Vue SPA：存在的檔案直接回傳，其餘路徑（/survey/1、/admin/...）回 index.html。"""
    root = root.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"STATIC_DIR={root} 找不到 index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        if full_path:
            target = (root / full_path).resolve()
            if target.is_file() and root in target.parents:
                cache = "public, max-age=2592000, immutable" if full_path.startswith("assets/") else "no-cache"
                return FileResponse(target, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


app = create_app()
