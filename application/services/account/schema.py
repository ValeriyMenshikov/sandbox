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
