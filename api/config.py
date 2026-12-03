from __future__ import annotations

import os
from urllib.parse import urlparse

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _resolve_mongodb_uri() -> str:
    for key in ("MONGODB_URI", "MONGODB_URL", "DATABASE_URL"):
        value = os.getenv(key, "").strip()
        if value.startswith(("mongodb://", "mongodb+srv://")):
            return value
    return "mongodb://localhost:27017"


def _resolve_mongodb_db_name() -> str:
    for key in ("MONGODB_DB_NAME", "DATABASE_NAME"):
        value = os.getenv(key, "").strip()
        if value:
            return value

    parsed_path = urlparse(_resolve_mongodb_uri()).path.lstrip("/").strip()
    if parsed_path:
        return parsed_path.split("/", maxsplit=1)[0]

    return "hoyo_codes"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    mongodb_uri: str = Field(default_factory=_resolve_mongodb_uri)
    mongodb_db_name: str = Field(default_factory=_resolve_mongodb_db_name)

    proxy_url: str | None = None
    host: str = "127.0.0.1"
    port: int = 1078
    api_token: str | None = None

    alert_webhook: str | None = Field(alias="DISCORD_WEBHOOK_URL", default=None)

    gi_new_code_webhook: str | None = None
    hsr_new_code_webhook: str | None = None
    zzz_new_code_webhook: str | None = None
    hyg_new_code_webhook: str | None = None


load_dotenv()
settings = Settings()
