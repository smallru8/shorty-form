"""問卷條件邏輯與答案驗證（純函式，無 DB 依賴）。

前端 frontend/src/logic/ 有對應的 JS 實作，兩邊共用 shared/logic-cases.json 測試案例，
修改任一邊的語意時，另一邊與共用案例都要一起改。

條件格式（visible_if）：
    {"logic": "and" | "or", "conditions": [Rule | Group, ...]}
    Rule  = {"question": <question_key>, "operator": <op>, "value": <any>[, "row": <列名稱>]}

    row 只用於方格題：指定後改以「該列的答案」比較（單選方格為欄名稱，核取方塊格為欄名稱清單），
    例如 {"question": "q5", "row": "服務", "operator": "eq", "value": "滿意"}
    表示「第 5 題『服務』這一列選了『滿意』」。未指定 row 時方格題只適合用 answered / not_answered。

operator：
    eq / neq            等於 / 不等於（多選題：eq = 有勾選該值）
    contains / not_contains   多選題有/沒有勾選；文字題包含/不包含子字串
    in                  答案是 value（list）其中之一（多選題：任一重疊）
    gt / gte / lt / lte 數值比較
    answered / not_answered   有作答 / 未作答

語意：
- 題目依區段、題號順序評估，條件只能引用「前面」的題目（後台儲存時會檢查）。
- 被隱藏的題目視為「未作答」，因此不會觸發後續條件（串接）。
- 除 not_answered 外，所有比較在「未作答」時都為 False（含 neq / not_contains），
  避免被隱藏的題目間接讓其他題目顯示。
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

QUESTION_TYPES = (
    "short_text",
    "paragraph",
    "radio",
    "checkbox",
    "dropdown",
    "linear_scale",
    "grid_radio",
    "grid_checkbox",
    "date",
    "time",
    "statement",
)
# 純顯示題型（後台名稱「段落」）：只顯示標題、說明與圖片，沒有答案、不可必填、不能當條件來源，
# 標題可空白；送出時一律忽略它的答案。它本身仍可設定顯示條件。
DISPLAY_TYPES = ("statement",)
CHOICE_TYPES = ("radio", "checkbox", "dropdown")
TEXT_TYPES = ("short_text", "paragraph")
GRID_TYPES = ("grid_radio", "grid_checkbox")
# 帶入選項：settings.carry_from = 前面某一題的 key，只顯示該題選了的列（方格題）或選項（選擇題）
CARRY_TYPES = ("radio", "checkbox", "dropdown", "grid_radio", "grid_checkbox")
CARRY_SOURCE_TYPES = ("radio", "checkbox", "dropdown")

# 可設定互斥選項的題型：settings.exclusive_options = [選項文字, ...]，選了就不能再選其他選項
EXCLUSIVE_TYPES = ("radio", "checkbox")

# 選項可加圖片的題型；圖片存在 settings.option_images = {選項文字: 圖片識別碼}
# 題目本身的圖片（任何題型，可多張）存在 settings.images = [圖片識別碼, ...]
MAX_QUESTION_IMAGES = 10
IMAGE_OPTION_TYPES = ("radio", "checkbox")
IMAGE_ID_RE = re.compile(r"^[0-9a-f]{32}\.(png|jpg|gif|webp)$")
OPERATORS = (
    "eq",
    "neq",
    "contains",
    "not_contains",
    "in",
    "gt",
    "gte",
    "lt",
    "lte",
    "answered",
    "not_answered",
)
OTHER_VALUE = "__other__"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+\Z")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d\Z")
NUMBER_RE = re.compile(r"^[-+]?(\d+(\.\d*)?|\.\d+)\Z")
INTEGER_RE = re.compile(r"^[-+]?\d+\Z")


# ---------------------------------------------------------------- 條件評估


def is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _to_str(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _to_num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def eval_rule(rule: dict, answers: dict) -> bool:
    op = rule.get("operator")
    value = answers.get(rule.get("question"))
    target = rule.get("value")
    row = rule.get("row")
    if row is not None:
        value = value.get(str(row)) if isinstance(value, dict) else None

    if op == "answered":
        return not is_empty(value)
    if op == "not_answered":
        return is_empty(value)
    if is_empty(value):
        return False

    if op in ("eq", "neq", "contains", "not_contains"):
        if isinstance(value, list):
            hit = _to_str(target) in [_to_str(v) for v in value]
        elif op in ("contains", "not_contains") and isinstance(value, str):
            hit = _to_str(target) in value
        else:
            hit = _to_str(value) == _to_str(target)
        return hit if op in ("eq", "contains") else not hit

    if op == "in":
        targets = [_to_str(t) for t in (target if isinstance(target, list) else [target])]
        values = value if isinstance(value, list) else [value]
        return any(_to_str(v) in targets for v in values)

    if op in ("gt", "gte", "lt", "lte"):
        a, b = _to_num(value), _to_num(target)
        if a is None or b is None:
            return False
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]

    return False


def eval_condition(cond: dict | None, answers: dict) -> bool:
    """None 或空條件 = 永遠顯示。"""
    if not cond:
        return True
    if "conditions" in cond:
        items = cond.get("conditions") or []
        if not items:
            return True
        results = (eval_condition(c, answers) for c in items)
        return any(results) if cond.get("logic") == "or" else all(results)
    return eval_rule(cond, answers)


def carry_list(q: dict) -> list:
    """這題受「帶入選項」篩選的清單：方格題是列，選擇題是選項。"""
    if q.get("type") in GRID_TYPES:
        return list((q.get("settings") or {}).get("rows") or [])
    return list(q.get("options") or [])


def carried_items(q: dict, source_value: Any) -> list:
    """依來源題的答案，回傳這題要顯示的列／選項（保持這題原本的順序）。"""
    values = source_value if isinstance(source_value, list) else [source_value]
    picked = {v for v in values if isinstance(v, str)}
    return [x for x in carry_list(q) if x in picked]


def filter_carried_answer(q: dict, items: list, value: Any) -> Any:
    """去掉答案中已不顯示的列／選項（來源題改選後留下的舊答案）。"""
    if value is None:
        return value
    keep = set(items)
    if q.get("type") in GRID_TYPES:
        if not isinstance(value, dict):
            return value
        return {row: v for row, v in value.items() if row in keep}
    if isinstance(value, list):
        return [v for v in value if v == OTHER_VALUE or v in keep]
    return value if value == OTHER_VALUE or value in keep else None


def carried_question(q: dict, items: list | None) -> dict:
    """套用帶入選項後實際顯示的題目（只換掉列／選項）。"""
    if items is None:
        return q
    if q.get("type") in GRID_TYPES:
        return {**q, "settings": {**(q.get("settings") or {}), "rows": items}}
    return {**q, "options": items}


def compute_visibility(definition: dict, answers: dict) -> dict:
    """回傳 {"sections": [可見區段 key], "questions": [可見題目 key], "answers": 有效答案,
    "carried": {題目 key: 帶入選項後要顯示的列／選項}}。"""
    effective: dict = {}
    visible_sections: list[str] = []
    visible_questions: list[str] = []
    carried: dict = {}
    for section in definition.get("sections", []):
        sec_visible = eval_condition(section.get("visible_if"), effective)
        if sec_visible:
            visible_sections.append(section["key"])
        for q in section.get("questions", []):
            if not sec_visible or not eval_condition(q.get("visible_if"), effective):
                continue
            value = answers.get(q["key"])
            source = (q.get("settings") or {}).get("carry_from")
            if source and q.get("type") in CARRY_TYPES:
                # 帶入選項：只留下來源題選了的列／選項；一個都沒有就整題不顯示
                items = carried_items(q, effective.get(source))
                if not items:
                    continue
                carried[q["key"]] = items
                value = filter_carried_answer(q, items, value)
            visible_questions.append(q["key"])
            if q.get("type") not in DISPLAY_TYPES and not is_empty(value):
                effective[q["key"]] = value
    return {"sections": visible_sections, "questions": visible_questions, "answers": effective, "carried": carried}


# ---------------------------------------------------------------- 答案驗證


def _validate_text(value: str, rule: dict | None) -> str | None:
    if not rule or not rule.get("type"):
        return None
    kind = rule["type"]
    custom = rule.get("message") or None
    lo, hi = rule.get("min"), rule.get("max")

    if kind in ("number", "integer"):
        text = value.strip()
        pattern = INTEGER_RE if kind == "integer" else NUMBER_RE
        if not pattern.match(text):
            return custom or ("請輸入整數" if kind == "integer" else "請輸入數字")
        num = float(text)
        if lo is not None and num < lo:
            return custom or f"數值不可小於 {_to_str(lo)}"
        if hi is not None and num > hi:
            return custom or f"數值不可大於 {_to_str(hi)}"
    elif kind == "length":
        n = len(value)
        if lo is not None and n < lo:
            return custom or f"至少需輸入 {_to_str(lo)} 個字"
        if hi is not None and n > hi:
            return custom or f"最多只能輸入 {_to_str(hi)} 個字"
    elif kind == "email":
        if not EMAIL_RE.match(value.strip()):
            return custom or "請輸入有效的 Email"
    elif kind == "regex":
        try:
            if not re.fullmatch(rule.get("pattern") or "", value):
                return custom or "格式不正確"
        except re.error:
            return None
    return None


def validate_answer(question: dict, value: Any, other_text: Any = None) -> str | None:
    """驗證單題答案（已確定非空），回傳錯誤訊息或 None。"""
    qtype = question["type"]
    options = [str(o) for o in question.get("options") or []]
    settings = question.get("settings") or {}
    allow_other = bool(settings.get("has_other")) and qtype in ("radio", "checkbox")

    def check_other() -> str | None:
        if not isinstance(other_text, str) or other_text.strip() == "":
            return "請填寫「其他」的內容"
        return None

    if qtype in TEXT_TYPES:
        if not isinstance(value, str):
            return "答案格式錯誤"
        if len(value) > 10000:
            return "內容過長"
        return _validate_text(value, settings.get("validation"))

    if qtype in ("radio", "dropdown"):
        if not isinstance(value, str):
            return "答案格式錯誤"
        if value == OTHER_VALUE and allow_other:
            return check_other()
        if value not in options:
            return "請選擇有效的選項"
        return None

    if qtype == "checkbox":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return "答案格式錯誤"
        if len(set(value)) != len(value):
            return "選項重複"
        for v in value:
            if v == OTHER_VALUE and allow_other:
                err = check_other()
                if err:
                    return err
            elif v not in options:
                return "請選擇有效的選項"
        # 互斥選項（例如「以上皆無」）只能單獨選，選了就不受「至少選幾項」限制
        exclusive = settings.get("exclusive_options") if isinstance(settings.get("exclusive_options"), list) else []
        picked = next((v for v in value if v in exclusive), None)
        if picked is not None:
            return f"「{picked}」不能與其他選項同時選擇" if len(value) > 1 else None
        lo, hi = settings.get("min_select"), settings.get("max_select")
        if lo and len(value) < lo:
            return f"至少需選擇 {lo} 項"
        if hi and len(value) > hi:
            return f"最多只能選擇 {hi} 項"
        return None

    if qtype == "linear_scale":
        if isinstance(value, bool) or not isinstance(value, int):
            return "答案格式錯誤"
        lo, hi = int(settings.get("min", 1)), int(settings.get("max", 5))
        if not lo <= value <= hi:
            return f"請選擇 {lo} 到 {hi} 之間的數值"
        return None

    if qtype in GRID_TYPES:
        rows = [str(r) for r in settings.get("rows") or []]
        cols = [str(c) for c in settings.get("columns") or []]
        if not isinstance(value, dict):
            return "答案格式錯誤"
        for row, sel in value.items():
            if row not in rows:
                return "答案格式錯誤"
            picked = sel if qtype == "grid_checkbox" else [sel]
            if not isinstance(picked, list) or any(c not in cols for c in picked):
                return "請選擇有效的選項"
        if question.get("required"):
            answered = [r for r in rows if not is_empty(value.get(r))]
            if len(answered) < len(rows):
                return "每一列都需要作答"
        return None

    if qtype == "date":
        if not isinstance(value, str) or not DATE_RE.match(value):
            return "請輸入有效的日期"
        try:
            date.fromisoformat(value)
        except ValueError:
            return "請輸入有效的日期"
        return None

    if qtype == "time":
        if not isinstance(value, str) or not TIME_RE.match(value):
            return "請輸入有效的時間"
        return None

    return "未知的題型"


def _normalize(question: dict, value: Any) -> Any:
    """去除格子題空列等雜訊，讓保存的資料乾淨。"""
    if question["type"] in GRID_TYPES and isinstance(value, dict):
        return {k: v for k, v in value.items() if not is_empty(v)}
    return value


def validate_submission(definition: dict, answers: dict, others: dict | None = None) -> dict:
    """後端最終驗證：依條件計算可見題目、檢查必填與格式。

    回傳 {"answers": 乾淨答案, "others": 乾淨其他文字, "errors": {question_key: 訊息}}。
    隱藏題目的答案一律丟棄，隱藏題目的必填也不生效。
    """
    answers = answers if isinstance(answers, dict) else {}
    others = others if isinstance(others, dict) else {}
    questions = {q["key"]: q for s in definition.get("sections", []) for q in s.get("questions", [])}

    cleaned = {k: _normalize(questions[k], v) for k, v in answers.items() if k in questions}
    visible = compute_visibility(definition, cleaned)

    out_answers: dict = {}
    out_others: dict = {}
    errors: dict = {}
    for key in visible["questions"]:
        # 帶入選項的題目只驗證實際顯示的列／選項；答案已去掉不顯示的部分
        q = carried_question(questions[key], visible["carried"].get(key))
        if q.get("type") in DISPLAY_TYPES:
            continue  # 純顯示，沒有答案也不檢查必填
        value = visible["answers"].get(key)
        if is_empty(value):
            if q.get("required"):
                errors[key] = "此題為必填"
            continue
        err = validate_answer(q, value, others.get(key))
        if err:
            errors[key] = err
            continue
        out_answers[key] = value
        uses_other = value == OTHER_VALUE or (isinstance(value, list) and OTHER_VALUE in value)
        if uses_other:
            out_others[key] = str(others.get(key, "")).strip()
    return {"answers": out_answers, "others": out_others, "errors": errors}


# ---------------------------------------------------------------- 定義檢查（後台儲存）


def normalize_question_settings(settings: dict) -> dict:
    """舊格式相容：settings.image（單張）併入 settings.images（多張），空清單則移除。"""
    if not isinstance(settings, dict):
        return settings
    legacy = settings.pop("image", None)
    if legacy:
        images = settings.get("images")
        images = list(images) if isinstance(images, list) else []
        if legacy not in images:
            images.insert(0, legacy)
        settings["images"] = images
    if settings.get("images") == []:
        settings.pop("images")
    return settings


def normalize_display_question(question: dict) -> dict:
    """段落（純顯示）不需要的設定一律清除：不可必填、沒有選項，設定只保留題目圖片。"""
    if question.get("type") in DISPLAY_TYPES:
        question["required"] = False
        question["options"] = []
        settings = question.get("settings") or {}
        question["settings"] = {"images": settings["images"]} if settings.get("images") else {}
    return question


def _iter_rules(cond: dict | None):
    if not cond:
        return
    if "conditions" in cond:
        for c in cond.get("conditions") or []:
            yield from _iter_rules(c)
    else:
        yield cond


def validate_definition(definition: dict) -> list[str]:
    """檢查問卷結構，回傳錯誤訊息清單（空 = 合法）。"""
    return [item["message"] for item in validate_definition_items(definition)]


def validate_definition_items(definition: dict) -> list[dict]:
    """同 validate_definition，但每筆錯誤附上位置，讓後台把訊息顯示在對應的區段或題目旁。

    回傳 [{"message": 完整訊息, "detail": 不含位置前綴的訊息,
           "section_index": 0 起算或 None, "question_index": 0 起算或 None,
           "section": 區段 key 或 None, "question": 題目 key 或 None}]
    """
    errors: list[str] = []
    # 位置前綴（例如「第 1 區段第 2 題」）→ (區段索引, 題目索引, 區段 key, 題目 key)
    places: dict[str, tuple] = {}
    seen_sections: set[str] = set()
    seen: dict[str, dict] = {}  # 目前位置之前的題目

    def check_condition(cond: dict | None, where: str) -> None:
        for rule in _iter_rules(cond):
            ref = rule.get("question")
            if rule.get("operator") not in OPERATORS:
                errors.append(f"{where}：條件運算子不正確")
            if ref not in seen:
                errors.append(f"{where}：條件只能引用前面的題目（{ref}）")
            elif seen[ref].get("type") in DISPLAY_TYPES:
                errors.append(f"{where}：條件不能引用「段落」（純顯示，沒有答案）")
            elif rule.get("row") is not None:
                source = seen[ref]
                rows = [str(r) for r in (source.get("settings") or {}).get("rows") or []]
                if source.get("type") not in GRID_TYPES:
                    errors.append(f"{where}：只有方格題的條件可以指定列")
                elif str(rule["row"]) not in rows:
                    errors.append(f"{where}：條件引用的列「{rule['row']}」不存在")

    sections = definition.get("sections") or []
    if not sections:
        errors.append("問卷至少需要一個區段")
    for si, section in enumerate(sections, 1):
        skey = section.get("key")
        if not skey or skey in seen_sections:
            errors.append(f"第 {si} 區段：key 重複或空白")
        seen_sections.add(skey)
        places[f"第 {si} 區段"] = (si - 1, None, skey, None)
        check_condition(section.get("visible_if"), f"第 {si} 區段")

        for qi, q in enumerate(section.get("questions") or [], 1):
            where = f"第 {si} 區段第 {qi} 題"
            key, qtype = q.get("key"), q.get("type")
            places[where] = (si - 1, qi - 1, skey, key)
            settings = q.get("settings") or {}
            if not key or key in seen:
                errors.append(f"{where}：key 重複或空白")
            if qtype not in QUESTION_TYPES:
                errors.append(f"{where}：題型不正確")
            if qtype not in DISPLAY_TYPES and not str(q.get("title") or "").strip():
                errors.append(f"{where}：標題不可空白")
            check_condition(q.get("visible_if"), where)

            if qtype in CHOICE_TYPES:
                opts = [str(o).strip() for o in q.get("options") or []]
                if not opts or any(o == "" for o in opts):
                    errors.append(f"{where}：選項不可空白")
                if len(set(opts)) != len(opts):
                    errors.append(f"{where}：選項不可重複")
                if OTHER_VALUE in opts:
                    errors.append(f"{where}：選項名稱不可使用保留字")
            question_images = settings.get("images")
            if question_images is not None:
                if not isinstance(question_images, list):
                    errors.append(f"{where}：題目圖片格式錯誤")
                else:
                    if len(question_images) > MAX_QUESTION_IMAGES:
                        errors.append(f"{where}：題目圖片最多 {MAX_QUESTION_IMAGES} 張")
                    if any(not isinstance(i, str) or not IMAGE_ID_RE.fullmatch(i) for i in question_images):
                        errors.append(f"{where}：題目圖片無效，請重新上傳")
            images = settings.get("option_images")
            if images:
                if qtype not in IMAGE_OPTION_TYPES:
                    errors.append(f"{where}：只有單選、多選題的選項可以加圖片")
                elif not isinstance(images, dict):
                    errors.append(f"{where}：選項圖片格式錯誤")
                else:
                    opts = [str(o) for o in q.get("options") or []]
                    for label, image_id in images.items():
                        if label not in opts:
                            errors.append(f"{where}：圖片對應的選項「{label}」不存在")
                        if not isinstance(image_id, str) or not IMAGE_ID_RE.fullmatch(image_id):
                            errors.append(f"{where}：選項「{label}」的圖片無效，請重新上傳")
            exclusive = settings.get("exclusive_options")
            if exclusive:
                if qtype not in EXCLUSIVE_TYPES:
                    errors.append(f"{where}：只有單選、多選題可以設定互斥選項")
                elif not isinstance(exclusive, list) or not all(isinstance(x, str) for x in exclusive):
                    errors.append(f"{where}：互斥選項格式錯誤")
                else:
                    opts = [str(o) for o in q.get("options") or []]
                    for label in exclusive:
                        if label not in opts:
                            errors.append(f"{where}：互斥選項「{label}」不存在")
                    if len(set(exclusive)) != len(exclusive):
                        errors.append(f"{where}：互斥選項不可重複")
            carry = settings.get("carry_from")
            if carry:
                if qtype not in CARRY_TYPES:
                    errors.append(f"{where}：只有單選、多選、下拉選單與方格題可以帶入選項")
                elif not isinstance(carry, str) or carry not in seen:
                    errors.append(f"{where}：帶入選項只能引用前面的題目（{carry}）")
                elif seen[carry].get("type") not in CARRY_SOURCE_TYPES:
                    errors.append(f"{where}：帶入選項的來源必須是單選、多選或下拉選單")
                else:
                    source_options = [str(o) for o in seen[carry].get("options") or []]
                    kind = "列" if qtype in GRID_TYPES else "選項"
                    for item in carry_list(q):
                        if str(item) not in source_options:
                            errors.append(f"{where}：{kind}「{item}」不是來源題目的選項，不會顯示")
            if qtype == "linear_scale":
                lo, hi = settings.get("min", 1), settings.get("max", 5)
                if lo not in (0, 1) or not isinstance(hi, int) or not 2 <= hi <= 10:
                    errors.append(f"{where}：線性刻度範圍需為 0~1 到 2~10")
            if qtype in GRID_TYPES:
                rows = settings.get("rows") or []
                cols = settings.get("columns") or []
                if not rows or not cols:
                    errors.append(f"{where}：方格題需要至少一列與一欄")
                if len(set(rows)) != len(rows) or len(set(cols)) != len(cols):
                    errors.append(f"{where}：列或欄不可重複")
            rule = settings.get("validation")
            if qtype in TEXT_TYPES and rule and rule.get("type") == "regex":
                try:
                    re.compile(rule.get("pattern") or "")
                except re.error:
                    errors.append(f"{where}：正規表示式格式錯誤")
            if key:
                seen[key] = q

    items = []
    for message in errors:
        prefix, sep, detail = message.partition("：")
        si, qi, skey, qkey = places.get(prefix, (None, None, None, None)) if sep else (None, None, None, None)
        items.append({
            "message": message,
            "detail": detail if si is not None else message,
            "section_index": si,
            "question_index": qi,
            "section": skey,
            "question": qkey,
        })
    return items
