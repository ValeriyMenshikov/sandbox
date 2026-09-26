from pydantic import BaseModel, ConfigDict, Field


class Registration(BaseModel):
    login: str
    email: str
    password: str


class User(BaseModel):
    # `validation_alias`/`serialization_alias` (not the single `alias=`) deliberately: mypy
    # natively understands pydantic v2 models via PEP 681 `dataclass_transform` and always uses
    # `Field(alias=...)` as *the* constructor parameter name it type-checks against -- it has no
    # notion of `populate_by_name=True` making the plain snake_case name valid too. Every already-
    # merged construction call site in `service.py` (e.g. `User(user_id=..., ...)`) would then
    # fail `mypy`'s `[call-arg]` check ("did you mean userId?") even though it runs fine.
    # Splitting the alias into validation/serialization keeps `user_id` as the one name mypy's
    # synthesized `__init__` stub sees, while `populate_by_name=True` still makes the wire's
    # `userId` spelling acceptable on input and used on output.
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
