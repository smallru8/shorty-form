<p align="center">
  <a href="README.md">繁體中文</a> | <b>English</b>
</p>

<p align="center">
  <img src="frontend/src/sficon.png" alt="shorty form logo" width="120" />
</p>

<h1 align="center">shorty form</h1>

<p align="center">
  A self-hosted survey system similar to Google Forms: responsive survey pages, a full admin panel, conditional questions, and respondent account passing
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

## Features

- **Common Google Forms question types**: short answer, paragraph, multiple choice, checkboxes, dropdown, linear scale, grids, date, time, plus display-only text blocks
- **Conditional display**: show or hide questions and sections based on earlier answers, with nested AND/OR; validated on both the frontend and the backend
- **Account passing**: pass the respondent's account via a URL parameter or an HTTP header, and limit each account to one response or let a new response overwrite the old one
- **Images**: questions, options and text blocks can include images; uploads are re-encoded with EXIF stripped, and unused images are cleaned up automatically
- **Admin panel**: survey editor, drag-and-drop ordering, preview, publish/close, open periods, response viewer, charts, CSV/Excel export
- **Permissions and security**: three admin roles and optional TOTP two-factor authentication; survey URLs use UUIDv7, so other surveys can't be guessed from sequential IDs
- **Portable surveys**: export a survey as a .zip and import it on another server, or have an AI build a package from the spec and import it directly
- **Multilingual survey pages**: Simplified Chinese, Traditional Chinese and English
- **Easy to deploy**: a single Docker image, configured entirely through environment variables

> [!NOTE]
> The survey pages respondents see are available in three languages. The admin panel is in Traditional Chinese only, so admin UI labels below are quoted in Chinese with an English translation.

## Contents

- [Quick start](#quick-start)
- [Features in detail](#features-in-detail)
- [Admin accounts and permissions](#admin-accounts-and-permissions)
- [Environment variables](#environment-variables)
- [Local development](#local-development)
- [Testing](#testing)
- [Deployment](#deployment)
- [Project structure](#project-structure)
- [License](#license)

## Quick start

You need Docker and Docker Compose. The included `docker-compose.yml` also starts MySQL 8.4:

```bash
git clone https://github.com/smallru8/shorty-form.git
cd shorty-form

export SECRET_KEY=$(openssl rand -hex 32)
export DB_PASSWORD='db-password' MYSQL_ROOT_PASSWORD='mysql-root-password' ADMIN_PASSWORD='admin-password'
docker compose up -d --build
```

Once it is running:

- Admin panel: <http://localhost:8000/admin>, sign in as `admin` with `ADMIN_PASSWORD`
- Survey page: `http://localhost:8000/survey/<survey-id>` (you get the ID after creating and publishing a survey in the admin panel)

Secrets are read from shell environment variables; `docker compose` fails immediately if any of them is missing. See [Environment variables](#environment-variables) for other settings.

## Features in detail

### Question types

Short answer, paragraph, multiple choice, checkboxes, dropdown, linear scale, multiple-choice grid, checkbox grid, date and time.

Each question can have:

- Required flag and description
- An "Other" option where the respondent types their own answer
- Text validation: number, integer, length, email, regular expression
- Minimum/maximum number of checkbox selections
- Exclusive options: for example "None of the above"; selecting it clears and disables the other options

A survey can be split into multiple sections (pages). Questions and options can be reordered by drag and drop in the admin panel.

### Text blocks

A text block (question type `statement`) sits between questions and shows multi-line text and up to 10 images. Its title may be left blank.

- It needs no answer, can't be required and has no question number
- It can't be used as a condition source for other questions, but it can have its own display condition
- It is always ignored on submit and never appears in responses, statistics or exports

### Images

**Question images**: any question type can show images below its description, up to 10 per question. In the admin panel, "🖼 加入題目圖片" (Add question images) accepts multiple files at once; thumbnails can be reordered or removed.
On the survey page a single image is shown as-is, and multiple images are shown as a thumbnail grid. Clicking an image enlarges it, and the arrow buttons or arrow keys switch between images.
Images are stored in order in the question's `settings.images` (`[image-id, …]`).

**Option images**: each option of a multiple-choice or checkbox question can have one image (the 🖼 button to the right of the option in the admin panel). When options have images, the survey page shows them as cards (about 220 px wide on desktop, two columns on mobile).
The zoom button in the top-right corner of an image opens a larger view (press Esc or click the background to close); zooming does not select the option.
The answer is still the option text, so conditions, statistics and exports are unaffected. Images are stored in the question's `settings.option_images` (`{option-text: image-id}`).

**Upload rules**:

- Only accounts with the "can create surveys" role or higher can upload (`POST /api/admin/uploads/images`)
- The format is detected from the file contents; only PNG, JPEG, GIF and WebP are accepted (no SVG). File size is capped by `UPLOAD_MAX_MB`, and pixel count is limited to prevent decompression bombs
- Still images are re-encoded: EXIF data (such as location) and embedded data are removed, and images with a side longer than 2000 px are scaled down. File names are generated randomly by the server
- Images are stored in `UPLOAD_DIR` and served publicly at `GET /api/uploads/<image-id>` (respondents need to see them)
- Surveys can only reference images uploaded to this server; external URLs are not accepted

**Automatic cleanup of unused images**: the service cleans up every `UPLOAD_CLEANUP_INTERVAL_HOURS` hours (default 24). No cron job is needed.

- Only images that are referenced by no survey **and** were uploaded more than `UPLOAD_CLEANUP_GRACE_HOURS` hours ago (default 24) are deleted, so images uploaded to a survey that hasn't been saved yet are safe
- Copied surveys share the same image files; an image is kept as long as any survey references it. After a survey is deleted or an image is removed, the file is deleted in the next cleanup
- Only file names generated by the system are touched; other files in `UPLOAD_DIR` are left alone. Cleanup is skipped when the database contains no surveys, to avoid deleting everything when connected to the wrong database
- When several workers or containers share one database, they compete for a lock in the `job_runs` table so each cycle runs only once; results are written to the service log
- Run it manually: `python -m app.cli cleanup-uploads --dry-run` (list only) or `python -m app.cli cleanup-uploads`

### Conditional display

Every question and section can have a `visible_if` rule:

```json
{ "logic": "and", "conditions": [ { "question": "q1", "operator": "eq", "value": "Yes" } ] }
```

- Operators: `eq` `neq` `contains` `not_contains` `in` `gt` `gte` `lt` `lte` `answered` `not_answered`, with nested AND/OR
- For grid questions, `row` selects which row to compare. For example, `{ "question": "q5", "row": "Service", "operator": "eq", "value": "Unsatisfied" }` means "Unsatisfied was chosen in the Service row". Without `row`, you can only check whether the question was answered at all
- Conditions can only refer to earlier questions. A hidden question counts as unanswered and can't trigger later conditions
- A hidden question's required flag is ignored and its answer is not saved. **The backend validates all of this again**

There are two ways to set conditions in the admin panel:

1. On the target question, use "依條件顯示此題" (Show this question based on conditions)
2. On the source question, use "依答案顯示後續題目" (Show later questions based on the answer) and tick which questions or sections to show for each answer. This works for multiple choice, checkboxes, dropdown, linear scale and grid questions. For grids, first choose which row to use, then tick which column in that row should show them

**Carry-over options** (`settings.carry_from`): multiple-choice, checkbox, dropdown and grid questions can show only the options or rows that were selected in an earlier multiple-choice, checkbox or dropdown question.
For example, if the first question asks "Which features have you used?", a later grid can ask for ratings of only the features that were selected. If nothing was selected, the whole question is hidden and its required flag is ignored; rows that weren't shown aren't saved.
In the admin panel, tick "只顯示前面某題選了的列／選項" (Only show rows/options selected in an earlier question) and choose the source question. The source question's options are copied over automatically and stay in sync when they are renamed.

The rules are implemented once in the backend (`backend/app/logic.py`) and once in the frontend (`frontend/src/logic/`). Both are tested against the cases in `shared/logic-cases.json` to make sure they agree.

### Account passing

| Method | Example |
|---|---|
| URL parameter | `/survey/<survey-id>?account=alice` |
| HTTP header | `X-Account: alice` (name set by `ACCOUNT_HEADER`) |

When both are present, `ACCOUNT_PRIORITY` decides which one wins; the header wins by default.

Each survey can be configured with:

- **Account required**
- **Response limit**: multiple responses allowed, one response per account, or one response per account where a new response overwrites the old one
- **Signed-in accounts only**: only the account from the header is used and `?account=` is always ignored. Without the header the survey can't be opened or submitted (error code `login_required`). This setting implies "account required"

In the admin panel, responses, statistics and exports can be filtered by account.

> [!WARNING]
> An account is just an identifier. It is **not authentication**.
>
> The survey page API only says whether an account has already responded. It never returns previous answers, so nobody can read someone else's response by passing their account.
> However, if accounts can be forged (using `?account=`, or with no trusted gateway in front that overwrites the header), anyone can still submit as someone else.
> With "one response per account" they use up that person's response; with "overwrite" they replace that person's response.
>
> The included Nginx config forwards any `X-Account` header sent by the user to the backend. To make accounts trustworthy, put a sign-in gateway in front that injects the account header,
> and enable `proxy_set_header X-Account "";` in `deploy/nginx-survey.conf` to strip any header of the same name sent by users.
> "Signed-in accounts only" is only meaningful with such a gateway.

### Survey URLs

Survey URLs look like `/survey/<survey-id>`, where the ID is a UUIDv7 (for example `/survey/019b7ca9-8c88-7827-8d7d-03a5e4547de1`), so other surveys can't be found by trying 1, 2, 3, ….
Tables still use integer primary keys internally, but integer IDs never appear in any URL or API response, and API calls with an integer ID always return 404.
(The first part of a UUIDv7 is a timestamp, so it reveals when the survey was created.)

### Survey export/import (.zip)

Useful for moving surveys between servers, or for having an AI package a drafted survey for direct import.

- **Export**: "匯出 .zip" (Export .zip) on the survey list or the edit page, available to every admin account. The package contains `survey.json` (questions, conditions, settings) and the referenced images, but no responses, status or IDs
- **Import**: "⇪ 匯入問卷（.zip）" (Import survey) on the survey list, for "can create surveys" and above. It always creates a new draft survey; images are re-validated, re-encoded and given new IDs
- Errors are listed one by one with their location (for example "Section 1, question 2: unknown field `visibleIf`"), and nothing is written, neither the survey nor its images
- The zip is read in memory only, with limits on size (`IMPORT_MAX_MB`), number of files and uncompressed size. Only `survey.json` and the referenced files under `images/` are read

The package format is documented in [.claude/skills/survey-package/SKILL.md](.claude/skills/survey-package/SKILL.md) (in Chinese), written for admins and AI agents. It comes with examples and a check/pack tool that needs no extra packages:

```bash
python .claude/skills/survey-package/pack_survey.py check my-survey
python .claude/skills/survey-package/pack_survey.py pack my-survey -o my-survey.zip
```

### Survey page languages

Simplified Chinese, Traditional Chinese and English, switchable in the top-right corner. The language is chosen in this order:

1. URL parameter `?lang=zh-CN|zh-TW|en`
2. The user's previous choice (stored in `localStorage`)
3. The browser language (`navigator.language`)
4. Simplified Chinese if none of the above applies

UI strings live in `frontend/src/i18n/locales/`. The survey's own title, questions, options and custom messages are shown exactly as entered in the admin panel.

### Admin panel

- Sign-in (JWT) with optional TOTP two-factor authentication
- Create, edit, copy, delete, publish and close surveys, and set open periods
- Preview (responses are not saved)
- Response list and single-response view, filterable by account and time
- Per-question charts
- Export to CSV (UTF-8 with BOM, so Excel opens it without garbled text) and Excel, from both the response list and the statistics page

## Admin accounts and permissions

Admins can create accounts, change roles, disable accounts, reset passwords and remove TOTP under "帳號管理" (Account management).

| Role | Permissions |
|---|---|
| Read-only (`viewer`) | View surveys, responses and statistics; export CSV and Excel |
| Can create surveys (`editor`) | Everything above, plus create, edit, publish, close, copy and delete surveys, and delete responses |
| Admin (`admin`) | Everything above, plus manage admin accounts |

- Permissions are enforced by the backend; the frontend only hides buttons
- Changing a role, disabling an account, resetting a password or removing TOTP immediately signs that account out everywhere
- At least one active admin always remains, and admins can't disable, demote or delete themselves

### Two-factor authentication (TOTP)

Each account can choose whether to enable it under "我的帳號" (My account). Any authenticator app works, such as Google Authenticator or Microsoft Authenticator.

- Once enabled, signing in requires the password and a 6-digit code. Each code can be used only once, and 5 wrong codes in a row require entering the password again
- TOTP secrets are encrypted with a key derived from `SECRET_KEY`. **After changing `SECRET_KEY`, every account with TOTP must set it up again** (an admin or `ADMIN_RESET_TOTP` can remove it)

### Admin account managed by environment variables

When `ADMIN_USERNAME` and `ADMIN_PASSWORD` are set, that account's password always follows `ADMIN_PASSWORD`. On every start or deployment:

- The account is created if it doesn't exist
- If the password in the database differs from `ADMIN_PASSWORD`, it is changed back and the account is signed out everywhere
- The account is made an active admin

Its password can't be changed in the admin panel, and it can't be disabled, demoted or deleted. To change the password, update `ADMIN_PASSWORD` and redeploy.

If you lose the authenticator for this account, set `ADMIN_RESET_TOTP=true` and restart to remove TOTP. Set it back to `false` afterwards, or TOTP will be removed again on every restart.

## Environment variables

All settings are passed as environment variables. For local development you can also put them in `backend/.env` (see `backend/.env.example`).

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | One of two | — | Full connection string, e.g. `mysql+pymysql://u:p@host:3306/survey?charset=utf8mb4` |
| `DB_HOST` `DB_PORT` `DB_USER` `DB_PASSWORD` `DB_NAME` | One of two | `3306` / `survey` / — / `survey` | Used when `DATABASE_URL` is not set (special characters in the password are encoded automatically) |
| `SECRET_KEY` | ✔ | — | JWT signing key, also used to encrypt TOTP secrets; at least 32 characters (TOTP must be set up again after changing it) |
| `ADMIN_USERNAME` `ADMIN_PASSWORD` | | — | Admin account. On every start its password is synced to `ADMIN_PASSWORD` (created if missing) and it is made an active admin; its password can't be changed in the admin panel |
| `ADMIN_RESET_TOTP` | | `false` | `true` removes TOTP from `ADMIN_USERNAME` on start; set it back to `false` afterwards |
| `TOTP_ISSUER` | | `Survey` | Name shown in authenticator apps |
| `TOKEN_EXPIRE_MINUTES` | | `720` | Admin session lifetime (minutes) |
| `ACCOUNT_HEADER` | | `X-Account` | Header to read the account from (case-insensitive). Use hyphens; Nginx drops headers containing underscores by default |
| `ACCOUNT_PRIORITY` | | `header` | `header` or `query`: which one wins when both are present |
| `CLIENT_IP_HEADER` | | empty | Header to take the respondent's IP from (e.g. `X-Client-IP`); must contain a single complete IP. If unset, missing or not a valid IP, `X-Real-IP` or the connection address is used |
| `UPLOAD_DIR` | | `./uploads` (Docker: `/data/uploads`) | Directory for uploaded images; can be external storage (NFS, a volume, etc.) and must be writable by the service user |
| `UPLOAD_MAX_MB` | | `5` | Max size of one image (MB); the `client_max_body_size` of any Nginx in front must be larger |
| `IMPORT_MAX_MB` | | `50` | Max size of a survey import package (.zip, MB); Nginx has a separate `client_max_body_size 60m` for `/api/admin/surveys/import`, so raise both together |
| `UPLOAD_CLEANUP_INTERVAL_HOURS` | | `24` | Hours between automatic cleanups of unreferenced images; `0` disables it |
| `UPLOAD_CLEANUP_GRACE_HOURS` | | `24` | Images younger than this are never cleaned up (protects images in surveys that haven't been saved yet) |
| `SITE_TITLE` | | empty | Site title shown on the home page, browser tab, admin sign-in page and admin header. When empty, survey pages show "问卷系统 / 問卷系統 / Survey" by language and the admin panel shows "問卷系統". Takes effect after a restart; no frontend rebuild needed |
| `API_DOCS_ENABLED` | | `false` | `true` serves the API docs at `/api/docs` (Swagger UI) and `/api/openapi.json`; otherwise these return 404. Keep it off in production |
| `CORS_ORIGINS` | | empty | Only needed when the frontend and backend are on different domains; comma-separated |
| `PORT` | | `8000` | Port the container listens on |
| `WEB_CONCURRENCY` | | `2` | Number of Gunicorn workers |
| `RUN_MIGRATIONS` | | `true` | Run `alembic upgrade head` on start |
| `DB_WAIT_TIMEOUT` | | `60` | Seconds to wait for the database on start |
| `FORWARDED_ALLOW_IPS` | | `*` | Which proxies to trust for `X-Forwarded-*` |
| `STATIC_DIR` | | `/app/frontend/dist` | Frontend static files directory; set to an empty string to serve the API only |

## Local development

Tech stack:

- Backend: Python 3.12, FastAPI, SQLAlchemy, Alembic, with MySQL 8
- Frontend: Vue 3, Vite (the survey page `/survey/:id` and the admin panel `/admin` are one SPA)

```bash
# Backend
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt     # Windows: .venv/Scripts/pip
cp .env.example .env                               # edit DATABASE_URL and other settings
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload            # API docs: http://127.0.0.1:8000/api/docs (needs API_DOCS_ENABLED=true)

# Frontend (in another terminal; /api is proxied to port 8000)
cd frontend
npm install
npm run dev                                        # http://localhost:5173
```

Management commands (run `python -m app.cli ...` in `backend/`):

| Command | Description |
|---|---|
| `create-admin <username> <password>` | Create an admin; if the account exists, reset its password and restore admin rights |
| `create-user <username> <password> <viewer\|editor\|admin>` | Create an admin panel account |
| `reset-totp <username>` | Remove TOTP from an account |
| `cleanup-uploads [--dry-run]` | Clean up unreferenced images now (normally done daily by the service) |

You can also set `ADMIN_USERNAME` and `ADMIN_PASSWORD` in `.env` to create or sync that admin on every start.

## Testing

```bash
# Backend: uses SQLite by default
cd backend
.venv/bin/python -m pytest

# Backend against a MySQL test database (its name must contain "test"; the tests wipe it)
TEST_DATABASE_URL="mysql+pymysql://survey:<password>@127.0.0.1:3306/survey_test?charset=utf8mb4" .venv/bin/python -m pytest

# Frontend unit and component tests
cd frontend
npm test

# E2E against a deployed environment, on desktop and mobile (Pixel 7) viewports
npx playwright install chromium
E2E_BASE_URL=http://<server> E2E_ADMIN_PASSWORD=<admin-password> npm run test:e2e
```

Surveys created by E2E tests have `[E2E]` in their title and are deleted when the tests finish.

## Deployment

### Docker

One image: FastAPI serves `/api` as well as the survey pages and the admin panel. Put Nginx or an Ingress in front for TLS.

**All settings are passed as environment variables.** The image contains no `.env` and reads nothing under `/etc` (`.dockerignore` excludes `.env*`).

```bash
docker build -t shorty-form .

docker run -d -p 8000:8000 \
  -e DB_HOST=mysql.example -e DB_USER=survey -e DB_PASSWORD='<db-password>' -e DB_NAME=survey \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e ADMIN_USERNAME=admin -e ADMIN_PASSWORD='<admin-password>' \
  -v survey-uploads:/data/uploads \
  shorty-form
```

If you already have MySQL, you can deploy only the `app` service from `docker-compose.yml` and point `DB_HOST` at your database.

Container startup: check required settings (print the reason and exit if anything is missing, including whether `UPLOAD_DIR` is writable) → wait for the database → run migrations → start Gunicorn.

- The container runs as a non-root user (uid 10001) and has a built-in `HEALTHCHECK` (`/api/health`)
- Uploaded images are stored in `/data/uploads` inside the container (declared as a `VOLUME`). **Mount a volume or external storage**, or images are lost when the container is recreated.
  For example `-v /mnt/nas/survey-uploads:/data/uploads`; the host directory must be writable by uid 10001 (`chown 10001 /mnt/nas/survey-uploads`).
  `docker-compose.yml` uses a volume named `uploads` by default
- Run management commands in a container: `docker run --rm -e ... shorty-form python -m app.cli create-user <username> <password> editor`

### systemd (Rocky Linux)

Without Docker, the included script deploys to Rocky Linux or other `dnf`-based servers:

```bash
bash deploy/deploy.sh root@<server>
```

It builds the frontend locally, uploads a package, and runs `deploy/remote-setup.sh` on the server (safe to run repeatedly):
sync the code to `/opt/survey`, install Python packages, run Alembic migrations, install the systemd and Nginx configs, and finish with a health check.

Secrets on the server (none of them are in the repo):

| File | Contents |
|---|---|
| `/etc/survey/db.pass` | Password of MySQL user `survey` (databases `survey` and `survey_test`) |
| `/etc/survey/admin.pass` | Password of the initial admin account `admin` |
| `/opt/survey/backend/.env` | Runtime settings (mode 600) |
| `/etc/nginx/ssl/survey.*` | Self-signed certificate; replace it once you have a real domain |

Uploaded images are stored in `/var/lib/survey/uploads` (`UPLOAD_DIR` in `.env`), outside the app directory, so redeploying doesn't delete them.
To use external storage, mount it, update `UPLOAD_DIR`, make it writable by the `survey` user, then run `systemctl restart survey-api`.

Common commands:

```bash
systemctl status survey-api
journalctl -u survey-api -f
nginx -t && systemctl reload nginx
```

## Project structure

```
backend/    FastAPI backend (app/), Alembic migrations, pytest tests
frontend/   Vue 3 frontend (src/), Vitest tests (*.spec.js), Playwright E2E (e2e/)
shared/     logic-cases.json: condition logic and validation test cases shared by frontend and backend
deploy/     Nginx config, systemd unit, deployment scripts
docker/     Container entrypoint script
.claude/skills/survey-package/  Survey import package (.zip) spec, examples and pack tool
```

## License

This project is licensed under the [MIT License](LICENSE).
