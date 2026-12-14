from functools import lru_cache
from typing import Literal
from urllib.parse import quote_plus

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """所有設定皆可由環境變數提供（名稱不分大小寫），.env 檔只是本機開發的便利選項。

    環境變數優先於 .env；Docker 部署時不需要任何 .env 或 /etc 下的檔案。
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 資料庫：直接給 DATABASE_URL，或給 DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME 由程式組合
    database_url: str = ""
    db_host: str | None = None
    db_port: int = 3306
    db_user: str = "survey"
    db_password: str = ""
    db_name: str = "survey"

    secret_key: str = "dev-secret-change-me"
    token_expire_minutes: int = 720

    # 帳號帶入設定：
    #   ACCOUNT_HEADER   讀取帳號的 HTTP header 名稱
    #   ACCOUNT_PRIORITY header 與 ?account= 同時存在時誰優先（預設 header，較不易被使用者竄改）
    account_header: str = "X-Account"
    account_priority: Literal["header", "query"] = "header"

    # 填寫者 IP 來源 header（例如 X-Client-IP）。內容須為單一完整 IP（1.10.2.3 或 2001::0:1）；
    # 未設定、沒有此 header 或內容不是合法 IP 時，改用原本的方式（X-Real-IP → 連線來源）。
    client_ip_header: str = ""

    # ADMIN_USERNAME 的密碼始終以 ADMIN_PASSWORD 為準：每次啟動時不存在就建立，
    # 密碼不一致就改成 ADMIN_PASSWORD，並確保為啟用中的管理員；後台無法修改此帳號的密碼。
    # ADMIN_RESET_TOTP=true：啟動時解除該帳號的 TOTP 綁定（用完請移除，否則每次重啟都會解除）
    admin_username: str | None = None
    admin_password: str | None = None
    admin_reset_totp: bool = False

    # 驗證器 App 中顯示的發行者名稱
    totp_issuer: str = "Survey"

    # 上傳檔案（選項圖片）存放目錄，可掛載外部空間（NFS、Docker volume 等）。相對路徑以程式工作目錄為準
    upload_dir: str = "./uploads"
    # 單一圖片大小上限（MB）；前方若有 Nginx，client_max_body_size 需大於此值
    upload_max_mb: float = 5
    # 問卷匯入包（.zip）大小上限（MB）；前方 Nginx 對 /api/admin/surveys/import 的 client_max_body_size 需大於此值
    import_max_mb: float = 50
    # 自動清除未被任何問卷引用的圖片：每隔幾小時執行一次（0 = 停用）
    upload_cleanup_interval_hours: float = 24
    # 上傳後多久內的圖片不清除（避免刪掉剛上傳、問卷還沒儲存的圖片）
    upload_cleanup_grace_hours: float = 24

    # 網站標題：顯示在首頁、瀏覽器分頁、後台登入頁。留空則依前台語言顯示預設名稱（问卷系统 / 問卷系統 / Survey）
    site_title: str = ""

    # API 文件（/api/docs Swagger UI、/api/openapi.json）。預設關閉，避免對外洩漏 API 結構；開發時再設 true
    api_docs_enabled: bool = False

    cors_origins: str = ""

    # 前端建置檔目錄；設定後由 FastAPI 直接提供前台/後台頁面（Docker 單一容器部署用）
    static_dir: str | None = None

    @model_validator(mode="after")
    def _build_database_url(self):
        if not self.database_url:
            if self.db_host:
                self.database_url = (
                    f"mysql+pymysql://{quote_plus(self.db_user)}:{quote_plus(self.db_password)}"
                    f"@{self.db_host}:{self.db_port}/{quote_plus(self.db_name)}?charset=utf8mb4"
                )
            else:
                self.database_url = "sqlite:///./survey.db"
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
