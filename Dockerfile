# syntax=docker/dockerfile:1
#
# 問卷系統：單一映像檔，FastAPI 同時提供 API（/api）與前台/後台頁面（Vue SPA）
#
#   docker build -t s8-rg-survey .
#   docker run -p 8000:8000 \
#     -e DB_HOST=mysql -e DB_USER=survey -e DB_PASSWORD=*** -e DB_NAME=survey \
#     -e SECRET_KEY=$(openssl rand -hex 32) \
#     -e ADMIN_USERNAME=admin -e ADMIN_PASSWORD=*** \
#     s8-rg-survey
#
# 所有設定都由環境變數傳入（見 README「Docker 部署」），映像檔內不含 .env，也不讀 /etc 下的檔案。

# ---------------------------------------------------------------- 前端建置
FROM node:22.17.1-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build

# ---------------------------------------------------------------- 執行環境
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt

COPY backend/ ./
COPY --from=frontend /src/frontend/dist /app/frontend/dist
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

RUN chmod 755 /usr/local/bin/entrypoint.sh \
    && useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data/uploads \
    && chown -R app:app /app /data/uploads
USER app

# 可被 docker run -e 覆寫的預設值
ENV STATIC_DIR=/app/frontend/dist \
    PORT=8000 \
    WEB_CONCURRENCY=2 \
    RUN_MIGRATIONS=true \
    DB_WAIT_TIMEOUT=60 \
    FORWARDED_ALLOW_IPS=* \
    UPLOAD_DIR=/data/uploads

# 上傳的圖片；請掛載 volume 或外部空間，否則容器重建後會遺失（掛載目錄需讓 uid 10001 可寫）
VOLUME ["/data/uploads"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=4)"

ENTRYPOINT ["entrypoint.sh"]
CMD ["serve"]
