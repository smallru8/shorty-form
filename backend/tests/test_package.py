"""問卷匯出／匯入包（.zip）。"""

import io
import json
import zipfile

import pytest

from app.config import get_settings
from app.uploads import upload_root

from .conftest import xuanwu_survey
from .test_uploads import image_bytes, upload
from .test_users import login

IMPORT = "/api/admin/surveys/import"


def make_zip(files: dict[str, bytes | str | dict], **zkw) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", **zkw) as zf:
        for name, content in files.items():
            if isinstance(content, dict):
                content = json.dumps(content, ensure_ascii=False)
            zf.writestr(name, content)
    return buf.getvalue()


def manifest(survey: dict, **extra) -> dict:
    return {"format": "rg-survey", "version": 1, "survey": survey, **extra}


def do_import(client, data: bytes, headers=None):
    return client.post(IMPORT, files={"file": ("survey.zip", data, "application/zip")}, headers=headers)


def upload_files() -> set[str]:
    root = upload_root()
    return {p.name for p in root.iterdir()} if root.exists() else set()


def errors_of(r) -> list[str]:
    return r.json()["detail"]["errors"]


# ---------------------------------------------------------------- 匯出 → 匯入（往返）


def test_export_import_roundtrip_with_images(admin_client):
    a = upload(admin_client, image_bytes(color=(200, 0, 0))).json()["id"]
    b = upload(admin_client, image_bytes(color=(0, 200, 0))).json()["id"]
    data = xuanwu_survey(title="往返測試", response_policy="once", submit_message="謝謝")
    qs = data["sections"][0]["questions"]
    qs[0]["settings"] = {"option_images": {"是": a, "否": b}, "images": [b, a]}
    qs.insert(1, {"key": "p", "type": "statement", "title": "", "description": "說明\n第二行", "settings": {"images": [a]}})
    src = admin_client.post("/api/admin/surveys", json=data).json()
    admin_client.patch(f"/api/admin/surveys/{src['id']}/status", json={"status": "published"})
    admin_client.post(f"/api/public/surveys/{src['id']}/responses", json={"answers": {"q1": "否"}})

    r = admin_client.get(f"/api/admin/surveys/{src['id']}/package")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert "attachment" in r.headers["content-disposition"]
    assert r.headers["x-package-warnings"] == "0"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(zf.namelist()) == sorted(["survey.json", f"images/{a}", f"images/{b}"])  # 同一張只放一次
    m = json.loads(zf.read("survey.json"))
    assert m["format"] == "rg-survey" and m["version"] == 1
    # 不匯出狀態、識別碼、時間戳記、回覆
    assert not {"id", "status", "created_at", "updated_at", "response_count"} & set(m["survey"])
    q1 = m["survey"]["sections"][0]["questions"][0]
    assert q1["settings"]["option_images"] == {"是": f"images/{a}", "否": f"images/{b}"}
    assert q1["settings"]["images"] == [f"images/{b}", f"images/{a}"]

    before = upload_files()
    r = do_import(admin_client, r.content)
    assert r.status_code == 201, r.text
    new = r.json()
    assert new["id"] != src["id"]
    assert new["status"] == "draft" and new["response_count"] == 0 and new["imported_images"] == 2
    assert new["title"] == "往返測試" and new["response_policy"] == "once" and new["submit_message"] == "謝謝"
    nq1 = new["sections"][0]["questions"][0]
    new_a, new_b = nq1["settings"]["option_images"]["是"], nq1["settings"]["option_images"]["否"]
    assert {new_a, new_b}.isdisjoint({a, b})  # 換成本機新的識別碼
    assert nq1["settings"]["images"] == [new_b, new_a]
    assert new["sections"][0]["questions"][1]["settings"]["images"] == [new_a]
    assert upload_files() - before == {new_a, new_b}
    assert admin_client.get(f"/api/uploads/{new_a}").status_code == 200
    # 題目與條件完整保留
    strip = lambda s: [[(q["key"], q["type"], q["title"], q["visible_if"]) for q in sec["questions"]] for sec in s["sections"]]
    assert strip(new) == strip(src)


def test_export_skips_missing_image_files(admin_client):
    a = upload(admin_client, image_bytes()).json()["id"]
    data = xuanwu_survey()
    data["sections"][0]["questions"][3]["settings"] = {"images": [a]}
    s = admin_client.post("/api/admin/surveys", json=data).json()
    (upload_root() / a).unlink()
    r = admin_client.get(f"/api/admin/surveys/{s['id']}/package")
    assert r.status_code == 200 and r.headers["x-package-warnings"] == "1"
    m = json.loads(zipfile.ZipFile(io.BytesIO(r.content)).read("survey.json"))
    assert "images" not in m["survey"]["sections"][0]["questions"][3]["settings"]


# ---------------------------------------------------------------- AI 撰寫的匯入包


def test_import_handwritten_package_with_omitted_keys(admin_client):
    cat = image_bytes(color=(255, 200, 0))
    survey = {
        "title": "手寫匯入",
        "sections": [
            {
                "questions": [
                    {"type": "statement", "description": "歡迎填寫", "settings": {"images": ["images/banner.png"]}},
                    {"key": "pet", "type": "radio", "title": "你養什麼？", "required": True, "options": ["貓", "狗"],
                     "settings": {"option_images": {"貓": "images/cat.png", "狗": "images/cat.png"}}},
                    {"type": "short_text", "title": "貓叫什麼名字？",
                     "visible_if": {"logic": "and", "conditions": [{"question": "pet", "operator": "eq", "value": "貓"}]}},
                ]
            },
            {"title": "第二頁", "questions": [{"type": "linear_scale", "title": "滿意度", "settings": {"min": 1, "max": 5}}]},
        ],
    }
    # 直接壓縮整個資料夾（survey.json 在唯一一層資料夾內），圖片檔名任意
    data = make_zip({
        "my-survey/survey.json": manifest(survey),
        "my-survey/images/cat.png": cat,
        "my-survey/images/banner.png": image_bytes(color=(0, 0, 255)),
        "my-survey/images/unused.png": image_bytes(),
        "__MACOSX/my-survey/._survey.json": b"junk",
    })
    r = do_import(admin_client, data)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["imported_images"] == 2  # 未引用的圖片不匯入；同一檔案只存一次
    s1, s2 = body["sections"]
    assert s1["key"] and s2["key"] and s1["key"] != s2["key"]
    keys = [q["key"] for q in s1["questions"]]
    assert keys[1] == "pet" and keys[0] and keys[2] and len(set(keys)) == 3
    imgs = s1["questions"][1]["settings"]["option_images"]
    assert imgs["貓"] == imgs["狗"]
    assert s1["questions"][2]["visible_if"]["conditions"][0]["question"] == "pet"
    assert s2["title"] == "第二頁"


# ---------------------------------------------------------------- 錯誤處理


def valid_survey():
    return {"title": "t", "sections": [{"questions": [{"type": "short_text", "title": "Q"}]}]}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a zip", "不是有效的 .zip 檔"),
        (make_zip({"readme.txt": "x"}), "找不到 survey.json"),
        (make_zip({"a/survey.json": manifest(valid_survey()), "b/survey.json": manifest(valid_survey())}), "多個 survey.json"),
        (make_zip({"survey.json": "{bad json"}), "不是有效的 JSON"),
        (make_zip({"survey.json": {"format": "other", "version": 1, "survey": valid_survey()}}), "format 必須是"),
        (make_zip({"survey.json": {"format": "rg-survey", "version": 2, "survey": valid_survey()}}), "不支援的版本"),
        (make_zip({"survey.json": manifest({"title": "t", "sections": []})}), "sections 必須是至少一個區段"),
        (make_zip({"survey.json": manifest(valid_survey()), "../evil.txt": "x"}), "不合法的路徑"),
    ],
)
def test_import_rejects_bad_packages(admin_client, data, message):
    r = do_import(admin_client, data)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert message in detail["message"] + " ".join(detail["errors"]), detail


def test_import_reports_all_problems_with_positions(admin_client):
    survey = {
        "title": "t",
        "status": "published",
        "sections": [
            {
                "questions": [
                    {"type": "radio", "title": "A", "options": ["x"], "visibleIf": None,
                     "settings": {"option_images": {"x": "images/missing.png"}, "colour": 1, "validation": {"kind": "x"}}},
                    {"type": "short_text", "title": "B", "settings": {"images": ["../../etc/passwd", "a" * 32 + ".png", "images/bad.png"]}},
                    {"key": "bad key!", "type": "short_text", "title": "C"},
                ]
            }
        ],
    }
    r = do_import(admin_client, make_zip({"survey.json": manifest(survey), "images/bad.png": b"<svg onload=alert(1)>"}))
    assert r.status_code == 422
    errors = " | ".join(errors_of(r))
    for expected in [
        "問卷：不認得的欄位「status」",
        "第 1 區段第 1 題：不認得的欄位「visibleIf」",
        "第 1 區段第 1 題的 settings：不認得的欄位「colour」",
        "settings.validation：不認得的欄位「kind」",
        "第 1 區段第 1 題選項「x」：zip 內找不到圖片「images/missing.png」",
        "第 1 區段第 2 題：圖片路徑「../../etc/passwd」不合法",
        "必須以 images/ 路徑引用 zip 內的檔案",
        "圖片「images/bad.png」無法使用",
        "第 1 區段第 3 題：key 只能使用",
    ]:
        assert expected in errors, (expected, errors)


def test_import_definition_errors_and_nothing_written(admin_client):
    survey = {"title": "t", "sections": [{"questions": [
        {"type": "short_text", "title": "A", "settings": {"images": ["images/a.png"]},
         "visible_if": {"conditions": [{"question": "later", "operator": "answered"}]}},
        {"key": "later", "type": "radio", "title": "", "options": []},
    ]}]}
    before = upload_files()
    n_before = len(admin_client.get("/api/admin/surveys").json())
    r = do_import(admin_client, make_zip({"survey.json": manifest(survey), "images/a.png": image_bytes()}))
    assert r.status_code == 422
    errors = " | ".join(errors_of(r))
    assert "第 1 區段第 1 題：條件只能引用前面的題目（later）" in errors
    assert "第 1 區段第 2 題：標題不可空白" in errors and "第 1 區段第 2 題：選項不可空白" in errors
    assert upload_files() == before  # 驗證失敗時不寫入圖片
    assert len(admin_client.get("/api/admin/surveys").json()) == n_before


def test_import_pydantic_errors_have_positions(admin_client):
    survey = {"title": "t", "sections": [{"questions": [{"type": "rating", "title": "A"}]}]}
    r = do_import(admin_client, make_zip({"survey.json": manifest(survey)}))
    assert r.status_code == 422
    assert any(e.startswith("第 1 區段第 1 題：type") for e in errors_of(r)), errors_of(r)


def test_import_size_limits(admin_client):
    settings = get_settings()
    saved = settings.import_max_mb
    settings.import_max_mb = 0.001
    try:
        r = do_import(admin_client, make_zip({"survey.json": manifest(valid_survey()), "pad.bin": b"x" * 5000}, compression=zipfile.ZIP_STORED))
        assert r.status_code == 413
    finally:
        settings.import_max_mb = saved
    # 圖片解壓後超過 UPLOAD_MAX_MB（壓縮率極高的檔案）
    survey = valid_survey()
    survey["sections"][0]["questions"][0]["settings"] = {"images": ["images/huge.png"]}
    big = b"\0" * int(settings.upload_max_mb * 1024 * 1024 + 10)
    r = do_import(admin_client, make_zip({"survey.json": manifest(survey), "images/huge.png": big}, compression=zipfile.ZIP_DEFLATED))
    assert r.status_code == 422
    assert any("過大" in e for e in errors_of(r))
    assert do_import(admin_client, b"").status_code == 400


def test_permissions(admin_client):
    s = admin_client.post("/api/admin/surveys", json=xuanwu_survey()).json()
    admin = login(admin_client, "admin", "admin-pass-123")
    admin_client.post("/api/admin/users", json={"username": "viewer2", "password": "pass-1234", "role": "viewer"}, headers=admin)
    viewer = login(admin_client, "viewer2", "pass-1234")
    pkg = admin_client.get(f"/api/admin/surveys/{s['id']}/package", headers=viewer)
    assert pkg.status_code == 200  # 只可讀帳號可匯出
    assert do_import(admin_client, pkg.content, headers=viewer).status_code == 403  # 但不能匯入
    admin_client.headers.pop("Authorization")
    assert admin_client.get(f"/api/admin/surveys/{s['id']}/package").status_code == 401
    assert do_import(admin_client, pkg.content).status_code == 401
