from pydantic_settings import BaseSettings

# Defaults are the docker-compose service names; outside compose set the hosts in the environment


class Settings(BaseSettings):
    HTTP_MAILHOG: str = "http://mailhog:8025/"
    DISABLE_LOG: bool = True
    DB_HOST: str = "postgres"
    DB_PORT: int = 5432
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "QAZWSX_EDC_2026"
    DB_DRIVER: str = "postgresql+asyncpg"
    DB_NAME: str = "dm3.5"
    CACHE_HOST: str = "cache"
    CACHE_PORT: int = 6379
    CACHE_DB: int = 0
    CH_HOST: str = "clickhouse"
    CH_PORT: int = 8123
    CH_DB: str = "sandbox"
    CH_USER: str = ""
    CH_PASSWORD: str = ""
    MAIL_FROM: str = '"DM.am" <info@dm.am>'
    SMTP_HOST: str = "mailhog"
    SMTP_PORT: int = 1025
    SMTP_PASSWORD: str = ""
    KAFKA_URL: str = "kafka:19092"
    KAFKA_REGISTER_TOPIC: str = "register-events"
    KAFKA_REGISTER_TOPIC_ERROR: str = "register-events-errors"

    MONGO_HOST: str = "mongo"
    MONGO_PORT: int = 27017
    MONGO_DB: str = "sandbox"

    RABBIT_HOST: str = "rabbitmq"
    RABBIT_PORT: int = 5672
    RABBIT_USER: str = "guest"
    RABBIT_PASSWORD: str = "guest"

    OPENSEARCH_HOST: str = "opensearch"
    OPENSEARCH_PORT: int = 9200

    WEB_URL: str = "http://localhost:5050/"

    # Auth-token key; dev-only default, set FERNET_KEY (`Fernet.generate_key()`) on a real deployment
    FERNET_KEY: str = "K2qx1GBaM6LfYXfbiu1OmwWqVYRuvEMEhfXek8wNIvY="

    @property
    def db_url(self) -> str:
        return f"{self.DB_DRIVER}://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    @property
    def ch_url(self) -> str:
        return f"http://{self.CH_HOST}:{self.CH_PORT}/"

    @property
    def mongo_url(self) -> str:
        return f"mongodb://{self.MONGO_HOST}:{self.MONGO_PORT}/"

    @property
    def rabbit_url(self) -> str:
        return f"amqp://{self.RABBIT_USER}:{self.RABBIT_PASSWORD}@{self.RABBIT_HOST}:{self.RABBIT_PORT}/"
