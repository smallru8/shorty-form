<p align="center">
  <b>繁體中文</b> | <a href="README.en.md">English</a>
</p>

<p align="center">
  <img src="frontend/src/sficon.png" alt="shorty form logo" width="120" />
</p>

<h1 align="center">shorty form</h1>

<p align="center">
  可自行架設、類似 Google Forms 的問卷系統：RWD 填寫頁、完整後台、依答案顯示題目、帳號帶入
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Vue-3-4FC08D?logo=vuedotjs&logoColor=white" alt="Vue 3" />
  <img src="https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white" alt="MySQL 8" />
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker" />
</p>

---

## 特色

- **Google Forms 常用題型**：簡答、詳答、單選、多選、下拉、線性刻度、方格題、日期、時間，以及純說明用的段落區塊
- **條件顯示**：依前面題目的答案決定後面要顯示哪些題目或區段，可巢狀 AND／OR，前後端都會驗證
- **帳號帶入**：用網址參數或 HTTP header 帶入填寫者帳號，可限制每個帳號只填一次或重填覆蓋
- **圖片**：題目、選項、段落都可加圖片；上傳時會重新編碼並去除 EXIF，系統會自動清除沒在用的圖片
- **後台**：問卷編輯、拖拉排序、預覽、發布／關閉、開放時間、回覆檢視、統計圖、匯出 CSV／Excel
- **權限與安全**：三種後台權限、可選用 TOTP 兩步驟驗證；問卷網址使用 UUIDv7，無法用連號猜到其他問卷
- **問卷搬移**：問卷可匯出成 .zip 再匯入到其他伺服器，也可以讓 AI 依規格打包後直接匯入
- **多語系**：填寫頁支援簡體中文、繁體中文、英文
- **好部署**：單一 Docker 映像檔，所有設定都用環境變數傳入

## 目錄

- [快速開始](#快速開始)
- [功能說明](#功能說明)
- [後台帳號與權限](#後台帳號與權限)
- [環境變數](#環境變數)
- [本機開發](#本機開發)
- [測試](#測試)
- [部署](#部署)
- [專案結構](#專案結構)
- [授權](#授權)

## 快速開始

需要 Docker 與 Docker Compose。專案附的 `docker-compose.yml` 會一起啟動 MySQL 8.4：

```bash
git clone https://github.com/smallru8/shorty-form.git
cd shorty-form

export SECRET_KEY=$(openssl rand -hex 32)
export DB_PASSWORD='資料庫密碼' MYSQL_ROOT_PASSWORD='MySQL root 密碼' ADMIN_PASSWORD='後台管理員密碼'
docker compose up -d --build
```

啟動後：

- 後台：<http://localhost:8000/admin>，用 `admin` 和 `ADMIN_PASSWORD` 登入
- 填寫頁：`http://localhost:8000/survey/<問卷識別碼>`（在後台建立並發布問卷後取得）

機敏值都從 shell 環境變數帶入，沒設定的話 `docker compose` 會直接報錯。其他設定見[環境變數](#環境變數)。

## 功能說明

### 題型

簡答、詳答、單選、多選、下拉、線性刻度、單選方格、核取方塊格、日期、時間。

每題可以設定：

- 必填、說明文字
- 「其他」選項（讓填寫者自行輸入）
- 文字驗證：數字、整數、長度、Email、正規表示式
- 多選數量限制
- 互斥選項：例如「以上皆無」，選了它就會取消並停用其他選項

問卷可以分成多個區段（分頁），題目和選項都能在後台拖拉排序。

### 段落

段落（題型值 `statement`）是放在題目之間的說明區塊，可以輸入多行文字和最多 10 張圖片，標題可以空白。

- 不需作答、不能設為必填、不編題號
- 不能當作其他題目的條件來源，但段落本身可以設定顯示條件
- 送出時一律忽略，不會出現在回覆、統計與匯出中

### 圖片

**題目圖片**：任何題型都可以在說明下方加圖片，每題最多 10 張。後台用「🖼 加入題目圖片」一次選多個檔案，縮圖可以調整順序或移除。
填寫頁只有一張時直接顯示，多張時以縮圖排列；點圖片可放大，並用左右按鈕或方向鍵切換。
圖片依序存在題目的 `settings.images`（`[圖片識別碼, …]`）。

**選項圖片**：單選、多選題的每個選項都可以加一張圖片（後台選項右側的 🖼）。有圖片時，填寫頁會改成卡片排列（桌機每張約 220 px 寬，手機兩欄）。
圖片右上角的放大鈕可開啟大圖（按 Esc 或點背景關閉），放大時不會選到該選項。
答案仍然是選項文字，條件、統計、匯出都不受影響。圖片存在題目的 `settings.option_images`（`{選項文字: 圖片識別碼}`）。

**上傳規則**：

- 只有「可建立問卷」以上的帳號能上傳（`POST /api/admin/uploads/images`）
- 以檔案實際內容判斷格式，只接受 PNG、JPEG、GIF、WebP（不接受 SVG）；大小上限為 `UPLOAD_MAX_MB`，並限制像素數，避免解壓縮炸彈
- 靜態圖片會重新編碼：去除 EXIF（例如拍攝地點）與夾帶的資料，邊長超過 2000 px 會縮小；檔名由伺服器隨機產生
- 圖片存在 `UPLOAD_DIR`，透過 `GET /api/uploads/<識別碼>` 公開讀取（填寫者要看得到）
- 問卷只能引用本系統上傳的圖片，不接受外部網址

**自動清除沒在用的圖片**：服務每 `UPLOAD_CLEANUP_INTERVAL_HOURS`（預設 24）小時自動清一次，不需要設定 cron。

- 只刪除「沒有任何問卷引用」而且「上傳超過 `UPLOAD_CLEANUP_GRACE_HOURS`（預設 24）小時」的圖片，剛上傳、問卷還沒儲存的圖片不會被刪
- 複製出來的問卷共用同一張圖，只要還有問卷引用就會保留；刪除問卷或移除圖片後，圖片會在下次清除時刪掉
- 只處理系統產生的檔名，`UPLOAD_DIR` 裡的其他檔案一律不動；資料庫裡沒有任何問卷時不執行，避免連錯資料庫時誤刪
- 多個 worker 或容器共用同一個資料庫時，會用 `job_runs` 資料表搶執行權，每個週期只執行一次；結果寫在服務 log
- 手動執行：`python -m app.cli cleanup-uploads --dry-run`（只列出）或 `python -m app.cli cleanup-uploads`

### 條件顯示

每個題目和區段都可以設定 `visible_if`：

```json
{ "logic": "and", "conditions": [ { "question": "q1", "operator": "eq", "value": "是" } ] }
```

- 運算子：`eq` `neq` `contains` `not_contains` `in` `gt` `gte` `lt` `lte` `answered` `not_answered`，可巢狀 AND／OR
- 方格題可以用 `row` 指定比較哪一列，例如 `{ "question": "q5", "row": "服務", "operator": "eq", "value": "不滿意" }` 表示「服務這一列選了不滿意」；沒指定列時只能判斷整題有沒有作答
- 條件只能引用前面的題目；被隱藏的題目視為沒作答，不會再觸發後面的條件
- 被隱藏的題目，必填不生效，送出時答案也不會保存，**後端會再驗證一次**

後台有兩種設定方式：

1. 在目標題目上設定「依條件顯示此題」
2. 在來源題目上用「依答案顯示後續題目」，勾選選到哪個答案時要顯示哪些題目或區段。適用於單選、多選、下拉、線性刻度與方格題；方格題要先選「依哪一列的答案」，再勾選該列選到哪一欄時顯示

**帶入選項**（`settings.carry_from`）：單選、多選、下拉與方格題可以只顯示前面某題（單選、多選、下拉）選了的選項或列。
例如第一題問「用過哪些功能」，後面的方格題就只對用過的功能評分；一個都沒選時整題不顯示、必填不生效，沒顯示的列也不保存。
後台勾選「只顯示前面某題選了的列／選項」並選擇來源題目後，會自動帶入來源題的選項；來源題的選項改名時也會跟著改。

條件規則在後端（`backend/app/logic.py`）與前端（`frontend/src/logic/`）各實作一份，兩邊都用 `shared/logic-cases.json` 的案例測試，確保結果一致。

### 帳號帶入

| 方式 | 範例 |
|---|---|
| 網址參數 | `/survey/<問卷識別碼>?account=alice` |
| HTTP header | `X-Account: alice`（名稱由 `ACCOUNT_HEADER` 設定） |

兩者同時存在時依 `ACCOUNT_PRIORITY` 決定，預設 header 優先。

每份問卷可以設定：

- **必須帶帳號**
- **填寫限制**：可重複填寫、每個帳號只能填一次、每個帳號一份且重填覆蓋
- **僅接受登入帳號填寫**：只採用 header 帶入的帳號，`?account=` 一律忽略；沒有 header 就無法開啟或送出（錯誤代碼 `login_required`）。這個設定也代表「必須帶帳號」

後台可以依帳號篩選回覆、統計與匯出。

> [!WARNING]
> 帳號只是識別碼，**不是登入驗證**。
>
> 填寫頁的 API 只會告知「這個帳號是否已填過」，絕不回傳先前的答案，以免有人帶入別人的帳號讀取回覆。
> 但如果帳號可以被偽造（使用 `?account=`，或前方沒有會覆寫 header 的可信任閘道），任何人仍然可以用別人的帳號送出：
> 在「每個帳號只能填一次」下會佔掉對方的名額，在「重填覆蓋」下會覆蓋對方的回覆。
>
> 專案附的 Nginx 設定預設會把使用者送來的 `X-Account` 轉給後端。要讓帳號可信，請在前方放一個登入閘道負責注入帳號 header，
> 並啟用 `deploy/nginx-survey.conf` 中的 `proxy_set_header X-Account "";`，清除使用者自行送來的同名 header。
> 「僅接受登入帳號填寫」也必須搭配這樣的閘道才有意義。

### 問卷網址

網址為 `/survey/<問卷識別碼>`，識別碼是 UUIDv7（例如 `/survey/019b7ca9-8c88-7827-8d7d-03a5e4547de1`），無法用 1、2、3… 連號猜出其他問卷。
資料表內部仍以整數主鍵關聯，但整數 ID 不會出現在任何網址或 API 回應中，用整數 ID 呼叫 API 一律回應 404。
（UUIDv7 的前段是建立時間，所以看得出問卷是什麼時候建立的。）

### 問卷匯出／匯入（.zip）

方便在不同伺服器之間搬移問卷，或讓 AI 把草擬好的問卷打包後直接匯入。

- **匯出**：問卷列表或編輯頁的「匯出 .zip」（所有後台帳號都可以用）。內含 `survey.json`（題目、條件、設定）與被引用的圖片，不含回覆、狀態與識別碼
- **匯入**：問卷列表的「⇪ 匯入問卷（.zip）」（可建立問卷以上）。一律建立成新的草稿問卷，圖片會重新驗證、重新編碼並換成新的識別碼
- 有錯誤時會逐條列出位置（例如「第 1 區段第 2 題：不認得的欄位「visibleIf」」），問卷和圖片都不會寫入
- zip 只在記憶體中讀取，會限制大小（`IMPORT_MAX_MB`）、檔案數與解壓後大小；只讀取 `survey.json` 與被引用的 `images/` 檔案

格式規格見 [.claude/skills/survey-package/SKILL.md](.claude/skills/survey-package/SKILL.md)，給管理員與 AI 撰寫匯入包用，附範例和不需安裝任何套件的檢查打包工具：

```bash
python .claude/skills/survey-package/pack_survey.py check my-survey
python .claude/skills/survey-package/pack_survey.py pack my-survey -o my-survey.zip
```

### 填寫頁多語系

支援簡體中文、繁體中文、英文，右上角可以切換。語言的決定順序：

1. 網址參數 `?lang=zh-CN|zh-TW|en`
2. 使用者先前的選擇（存在 `localStorage`）
3. 瀏覽器語言（`navigator.language`）
4. 都無法判斷時使用簡體中文

介面文字在 `frontend/src/i18n/locales/`；問卷本身的標題、題目、選項與自訂訊息會照後台輸入的原文顯示。

### 後台

- 登入（JWT）、可選用 TOTP 兩步驟驗證
- 問卷新增、編輯、複製、刪除、發布、關閉、設定開放時間
- 預覽（不會存回覆）
- 回覆列表與單筆檢視，可依帳號、時間篩選
- 各題統計圖
- 匯出 CSV（UTF-8 BOM，Excel 直接開不會亂碼）與 Excel，回覆列表頁和統計頁都可以匯出

## 後台帳號與權限

管理員可以在「帳號管理」建立帳號、調整權限、停用、重設密碼、解除 TOTP。

| 權限 | 可以做的事 |
|---|---|
| 只可讀問卷（`viewer`） | 檢視問卷內容、回覆、統計，匯出 CSV 與 Excel |
| 可建立問卷（`editor`） | 以上全部，加上新增、編輯、發布、關閉、複製、刪除問卷，以及刪除回覆 |
| 管理員（`admin`） | 以上全部，加上管理後台帳號 |

- 權限由後端檢查，前端只是隱藏按鈕
- 變更權限、停用、重設密碼、解除 TOTP 後，該帳號已登入的工作階段會立即失效
- 系統至少保留一個啟用中的管理員，管理員也不能停用、降級或刪除自己

### 兩步驟驗證（TOTP）

每個帳號可以在「我的帳號」自行選擇是否綁定，Google Authenticator、Microsoft Authenticator 等驗證器 App 都可以用。

- 綁定後登入需要輸入密碼與 6 位數驗證碼；同一組驗證碼只能用一次，連續輸錯 5 次要重新輸入密碼
- TOTP 金鑰以 `SECRET_KEY` 衍生的金鑰加密存放，**更換 `SECRET_KEY` 後，已綁定的帳號都要重新綁定**（由管理員或 `ADMIN_RESET_TOTP` 解除）

### 由環境變數管理的管理員

設定 `ADMIN_USERNAME` 與 `ADMIN_PASSWORD` 後，這個帳號的密碼始終以 `ADMIN_PASSWORD` 為準。每次啟動或部署時：

- 帳號不存在就建立
- 資料庫內的密碼和 `ADMIN_PASSWORD` 不同就改回來，同時讓該帳號已登入的工作階段失效
- 確保它是啟用中的管理員

後台無法修改這個帳號的密碼，也不能停用、降級或刪除它。要換密碼，請修改 `ADMIN_PASSWORD` 後重新部署。

遺失這個帳號的驗證器時，設定 `ADMIN_RESET_TOTP=true` 後重啟即可解除 TOTP；完成後請改回 `false`，否則每次重啟都會再解除一次。

## 環境變數

所有設定都用環境變數傳入；本機開發也可以寫在 `backend/.env`（參考 `backend/.env.example`）。

| 環境變數 | 必填 | 預設 | 說明 |
|---|---|---|---|
| `DATABASE_URL` | 二擇一 | — | 完整連線字串，例如 `mysql+pymysql://u:p@host:3306/survey?charset=utf8mb4` |
| `DB_HOST` `DB_PORT` `DB_USER` `DB_PASSWORD` `DB_NAME` | 二擇一 | `3306` / `survey` / — / `survey` | 沒給 `DATABASE_URL` 時用這些組合（密碼中的特殊字元會自動編碼） |
| `SECRET_KEY` | ✔ | — | JWT 簽章金鑰，也用來加密 TOTP 金鑰，至少 32 字元（更換後已綁定的 TOTP 要重新綁定） |
| `ADMIN_USERNAME` `ADMIN_PASSWORD` | | — | 管理員帳號。每次啟動都會把密碼同步成 `ADMIN_PASSWORD`（不存在就建立），並確保為啟用中的管理員；後台無法修改其密碼 |
| `ADMIN_RESET_TOTP` | | `false` | `true`：啟動時解除 `ADMIN_USERNAME` 的 TOTP，用完請改回 `false` |
| `TOTP_ISSUER` | | `Survey` | 驗證器 App 中顯示的名稱 |
| `TOKEN_EXPIRE_MINUTES` | | `720` | 後台登入有效時間（分鐘） |
| `ACCOUNT_HEADER` | | `X-Account` | 讀取帳號的 header 名稱（不分大小寫）。請用連字號，Nginx 預設會丟棄含底線的 header |
| `ACCOUNT_PRIORITY` | | `header` | `header` 或 `query`：兩者同時存在時誰優先 |
| `CLIENT_IP_HEADER` | | 空 | 記錄填寫者 IP 的來源 header（例如 `X-Client-IP`），內容須為單一完整 IP。沒設定、沒有這個 header 或內容不是合法 IP 時，改用 `X-Real-IP` 或連線來源 |
| `UPLOAD_DIR` | | `./uploads`（Docker：`/data/uploads`） | 上傳圖片的存放目錄，可掛載外部空間（NFS、volume 等），執行使用者需要有寫入權限 |
| `UPLOAD_MAX_MB` | | `5` | 單一圖片大小上限（MB）；前方 Nginx 的 `client_max_body_size` 需大於此值 |
| `IMPORT_MAX_MB` | | `50` | 問卷匯入包（.zip）大小上限（MB）；Nginx 對 `/api/admin/surveys/import` 另設 `client_max_body_size 60m`，調高時要一起改 |
| `UPLOAD_CLEANUP_INTERVAL_HOURS` | | `24` | 每隔幾小時自動清除沒被問卷引用的圖片，`0` 表示停用 |
| `UPLOAD_CLEANUP_GRACE_HOURS` | | `24` | 上傳未滿這個時數的圖片不清除（保護剛上傳、問卷還沒儲存的圖片） |
| `SITE_TITLE` | | 空 | 網站標題，顯示在首頁、瀏覽器分頁、後台登入頁與後台左上角。留空時填寫頁依語言顯示「问卷系统／問卷系統／Survey」，後台顯示「問卷系統」。修改後重啟服務即生效，不需重新建置前端 |
| `API_DOCS_ENABLED` | | `false` | `true` 才提供 API 文件 `/api/docs`（Swagger UI）與 `/api/openapi.json`，關閉時這些路徑回應 404。正式環境建議保持關閉 |
| `CORS_ORIGINS` | | 空 | 前後端在不同網域時才需要，以逗號分隔 |
| `PORT` | | `8000` | 容器內監聽的埠 |
| `WEB_CONCURRENCY` | | `2` | Gunicorn worker 數 |
| `RUN_MIGRATIONS` | | `true` | 啟動時執行 `alembic upgrade head` |
| `DB_WAIT_TIMEOUT` | | `60` | 啟動時等待資料庫的秒數 |
| `FORWARDED_ALLOW_IPS` | | `*` | 信任哪些代理送來的 `X-Forwarded-*` |
| `STATIC_DIR` | | `/app/frontend/dist` | 前端靜態檔目錄，設為空字串則只提供 API |

## 本機開發

技術棧：

- 後端：Python 3.12、FastAPI、SQLAlchemy、Alembic，資料庫 MySQL 8
- 前端：Vue 3、Vite（填寫頁 `/survey/:id` 與後台 `/admin` 在同一個 SPA）

```bash
# 後端
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt     # Windows：.venv/Scripts/pip
cp .env.example .env                               # 修改 DATABASE_URL 等設定
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload            # API 文件：http://127.0.0.1:8000/api/docs（需 API_DOCS_ENABLED=true）

# 前端（另開終端機，/api 會 proxy 到 8000）
cd frontend
npm install
npm run dev                                        # http://localhost:5173
```

管理指令（在 `backend/` 下執行 `python -m app.cli ...`）：

| 指令 | 說明 |
|---|---|
| `create-admin <帳號> <密碼>` | 建立管理員；已存在則重設密碼並恢復管理員權限 |
| `create-user <帳號> <密碼> <viewer\|editor\|admin>` | 建立後台帳號 |
| `reset-totp <帳號>` | 解除帳號的 TOTP |
| `cleanup-uploads [--dry-run]` | 立即清除沒被問卷引用的圖片（平常由服務每日自動執行） |

也可以在 `.env` 設定 `ADMIN_USERNAME` 與 `ADMIN_PASSWORD`，每次啟動都會建立或同步這個管理員。

## 測試

```bash
# 後端：預設使用 SQLite
cd backend
.venv/bin/python -m pytest

# 後端：對 MySQL 測試庫（資料庫名稱必須含「test」，測試會清空它）
TEST_DATABASE_URL="mysql+pymysql://survey:<密碼>@127.0.0.1:3306/survey_test?charset=utf8mb4" .venv/bin/python -m pytest

# 前端單元與元件測試
cd frontend
npm test

# E2E：對已部署的環境，跑桌機與手機（Pixel 7）兩種畫面尺寸
npx playwright install chromium
E2E_BASE_URL=http://<伺服器> E2E_ADMIN_PASSWORD=<管理員密碼> npm run test:e2e
```

E2E 建立的問卷標題都帶有 `[E2E]`，測試結束後會自動刪除。

## 部署

### Docker

單一映像檔：FastAPI 同時提供 `/api` 與填寫頁、後台頁面，前面可以再接 Nginx 或 Ingress 處理 TLS。

**所有設定都用環境變數傳入**，映像檔內沒有 `.env`，也不讀 `/etc` 下的任何檔案（`.dockerignore` 已排除 `.env*`）。

```bash
docker build -t shorty-form .

docker run -d -p 8000:8000 \
  -e DB_HOST=mysql.example -e DB_USER=survey -e DB_PASSWORD='<資料庫密碼>' -e DB_NAME=survey \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e ADMIN_USERNAME=admin -e ADMIN_PASSWORD='<管理員密碼>' \
  -v survey-uploads:/data/uploads \
  shorty-form
```

已經有 MySQL 的話，也可以只部署 `docker-compose.yml` 中的 `app` 服務，把 `DB_HOST` 指向既有的資料庫。

容器啟動流程：檢查必要設定（缺少就印出原因並結束，包含 `UPLOAD_DIR` 是否可寫）→ 等待資料庫 → 執行 migration → 啟動 Gunicorn。

- 容器以非 root 使用者（uid 10001）執行，內建 `HEALTHCHECK`（`/api/health`）
- 上傳的圖片放在容器內的 `/data/uploads`（已宣告為 `VOLUME`），**請掛載 volume 或外部空間**，否則重建容器後圖片會遺失。
  例如 `-v /mnt/nas/survey-uploads:/data/uploads`，主機目錄需讓 uid 10001 可寫（`chown 10001 /mnt/nas/survey-uploads`）。
  `docker-compose.yml` 預設使用名為 `uploads` 的 volume
- 在容器中執行管理指令：`docker run --rm -e ... shorty-form python -m app.cli create-user 帳號 密碼 editor`

### systemd（Rocky Linux）

不使用 Docker 時，可以用附的腳本部署到 Rocky Linux 等使用 `dnf` 的伺服器：

```bash
bash deploy/deploy.sh root@<伺服器>
```

這個指令會在本機建置前端、打包上傳，再到伺服器執行 `deploy/remote-setup.sh`（可重複執行）：
同步程式碼到 `/opt/survey`、安裝 Python 套件、執行 Alembic migration、安裝 systemd 與 Nginx 設定，最後做健康檢查。

伺服器上的機敏資料（都不在 repo 內）：

| 檔案 | 內容 |
|---|---|
| `/etc/survey/db.pass` | MySQL 使用者 `survey` 的密碼（資料庫 `survey`、`survey_test`） |
| `/etc/survey/admin.pass` | 初始後台管理員 `admin` 的密碼 |
| `/opt/survey/backend/.env` | 執行設定（權限 600） |
| `/etc/nginx/ssl/survey.*` | 自簽憑證，有正式網域時請替換 |

上傳的圖片放在 `/var/lib/survey/uploads`（`.env` 的 `UPLOAD_DIR`），位於程式目錄外，重新部署時不會被刪除。
要改用外部空間時，掛載後修改 `UPLOAD_DIR` 並讓 `survey` 使用者可寫，再執行 `systemctl restart survey-api`。

常用指令：

```bash
systemctl status survey-api
journalctl -u survey-api -f
nginx -t && systemctl reload nginx
```

## 專案結構

```
backend/    FastAPI 後端（app/）、Alembic migration、pytest 測試
frontend/   Vue 3 前端（src/）、Vitest 測試（*.spec.js）、Playwright E2E（e2e/）
shared/     logic-cases.json：前後端共用的條件邏輯與驗證測試案例
deploy/     Nginx 設定、systemd unit、部署腳本
docker/     容器啟動腳本
.claude/skills/survey-package/  問卷匯入包（.zip）規格、範例與打包工具
```

## 授權

本專案以 [MIT License](LICENSE) 授權。
