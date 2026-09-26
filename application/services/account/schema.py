from pydantic import BaseModel


class Registration(BaseModel):
    login: str
    email: str
    password: str


class User(BaseModel):
    user_id: str
    login: str
    email: str
    activated: bool


class UserEnvelope(BaseModel):
    resource: User
    metadata: dict | None = None


class LoginCredentials(BaseModel):
    login: str
    password: str
    remember_me: bool = False


class UserDetails(BaseModel):
    user_id: str
    login: str
    email: str
    activated: bool


class ResetPasswordRequest(BaseModel):
    login: str
    email: str


class ChangePasswordRequest(BaseModel):
    login: str
    token: str | None = None
    old_password: str | None = None
    new_password: str
