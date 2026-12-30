from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    store_path: Path = Path("data/store.json")
    session_ttl_seconds: int = Field(default=120, gt=0)
    ai_mode: Literal["local", "remote", "solar"] = "local"
    ai_timeout_seconds: float = Field(default=8, gt=0, le=8)
    ai_base_url: str = ""
    ai_model: str = ""
    ai_api_key: SecretStr = SecretStr("")
    upstage_api_key: SecretStr = SecretStr("")
    upstage_reasoning_effort: Literal["none", "low"] = "none"
