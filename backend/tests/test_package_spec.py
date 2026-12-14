"""規格文件（.claude/skills/survey-package）與伺服器實作一致：

- 範例資料夾以 pack_survey.py 打包後，伺服器可以匯入
- 伺服器匯出的 zip，pack_survey.py 檢查通過
- 錯誤案例：pack_survey.py 與伺服器都拒絕

部署到伺服器的套件不含 .claude/，找不到工具時略過（在開發機執行）。
"""

import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest

from .conftest import xuanwu_survey
from .test_package import do_import, make_zip, manifest
from .test_uploads import image_bytes, upload

SKILL = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "survey-package"
if not (SKILL / "pack_survey.py").is_file():
    pytest.skip("找不到 .claude/skills/survey-package（部署環境不含規格文件）", allow_module_level=True)

spec = importlib.util.spec_from_file_location("pack_survey", SKILL / "pack_survey.py")
pack_survey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack_survey)


def tool_check(data: bytes, tmp_path: Path):
    path = tmp_path / "pkg.zip"
    path.write_bytes(data)
    return pack_survey.check_path(path, pack_survey.DEFAULT_MAX_IMAGE_MB)


def test_example_packs_and_imports(admin_client, tmp_path):
    out = tmp_path / "example.zip"
    names = pack_survey.pack(SKILL / "example", out)
    assert names[0] == "survey.json" and len(names) == 4
    errors, warnings = tool_check(out.read_bytes(), tmp_path)
    assert errors == [] and warnings == []
    r = do_import(admin_client, out.read_bytes())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["title"] == "新版介面意見調查（範例）" and body["imported_images"] == 3
    types = {q["type"] for s in body["sections"] for q in s["questions"]}
    assert types == set(pack_survey.QUESTION_TYPES)  # 範例涵蓋所有題型
    assert pack_survey.QUESTION_TYPES == set(__import__("app.logic", fromlist=["x"]).QUESTION_TYPES)


def test_server_export_passes_tool_check(admin_client, tmp_path):
    img = upload(admin_client, image_bytes()).json()["id"]
    data = xuanwu_survey()
    data["sections"][0]["questions"][0]["settings"] = {"option_images": {"是": img}, "images": [img]}
    s = admin_client.post("/api/admin/surveys", json=data).json()
    pkg = admin_client.get(f"/api/admin/surveys/{s['id']}/package").content
    errors, _ = tool_check(pkg, tmp_path)
    assert errors == []


BASE = {"title": "t", "sections": [{"questions": [{"key": "a", "type": "radio", "title": "A", "options": ["x", "y"]}]}]}


def with_question(q):
    s = json.loads(json.dumps(BASE))
    s["sections"][0]["questions"].append(q)
    return s


@pytest.mark.parametrize(
    "survey",
    [
        {**BASE, "status": "published"},  # 不認得的欄位
        with_question({"type": "short_text", "title": "B", "visibleIf": None}),
        with_question({"type": "rating", "title": "B"}),
        with_question({"type": "short_text", "title": ""}),
        with_question({"type": "radio", "title": "B", "options": []}),
        with_question({"type": "radio", "title": "B", "options": ["x", "x"]}),
        with_question({"type": "linear_scale", "title": "B", "settings": {"min": 2, "max": 5}}),
        with_question({"type": "grid_radio", "title": "B", "settings": {"rows": [], "columns": ["c"]}}),
        with_question({"type": "dropdown", "title": "B", "options": ["x"], "settings": {"option_images": {"x": "images/a.png"}}}),
        with_question({"type": "short_text", "title": "B", "settings": {"images": ["../a.png"]}}),
        with_question({"type": "short_text", "title": "B", "settings": {"images": ["images/missing.png"]}}),
        with_question({"type": "short_text", "title": "B", "settings": {"images": ["images/a.png"] * 11}}),
        with_question({"type": "short_text", "title": "B", "visible_if": {"conditions": [{"question": "zzz", "operator": "answered"}]}}),
        with_question({"type": "short_text", "title": "B", "visible_if": {"conditions": [{"question": "a", "operator": "between", "value": 1}]}}),
        with_question({"type": "short_text", "title": "B", "visible_if": {"conditions": [{"question": "a", "operator": "eq", "value": "x", "row": "r"}]}}),
        with_question({"key": "a", "type": "short_text", "title": "dup key"}),
        with_question({"type": "checkbox", "title": "B", "options": ["x"], "settings": {"exclusive_options": ["沒有"]}}),
        with_question({"type": "dropdown", "title": "B", "options": ["x"], "settings": {"exclusive_options": ["x"]}}),
        with_question({"type": "grid_radio", "title": "B", "settings": {"carry_from": "a", "rows": ["z"], "columns": ["c"]}}),
        with_question({"type": "radio", "title": "B", "options": ["x"], "settings": {"carry_from": "nope"}}),
        with_question({"type": "short_text", "title": "B", "settings": {"carry_from": "a"}}),
    ],
)
def test_tool_and_server_both_reject(admin_client, tmp_path, survey):
    data = make_zip({"survey.json": manifest(survey), "images/a.png": image_bytes()})
    errors, _ = tool_check(data, tmp_path)
    assert errors, "pack_survey.py 應該要拒絕"
    r = do_import(admin_client, data)
    assert r.status_code == 422, r.text


def test_tool_stricter_condition_value_check(tmp_path):
    """條件值不是選項時伺服器仍接受（條件永遠不成立），工具會提早指出，方便 AI 修正。"""
    survey = with_question({"type": "short_text", "title": "B",
                            "visible_if": {"conditions": [{"question": "a", "operator": "eq", "value": "X"}]}})
    errors, _ = tool_check(make_zip({"survey.json": manifest(survey)}), tmp_path)
    assert any("不是題目 a 的選項" in e for e in errors)


def test_tool_reads_folder_zip(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("folder/survey.json", json.dumps(manifest(BASE)))
    errors, _ = tool_check(buf.getvalue(), tmp_path)
    assert errors == []
