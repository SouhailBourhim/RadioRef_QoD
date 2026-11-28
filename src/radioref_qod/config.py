"""Settings, read from the environment and .env.

The standard libpq variables (PGHOST, PGPORT, ...) are used so that psql, dbt and
Python share one configuration.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    pghost: str = "localhost"
    pgport: int = 5433
    pgdatabase: str = "radioref"
    pguser: str = "radioref"
    pgpassword: str = "radioref"

    radioref_dataset_id: str = "551d4ff3c751df55da0cd89f"
    radioref_data_dir: Path = Path("data")

    @property
    def data_dir(self) -> Path:
        d = self.radioref_data_dir
        return d if d.is_absolute() else PROJECT_ROOT / d


@lru_cache
def get_settings() -> Settings:
    return Settings()
