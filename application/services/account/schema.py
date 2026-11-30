from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from application.services.dm.models import Envelope
from application.services.dm.users import User, UserDetails

UserEnvelope = Envelope[User]
UserDetailsEnvelope = Envelope[UserDetails]

# Request bodies take nulls like dm's DTOs: a missing field is reported by validation as "Empty"


class Registration(BaseModel):
    login: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None


class LoginCredentials(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    login: Optional[str] = None
    password: Optional[str] = None
    remember_me: bool = Field(False, validation_alias="rememberMe", serialization_alias="rememberMe")


class ResetPasswordRequest(BaseModel):
    login: Optional[str] = None
    email: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    login: Optional[str] = None
    token: Optional[str] = None
    old_password: Optional[str] = Field(default=None, validation_alias="oldPassword", serialization_alias="oldPassword")
    new_password: Optional[str] = Field(default=None, validation_alias="newPassword", serialization_alias="newPassword")


class ChangeEmailRequest(BaseModel):
    login: Optional[str] = None
    password: Optional[str] = None
    email: Optional[str] = None
