from datetime import datetime
from enum import StrEnum
from urllib.parse import urlsplit

from dotenv import find_dotenv
from pydantic import Field, SecretStr, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class DiagnosisMode(StrEnum):
    MODEL_DRIVEN = "model_driven"
    SHADOW = "shadow"
    LEGACY = "legacy"


class ModelBackend(StrEnum):
    API = "api"
    FINETUNED = "finetuned"


class OptionalModelBackend(StrEnum):
    API = "api"
    FINETUNED = "finetuned"
    NONE = "none"


class ModelApiStyle(StrEnum):
    AUTO = "auto"
    CHAT_COMPLETIONS = "chat_completions"
    RESPONSES = "responses"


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
    ENVIRONMENT: Environment = Environment.DEVELOPMENT
    AUTH_SECRET: SecretStr | None = None
    UI_FRAME_ANCESTORS: str = "http://127.0.0.1:*,http://localhost:*"

    SERVICE_NAME: str = "S Pay Agent"
    DEFAULT_AGENT: str = "order_ops_agent"

    MALL_MYSQL_HOST: str | None = None
    MALL_MYSQL_PORT: int = 3306
    MALL_MYSQL_USER: str | None = None
    MALL_MYSQL_PASSWORD: SecretStr | None = None
    MALL_MYSQL_DATABASE: str = "s-pay-mall"

    MARKET_MYSQL_HOST: str | None = None
    MARKET_MYSQL_PORT: int = 3306
    MARKET_MYSQL_USER: str | None = None
    MARKET_MYSQL_PASSWORD: SecretStr | None = None
    MARKET_MYSQL_DATABASE: str = "group_buy_market"

    MYSQL_POOL_MIN_SIZE: int = 1
    MYSQL_POOL_MAX_SIZE: int = 5
    MYSQL_CONNECT_TIMEOUT_SECONDS: float = 3.0
    TOOL_TIMEOUT_SECONDS: float = 5.0

    RABBITMQ_MANAGEMENT_URL: str | None = None
    RABBITMQ_MANAGEMENT_USER: str | None = None
    RABBITMQ_MANAGEMENT_PASSWORD: SecretStr | None = None
    RABBITMQ_VHOST: str = "/"
    TEAM_SUCCESS_QUEUE: str = "s_pay_mall_queue_2_topic_team_success"
    TEAM_REFUND_QUEUE: str = "s_pay_mall_queue_2_topic_team_refund"

    GROUP_BUY_HEALTH_URL: str | None = "http://127.0.0.1:8091/actuator/health"
    MALL_HEALTH_URL: str | None = None

    LLM_ENABLED: bool = False
    LLM_BASE_URL: str | None = None
    LLM_API_KEY: SecretStr | None = None
    LLM_MODEL: str | None = None
    LLM_TIMEOUT_SECONDS: float = 30.0
    LLM_MAX_COMPLETION_TOKENS: int = Field(default=1200, ge=128, le=8192)
    LLM_API_STYLE: ModelApiStyle = ModelApiStyle.AUTO
    FINETUNED_LLM_BASE_URL: str | None = None
    FINETUNED_LLM_API_KEY: SecretStr | None = None
    FINETUNED_LLM_MODEL: str | None = None
    FINETUNED_LLM_API_STYLE: ModelApiStyle = ModelApiStyle.AUTO

    DIAGNOSIS_MODE: DiagnosisMode = DiagnosisMode.MODEL_DRIVEN
    MODEL_PRIMARY: ModelBackend = ModelBackend.API
    MODEL_FALLBACK: OptionalModelBackend = OptionalModelBackend.NONE
    MODEL_MAX_RETRIES: int = Field(default=2, ge=1, le=5)
    MODEL_TEMPERATURE: float = Field(default=0.1, ge=0, le=1)
    AGENT_MAX_STEPS: int = Field(default=8, ge=1, le=20)
    AGENT_TOTAL_TIMEOUT_SECONDS: float = Field(default=90.0, ge=5, le=180)
    ORDER_CHAIN_PREFETCH_ENABLED: bool = True
    CONSUME_AUDIT_ENFORCEMENT_STARTED_AT: datetime | None = None

    INTERNAL_TOOL_SECRET: SecretStr | None = None
    INTERNAL_TOOL_BASE_URL: str = "http://127.0.0.1:8808"

    PAYMENT_STUCK_SECONDS: int = 30 * 60
    SETTLEMENT_STUCK_SECONDS: int = 2 * 60
    NOTIFY_STUCK_SECONDS: int = 30 * 60
    USER_ORDER_CANDIDATE_LIMIT: int = 10
    TEAM_ORDER_LIMIT: int = 500

    @computed_field  # type: ignore[prop-decorator]
    @property
    def BASE_URL(self) -> str:
        return f"http://{self.HOST}:{self.PORT}"

    @property
    def mall_mysql_configured(self) -> bool:
        return bool(self.MALL_MYSQL_HOST and self.MALL_MYSQL_USER and self.MALL_MYSQL_PASSWORD)

    @property
    def market_mysql_configured(self) -> bool:
        return bool(
            self.MARKET_MYSQL_HOST and self.MARKET_MYSQL_USER and self.MARKET_MYSQL_PASSWORD
        )

    @property
    def rabbitmq_configured(self) -> bool:
        return bool(
            self.RABBITMQ_MANAGEMENT_URL
            and self.RABBITMQ_MANAGEMENT_USER
            and self.RABBITMQ_MANAGEMENT_PASSWORD
        )

    @property
    def consume_audit_enforcement_configured(self) -> bool:
        return self.CONSUME_AUDIT_ENFORCEMENT_STARTED_AT is not None

    @property
    def llm_configured(self) -> bool:
        return self.api_model_configured

    @property
    def api_model_configured(self) -> bool:
        return bool(
            self.LLM_ENABLED and self.LLM_BASE_URL and self.LLM_API_KEY and self.LLM_MODEL
        )

    @property
    def finetuned_model_configured(self) -> bool:
        return bool(
            self.LLM_ENABLED and self.FINETUNED_LLM_BASE_URL and self.FINETUNED_LLM_MODEL
        )

    def model_configured(self, backend: ModelBackend) -> bool:
        if backend == ModelBackend.API:
            return self.api_model_configured
        return self.finetuned_model_configured

    @property
    def allowed_queues(self) -> set[str]:
        return {self.TEAM_SUCCESS_QUEUE, self.TEAM_REFUND_QUEUE}

    @property
    def service_health_urls(self) -> dict[str, str]:
        values = {
            "group-buy-market": self.GROUP_BUY_HEALTH_URL,
            "s-pay-mall": self.MALL_HEALTH_URL,
        }
        return {name: url for name, url in values.items() if url}

    @property
    def ui_frame_ancestors(self) -> tuple[str, ...]:
        origins: list[str] = ["'self'"]
        for raw_origin in self.UI_FRAME_ANCESTORS.split(","):
            origin = raw_origin.strip().rstrip("/")
            if not origin:
                continue
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
            ):
                raise RuntimeError(
                    "S_PAY_AGENT_UI_FRAME_ANCESTORS must contain comma-separated HTTP origins"
                )
            origins.append(origin)
        return tuple(dict.fromkeys(origins))

    def validate_for_startup(self) -> None:
        if self.ENVIRONMENT == Environment.PRODUCTION and not self.AUTH_SECRET:
            raise RuntimeError("S_PAY_AGENT_AUTH_SECRET is required in production")
        if (
            self.ENVIRONMENT == Environment.PRODUCTION
            and self.DIAGNOSIS_MODE != DiagnosisMode.LEGACY
            and not self.INTERNAL_TOOL_SECRET
        ):
            raise RuntimeError(
                "S_PAY_AGENT_INTERNAL_TOOL_SECRET is required for model-driven production"
            )
        self.ui_frame_ancestors


settings = Settings()
