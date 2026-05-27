#!/usr/bin/env python
from __future__ import annotations

import argparse

from production_ro.analytics import run_analytics
from production_ro.config import PROCESSED_DIR, ensure_directories, load_settings
from production_ro.data_gov import build_financial_top, enrich_with_onrc
from production_ro.geocoding import geocode_companies
from production_ro.map_generation import generate_map
from production_ro.osm import extract_roads


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the open-data pipeline from data.gov.ro.")
    parser.add_argument("--top-n", type=int, default=100)
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--skip-osm", action="store_true")
    args = parser.parse_args()

    ensure_directories()
    top = build_financial_top(top_n=args.top_n, year=args.year)
    enriched = enrich_with_onrc(top)
    geocode_companies(enriched, load_settings(), output_csv=PROCESSED_DIR / "companies_clean.csv")

    roads_path = PROCESSED_DIR / "romania_roads.geojson"
    if not args.skip_osm or not roads_path.exists():
        extract_roads(roads_path)

    run_analytics(PROCESSED_DIR / "companies_clean.csv", roads_path, PROCESSED_DIR / "companies.geojson")
    generate_map()
    print("Open-data pipeline complete.")


if __name__ == "__main__":
    main()
