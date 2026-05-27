#!/usr/bin/env python
from __future__ import annotations

import argparse
from pathlib import Path

from production_ro.config import PROCESSED_DIR, ensure_directories
from production_ro.osm import extract_roads


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract Romanian motorway and trunk/express-candidate roads from OSM.")
    parser.add_argument("--output", type=Path, default=PROCESSED_DIR / "romania_roads.geojson")
    args = parser.parse_args()

    ensure_directories()
    roads = extract_roads(args.output)
    print(f"Saved {len(roads)} road segments to {args.output}")


if __name__ == "__main__":
    main()
