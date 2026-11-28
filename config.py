from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator
from typing import Optional
from functools import lru_cache


class Settings(BaseSettings):

    # App info
    app_name: str = "MediAssist API"
    version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False

    # Database
    database_url: str = Field(default="sqlite:///./mediassist.db")

    # Security
    secret_key: str = Field(default="dev-secret-key-change-in-production")
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # CORS
    allowed_origins: str = "http://localhost:3000"

    # Email
    smtp_host: Optional[str] = None
    smtp_port: int = 587
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None

    # AI
    anthropic_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    # Server
    port: int = 8000

    # FIELD VALIDATOR 1: SECRET KEY
    @field_validator("secret_key")
    @classmethod
    def secret_key_must_be_set(cls, v, info):
        environment = info.data.get("environment", "development")

        if environment == "production":
            if v == "dev-secret-key-change-in-production" or len(v) < 32:
                raise ValueError(
                    "SECRET_KEY must be at least 32 characters " "in production!"
                )

        return v

    # FIELD VALIDATOR 2: DATABASE URL
    @field_validator("database_url")
    @classmethod
    def database_url_production_must_be_postgres(cls, v, info):
        environment = info.data.get("environment", "development")

        if environment == "production" and "sqlite" in v.lower():
            raise ValueError(
                "SQLite is not recommended for production! " "Use PostgreSQL."
            )

        return v

    # PROPERTY: CORS ORIGINS
    @property
    def cors_origins(self) -> list:
        return [origin.strip() for origin in self.allowed_origins.split(",")]

    # PROPERTY: PRODUCTION CHECK
    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    # PYDANTIC SETTINGS CONFIGURATION
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()


# Usage:
# from config import get_settings
# settings = get_settings()
