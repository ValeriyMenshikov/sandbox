import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

# CREATE USER is a PostgreSQL utility statement: it cannot take bind parameters (see
# AdminRepository.create_readonly_user), so username/password end up interpolated as SQL string
# literals. Reject the characters that would let a value escape that literal instead of relying
# solely on the ''-doubling escape in the repository layer.
_SQL_LITERAL_BREAKOUT_CHARS = ("'", '"', "\\")


class CreateReadOnlyUserRequest(BaseModel):
    """Запрос на создание пользователя PostgreSQL с правами только на чтение."""

    username: str = Field(..., description="Имя пользователя PostgreSQL")
    password: str = Field(..., description="Пароль пользователя PostgreSQL")
    expiration_days: Optional[int] = Field(30, description="Срок действия прав в днях")

    @field_validator("username", "password")
    @classmethod
    def _reject_sql_literal_breakout_chars(cls, value: str) -> str:
        if any(char in value for char in _SQL_LITERAL_BREAKOUT_CHARS):
            raise ValueError("must not contain a single quote, double quote, or backslash")
        return value


class CreateReadOnlyUserResponse(BaseModel):
    """Ответ на запрос создания пользователя PostgreSQL с правами только на чтение."""

    username: str
    expiration_date: datetime
    message: str


class ExtendUserAccessRequest(BaseModel):
    """Запрос на продление доступа пользователя PostgreSQL."""

    days_to_extend: int = Field(..., description="Количество дней, на которое нужно продлить доступ")


class ExtendUserAccessResponse(BaseModel):
    """Ответ на запрос продления доступа пользователя PostgreSQL."""

    username: str
    new_expiration_date: datetime
    days_extended: int
    message: str


class UserExpirationResponse(BaseModel):
    """Ответ на запрос информации о дате истечения прав пользователя PostgreSQL."""

    username: str
    expiration_date: datetime
    days_left: int


class RevokeUserAccessResponse(BaseModel):
    """Ответ на запрос отзыва доступа пользователя PostgreSQL."""

    username: str
    message: str


class UpsertForumModeratorRequest(BaseModel):
    forum_moderator_id: uuid.UUID = Field(..., description="ForumModeratorId")
    forum_id: uuid.UUID = Field(..., description="ForumId")
    user_id: uuid.UUID = Field(..., description="UserId")


class UpsertForumModeratorResponse(BaseModel):
    forum_moderator_id: uuid.UUID
    forum_id: uuid.UUID
    user_id: uuid.UUID
    message: str


class GetForumModeratorResponse(BaseModel):
    forum_moderator_id: uuid.UUID
    forum_id: uuid.UUID
    user_id: uuid.UUID
