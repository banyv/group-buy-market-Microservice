from enum import StrEnum

from dotenv import find_dotenv
from pydantic import SecretStr, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=find_dotenv(),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        env_prefix="S_PAY_AGENT_",
    )

    HOST: str = "0.0.0.0"
    PORT: int = 8808
    LOG_LEVEL: LogLevel = LogLevel.INFO
    AUTH_SECRET: SecretStr | None = None

    SERVICE_NAME: str = "S Pay Agent"
    DEFAULT_AGENT: str = "order_ops_agent"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def BASE_URL(self) -> str:
        return f"http://{self.HOST}:{self.PORT}"


settings = Settings()

