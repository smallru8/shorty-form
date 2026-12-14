from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_serializer

from .logic import OPERATORS, QUESTION_TYPES

Operator = Literal[OPERATORS]  # type: ignore[valid-type]
QuestionType = Literal[QUESTION_TYPES]  # type: ignore[valid-type]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=64)
    operator: Operator
    value: Any = None
    # 方格題：指定比較哪一列的答案（見 logic.py）
    row: str | None = Field(default=None, max_length=5000)

    @model_serializer(mode="wrap")
    def _drop_empty_row(self, handler):
        data = handler(self)
        if data.get("row") is None:
            data.pop("row", None)
        return data


class ConditionGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    logic: Literal["and", "or"] = "and"
    conditions: list[Union[Rule, ConditionGroup]] = Field(default_factory=list)


class QuestionIn(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    type: QuestionType
    title: str = Field(max_length=5000)
    description: str = ""
    required: bool = False
    options: list[str] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)
    visible_if: ConditionGroup | None = None


class SectionIn(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    title: str = Field(default="", max_length=255)
    description: str = ""
    visible_if: ConditionGroup | None = None
    questions: list[QuestionIn] = Field(default_factory=list)


class SurveyIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str = ""
    status: Literal["draft", "published", "closed"] = "draft"
    start_at: datetime | None = None
    end_at: datetime | None = None
    require_account: bool = False
    require_login: bool = False
    response_policy: Literal["multiple", "once", "overwrite"] = "multiple"
    submit_message: str = ""
    sections: list[SectionIn] = Field(default_factory=list)


class StatusIn(BaseModel):
    status: Literal["draft", "published", "closed"]


class LoginIn(BaseModel):
    username: str
    password: str


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


Role = Literal["viewer", "editor", "admin"]
Username = Annotated[str, Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.@-]+$")]
Password = Annotated[str, Field(min_length=8, max_length=128)]


class LoginTotpIn(BaseModel):
    ticket: str
    code: str = Field(max_length=16)


class TotpCodeIn(BaseModel):
    code: str = Field(max_length=16)


class TotpDisableIn(BaseModel):
    password: str
    code: str = Field(max_length=16)


class UserCreateIn(BaseModel):
    username: Username
    password: Password
    role: Role = "viewer"


class UserUpdateIn(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


class UserPasswordIn(BaseModel):
    password: Password


class SubmissionIn(BaseModel):
    answers: dict[str, Any] = Field(default_factory=dict)
    others: dict[str, Any] = Field(default_factory=dict)
