from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
INTERIM_DIR = DATA_DIR / "interim"
PROCESSED_DIR = DATA_DIR / "processed"
CACHE_DIR = DATA_DIR / "cache"
OUTPUT_DIR = PROJECT_ROOT / "outputs"


@dataclass(frozen=True)
class Settings:
    nominatim_user_agent: str
    nominatim_rate_limit_seconds: float


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    return Settings(
        nominatim_user_agent=os.getenv(
            "NOMINATIM_USER_AGENT", "production-ro-geospatial-analysis"
        ),
        nominatim_rate_limit_seconds=float(os.getenv("NOMINATIM_RATE_LIMIT_SECONDS", "1.1")),
    )


def ensure_directories() -> None:
    for path in [
        RAW_DIR,
        INTERIM_DIR,
        PROCESSED_DIR,
        CACHE_DIR,
        OUTPUT_DIR,
        OUTPUT_DIR / "maps",
        OUTPUT_DIR / "reports",
    ]:
        path.mkdir(parents=True, exist_ok=True)
