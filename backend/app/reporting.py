"""統計與匯出。"""

from __future__ import annotations

import csv
import io
from collections import Counter

from openpyxl import Workbook

from .logic import CHOICE_TYPES, DISPLAY_TYPES, GRID_TYPES, OTHER_VALUE, is_empty
from .models import Question, Response
from .service import iso

TEXT_SAMPLE_LIMIT = 50


def answerable(questions: list[Question]) -> list[Question]:
    """去除「段落」等純顯示題目（沒有答案，不列入統計與匯出）。"""
    return [q for q in questions if q.type not in DISPLAY_TYPES]


def compute_stats(questions: list[Question], responses: list[Response]) -> dict:
    result = []
    for q in answerable(questions):
        values = [r.answers.get(q.key) for r in responses if not is_empty((r.answers or {}).get(q.key))]
        item: dict = {"key": q.key, "type": q.type, "title": q.title, "answered": len(values)}
        settings = q.settings or {}

        if q.type in CHOICE_TYPES:
            counter: Counter = Counter()
            for v in values:
                for picked in v if isinstance(v, list) else [v]:
                    counter[picked] += 1
            labels = list(q.options or [])
            rows = [{"label": o, "count": counter.get(o, 0)} for o in labels]
            if settings.get("has_other") or counter.get(OTHER_VALUE):
                rows.append({"label": "其他", "count": counter.get(OTHER_VALUE, 0), "other": True})
                item["other_texts"] = [
                    (r.others or {}).get(q.key)
                    for r in responses
                    if (r.others or {}).get(q.key)
                ][:TEXT_SAMPLE_LIMIT]
            item["options"] = rows
        elif q.type == "linear_scale":
            lo, hi = int(settings.get("min", 1)), int(settings.get("max", 5))
            counter = Counter(v for v in values if isinstance(v, int))
            item["options"] = [{"label": str(i), "count": counter.get(i, 0)} for i in range(lo, hi + 1)]
            nums = [v for v in values if isinstance(v, int)]
            item["average"] = round(sum(nums) / len(nums), 2) if nums else None
        elif q.type in GRID_TYPES:
            rows = settings.get("rows") or []
            cols = settings.get("columns") or []
            matrix = {row: Counter() for row in rows}
            for v in values:
                if not isinstance(v, dict):
                    continue
                for row, sel in v.items():
                    if row in matrix:
                        for c in sel if isinstance(sel, list) else [sel]:
                            matrix[row][c] += 1
            item["rows"] = rows
            item["columns"] = cols
            item["matrix"] = [[matrix[r].get(c, 0) for c in cols] for r in rows]
        else:
            item["samples"] = [str(v) for v in values[-TEXT_SAMPLE_LIMIT:]][::-1]
        result.append(item)
    return {"total": len(responses), "questions": result}


def format_value(q: Question, value, other_text: str | None) -> str:
    if is_empty(value):
        return ""

    def label(v):
        return f"其他：{other_text or ''}" if v == OTHER_VALUE else str(v)

    if isinstance(value, list):
        return ", ".join(label(v) for v in value)
    if isinstance(value, dict):
        parts = []
        for row in (q.settings or {}).get("rows") or list(value.keys()):
            sel = value.get(row)
            if is_empty(sel):
                continue
            parts.append(f"{row}: {', '.join(sel) if isinstance(sel, list) else sel}")
        return "; ".join(parts)
    return label(value)


def export_rows(questions: list[Question], responses: list[Response]) -> tuple[list[str], list[list]]:
    questions = answerable(questions)
    header = ["回覆編號", "帳號", "IP", "填寫時間(UTC)", "更新時間(UTC)"] + [q.title for q in questions]
    rows = []
    for r in responses:
        answers, others = r.answers or {}, r.others or {}
        rows.append(
            [r.id, r.account or "", r.ip or "", iso(r.created_at), iso(r.updated_at)]
            + [format_value(q, answers.get(q.key), others.get(q.key)) for q in questions]
        )
    return header, rows


def _safe_cell(v):
    # 避免 CSV/Excel 公式注入
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def to_csv(header: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe_cell(v) for v in row])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM 讓 Excel 正確辨識 UTF-8


def to_xlsx(header: list[str], rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "回覆"
    ws.append(header)
    for row in rows:
        ws.append([_safe_cell(v) for v in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
