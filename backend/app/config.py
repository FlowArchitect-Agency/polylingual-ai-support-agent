from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration kept entirely outside source control."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "staging", "production"] = "development"
    provider_mode: Literal["mock", "anthropic", "nvidia"] = "mock"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-20250514"
    nvidia_api_key: str | None = None
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "z-ai/glm-5.2"
    nvidia_enable_thinking: bool = False
    nvidia_max_tokens: int = 280
    nvidia_request_timeout_seconds: int = 35
    database_url: str = "postgresql+asyncpg://polylingual:polylingual@localhost:5432/polylingual"
    database_host: str | None = None
    database_port: int = 5432
    database_name: str = "polylingual"
    database_user: str = "polylingual"
    database_password: str | None = None
    frontend_origin: str = "http://localhost:3000"
    cloudfront_origin_secret: str | None = None
    public_demo_mode: bool = False
    public_demo_rate_limit: int = 12
    auto_resolution_threshold: float = 0.78
    vector_dimensions: int = 384
    langsmith_tracing: bool = True
    langsmith_api_key: str | None = None
    langsmith_project: str = "polylingual-support-agent"
    slack_signing_secret: str = "change-me"
    zendesk_webhook_secret: str = "change-me"
    email_webhook_secret: str = "change-me"
    slack_webhook_url: str | None = None
    zendesk_subdomain: str | None = None
    zendesk_email: str | None = None
    zendesk_api_token: str | None = None
    input_token_cost_usd: float = 0.000003
    output_token_cost_usd: float = 0.000015

    @property
    def uses_live_model(self) -> bool:
        return (
            self.provider_mode == "anthropic" and bool(self.anthropic_api_key)
        ) or (
            self.provider_mode == "nvidia" and bool(self.nvidia_api_key)
        )

    @property
    def effective_token_costs(self) -> tuple[float, float]:
        """Keep cost telemetry truthful for NVIDIA's free prototype endpoint."""
        if self.provider_mode == "nvidia":
            return 0.0, 0.0
        return self.input_token_cost_usd, self.output_token_cost_usd

    @property
    def resolved_database_url(self) -> str:
        if self.database_host and self.database_password:
            return (
                f"postgresql+asyncpg://{self.database_user}:{self.database_password}@"
                f"{self.database_host}:{self.database_port}/{self.database_name}"
            )
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
