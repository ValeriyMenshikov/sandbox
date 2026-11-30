from pydantic import BaseModel, ConfigDict, Field


class Registration(BaseModel):
    login: str
    email: str
    password: str


class User(BaseModel):
    # Not `alias=`: mypy would then accept only `User(userId=...)`
    model_config = ConfigDict(populate_by_name=True)
    user_id: str = Field(validation_alias="userId", serialization_alias="userId")
    login: str
    email: str
    activated: bool


class UserEnvelope(BaseModel):
    resource: User
    metadata: dict | None = None


class LoginCredentials(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    login: str
    password: str
    remember_me: bool = Field(False, validation_alias="rememberMe", serialization_alias="rememberMe")


class UserDetails(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    user_id: str = Field(validation_alias="userId", serialization_alias="userId")
    login: str
    email: str
    activated: bool


class ResetPasswordRequest(BaseModel):
    login: str
    email: str


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    login: str
    token: str | None = None
    old_password: str | None = Field(default=None, validation_alias="oldPassword", serialization_alias="oldPassword")
    new_password: str = Field(validation_alias="newPassword", serialization_alias="newPassword")


class ChangeEmailRequest(BaseModel):
    login: str
    password: str
    email: str
