"""填寫者 IP 解析。

1. CLIENT_IP_HEADER 有設定、request 帶有該 header、且內容是合法的單一 IP → 採用（正規化後儲存）
2. 否則沿用原本方式：X-Real-IP（Nginx 設定）→ 連線來源位址
"""

import ipaddress

from fastapi import Request

from .config import get_settings


def _parse_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        # 正規化：IPv6 會壓縮成標準格式（2001::0:1 → 2001::1），IPv4 去除多餘空白
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def get_client_ip(request: Request) -> str | None:
    header = get_settings().client_ip_header.strip()
    if header:
        ip = _parse_ip(request.headers.get(header))
        if ip:
            return ip
    return request.headers.get("x-real-ip") or (request.client.host if request.client else None)
