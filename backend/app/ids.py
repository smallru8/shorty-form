"""對外識別碼：UUIDv7（RFC 9562）。

問卷對外（網址、API）一律使用 UUIDv7，內部仍以自動遞增整數作為主鍵與外鍵：
- 無法用 1、2、3… 猜出其他問卷（74 位元隨機值）
- 依建立時間排序，資料庫索引友善
- 注意：前 48 位元是建立時間（毫秒），可看出問卷建立時間，但無法推出其他問卷的識別碼
"""

import re
import secrets
import time
import uuid

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


def new_uuid7(timestamp_ms: int | None = None) -> str:
    ms = int(time.time() * 1000) if timestamp_ms is None else int(timestamp_ms)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    value = (ms & ((1 << 48) - 1)) << 80 | 0x7 << 76 | rand_a << 64 | 0b10 << 62 | rand_b
    return str(uuid.UUID(int=value))


def is_uuid7(value: str | None) -> bool:
    return bool(value) and UUID_RE.fullmatch(value) is not None
