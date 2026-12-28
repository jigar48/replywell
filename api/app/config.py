from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    environment: Literal["development", "production"] = "development"
    database_url: str = "postgresql+psycopg://replywell:replywell@localhost:5432/replywell"

    # "claude" drafts with the Claude API. "rules" is an offline keyword matcher; it uses no AI.
    agent: Literal["claude", "rules"] = "rules"
    claude_model: str = "claude-opus-5-6"
    claude_effort: Literal["low", "medium", "high"] = "medium"
    # USD per million tokens, used only for cost estimates.
    price_input: float = 4.0
    price_output: float = 20.0
    price_cache_write: float = 5.0
    price_cache_read: float = 0.2

    # The shop's currency. AED gives the demo shop Dubai prices and limits; amounts stay in the smallest unit (fils).
    currency: Literal["USD", "AED"] = "USD"

    # Shows the "Demo" tag, lets the seeder run and turns on the "Try an email" form.
    demo_mode: bool = False

    session_hours: int = 10
    cookie_secure: bool = True

    # Shared key for the system that forwards customer emails in.
    integration_api_key: str = ""

    job_max_attempts: int = 4
    job_lease_seconds: int = 900

    @model_validator(mode="after")
    def check(self):
        if self.integration_api_key and len(self.integration_api_key) < 24:
            raise ValueError("INTEGRATION_API_KEY must be at least 24 characters")
        if self.environment == "production" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
