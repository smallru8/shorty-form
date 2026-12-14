"""圖片上傳（可建立問卷以上）與讀取（公開，前台填寫需要）。"""

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from ..auth import require_editor
from ..models import AdminUser
from ..uploads import MEDIA_TYPES, InvalidImage, image_path, max_bytes, save_image

router = APIRouter(tags=["uploads"])

CHUNK = 64 * 1024


@router.post("/api/admin/uploads/images", status_code=201)
async def upload_image(file: UploadFile, _: AdminUser = Depends(require_editor)):
    limit = max_bytes()
    chunks, total = [], 0
    while chunk := await file.read(CHUNK):
        total += len(chunk)
        if total > limit:
            raise HTTPException(413, f"圖片不可超過 {limit // (1024 * 1024)} MB")
        chunks.append(chunk)
    if not total:
        raise HTTPException(400, "檔案是空的")
    try:
        return await run_in_threadpool(save_image, b"".join(chunks))
    except InvalidImage as e:
        raise HTTPException(415, str(e)) from None


@router.get("/api/uploads/{image_id}")
def get_image(image_id: str):
    path = image_path(image_id)
    if path is None:
        raise HTTPException(404, "Not Found")
    return FileResponse(
        path,
        media_type=MEDIA_TYPES[path.suffix[1:]],
        headers={
            # 檔名為隨機值且內容不會變動
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": "inline",
        },
    )
