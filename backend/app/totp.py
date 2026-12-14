"""TOTP（RFC 6238，30 秒、6 位數，相容 Google Authenticator / Microsoft Authenticator 等）。

- 金鑰以 SECRET_KEY 衍生的 Fernet 金鑰加密後存入資料庫（更換 SECRET_KEY 後需重新綁定，
  可用 ADMIN_RESET_TOTP 或管理員重置）
- 驗證允許前後各一個時間窗（±30 秒），且同一個時間窗的驗證碼只能用一次
"""

import base64
import hashlib
import hmac
import time

import pyotp
import segno
from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings

INTERVAL = 30
DIGITS = 6
VALID_WINDOW = 1


def _fernet() -> Fernet:
    key = hashlib.sha256(("totp:" + get_settings().secret_key).encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_secret(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("ascii")
    except (InvalidToken, ValueError):
        return None


def new_secret() -> str:
    return pyotp.random_base32(32)


def provisioning_uri(secret: str, username: str) -> str:
    issuer = get_settings().totp_issuer
    return pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL).provisioning_uri(name=username, issuer_name=issuer)


def qr_svg_data_uri(uri: str) -> str:
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=2)


def match_counter(secret: str, code: str, *, last_counter: int | None, now: float | None = None) -> int | None:
    """驗證碼正確且未被使用過時，回傳其時間窗編號；否則回傳 None。"""
    code = (code or "").strip().replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    totp = pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL)
    current = int((time.time() if now is None else now) // INTERVAL)
    for counter in range(current - VALID_WINDOW, current + VALID_WINDOW + 1):
        if hmac.compare_digest(totp.generate_otp(counter), code):
            if last_counter is not None and counter <= last_counter:
                return None  # 重複使用
            return counter
    return None
