"""選項圖片：上傳權限、檔案驗證、讀取、問卷設定驗證。"""

import io
from pathlib import Path

import pytest
from PIL import Image

from app.config import get_settings
from app.uploads import upload_root

from .conftest import xuanwu_survey
from .test_users import login

URL = "/api/admin/uploads/images"


def image_bytes(fmt="PNG", size=(40, 30), color=(27, 59, 112), **save_kw) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt, **save_kw)
    return buf.getvalue()


def upload(client, data: bytes, name="a.png", ctype="image/png", headers=None):
    return client.post(URL, files={"file": (name, data, ctype)}, headers=headers)


@pytest.fixture
def uploaded(admin_client):
    r = upload(admin_client, image_bytes())
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- 權限


def test_upload_requires_editor(admin_client):
    data = image_bytes()
    admin_client.headers.pop("Authorization")
    assert upload(admin_client, data).status_code == 401
    admin = login(admin_client, "admin", "admin-pass-123")
    admin_client.post("/api/admin/users", json={"username": "viewer1", "password": "pass-1234", "role": "viewer"}, headers=admin)
    admin_client.post("/api/admin/users", json={"username": "editor1", "password": "pass-1234", "role": "editor"}, headers=admin)
    viewer = login(admin_client, "viewer1", "pass-1234")
    editor = login(admin_client, "editor1", "pass-1234")
    assert upload(admin_client, data, headers=viewer).status_code == 403
    assert upload(admin_client, data, headers=editor).status_code == 201
    assert upload(admin_client, data, headers=admin).status_code == 201


# ---------------------------------------------------------------- 上傳與讀取


def test_upload_and_serve(admin_client, uploaded):
    assert uploaded["url"] == f"/api/uploads/{uploaded['id']}"
    assert uploaded["id"].endswith(".png") and (uploaded["width"], uploaded["height"]) == (40, 30)
    assert (upload_root() / uploaded["id"]).is_file()
    # 不需登入即可讀取（前台填寫者要看得到）
    admin_client.headers.pop("Authorization")
    r = admin_client.get(uploaded["url"])
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"]
    assert "immutable" in r.headers["cache-control"]
    assert Image.open(io.BytesIO(r.content)).size == (40, 30)


def test_upload_dir_comes_from_env(uploaded):
    assert upload_root() == Path(get_settings().upload_dir).resolve()
    assert "survey-uploads-" in str(upload_root())


@pytest.mark.parametrize(
    ("fmt", "ext"), [("PNG", "png"), ("JPEG", "jpg"), ("GIF", "gif"), ("WEBP", "webp")]
)
def test_supported_formats_by_content_not_name(admin_client, fmt, ext):
    # 檔名與 Content-Type 故意給錯，仍以實際內容判斷
    r = upload(admin_client, image_bytes(fmt), name="photo.txt", ctype="text/plain")
    assert r.status_code == 201, r.text
    assert r.json()["id"].endswith("." + ext)


def test_exif_is_stripped(admin_client):
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"  # Make
    exif[0x8825] = {2: (25.0, 2.0, 0.0)}  # GPSInfo
    data = image_bytes("JPEG", exif=exif)
    assert b"SecretCamera" in data
    r = upload(admin_client, data, name="a.jpg", ctype="image/jpeg")
    assert r.status_code == 201
    saved = (upload_root() / r.json()["id"]).read_bytes()
    assert b"SecretCamera" not in saved
    assert not Image.open(io.BytesIO(saved)).getexif()


def test_large_image_is_downscaled(admin_client):
    r = upload(admin_client, image_bytes(size=(3000, 1500)))
    assert (r.json()["width"], r.json()["height"]) == (2000, 1000)


def test_animated_gif_kept(admin_client):
    frames = [Image.new("RGB", (20, 20), c) for c in ((255, 0, 0), (0, 255, 0))]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=100, loop=0)
    r = upload(admin_client, buf.getvalue(), name="a.gif", ctype="image/gif")
    assert r.status_code == 201
    saved = Image.open(upload_root() / r.json()["id"])
    assert saved.is_animated and saved.n_frames == 2


@pytest.mark.parametrize(
    "data",
    [
        b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b"<html><script>alert(1)</script></html>",
        b"\x89PNG\r\n\x1a\n" + b"garbage" * 20,  # 偽造的 PNG 檔頭
        b"GIF89a<script>alert(1)</script>",
    ],
)
def test_rejects_non_images(admin_client, data):
    r = upload(admin_client, data, name="x.png")
    assert r.status_code == 415
    assert not [p for p in upload_root().iterdir() if p.name.startswith(".")]  # 沒有殘留暫存檔


def test_rejects_other_image_formats(admin_client):
    r = upload(admin_client, image_bytes("BMP"), name="a.bmp", ctype="image/bmp")
    assert r.status_code == 415


def test_rejects_empty_and_missing(admin_client):
    assert upload(admin_client, b"").status_code == 400
    assert admin_client.post(URL).status_code == 422


def test_rejects_decompression_bomb(admin_client):
    buf = io.BytesIO()
    Image.new("1", (10000, 5000)).save(buf, "PNG")  # 5,000 萬像素，壓縮後很小
    assert len(buf.getvalue()) < 200_000
    r = upload(admin_client, buf.getvalue())
    assert r.status_code == 415


def test_size_limit(admin_client):
    s = get_settings()
    saved = s.upload_max_mb
    try:
        s.upload_max_mb = 0.01  # 約 10 KB
        noise = Image.effect_noise((200, 200), 100).convert("RGB")
        buf = io.BytesIO()
        noise.save(buf, "PNG")
        assert len(buf.getvalue()) > 20_000
        r = upload(admin_client, buf.getvalue())
        assert r.status_code == 413
        assert "MB" in r.json()["detail"]
    finally:
        s.upload_max_mb = saved


@pytest.mark.parametrize(
    "image_id",
    ["nope.png", "../secret.png", "..%2F..%2Fetc%2Fpasswd", "0" * 32 + ".svg", "0" * 32 + ".png"],
)
def test_get_invalid_or_missing(client, image_id):
    assert client.get(f"/api/uploads/{image_id}").status_code == 404


# ---------------------------------------------------------------- 問卷設定


def survey_with_images(images, qtype="radio"):
    data = xuanwu_survey()
    q1 = data["sections"][0]["questions"][0]
    q1["type"] = qtype
    q1["settings"] = {"option_images": images}
    return data


def test_survey_option_images_roundtrip(admin_client, uploaded):
    data = survey_with_images({"是": uploaded["id"]})
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    public = admin_client.get(f"/api/public/surveys/{sid}").json()
    q1 = public["sections"][0]["questions"][0]
    assert q1["settings"]["option_images"] == {"是": uploaded["id"]}
    # 答案仍是選項文字，條件邏輯不受影響
    r = admin_client.post(f"/api/public/surveys/{sid}/responses", json={"answers": {"q1": "否"}})
    assert r.status_code == 201


@pytest.mark.parametrize(
    ("images", "qtype", "message"),
    [
        ({"是": "https://evil.example/x.png"}, "radio", "圖片無效"),
        ({"是": "../../etc/passwd"}, "radio", "圖片無效"),
        ({"不存在": "0" * 32 + ".png"}, "radio", "不存在"),
        ({"是": "0" * 32 + ".png"}, "dropdown", "只有單選、多選題"),
        (["0" * 32 + ".png"], "checkbox", "格式錯誤"),
    ],
)
def test_survey_option_images_validated(admin_client, images, qtype, message):
    r = admin_client.post("/api/admin/surveys", json=survey_with_images(images, qtype))
    assert r.status_code == 422
    assert any(message in e for e in r.json()["detail"]["errors"]), r.json()


def test_checkbox_images_allowed(admin_client):
    data = survey_with_images({"是": "a" * 32 + ".jpg", "否": "b" * 32 + ".webp"}, "checkbox")
    assert admin_client.post("/api/admin/surveys", json=data).status_code == 201


# ---------------------------------------------------------------- 題目圖片


def test_question_images_roundtrip_any_type(admin_client, uploaded):
    second = "c" * 32 + ".png"
    data = xuanwu_survey()
    for q in data["sections"][0]["questions"]:
        q["settings"] = {**(q.get("settings") or {}), "images": [uploaded["id"], second]}
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 201, r.text
    public = admin_client.get(f"/api/public/surveys/{r.json()['id']}").json()
    for q in public["sections"][0]["questions"]:
        assert q["settings"]["images"] == [uploaded["id"], second]  # 保留順序


def test_legacy_single_question_image_is_converted(admin_client, uploaded):
    data = xuanwu_survey()
    data["sections"][0]["questions"][3]["settings"] = {"image": uploaded["id"]}
    data["sections"][0]["questions"][2]["settings"]["images"] = []
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 201, r.text
    questions = r.json()["sections"][0]["questions"]
    assert questions[3]["settings"] == {"images": [uploaded["id"]]}
    assert "images" not in questions[2]["settings"]  # 空清單不保存


@pytest.mark.parametrize(
    ("images", "message"),
    [
        (["https://evil.example/x.png"], "題目圖片無效"),
        (["../../etc/passwd"], "題目圖片無效"),
        ([123], "題目圖片無效"),
        ("a" * 32 + ".png", "題目圖片格式錯誤"),
        (["a" * 32 + ".png"] * 11, "最多 10 張"),
    ],
)
def test_question_images_validated(admin_client, images, message):
    data = xuanwu_survey()
    data["sections"][0]["questions"][1]["settings"]["images"] = images
    r = admin_client.post("/api/admin/surveys", json=data)
    assert r.status_code == 422
    assert any(message in e for e in r.json()["detail"]["errors"]), r.json()
