#!/bin/sh
# 容器進入點
#   serve（預設）：檢查設定 → 等待資料庫 → migration → 啟動 gunicorn
#   其他指令直接執行，例如：
#     docker run --rm --env-file ... image python -m app.cli create-user alice pass1234 editor
set -e

if [ "$1" = "serve" ]; then
  python -m app.cli check-env
  python -m app.cli wait-db "${DB_WAIT_TIMEOUT:-60}"
  if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    alembic upgrade head
  fi
  exec gunicorn app.main:app \
    --worker-class uvicorn.workers.UvicornWorker \
    --workers "${WEB_CONCURRENCY:-2}" \
    --bind "0.0.0.0:${PORT:-8000}" \
    --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-*}" \
    --timeout "${GUNICORN_TIMEOUT:-60}" \
    --access-logfile - \
    --error-logfile -
fi

exec "$@"
