from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Instellingen, gelezen uit omgevingsvariabelen of het bestand .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8-sig", extra="ignore")

    database_url: str = "sqlite:///./docapp.db"
    secret_key: str = "dev-only-change-me"
    token_minutes: int = 480

    erp_mode: Literal["demo", "odbc"] = "demo"
    erp_odbc_connection: str = ""
    erp_company: str = ""
    erp_schema: str = "PUB"
    erp_adeq_connection: str = ""
    erp_language: str = "N"
    erp_spec_group_type: str = "E-SHOP"
    # Eenheid in ItemUnit die als verpakking op de DoC komt.
    erp_package_unit: str = "VERP"

    # AI voor het lezen van regelgevingen en leveranciers-DoC's (Claude API).
    # De sleutel typt de beheerder zelf in .env op de server.
    anthropic_api_key: str = ""
    ai_model: str = "claude-opus-5-5"
    ai_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"


@lru_cache
def get_settings() -> Settings:
    return Settings()
