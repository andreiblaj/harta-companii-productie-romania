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
    termene_base_url: str
    termene_v2_url: str
    termene_username: str | None
    termene_password: str | None
    termene_api_key: str | None
    termene_auth_mode: str
    termene_rate_limit_seconds: float
    termene_cache_expire_days: int
    nominatim_user_agent: str
    nominatim_rate_limit_seconds: float


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    return Settings(
        termene_base_url=os.getenv(
            "TERMENE_BASE_URL", "https://termene.ro/api/dateFirmaSumar.php"
        ),
        termene_v2_url=os.getenv("TERMENE_V2_URL", "https://api.termene.ro/v2"),
        termene_username=os.getenv("TERMENE_USERNAME") or None,
        termene_password=os.getenv("TERMENE_PASSWORD") or None,
        termene_api_key=os.getenv("TERMENE_API_KEY") or None,
        termene_auth_mode=os.getenv("TERMENE_AUTH_MODE", "basic").lower(),
        termene_rate_limit_seconds=float(os.getenv("TERMENE_RATE_LIMIT_SECONDS", "1.2")),
        termene_cache_expire_days=int(os.getenv("TERMENE_CACHE_EXPIRE_DAYS", "30")),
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
