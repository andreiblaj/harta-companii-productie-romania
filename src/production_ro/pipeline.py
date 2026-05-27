from __future__ import annotations

from pathlib import Path

import pandas as pd

from .analytics import run_analytics
from .config import PROCESSED_DIR, ensure_directories, load_settings
from .geocoding import geocode_companies
from .map_generation import generate_map
from .osm import extract_roads
from .termene_api import TermeneClient, fetch_top_manufacturing_companies


def run_full_pipeline(
    top_n: int = 1000,
    skip_termene: bool = False,
    skip_geocoding: bool = False,
    skip_osm: bool = False,
    stop_after_candidates: int | None = None,
) -> None:
    ensure_directories()
    settings = load_settings()

    companies_csv = PROCESSED_DIR / "companies_clean.csv"
    if skip_termene and companies_csv.exists():
        companies = pd.read_csv(companies_csv)
    else:
        client = TermeneClient(settings)
        companies = fetch_top_manufacturing_companies(
            client,
            top_n=top_n,
            stop_after_candidates=stop_after_candidates,
        )
        companies.to_csv(PROCESSED_DIR / "companies_termene_top.csv", index=False)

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
