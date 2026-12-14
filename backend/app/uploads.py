"""圖片上傳：驗證、重新編碼、存放到 UPLOAD_DIR。

安全設計：
- 只有「可建立問卷」以上的帳號能上傳（路由使用 require_editor）
- 不相信副檔名與 Content-Type，以 Pillow 實際解析內容，只接受 PNG / JPEG / GIF / WebP（不接受 SVG，避免夾帶腳本）
- 限制檔案大小（UPLOAD_MAX_MB）與像素數（防解壓縮炸彈）
- 靜態圖片重新編碼：去除 EXIF（含 GPS 等個資）與夾帶的其他資料，過大的圖片縮小
- 檔名一律由伺服器產生（隨機 32 位十六進位 + 副檔名），使用者無法控制路徑
"""

import io
import os
import secrets
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import get_settings
from .logic import IMAGE_ID_RE  # 圖片識別碼 = 檔名，例如 3f2a...e9.png

FORMATS = {
    "PNG": ("png", "image/png"),
    "JPEG": ("jpg", "image/jpeg"),
    "GIF": ("gif", "image/gif"),
    "WEBP": ("webp", "image/webp"),
}
MEDIA_TYPES = {ext: media for ext, media in FORMATS.values()}
MAX_PIXELS = 40_000_000  # 例如 8000 x 5000
MAX_SIDE = 2000  # 靜態圖片超過此邊長會等比例縮小

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class InvalidImage(ValueError):
    pass


def upload_root() -> Path:
    return Path(get_settings().upload_dir).resolve()


def ensure_upload_dir() -> Path:
    root = upload_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def max_bytes() -> int:
    return int(get_settings().upload_max_mb * 1024 * 1024)


def process_image(data: bytes) -> tuple[bytes, str, int, int]:
    """驗證並重新編碼圖片，回傳 (內容, 副檔名, 寬, 高)。不合法時拋出 InvalidImage。"""
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = im.format
            if fmt not in FORMATS:
                raise InvalidImage("只接受 PNG、JPEG、GIF、WebP 圖片")
            if im.width * im.height > MAX_PIXELS:
                raise InvalidImage("圖片尺寸過大")
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            ext = FORMATS[fmt][0]
            if getattr(im, "is_animated", False):
                # 動畫保留原檔（重新編碼動畫容易失真），已通過格式與尺寸驗證
                return data, ext, im.width, im.height
            im.load()
            out_im = ImageOps.exif_transpose(im)
            out_im.thumbnail((MAX_SIDE, MAX_SIDE))
            buf = io.BytesIO()
            if fmt == "JPEG":
                if out_im.mode not in ("RGB", "L"):
                    out_im = out_im.convert("RGB")
                out_im.save(buf, "JPEG", quality=88, optimize=True)
            elif fmt == "PNG":
                out_im.save(buf, "PNG", optimize=True)
            elif fmt == "GIF":
                out_im.save(buf, "GIF")
            else:
                out_im.save(buf, "WEBP", quality=88)
            return buf.getvalue(), ext, out_im.width, out_im.height
    except InvalidImage:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as e:
        raise InvalidImage("無法辨識的圖片檔") from e


def new_image_id(ext: str) -> str:
    return f"{secrets.token_hex(16)}.{ext}"


def write_image(image_id: str, content: bytes) -> None:
    """寫入已驗證、重新編碼過的圖片（先寫暫存檔再改名，避免讀到寫一半的檔案）。"""
    if not IMAGE_ID_RE.fullmatch(image_id):
        raise ValueError("invalid image id")
    root = ensure_upload_dir()
    tmp = root / f".{image_id}.tmp"
    with open(tmp, "wb") as f:
        f.write(content)
    os.replace(tmp, root / image_id)


def save_image(data: bytes) -> dict:
    content, ext, width, height = process_image(data)
    image_id = new_image_id(ext)
    write_image(image_id, content)
    return {"id": image_id, "url": image_url(image_id), "width": width, "height": height, "size": len(content)}


def image_url(image_id: str) -> str:
    return f"/api/uploads/{image_id}"


def image_path(image_id: str) -> Path | None:
    if not IMAGE_ID_RE.fullmatch(image_id or ""):
        return None
    path = upload_root() / image_id
    return path if path.is_file() else None
