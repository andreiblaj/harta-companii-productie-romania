from __future__ import annotations

from pathlib import Path

from .analytics import run_analytics
from .config import PROCESSED_DIR, ensure_directories, load_settings
from .data_gov import build_financial_top, enrich_with_onrc
from .geocoding import geocode_companies
from .map_generation import generate_map
from .osm import extract_roads


def run_full_pipeline(
    top_n: int = 100,
    year: int = 2024,
    skip_geocoding: bool = False,
    skip_osm: bool = False,
) -> None:
    ensure_directories()
    settings = load_settings()

    companies_csv = PROCESSED_DIR / "companies_clean.csv"
    top = build_financial_top(top_n=top_n, year=year)
    companies = enrich_with_onrc(top)

    if not skip_geocoding:
        geocode_companies(companies, settings, output_csv=companies_csv)

    roads_path = PROCESSED_DIR / "romania_roads.geojson"
    if not skip_osm or not roads_path.exists():
        extract_roads(roads_path)

    run_analytics(companies_csv=companies_csv, roads_geojson=roads_path)
    generate_map()


def require_file(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"Missing required file: {path}")
    return path
