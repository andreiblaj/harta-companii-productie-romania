#!/usr/bin/env python
from __future__ import annotations

import argparse
from pathlib import Path

from production_ro.analytics import run_analytics
from production_ro.config import PROCESSED_DIR, ensure_directories


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute road proximity, industrial clusters, and corridor summaries.")
    parser.add_argument("--companies", type=Path, default=PROCESSED_DIR / "companies_clean.csv")
    parser.add_argument("--roads", type=Path, default=PROCESSED_DIR / "romania_roads.geojson")
    parser.add_argument("--output", type=Path, default=PROCESSED_DIR / "companies.geojson")
    args = parser.parse_args()

    ensure_directories()
    gdf = run_analytics(args.companies, args.roads, args.output)
    print(f"Saved {len(gdf)} companies with analytics to {args.output}")


if __name__ == "__main__":
    main()
