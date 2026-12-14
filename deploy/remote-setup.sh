#!/usr/bin/env bash
# 在伺服器上執行（由 deploy.sh 呼叫）。可重複執行。
#   - 安裝/更新後端 venv 與套件
#   - 首次部署時產生 .env（DB 密碼取自 /etc/survey/db.pass；SECRET_KEY、管理員密碼隨機產生）
#   - 執行 Alembic migration
#   - 安裝 systemd 服務與 Nginx 設定
set -euo pipefail

APP=/opt/survey
SRC=${1:-/tmp/survey-release}

id survey &>/dev/null || useradd --system --home-dir "$APP" --shell /sbin/nologin survey
mkdir -p "$APP/backend" "$APP/frontend/dist" "$APP/shared" "$APP/deploy"

# ---- 同步程式碼（保留 .env 與 venv）
rsync -a --delete --exclude '.env' --exclude '.venv' "$SRC/backend/" "$APP/backend/"
rsync -a --delete "$SRC/frontend/dist/" "$APP/frontend/dist/"
rsync -a --delete "$SRC/shared/" "$APP/shared/"
rsync -a --delete "$SRC/deploy/" "$APP/deploy/"

# ---- Python 套件
cd "$APP/backend"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements-dev.txt

# ---- .env（只在第一次建立）
if [ ! -f .env ]; then
  DB_PASS=$(cat /etc/survey/db.pass)
  [ -f /etc/survey/admin.pass ] || { openssl rand -base64 12 | tr -d '/+=' > /etc/survey/admin.pass; chmod 600 /etc/survey/admin.pass; }
  cat > .env <<EOF
DATABASE_URL=mysql+pymysql://survey:${DB_PASS}@127.0.0.1:3306/survey?charset=utf8mb4
SECRET_KEY=$(openssl rand -hex 32)
TOKEN_EXPIRE_MINUTES=720
ACCOUNT_HEADER=X-Account
ACCOUNT_PRIORITY=header
ADMIN_USERNAME=admin
ADMIN_PASSWORD=$(cat /etc/survey/admin.pass)
EOF
  echo "created $APP/backend/.env"
fi
# 後續版本新增的設定：舊的 .env 缺少時補上
grep -q '^UPLOAD_DIR=' .env || echo 'UPLOAD_DIR=/var/lib/survey/uploads' >> .env
chmod 600 .env

# ---- 上傳檔案目錄（放在程式目錄外，部署同步時不會被刪除；可改掛載外部空間）
UPLOAD_DIR=$(grep '^UPLOAD_DIR=' .env | tail -1 | cut -d= -f2-)
mkdir -p "$UPLOAD_DIR"
chown survey:survey "$UPLOAD_DIR"
chmod 750 "$UPLOAD_DIR"
chown -R survey:survey "$APP"

# ---- Migration
runuser -u survey -- .venv/bin/alembic upgrade head

# ---- 自簽憑證（若尚無）
if [ ! -f /etc/nginx/ssl/survey.crt ]; then
  mkdir -p /etc/nginx/ssl
  openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
    -keyout /etc/nginx/ssl/survey.key -out /etc/nginx/ssl/survey.crt \
    -subj "/CN=$(hostname -I | awk '{print $1}')" \
    -addext "subjectAltName=IP:$(hostname -I | awk '{print $1}')" 2>/dev/null
  chmod 600 /etc/nginx/ssl/survey.key
fi

# ---- SELinux：允許 nginx 讀取前端檔案並連線到後端
if command -v semanage &>/dev/null; then
  semanage fcontext -a -t httpd_sys_content_t "$APP/frontend/dist(/.*)?" 2>/dev/null || true
fi
restorecon -R "$APP/frontend/dist" 2>/dev/null || chcon -R -t httpd_sys_content_t "$APP/frontend/dist" || true
setsebool -P httpd_can_network_connect 1 || true

# ---- systemd + nginx
install -m 644 "$APP/deploy/survey-api.service" /etc/systemd/system/survey-api.service
install -m 644 "$APP/deploy/nginx-survey.conf" /etc/nginx/conf.d/survey.conf
# 移除發行版預設 server（避免 default_server 衝突）
if grep -q 'listen       80;' /etc/nginx/nginx.conf 2>/dev/null; then
  python3 - <<'PY'
import re
p = "/etc/nginx/nginx.conf"
s = open(p).read()
# 註解掉 nginx.conf 內建的 server { ... } 區塊
start = s.find("    server {")
if start != -1:
    depth, i = 0, start
    while i < len(s):
        if s[i] == "{": depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0: break
        i += 1
    block = s[start:i + 1]
    s = s[:start] + "\n".join("#" + l for l in block.splitlines()) + s[i + 1:]
    open(p, "w").write(s)
PY
fi
nginx -t
systemctl daemon-reload
systemctl enable --now survey-api
systemctl restart survey-api
systemctl reload nginx

for i in $(seq 1 20); do
  curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS http://127.0.0.1/api/health && echo " <- api via nginx OK"
