"""環境變數設定、容器啟動檢查、前端靜態檔提供。"""

from fastapi.testclient import TestClient

from app import cli
from app.config import Settings
from app.main import mount_frontend


def make_settings(monkeypatch, **env):
    for key in ("DATABASE_URL", "DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_database_url_from_parts(monkeypatch):
    s = make_settings(monkeypatch, DB_HOST="mysql", DB_PORT="3307", DB_USER="u", DB_PASSWORD="p@ss:/w#rd", DB_NAME="survey")
    assert s.database_url == "mysql+pymysql://u:p%40ss%3A%2Fw%23rd@mysql:3307/survey?charset=utf8mb4"


def test_database_url_explicit_wins(monkeypatch):
    s = make_settings(monkeypatch, DATABASE_URL="mysql+pymysql://a:b@h/x", DB_HOST="ignored")
    assert s.database_url == "mysql+pymysql://a:b@h/x"


def test_database_url_default_sqlite(monkeypatch):
    assert make_settings(monkeypatch).database_url.startswith("sqlite")


def test_all_settings_from_env(monkeypatch):
    s = make_settings(
        monkeypatch,
        SECRET_KEY="k" * 40,
        TOKEN_EXPIRE_MINUTES="30",
        ACCOUNT_HEADER="X-Remote-User",
        ACCOUNT_PRIORITY="query",
        ADMIN_USERNAME="root",
        ADMIN_PASSWORD="pw",
        CORS_ORIGINS="https://a.example",
        STATIC_DIR="/app/frontend/dist",
    )
    assert (s.secret_key, s.token_expire_minutes, s.account_header, s.account_priority) == ("k" * 40, 30, "X-Remote-User", "query")
    assert (s.admin_username, s.admin_password, s.cors_origins, s.static_dir) == ("root", "pw", "https://a.example", "/app/frontend/dist")


def test_check_env(monkeypatch):
    bad = make_settings(monkeypatch, SECRET_KEY="short", ADMIN_USERNAME="admin", ADMIN_PASSWORD="")
    monkeypatch.setattr(cli, "get_settings", lambda: bad)
    assert len(cli.check_env()) == 3

    good = make_settings(monkeypatch, SECRET_KEY="x" * 64, DB_HOST="db", DB_PASSWORD="p", ADMIN_USERNAME="admin", ADMIN_PASSWORD="pw")
    monkeypatch.setattr(cli, "get_settings", lambda: good)
    assert cli.check_env() == []


def test_spa_static_serving(tmp_path):
    from fastapi import FastAPI

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>SPA</html>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("nope", encoding="utf-8")

    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    mount_frontend(app, tmp_path)
    c = TestClient(app)

    assert c.get("/api/health").json() == {"status": "ok"}
    for path in ("/", "/survey/1?account=a", "/admin/surveys/3"):
        r = c.get(path)
        assert r.status_code == 200 and "SPA" in r.text and r.headers["cache-control"] == "no-cache"
    r = c.get("/assets/app.js")
    assert r.text == "console.log(1)" and "immutable" in r.headers["cache-control"]
    assert c.get("/api/not-exist").status_code == 404
    assert "nope" not in c.get("/..%2Fsecret.txt").text


# ---------------------------------------------------------------- API 文件開關

DOC_PATHS = ["/api/docs", "/api/openapi.json", "/api/docs/oauth2-redirect", "/api/redoc", "/docs", "/openapi.json", "/redoc"]


def _app_with_docs(enabled: bool):
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    s = get_settings()
    saved = s.api_docs_enabled
    s.api_docs_enabled = enabled
    try:
        return TestClient(create_app())
    finally:
        s.api_docs_enabled = saved


def test_api_docs_disabled_by_default():
    from app.config import Settings

    assert Settings(_env_file=None).api_docs_enabled is False
    client = _app_with_docs(False)
    for path in DOC_PATHS:
        assert client.get(path).status_code == 404, path
    assert client.get("/api/health").status_code == 200


def test_api_docs_enabled_by_env(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("API_DOCS_ENABLED", "true")
    assert Settings().api_docs_enabled is True
    client = _app_with_docs(True)
    assert client.get("/api/docs").status_code == 200
    spec = client.get("/api/openapi.json")
    assert spec.status_code == 200 and "/api/admin/login" in spec.json()["paths"]
    assert client.get("/api/redoc").status_code == 404
    assert client.get("/docs").status_code == 404


def test_api_docs_disabled_with_spa(tmp_path):
    """有 STATIC_DIR 時，/api/docs 也不會被 SPA 回 index.html 帶過，而是 404；/docs 只是前台頁面。"""
    from app.main import mount_frontend

    (tmp_path / "index.html").write_text("<html>spa</html>", encoding="utf-8")
    client = _app_with_docs(False)
    mount_frontend(client.app, tmp_path)
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404
    r = client.get("/docs")
    assert r.status_code == 200 and "spa" in r.text and "swagger" not in r.text.lower()
