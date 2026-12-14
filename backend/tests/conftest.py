"""測試設定。

使用獨立的測試資料庫：TEST_DATABASE_URL（建議 MySQL 的 survey_test），
未設定時退回本機 SQLite 檔案以便快速執行。測試會清空整個測試資料庫，切勿指向正式庫。
"""

import os
import tempfile

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_survey.db")
if not TEST_DATABASE_URL.startswith("sqlite") and "test" not in TEST_DATABASE_URL.rsplit("/", 1)[-1]:
    raise RuntimeError("TEST_DATABASE_URL 的資料庫名稱必須包含 test，避免誤刪正式資料")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["SECRET_KEY"] = "test-secret"
os.environ["ADMIN_USERNAME"] = ""
os.environ["ADMIN_PASSWORD"] = ""
os.environ["CORS_ORIGINS"] = ""
os.environ["CLIENT_IP_HEADER"] = ""
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="survey-uploads-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import ensure_admin  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

ADMIN = ("admin", "admin-pass-123")


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables():
    yield
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())


@pytest.fixture(autouse=True)
def _reset_settings():
    settings = get_settings()
    saved = (settings.account_header, settings.account_priority, settings.client_ip_header)
    yield
    settings.account_header, settings.account_priority, settings.client_ip_header = saved


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin_client(client):
    db = SessionLocal()
    try:
        ensure_admin(db, *ADMIN)
    finally:
        db.close()
    r = client.post("/api/admin/login", json={"username": ADMIN[0], "password": ADMIN[1]})
    assert r.status_code == 200, r.text
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return client


def xuanwu_survey(**overrides):
    """題目一：你用過Discord嗎？是 → 看到 2、3、4；否 → 看不到。"""
    yes = {"logic": "and", "conditions": [{"question": "q1", "operator": "eq", "value": "是"}]}
    data = {
        "title": "Discord使用調查",
        "description": "測試用",
        "status": "published",
        "require_account": False,
        "response_policy": "multiple",
        "sections": [
            {
                "key": "s1",
                "title": "第一頁",
                "questions": [
                    {"key": "q1", "type": "radio", "title": "你用過Discord嗎？", "required": True, "options": ["是", "否"]},
                    {"key": "q2", "type": "linear_scale", "title": "滿意度", "required": True,
                     "settings": {"min": 1, "max": 5, "min_label": "差", "max_label": "好"}, "visible_if": yes},
                    {"key": "q3", "type": "checkbox", "title": "用過哪些功能", "required": True,
                     "options": ["A", "B", "C"], "settings": {"has_other": True}, "visible_if": yes},
                    {"key": "q4", "type": "paragraph", "title": "建議", "visible_if": yes},
                ],
            }
        ],
    }
    data.update(overrides)
    return data


@pytest.fixture
def make_survey(admin_client):
    def _make(**overrides):
        r = admin_client.post("/api/admin/surveys", json=xuanwu_survey(**overrides))
        assert r.status_code == 201, r.text
        return r.json()

    return _make
