#!/usr/bin/env python
from __future__ import annotations

import argparse

from production_ro.pipeline import run_full_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the complete open-data Romanian industrial geospatial pipeline.")
    parser.add_argument("--top-n", type=int, default=100)
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--skip-geocoding", action="store_true")
    parser.add_argument("--skip-osm", action="store_true")
    args = parser.parse_args()

    run_full_pipeline(
        top_n=args.top_n,
        year=args.year,
        skip_geocoding=args.skip_geocoding,
        skip_osm=args.skip_osm,
    )


if __name__ == "__main__":
    main()
