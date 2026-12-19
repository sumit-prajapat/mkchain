from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    environment: str = "development"
    debug: bool = False
    api_version: str = "v1"

    # Database
    database_url: str = "postgresql://mkchain:mkchain123@localhost:5432/mkchain"

    # CORS
    frontend_url: str = "http://localhost:3000"

    # Auth (Supabase JWT HS256)
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    require_auth: bool = True  # ENFORCE AUTH BY DEFAULT

    # Blockchain APIs
    etherscan_api_key: str = ""
    blockcypher_token: str = ""
    groq_api_key: str = ""

    # Security
    rate_limit_requests_per_minute: int = 60
    rate_limit_window_seconds: int = 60
    
    # Authentication & Security
    totp_encryption_key: str = ""  # Fernet encryption key for TOTP secrets

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug_mode(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"release", "production", "prod"}:
                return False
            if normalized in {"development", "dev"}:
                return True
        return value

    @property
    def cors_origins(self) -> list[str]:
        origins = ["http://localhost:5173", "http://localhost:3000"]
        if self.frontend_url and self.frontend_url not in origins:
            origins.append(self.frontend_url)
        return origins

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
