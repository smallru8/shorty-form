from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, false, true, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .ids import new_uuid7


def utcnow() -> datetime:
    """資料庫一律存 naive UTC。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # admin（管理員，可管理帳號）| editor（可建立/編輯問卷）| viewer（只可讀問卷）
    role: Mapped[str] = mapped_column(String(16), default="viewer", server_default="admin")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # 變更密碼、重置 TOTP、停用帳號時 +1，使既有登入權杖全部失效
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # TOTP 金鑰以 SECRET_KEY 衍生的金鑰加密保存；totp_secret 有值代表已啟用
    totp_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_pending_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_last_counter: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # 防止驗證碼重複使用
    totp_failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 登入時連續輸錯次數
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Survey(Base):
    __tablename__ = "surveys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # 對外識別碼（網址、API）：UUIDv7，避免以連號猜出其他問卷；內部關聯仍用整數 id
    public_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, default=new_uuid7)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    # draft | published | closed
    status: Mapped[str] = mapped_column(String(16), default="draft")
    start_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    end_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    require_account: Mapped[bool] = mapped_column(Boolean, default=False)
    # 僅接受登入帳號填寫：只採用 header（ACCOUNT_HEADER）帶入的帳號，忽略 ?account=
    require_login: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # multiple（可重複填）| once（每帳號一次）| overwrite（重填覆蓋）
    response_policy: Mapped[str] = mapped_column(String(16), default="multiple")
    submit_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    sections: Mapped[list["Section"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", order_by="Section.position"
    )
    responses: Mapped[list["Response"]] = relationship(
        back_populates="survey", cascade="all, delete-orphan", passive_deletes=True
    )


class Section(Base):
    __tablename__ = "sections"
    __table_args__ = (UniqueConstraint("survey_id", "key", name="uq_section_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[int] = mapped_column(Integer, default=0)
    visible_if: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    survey: Mapped[Survey] = relationship(back_populates="sections")
    questions: Mapped[list["Question"]] = relationship(
        back_populates="section", cascade="all, delete-orphan", order_by="Question.position"
    )


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (UniqueConstraint("survey_id", "key", name="uq_question_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"), index=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    type: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    options: Mapped[list] = mapped_column(JSON, default=list)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    visible_if: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    section: Mapped[Section] = relationship(back_populates="questions")


class Response(Base):
    __tablename__ = "responses"
    __table_args__ = (Index("ix_responses_survey_account", "survey_id", "account"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id", ondelete="CASCADE"), index=True)
    account: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    # {question_key: value}，只保存送出當下「可見」題目的答案
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    # {question_key: 「其他」選項的自填文字}
    others: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    survey: Mapped[Survey] = relationship(back_populates="responses")


class JobRun(Base):
    """定期工作的最後執行時間；多個 worker / 容器以原子更新搶到執行權，同一週期只跑一次。"""

    __tablename__ = "job_runs"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
