from pydantic_settings import BaseSettings

# BASE_HOST = "5.63.153.31"
BASE_HOST = "185.185.143.231"


class Settings(BaseSettings):
    HTTP_API_ACCOUNT: str = f"http://{BASE_HOST}:5051/"
    HTTP_API_LOGIN: str = f"http://{BASE_HOST}:5051/"
    HTTP_API_FORUM: str = f"http://{BASE_HOST}:5051/"
    HTTP_MAILHOG: str = f"http://{BASE_HOST}:5025/"
    DISABLE_LOG: bool = True
    # DB_HOST: str = "postgres"
    DB_HOST: str = BASE_HOST
    DB_PORT: int = 5432
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "QAZWSX_EDC_2026"
    DB_DRIVER: str = "postgresql+asyncpg"
    DB_NAME: str = "dm3.5"
    CACHE_HOST: str = "redis-sandbox"
    # CACHE_HOST: str = "localhost"
    CACHE_PORT: int = 6379
    CACHE_DB: int = 0
    # CH_HOST: str = "localhost"
    # CH_HOST: str = "clickhouse-sandbox"
    CH_HOST: str = BASE_HOST
    CH_PORT: int = 8123
    CH_DB: str = "sandbox"
    CH_USER: str = ""
    CH_PASSWORD: str = ""
    MAIL_FROM: str = '"DM.am" <info@dm.am>'
    SMTP_HOST: str = BASE_HOST
    SMTP_PORT: int = 1025
    SMTP_PASSWORD: str = ""
    KAFKA_URL: str = "kafka:19092"
    # KAFKA_URL: str = f"{BASE_HOST}:9092"
    # KAFKA_URL: str = "localhost:9092"
    KAFKA_REGISTER_TOPIC: str = "register-events"
    KAFKA_REGISTER_TOPIC_ERROR: str = "register-events-errors"

    MONGO_HOST: str = "mongo"
    MONGO_PORT: int = 27017
    MONGO_DB: str = "sandbox"

    RABBIT_HOST: str = "rabbitmq"
    RABBIT_PORT: int = 5672
    RABBIT_USER: str = "guest"
    RABBIT_PASSWORD: str = "guest"

    WEB_URL: str = "http://localhost:5050/"

    # Fernet key for the account auth-token codec. This MUST be a real generated key in any
    # shared/deployed environment (`Fernet.generate_key()`), not this literal placeholder --
    # override via the FERNET_KEY env var. A fixed dev-only default keeps local `docker compose up`
    # working without extra setup; it is NOT a secret worth protecting in this teaching sandbox
    # (no real user data), but it is NOT safe to reuse across separate real deployments either.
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
