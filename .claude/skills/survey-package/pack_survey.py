#!/usr/bin/env python3
"""rg-survey 問卷匯入包（.zip）檢查與打包工具。只使用 Python 標準函式庫（3.9+）。

用法：
    python pack_survey.py init  <資料夾>              建立範本（survey.json + images/）
    python pack_survey.py check <資料夾或 .zip>       依規格檢查，列出所有問題
    python pack_survey.py pack  <資料夾> [-o 輸出.zip]  檢查通過後打包成 .zip

規格見同目錄 SKILL.md。這裡的檢查與伺服器規則一致，但圖片只檢查格式與大小；
伺服器匯入時還會實際解碼圖片，並再做一次完整驗證，以伺服器的結果為準。
"""

from __future__ import annotations

import argparse
import io
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path
from typing import Callable

FORMAT = "rg-survey"
VERSION = 1
MANIFEST = "survey.json"

QUESTION_TYPES = {
    "short_text", "paragraph", "radio", "checkbox", "dropdown", "linear_scale",
    "grid_radio", "grid_checkbox", "date", "time", "statement",
}
CHOICE_TYPES = {"radio", "checkbox", "dropdown"}
TEXT_TYPES = {"short_text", "paragraph"}
GRID_TYPES = {"grid_radio", "grid_checkbox"}
IMAGE_OPTION_TYPES = {"radio", "checkbox"}
DISPLAY_TYPES = {"statement"}
OPERATORS = {"eq", "neq", "contains", "not_contains", "in", "gt", "gte", "lt", "lte", "answered", "not_answered"}
VALIDATION_TYPES = {"number", "integer", "length", "email", "regex"}
OTHER_VALUE = "__other__"
MAX_QUESTION_IMAGES = 10

MANIFEST_FIELDS = {"format", "version", "exported_at", "generator", "survey"}
SURVEY_FIELDS = {"title", "description", "start_at", "end_at", "require_account", "require_login",
                 "response_policy", "submit_message", "sections"}
SECTION_FIELDS = {"key", "title", "description", "visible_if", "questions"}
QUESTION_FIELDS = {"key", "type", "title", "description", "required", "options", "settings", "visible_if"}
GROUP_FIELDS = {"logic", "conditions"}
RULE_FIELDS = {"question", "operator", "value", "row"}
SETTINGS_FIELDS = {"has_other", "min_select", "max_select", "min", "max", "min_label", "max_label",
                   "rows", "columns", "validation", "option_images", "images", "exclusive_options",
                   "carry_from"}
VALIDATION_FIELDS = {"type", "min", "max", "pattern", "message"}
KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$")
IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")

DEFAULT_MAX_IMAGE_MB = 5  # 伺服器 UPLOAD_MAX_MB 預設值
DEFAULT_MAX_ZIP_MB = 50  # 伺服器 IMPORT_MAX_MB 預設值


def _is_image(data: bytes) -> bool:
    return data.startswith(IMAGE_MAGIC) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def _rules(cond):
    if isinstance(cond, dict):
        if "conditions" in cond:
            for c in cond.get("conditions") or []:
                yield from _rules(c)
        else:
            yield cond


def validate(manifest, read_file: Callable[[str], bytes | None], max_image_mb: float = DEFAULT_MAX_IMAGE_MB):
    """回傳 (errors, warnings)。read_file(相對路徑) 回傳檔案內容，不存在時回傳 None。"""
    errors: list[str] = []
    warnings: list[str] = []
    err = errors.append

    def unknown(obj, allowed, where):
        for k in obj:
            if k not in allowed:
                err(f"{where}：不認得的欄位「{k}」")

    if not isinstance(manifest, dict):
        return ["survey.json 最外層必須是物件"], []
    unknown(manifest, MANIFEST_FIELDS, "survey.json")
    if manifest.get("format") != FORMAT:
        err(f'survey.json 的 format 必須是 "{FORMAT}"')
    if manifest.get("version") != VERSION:
        err(f"survey.json 的 version 必須是 {VERSION}")
    survey = manifest.get("survey")
    if not isinstance(survey, dict):
        return errors + ["survey.json 缺少 survey 物件"], warnings

    unknown(survey, SURVEY_FIELDS, "問卷")
    title = survey.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 255:
        err("問卷：title 必填（1–255 字）")
    for f in ("description", "submit_message"):
        if f in survey and not isinstance(survey[f], str):
            err(f"問卷：{f} 必須是字串")
    for f in ("require_account", "require_login"):
        if f in survey and not isinstance(survey[f], bool):
            err(f"問卷：{f} 必須是 true / false")
    if survey.get("response_policy", "multiple") not in ("multiple", "once", "overwrite"):
        err("問卷：response_policy 只能是 multiple、once、overwrite")
    for f in ("start_at", "end_at"):
        v = survey.get(f)
        if v is not None and (not isinstance(v, str) or not ISO_RE.match(v)):
            err(f"問卷：{f} 必須是含時區的 ISO 8601 時間（例如 2027-01-01T09:00:00+08:00）或 null")
    if isinstance(survey.get("start_at"), str) and isinstance(survey.get("end_at"), str):
        if ISO_RE.match(survey["start_at"]) and ISO_RE.match(survey["end_at"]):
            from datetime import datetime
            fix = lambda s: s.replace("Z", "+00:00")
            if datetime.fromisoformat(fix(survey["start_at"])) >= datetime.fromisoformat(fix(survey["end_at"])):
                err("問卷：結束時間必須晚於開始時間")

    sections = survey.get("sections")
    if not isinstance(sections, list) or not sections:
        return errors + ["問卷：sections 必須是至少一個區段的陣列"], warnings

    seen_keys: set[str] = set()
    before: dict[str, dict] = {}  # 目前位置之前的題目
    images_used: dict[str, int] = {}
    image_cache: dict[str, bool] = {}

    def check_image(ref, where):
        if not isinstance(ref, str) or "\\" in ref or ref.startswith("/"):
            err(f"{where}：圖片路徑「{ref}」不合法，必須是 images/ 底下的相對路徑")
            return
        norm = posixpath.normpath(ref)
        if not norm.startswith("images/") or norm.startswith("../"):
            err(f"{where}：圖片路徑「{ref}」不合法，必須是 images/ 底下的相對路徑")
            return
        if norm not in image_cache:
            data = read_file(norm)
            if data is None:
                err(f"{where}：找不到圖片「{norm}」")
                image_cache[norm] = False
                return
            ok = True
            if not _is_image(data):
                err(f"{where}：「{norm}」不是 PNG、JPEG、GIF 或 WebP 圖片（不接受 SVG）")
                ok = False
            if len(data) > max_image_mb * 1024 * 1024:
                err(f"{where}：「{norm}」超過 {max_image_mb} MB")
                ok = False
            image_cache[norm] = ok
        images_used[norm] = images_used.get(norm, 0) + 1

    def check_condition(cond, where):
        if cond is None:
            return
        if not isinstance(cond, dict):
            err(f"{where}：visible_if 必須是物件或 null")
            return
        if "conditions" in cond:
            unknown(cond, GROUP_FIELDS, f"{where}的條件群組")
            if cond.get("logic", "and") not in ("and", "or"):
                err(f"{where}：條件群組的 logic 只能是 and 或 or")
            if not isinstance(cond.get("conditions"), list):
                err(f"{where}：conditions 必須是陣列")
                return
            for c in cond["conditions"]:
                check_condition(c, where)
            return
        unknown(cond, RULE_FIELDS, f"{where}的條件")
        ref, op = cond.get("question"), cond.get("operator")
        if op not in OPERATORS:
            err(f"{where}：條件運算子「{op}」不正確")
        if ref not in before:
            err(f"{where}：條件只能引用前面的題目（{ref}），且該題必須有 key")
            return
        src = before[ref]
        stype = src.get("type")
        if stype in DISPLAY_TYPES:
            err(f"{where}：條件不能引用「段落」（{ref}）")
            return
        row = cond.get("row")
        if row is not None:
            if stype not in GRID_TYPES:
                err(f"{where}：只有方格題的條件可以指定 row")
            elif row not in ((src.get("settings") or {}).get("rows") or []):
                err(f"{where}：條件引用的列「{row}」不存在")
        needs_value = op not in ("answered", "not_answered")
        value = cond.get("value")
        if needs_value and value is None:
            err(f"{where}：運算子 {op} 需要 value")
        if op == "in" and needs_value and not isinstance(value, list):
            err(f"{where}：運算子 in 的 value 必須是陣列")
        # 選項類：value 必須是存在的選項（否則條件永遠不成立）
        if needs_value and value is not None:
            choices = None
            if stype in CHOICE_TYPES:
                choices = list(src.get("options") or [])
                if (src.get("settings") or {}).get("has_other"):
                    choices.append(OTHER_VALUE)
            elif stype in GRID_TYPES and row is not None:
                choices = list((src.get("settings") or {}).get("columns") or [])
            if choices is not None and op in ("eq", "neq", "in"):
                for v in value if isinstance(value, list) else [value]:
                    if v not in choices:
                        err(f"{where}：條件的值「{v}」不是題目 {ref} 的選項（大小寫、空白需完全一致）")
            if stype == "linear_scale" and op in ("eq", "neq", "gt", "gte", "lt", "lte"):
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    err(f"{where}：線性刻度的條件值必須是數字")
            if stype in GRID_TYPES and row is None:
                err(f"{where}：方格題沒有指定 row 時只能用 answered / not_answered")

    for si, s in enumerate(sections, 1):
        where_s = f"第 {si} 區段"
        if not isinstance(s, dict):
            err(f"{where_s}：必須是物件")
            continue
        unknown(s, SECTION_FIELDS, where_s)
        key = s.get("key")
        if key is not None:
            if not isinstance(key, str) or not KEY_RE.fullmatch(key):
                err(f"{where_s}：key 只能使用英數字、底線、點、連字號（最多 64 字）")
            elif key in seen_keys:
                err(f"{where_s}：key「{key}」重複")
            seen_keys.add(key)
        check_condition(s.get("visible_if"), where_s)
        questions = s.get("questions", [])
        if not isinstance(questions, list):
            err(f"{where_s}：questions 必須是陣列")
            continue
        for qi, q in enumerate(questions, 1):
            where = f"第 {si} 區段第 {qi} 題"
            if not isinstance(q, dict):
                err(f"{where}：必須是物件")
                continue
            unknown(q, QUESTION_FIELDS, where)
            qtype = q.get("type")
            settings = q.get("settings") or {}
            if qtype not in QUESTION_TYPES:
                err(f"{where}：type「{qtype}」不正確，可用：{', '.join(sorted(QUESTION_TYPES))}")
            title = q.get("title", "")
            if not isinstance(title, str):
                err(f"{where}：title 必須是字串")
            elif qtype not in DISPLAY_TYPES and not title.strip():
                err(f"{where}：title 不可空白")
            if "required" in q and not isinstance(q["required"], bool):
                err(f"{where}：required 必須是 true / false")
            if qtype in DISPLAY_TYPES and q.get("required"):
                warnings.append(f"{where}：段落不需作答，required 會被忽略")
            key = q.get("key")
            if key is not None:
                if not isinstance(key, str) or not KEY_RE.fullmatch(key):
                    err(f"{where}：key 只能使用英數字、底線、點、連字號（最多 64 字）")
                elif key in seen_keys:
                    err(f"{where}：key「{key}」重複")
                seen_keys.add(key)
            check_condition(q.get("visible_if"), where)
            if not isinstance(settings, dict):
                err(f"{where}：settings 必須是物件")
                settings = {}
            unknown(settings, SETTINGS_FIELDS, f"{where}的 settings")

            options = q.get("options", [])
            if qtype in CHOICE_TYPES:
                if not isinstance(options, list) or not options:
                    err(f"{where}：選擇題需要 options（至少一個）")
                    options = []
                elif any(not isinstance(o, str) or not o.strip() for o in options):
                    err(f"{where}：選項不可空白，且必須是字串")
                elif len({o.strip() for o in options}) != len(options):
                    err(f"{where}：選項不可重複")
                if OTHER_VALUE in options:
                    err(f"{where}：選項名稱不可使用保留字 {OTHER_VALUE}")
            elif options:
                warnings.append(f"{where}：{qtype} 不使用 options，會被忽略")

            if settings.get("has_other") and qtype not in ("radio", "checkbox"):
                warnings.append(f"{where}：只有單選、多選題支援 has_other")
            if qtype == "checkbox":
                for f in ("min_select", "max_select"):
                    v = settings.get(f)
                    if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
                        err(f"{where}：{f} 必須是 0 以上的整數")
            if qtype == "linear_scale":
                lo, hi = settings.get("min", 1), settings.get("max", 5)
                if lo not in (0, 1) or not isinstance(hi, int) or isinstance(hi, bool) or not 2 <= hi <= 10:
                    err(f"{where}：線性刻度 min 只能是 0 或 1，max 為 2–10 的整數")
            if qtype in GRID_TYPES:
                rows, cols = settings.get("rows") or [], settings.get("columns") or []
                if not rows or not cols:
                    err(f"{where}：方格題需要 settings.rows 與 settings.columns（各至少一個）")
                if len(set(rows)) != len(rows) or len(set(cols)) != len(cols):
                    err(f"{where}：列或欄不可重複")
            v = settings.get("validation")
            if v is not None:
                if qtype not in TEXT_TYPES:
                    warnings.append(f"{where}：只有簡答、詳答支援 validation")
                elif not isinstance(v, dict) or v.get("type") not in VALIDATION_TYPES:
                    err(f"{where}：validation.type 只能是 {', '.join(sorted(VALIDATION_TYPES))}")
                else:
                    unknown(v, VALIDATION_FIELDS, f"{where}的 settings.validation")
                    if v["type"] == "regex":
                        try:
                            re.compile(v.get("pattern") or "")
                        except re.error:
                            err(f"{where}：validation.pattern 不是有效的正規表示式")

            carry = settings.get("carry_from")
            if carry is not None:
                if qtype not in ("radio", "checkbox", "dropdown", "grid_radio", "grid_checkbox"):
                    err(f"{where}：只有單選、多選、下拉選單與方格題可以設定 carry_from")
                elif not isinstance(carry, str) or carry not in before:
                    err(f"{where}：carry_from 只能引用前面的題目（{carry}），且該題必須有 key")
                elif before[carry].get("type") not in CHOICE_TYPES:
                    err(f"{where}：carry_from 的來源必須是 radio、checkbox 或 dropdown")
                else:
                    source_options = set(before[carry].get("options") or [])
                    if qtype in GRID_TYPES:
                        kind, items = "列", settings.get("rows") or []
                    else:
                        kind, items = "選項", options if isinstance(options, list) else []
                    for item in items:
                        if item not in source_options:
                            err(f"{where}：{kind}「{item}」不是 carry_from 來源題目的選項")

            exclusive = settings.get("exclusive_options")
            if exclusive is not None:
                if qtype not in ("radio", "checkbox"):
                    err(f"{where}：只有單選（radio）、多選（checkbox）可以設定 exclusive_options")
                elif not isinstance(exclusive, list) or not all(isinstance(x, str) for x in exclusive):
                    err(f"{where}：exclusive_options 必須是選項文字陣列")
                else:
                    for label in exclusive:
                        if label not in options:
                            err(f"{where}：exclusive_options 的「{label}」不是這題的選項")
                    if len(set(exclusive)) != len(exclusive):
                        err(f"{where}：exclusive_options 不可重複")

            opt_images = settings.get("option_images")
            if opt_images is not None:
                if qtype not in IMAGE_OPTION_TYPES:
                    err(f"{where}：只有單選（radio）、多選（checkbox）的選項可以加圖片")
                elif not isinstance(opt_images, dict):
                    err(f"{where}：option_images 必須是物件（選項文字 → 圖片路徑）")
                else:
                    for label, ref in opt_images.items():
                        if label not in options:
                            err(f"{where}：option_images 的「{label}」不是這題的選項")
                        check_image(ref, f"{where}選項「{label}」")
            imgs = settings.get("images")
            if imgs is not None:
                if not isinstance(imgs, list):
                    err(f"{where}：images 必須是陣列（圖片路徑）")
                else:
                    if len(imgs) > MAX_QUESTION_IMAGES:
                        err(f"{where}：題目圖片最多 {MAX_QUESTION_IMAGES} 張")
                    for ref in imgs:
                        check_image(ref, where)
            if isinstance(key, str):
                before[key] = q
    return errors, warnings


# ---------------------------------------------------------------- 讀取資料夾 / zip


def _folder_reader(folder: Path):
    root = folder.resolve()

    def read(rel: str):
        p = (root / rel).resolve()
        if root not in p.parents or not p.is_file():
            return None
        return p.read_bytes()

    return read


def check_path(path: Path, max_image_mb: float) -> tuple[list[str], list[str]]:
    if path.is_dir():
        mf = path / MANIFEST
        if not mf.is_file():
            return [f"找不到 {mf}"], []
        read = _folder_reader(path)
        raw = mf.read_bytes()
    else:
        try:
            zf = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as e:
            return [f"不是有效的 .zip 檔：{e}"], []
        names = zf.namelist()
        cands = [n for n in names if posixpath.basename(n) == MANIFEST and n.count("/") <= 1 and not n.startswith("__MACOSX/")]
        if len(cands) != 1:
            return ["zip 內必須剛好有一個 survey.json（在最上層，或唯一一層資料夾內）"], []
        base = cands[0][: -len(MANIFEST)]
        raw = zf.read(cands[0])

        def read(rel: str):
            try:
                return zf.read(base + rel)
            except KeyError:
                return None

        warnings = []
        size = path.stat().st_size
        if size > DEFAULT_MAX_ZIP_MB * 1024 * 1024:
            warnings.append(f"zip 大小 {size / 1024 / 1024:.1f} MB，超過伺服器預設上限 {DEFAULT_MAX_ZIP_MB} MB")
    try:
        manifest = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        return [f"survey.json 不是有效的 JSON（UTF-8）：{e}"], []
    errors, warns = validate(manifest, read, max_image_mb)
    if not path.is_dir():
        warns = warnings + warns
    return errors, warns


def pack(folder: Path, out: Path) -> list[str]:
    """把 survey.json 與被引用的圖片打包成 zip（未引用的檔案不會放進去）。回傳放入的檔名。"""
    manifest = json.loads((folder / MANIFEST).read_text("utf-8-sig"))
    refs: list[str] = []
    for s in manifest["survey"]["sections"]:
        for q in s.get("questions") or []:
            st = q.get("settings") or {}
            refs += list((st.get("option_images") or {}).values()) + list(st.get("images") or [])
    names = [MANIFEST] + sorted({posixpath.normpath(r) for r in refs})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2), compress_type=zipfile.ZIP_DEFLATED)
        for n in names[1:]:
            zf.write(folder / n, n, compress_type=zipfile.ZIP_STORED)
    out.write_bytes(buf.getvalue())
    return names


TEMPLATE = {
    "format": FORMAT,
    "version": VERSION,
    "survey": {
        "title": "新問卷",
        "description": "",
        "response_policy": "multiple",
        "sections": [
            {
                "title": "",
                "questions": [
                    {"type": "statement", "description": "歡迎填寫本問卷。"},
                    {"key": "q1", "type": "radio", "title": "第一題", "required": True, "options": ["是", "否"]},
                ],
            }
        ],
    },
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="rg-survey 問卷匯入包檢查與打包工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="建立範本資料夾")
    p_init.add_argument("folder", type=Path)
    p_check = sub.add_parser("check", help="檢查資料夾或 .zip")
    p_check.add_argument("path", type=Path)
    p_check.add_argument("--max-image-mb", type=float, default=DEFAULT_MAX_IMAGE_MB)
    p_pack = sub.add_parser("pack", help="檢查後打包")
    p_pack.add_argument("folder", type=Path)
    p_pack.add_argument("-o", "--output", type=Path)
    p_pack.add_argument("--max-image-mb", type=float, default=DEFAULT_MAX_IMAGE_MB)
    args = ap.parse_args(argv)

    if args.cmd == "init":
        args.folder.mkdir(parents=True, exist_ok=True)
        (args.folder / "images").mkdir(exist_ok=True)
        mf = args.folder / MANIFEST
        if mf.exists():
            print(f"{mf} 已存在，不覆蓋", file=sys.stderr)
            return 1
        mf.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已建立 {mf}")
        return 0

    target = args.path if args.cmd == "check" else args.folder
    if args.cmd == "pack" and not target.is_dir():
        print("pack 需要指定資料夾（內含 survey.json 與 images/）", file=sys.stderr)
        return 2
    errors, warnings = check_path(target, args.max_image_mb)
    for w in warnings:
        print(f"警告：{w}")
    for e in errors:
        print(f"錯誤：{e}")
    if errors:
        print(f"共 {len(errors)} 個錯誤，請修正後再試。")
        return 1
    if args.cmd == "check":
        print("檢查通過。")
        return 0
    out = args.output or target.with_suffix(".zip")
    names = pack(target, out)
    print(f"已打包 {out}（{len(names)} 個檔案：{', '.join(names)}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
