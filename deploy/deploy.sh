#!/usr/bin/env bash
# 本機執行：建置前端 → 打包 → 上傳 → 在伺服器執行 remote-setup.sh
#   用法：deploy/deploy.sh root@<伺服器>
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "用法：$0 root@<伺服器>" >&2
  exit 1
fi
HOST=$1
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

echo "==> build frontend"
(cd frontend && npm ci --no-audit --no-fund >/dev/null && npx vite build >/dev/null)

echo "==> package"
TMP=$(mktemp -d)
tar -czf "$TMP/release.tgz" \
  --exclude='backend/.venv' --exclude='backend/.env' --exclude='__pycache__' \
  --exclude='backend/*.db' --exclude='.pytest_cache' \
  backend frontend/dist shared deploy

echo "==> upload to $HOST"
scp -q "$TMP/release.tgz" "$HOST:/tmp/survey-release.tgz"
rm -rf "$TMP"

echo "==> remote setup"
ssh "$HOST" 'command -v rsync >/dev/null || dnf -y -q install rsync
rm -rf /tmp/survey-release && mkdir -p /tmp/survey-release
tar -xzf /tmp/survey-release.tgz -C /tmp/survey-release
bash /tmp/survey-release/deploy/remote-setup.sh /tmp/survey-release'
echo "==> done: http://${HOST#*@}/  |  admin: http://${HOST#*@}/admin"
