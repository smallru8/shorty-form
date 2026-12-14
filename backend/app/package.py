"""問卷匯出／匯入包（.zip）。

完整規格（給管理員與 AI 撰寫匯入包用）：.claude/skills/survey-package/SKILL.md

    my-survey.zip
    ├── survey.json        {"format": "rg-survey", "version": 1, "survey": {...}}
    └── images/            survey.json 以 "images/<檔名>" 引用的圖片
        └── cat.png

- 匯出：只包含問卷設定與被引用的圖片，不含回覆、狀態、識別碼與時間戳記。
- 匯入：一律建立為新的「草稿」問卷；圖片重新驗證、重新編碼，並換成本機新的識別碼。
- survey.json 可以放在 zip 根目錄，或唯一一個資料夾內（直接壓縮整個資料夾的情況）。
- 題目／區段的 key 可省略（自動產生），被條件引用的題目才需要自己給 key。
- 不認得的欄位一律報錯（避免拼錯的欄位被默默忽略）。

安全：zip 只在記憶體讀取、不解壓到磁碟；限制檔案數量、單檔與總解壓大小；
只讀取 survey.json 與被引用、且位於 images/ 之下的檔案；圖片內容一律交給 uploads.process_image 驗證。
"""

from __future__ import annotations

import io
import json
import posixpath
import re
import secrets
import zipfile
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from .config import get_settings
from .logic import IMAGE_ID_RE, MAX_QUESTION_IMAGES
from .models import Survey
from .schemas import SurveyIn
from .service import survey_full
from .uploads import InvalidImage, image_path, new_image_id, process_image

FORMAT = "rg-survey"
VERSION = 1
MANIFEST = "survey.json"
IMAGE_DIR = "images"

MAX_ENTRIES = 2000  # zip 內檔案數上限
MAX_MANIFEST_BYTES = 5 * 1024 * 1024
MAX_IMAGES = 1000  # 一份問卷最多引用幾張不同的圖片
MAX_TOTAL_UNCOMPRESSED = 1024 * 1024 * 1024  # 被讀取檔案的解壓總量上限（防 zip 炸彈）

MANIFEST_FIELDS = {"format", "version", "exported_at", "generator", "survey"}
SURVEY_FIELDS = {
    "title", "description", "start_at", "end_at", "require_account", "require_login",
    "response_policy", "submit_message", "sections",
}
SECTION_FIELDS = {"key", "title", "description", "visible_if", "questions"}
QUESTION_FIELDS = {"key", "type", "title", "description", "required", "options", "settings", "visible_if"}
GROUP_FIELDS = {"logic", "conditions"}
RULE_FIELDS = {"question", "operator", "value", "row"}
SETTINGS_FIELDS = {
    "has_other", "min_select", "max_select", "min", "max", "min_label", "max_label",
    "rows", "columns", "validation", "option_images", "images", "exclusive_options",
    "carry_from",
}
VALIDATION_FIELDS = {"type", "min", "max", "pattern", "message"}
KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class PackageError(Exception):
    """匯入包有誤；errors 為逐條訊息（含位置），會原樣回給管理員。"""

    def __init__(self, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.message = message
        self.errors = errors or []


# ---------------------------------------------------------------- 匯出


def _image_refs(settings: dict) -> list[str]:
    ids = list((settings.get("option_images") or {}).values())
    ids += list(settings.get("images") or [])
    return [i for i in ids if isinstance(i, str)]


def build_package(survey: Survey) -> tuple[bytes, list[str]]:
    """匯出問卷為 zip，回傳 (zip 內容, 警告訊息)。伺服器上已不存在的圖片會略過並列入警告。"""
    full = survey_full(survey)
    data = {k: full[k] for k in ("title", "description", "start_at", "end_at", "require_account",
                                 "require_login", "response_policy", "submit_message")}
    files: dict[str, bytes] = {}
    warnings: list[str] = []

    def ref(image_id: str, where: str) -> str | None:
        name = f"{IMAGE_DIR}/{image_id}"
        if name in files:
            return name
        path = image_path(image_id)
        if path is None:
            warnings.append(f"{where}：圖片 {image_id} 已不存在，未匯出")
            return None
        files[name] = path.read_bytes()
        return name

    sections = []
    for si, s in enumerate(full["sections"], 1):
        questions = []
        for qi, q in enumerate(s["questions"], 1):
            where = f"第 {si} 區段第 {qi} 題"
            settings = dict(q["settings"] or {})
            if settings.get("option_images"):
                mapped = {label: ref(i, where) for label, i in settings["option_images"].items()}
                settings["option_images"] = {k: v for k, v in mapped.items() if v}
                if not settings["option_images"]:
                    del settings["option_images"]
            if settings.get("images"):
                settings["images"] = [r for r in (ref(i, where) for i in settings["images"]) if r]
                if not settings["images"]:
                    del settings["images"]
            questions.append({**q, "settings": settings})
        sections.append({**s, "questions": questions})
    data["sections"] = sections

    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator": "rg-survey",
        "survey": data,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2), compress_type=zipfile.ZIP_DEFLATED)
        for name, content in files.items():
            zf.writestr(name, content, compress_type=zipfile.ZIP_STORED)  # 圖片本身已壓縮
    return buf.getvalue(), warnings


# ---------------------------------------------------------------- 匯入：讀取 zip


def _find_base(names: list[str]) -> str:
    """回傳 survey.json 所在目錄（"" 或 "資料夾/"）；允許根目錄或唯一一層資料夾。"""
    candidates = [
        n for n in names
        if posixpath.basename(n) == MANIFEST and n.count("/") <= 1 and not n.startswith("__MACOSX/")
    ]
    if not candidates:
        raise PackageError("找不到 survey.json：請把 survey.json 放在 zip 的最上層")
    if len(candidates) > 1:
        raise PackageError("zip 內有多個 survey.json，請只放一份問卷")
    return candidates[0][: -len(MANIFEST)]


class _Reader:
    def __init__(self, zf: zipfile.ZipFile, base: str):
        self.zf = zf
        self.base = base
        self.infos = {i.filename: i for i in zf.infolist() if not i.is_dir()}
        self.total = 0

    def read(self, name: str, limit: int, label: str) -> bytes:
        info = self.infos.get(self.base + name)
        if info is None:
            raise KeyError(name)
        if info.flag_bits & 0x1:
            raise PackageError(f"{label} 已加密，請上傳未加密的 zip")
        if info.file_size > limit:
            raise PackageError(f"{label} 過大（上限 {limit // (1024 * 1024) or 1} MB）")
        with self.zf.open(info) as f:
            data = f.read(limit + 1)  # 不相信 zip 標頭的大小，實際讀取時再限制一次
        if len(data) > limit:
            raise PackageError(f"{label} 過大（上限 {limit // (1024 * 1024) or 1} MB）")
        self.total += len(data)
        if self.total > MAX_TOTAL_UNCOMPRESSED:
            raise PackageError("匯入包解壓後過大")
        return data


def _normalize_ref(value: Any) -> str | None:
    """圖片引用必須是 images/ 底下的相對路徑，回傳正規化後的路徑；不合法回傳 None。"""
    if not isinstance(value, str) or not value or "\\" in value or value.startswith("/"):
        return None
    norm = posixpath.normpath(value)
    if norm.startswith("../") or norm == ".." or not norm.startswith(f"{IMAGE_DIR}/") or norm.count("/") < 1:
        return None
    return norm


# ---------------------------------------------------------------- 匯入：結構檢查


def _unknown(obj: dict, allowed: set[str], where: str, errors: list[str]) -> None:
    for k in obj:
        if k not in allowed:
            errors.append(f"{where}：不認得的欄位「{k}」")


def _check_condition(cond: Any, where: str, errors: list[str]) -> None:
    if cond is None:
        return
    if not isinstance(cond, dict):
        errors.append(f"{where}：visible_if 必須是物件")
        return
    if "conditions" in cond:
        _unknown(cond, GROUP_FIELDS, f"{where}的條件群組", errors)
        items = cond.get("conditions")
        if not isinstance(items, list):
            errors.append(f"{where}：conditions 必須是陣列")
            return
        for c in items:
            _check_condition(c, where, errors)
    else:
        _unknown(cond, RULE_FIELDS, f"{where}的條件", errors)


def _prepare(survey: Any) -> tuple[dict, list[str]]:
    """檢查欄位、補上省略的 key，回傳 (survey dict, 錯誤)。"""
    errors: list[str] = []
    if not isinstance(survey, dict):
        raise PackageError("survey.json 的 survey 必須是物件")
    _unknown(survey, SURVEY_FIELDS, "問卷", errors)
    sections = survey.get("sections")
    if not isinstance(sections, list) or not sections:
        raise PackageError("問卷設定有誤", errors + ["問卷：sections 必須是至少一個區段的陣列"])

    used = {
        x.get("key") for s in sections if isinstance(s, dict)
        for x in [s, *[q for q in (s.get("questions") or []) if isinstance(q, dict)]]
        if isinstance(x.get("key"), str)
    }

    def auto_key(prefix: str) -> str:
        while True:
            k = f"{prefix}_{secrets.token_hex(4)}"
            if k not in used:
                used.add(k)
                return k

    for si, s in enumerate(sections, 1):
        where = f"第 {si} 區段"
        if not isinstance(s, dict):
            errors.append(f"{where}：必須是物件")
            continue
        _unknown(s, SECTION_FIELDS, where, errors)
        if s.get("key") is None:
            s["key"] = auto_key("s")
        elif not isinstance(s["key"], str) or not KEY_RE.fullmatch(s["key"]):
            errors.append(f"{where}：key 只能使用英數字、底線、點、連字號（最多 64 字）")
        _check_condition(s.get("visible_if"), where, errors)
        questions = s.get("questions", [])
        if not isinstance(questions, list):
            errors.append(f"{where}：questions 必須是陣列")
            continue
        for qi, q in enumerate(questions, 1):
            qwhere = f"第 {si} 區段第 {qi} 題"
            if not isinstance(q, dict):
                errors.append(f"{qwhere}：必須是物件")
                continue
            _unknown(q, QUESTION_FIELDS, qwhere, errors)
            q.setdefault("title", "")  # 段落可省略標題；其他題型由問卷規則回報「標題不可空白」
            if q.get("key") is None:
                q["key"] = auto_key("q")
            elif not isinstance(q["key"], str) or not KEY_RE.fullmatch(q["key"]):
                errors.append(f"{qwhere}：key 只能使用英數字、底線、點、連字號（最多 64 字）")
            _check_condition(q.get("visible_if"), qwhere, errors)
            settings = q.get("settings")
            if settings is None:
                continue
            if not isinstance(settings, dict):
                errors.append(f"{qwhere}：settings 必須是物件")
                continue
            _unknown(settings, SETTINGS_FIELDS, f"{qwhere}的 settings", errors)
            if isinstance(settings.get("validation"), dict):
                _unknown(settings["validation"], VALIDATION_FIELDS, f"{qwhere}的 settings.validation", errors)
    return survey, errors


def _pydantic_errors(e: ValidationError) -> list[str]:
    out = []
    for err in e.errors():
        loc = list(err.get("loc", ()))
        where, field = "問卷", []
        if len(loc) >= 2 and loc[0] == "sections" and isinstance(loc[1], int):
            where = f"第 {loc[1] + 1} 區段"
            loc = loc[2:]
            if len(loc) >= 2 and loc[0] == "questions" and isinstance(loc[1], int):
                where += f"第 {loc[1] + 1} 題"
                loc = loc[2:]
        field = ".".join(str(x) for x in loc)
        out.append(f"{where}：{field + ' ' if field else ''}{err.get('msg')}")
    return out


# ---------------------------------------------------------------- 匯入：主流程


def read_package(data: bytes) -> tuple[SurveyIn, dict[str, bytes]]:
    """解析並驗證匯入包，回傳 (問卷設定, {新圖片識別碼: 重新編碼後的內容})。

    圖片引用已換成新的識別碼；呼叫端在問卷寫入資料庫成功後才把圖片寫入 UPLOAD_DIR。
    問卷本身的規則（條件、題型設定等）由 apply_survey 再檢查一次。
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise PackageError("不是有效的 .zip 檔") from None
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRIES:
            raise PackageError(f"zip 內檔案過多（上限 {MAX_ENTRIES} 個）")
        names = [i.filename for i in infos]
        if any(posixpath.isabs(n) or ".." in n.split("/") or "\\" in n for n in names):
            raise PackageError("zip 內含不合法的路徑")
        reader = _Reader(zf, _find_base(names))

        raw = reader.read(MANIFEST, MAX_MANIFEST_BYTES, MANIFEST)
        try:
            manifest = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise PackageError(f"survey.json 不是有效的 JSON（UTF-8）：{e}") from None
        if not isinstance(manifest, dict):
            raise PackageError("survey.json 最外層必須是物件")
        if manifest.get("format") != FORMAT:
            raise PackageError(f"survey.json 的 format 必須是 \"{FORMAT}\"")
        if manifest.get("version") != VERSION:
            raise PackageError(f"不支援的版本 {manifest.get('version')!r}，目前支援 version {VERSION}")
        errors: list[str] = []
        _unknown(manifest, MANIFEST_FIELDS, "survey.json", errors)
        survey, more = _prepare(manifest.get("survey"))
        errors += more

        # 圖片：讀取、驗證、重新編碼，並換成新的識別碼（同一個檔案只處理一次）
        limit = int(get_settings().upload_max_mb * 1024 * 1024)
        new_ids: dict[str, str] = {}
        images: dict[str, bytes] = {}

        def resolve(value: Any, where: str) -> str | None:
            norm = _normalize_ref(value)
            if norm is None:
                if isinstance(value, str) and IMAGE_ID_RE.fullmatch(value):
                    errors.append(f"{where}：圖片「{value}」必須以 images/ 路徑引用 zip 內的檔案")
                else:
                    errors.append(f"{where}：圖片路徑「{value}」不合法，必須是 images/ 底下的相對路徑")
                return None
            if norm in new_ids:
                return new_ids[norm]
            if len(new_ids) >= MAX_IMAGES:
                errors.append(f"{where}：引用的圖片超過 {MAX_IMAGES} 張")
                return None
            try:
                content = reader.read(norm, limit, f"圖片「{norm}」")
            except KeyError:
                errors.append(f"{where}：zip 內找不到圖片「{norm}」")
                return None
            except PackageError as e:
                errors.append(f"{where}：{e.message}")
                return None
            try:
                processed, ext, _, _ = process_image(content)
            except InvalidImage as e:
                errors.append(f"{where}：圖片「{norm}」無法使用：{e}")
                return None
            image_id = new_image_id(ext)
            new_ids[norm] = image_id
            images[image_id] = processed
            return image_id

        for si, s in enumerate(survey["sections"], 1):
            if not isinstance(s, dict) or not isinstance(s.get("questions", []), list):
                continue
            for qi, q in enumerate(s.get("questions", []), 1):
                settings = q.get("settings") if isinstance(q, dict) else None
                if not isinstance(settings, dict):
                    continue
                where = f"第 {si} 區段第 {qi} 題"
                opt = settings.get("option_images")
                if isinstance(opt, dict):
                    settings["option_images"] = {
                        label: r for label, v in opt.items() if (r := resolve(v, f"{where}選項「{label}」"))
                    }
                elif opt is not None:
                    errors.append(f"{where}：option_images 必須是物件（選項文字 → 圖片路徑）")
                imgs = settings.get("images")
                if isinstance(imgs, list):
                    if len(imgs) > MAX_QUESTION_IMAGES:
                        errors.append(f"{where}：題目圖片最多 {MAX_QUESTION_IMAGES} 張")
                    settings["images"] = [r for v in imgs if (r := resolve(v, where))]
                elif imgs is not None:
                    errors.append(f"{where}：images 必須是陣列（圖片路徑）")

    if errors:
        raise PackageError("匯入檔有誤", errors)
    try:
        parsed = SurveyIn.model_validate({**survey, "status": "draft"})
    except ValidationError as e:
        raise PackageError("匯入檔有誤", _pydantic_errors(e)) from None
    return parsed, images
