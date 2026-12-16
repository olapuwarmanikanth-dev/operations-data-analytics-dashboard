from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # Pipeline writes with this account (owner of the schemas).
    database_url: str = ""
    # The API reads with this account; point it at a SELECT-only role in real deployments.
    # Falls back to DATABASE_URL so a single-user local setup still works.
    reader_database_url: str = ""
    test_database_url: str = ""

    data_dir: Path = BACKEND_DIR.parent / "data"
    # The dashboard shows a stale-data warning when the last successful run is older than this.
    stale_after_hours: float = 24.0
    # Built frontend served by the API in the single-container setup (optional).
    web_dist_dir: Path | None = None
    cors_origins: list[str] = ["http://localhost:5173"]

    @property
    def api_database_url(self) -> str:
        return self.reader_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
