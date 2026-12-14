"""條件邏輯與驗證：跑前後端共用的 shared/logic-cases.json。"""

import json
from pathlib import Path

import pytest

from app.logic import compute_visibility, eval_rule, validate_definition, validate_submission

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared" / "logic-cases.json").read_text("utf-8"))
DEFS = CASES["definitions"]


@pytest.mark.parametrize("case", CASES["visibility"], ids=lambda c: c["name"])
def test_visibility(case):
    result = compute_visibility(DEFS[case["definition"]], case["answers"])
    assert result["questions"] == case["visible"]
    if "sections" in case:
        assert result["sections"] == case["sections"]
    if "carried" in case:
        assert result["carried"] == case["carried"]


@pytest.mark.parametrize("case", CASES["validation"], ids=lambda c: c["name"])
def test_validation(case):
    result = validate_submission(DEFS[case["definition"]], case["answers"], case.get("others", {}))
    assert sorted(result["errors"]) == sorted(case["errors"])
    assert sorted(result["answers"]) == sorted(case["saved"])
    assert sorted(result["others"]) == sorted(case.get("saved_others", []))
    if "saved_values" in case:
        assert result["answers"] == case["saved_values"]


def test_unknown_operator_is_false():
    assert eval_rule({"question": "a", "operator": "bogus", "value": 1}, {"a": 1}) is False


def test_definition_rejects_forward_reference():
    errors = validate_definition({
        "sections": [{"key": "s", "questions": [
            {"key": "a", "type": "short_text", "title": "A",
             "visible_if": {"conditions": [{"question": "b", "operator": "answered"}]}},
            {"key": "b", "type": "short_text", "title": "B"},
        ]}]
    })
    assert any("前面的題目" in e for e in errors)


def test_definition_rejects_self_reference_and_duplicates():
    errors = validate_definition({
        "sections": [{"key": "s", "questions": [
            {"key": "a", "type": "radio", "title": "A", "options": ["x", "x"],
             "visible_if": {"conditions": [{"question": "a", "operator": "answered"}]}},
            {"key": "a", "type": "short_text", "title": "dup"},
        ]}]
    })
    joined = " ".join(errors)
    assert "前面的題目" in joined and "選項不可重複" in joined and "key 重複" in joined


def test_definition_checks_types():
    errors = validate_definition({
        "sections": [{"key": "s", "questions": [
            {"key": "a", "type": "radio", "title": "A", "options": []},
            {"key": "b", "type": "linear_scale", "title": "B", "settings": {"min": 3, "max": 20}},
            {"key": "c", "type": "grid_radio", "title": "C", "settings": {"rows": [], "columns": ["x"]}},
            {"key": "d", "type": "short_text", "title": "D", "settings": {"validation": {"type": "regex", "pattern": "("}}},
            {"key": "e", "type": "short_text", "title": "  "},
        ]}]
    })
    assert len(errors) == 5


def test_definition_requires_section():
    assert validate_definition({"sections": []}) == ["問卷至少需要一個區段"]


def _grid_definition(rule):
    return {"sections": [{"key": "s", "questions": [
        {"key": "g", "type": "grid_radio", "title": "G", "settings": {"rows": ["r1", "r2"], "columns": ["c1", "c2"]}},
        {"key": "r", "type": "radio", "title": "R", "options": ["x", "y"]},
        {"key": "t", "type": "short_text", "title": "T", "visible_if": {"conditions": [rule]}},
    ]}]}


def test_definition_accepts_grid_row_condition():
    assert validate_definition(_grid_definition({"question": "g", "row": "r2", "operator": "eq", "value": "c1"})) == []


@pytest.mark.parametrize(
    ("rule", "message"),
    [
        ({"question": "g", "row": "不存在", "operator": "eq", "value": "c1"}, "列「不存在」不存在"),
        ({"question": "r", "row": "r1", "operator": "eq", "value": "x"}, "只有方格題"),
    ],
)
def test_definition_rejects_bad_grid_row(rule, message):
    errors = validate_definition(_grid_definition(rule))
    assert any(message in e for e in errors), errors


def test_grid_row_rule_on_non_dict_answer_is_false():
    rule = {"question": "g", "row": "r1", "operator": "eq", "value": "c1"}
    assert eval_rule(rule, {"g": "c1"}) is False
    assert eval_rule({**rule, "operator": "not_answered"}, {"g": "c1"}) is True


def test_normalize_question_settings():
    from app.logic import normalize_question_settings

    img = "a" * 32 + ".png"
    other = "b" * 32 + ".png"
    assert normalize_question_settings({"image": img}) == {"images": [img]}
    assert normalize_question_settings({"image": img, "images": [other]}) == {"images": [img, other]}
    assert normalize_question_settings({"image": img, "images": [img]}) == {"images": [img]}
    assert normalize_question_settings({"images": [], "min": 1}) == {"min": 1}
    assert normalize_question_settings({"image": None}) == {}


def _exclusive_definition(qtype="checkbox", exclusive=("都沒有",), options=("A", "B", "都沒有")):
    return {"sections": [{"key": "s", "questions": [
        {"key": "q", "type": qtype, "title": "Q", "options": list(options),
         "settings": {"exclusive_options": list(exclusive)}},
    ]}]}


def test_definition_accepts_exclusive_options():
    assert validate_definition(_exclusive_definition()) == []
    assert validate_definition(_exclusive_definition("radio")) == []


@pytest.mark.parametrize(
    ("definition", "message"),
    [
        (_exclusive_definition(exclusive=["不存在"]), "互斥選項「不存在」不存在"),
        (_exclusive_definition(exclusive=["都沒有", "都沒有"]), "互斥選項不可重複"),
        (_exclusive_definition("dropdown"), "只有單選、多選題可以設定互斥選項"),
        (_exclusive_definition(exclusive=[1]), "互斥選項格式錯誤"),
    ],
)
def test_definition_rejects_bad_exclusive_options(definition, message):
    errors = validate_definition(definition)
    assert any(message in e for e in errors), errors


def _carry_definition(target, source_type="checkbox"):
    return {"sections": [{"key": "s", "questions": [
        {"key": "used", "type": source_type, "title": "用過", "options": ["匯入", "刪除"]},
        {"key": "t", "title": "T", **target},
    ]}]}


def test_definition_accepts_carry_from():
    grid = {"type": "grid_radio", "settings": {"carry_from": "used", "rows": ["匯入", "刪除"], "columns": ["是", "否"]}}
    assert validate_definition(_carry_definition(grid)) == []
    choice = {"type": "checkbox", "options": ["刪除"], "settings": {"carry_from": "used"}}
    assert validate_definition(_carry_definition(choice, "radio")) == []


@pytest.mark.parametrize(
    ("definition", "message"),
    [
        (_carry_definition({"type": "short_text", "settings": {"carry_from": "used"}}), "只有單選、多選、下拉選單與方格題可以帶入選項"),
        (_carry_definition({"type": "radio", "options": ["匯入"], "settings": {"carry_from": "zzz"}}), "帶入選項只能引用前面的題目"),
        (_carry_definition({"type": "radio", "options": ["匯入"], "settings": {"carry_from": "t"}}), "帶入選項只能引用前面的題目"),
        (_carry_definition({"type": "radio", "options": ["匯入", "新增"], "settings": {"carry_from": "used"}}), "選項「新增」不是來源題目的選項"),
        (_carry_definition({"type": "grid_radio", "settings": {"carry_from": "used", "rows": ["x"], "columns": ["1"]}}), "列「x」不是來源題目的選項"),
    ],
)
def test_definition_rejects_bad_carry_from(definition, message):
    errors = validate_definition(definition)
    assert any(message in e for e in errors), errors


def test_definition_rejects_carry_from_non_choice_source():
    d = {"sections": [{"key": "s", "questions": [
        {"key": "g", "type": "grid_radio", "title": "G", "settings": {"rows": ["r"], "columns": ["c"]}},
        {"key": "t", "type": "radio", "title": "T", "options": ["r"], "settings": {"carry_from": "g"}},
    ]}]}
    assert any("帶入選項的來源必須是單選、多選或下拉選單" in e for e in validate_definition(d))
