from pydantic import Field
from pydantic_settings import BaseSettings


class DependenciesSettings(BaseSettings):
    connect_timeout: int = Field(default=30, validation_alias="CONNECT_TIMEOUT_SECONDS")
