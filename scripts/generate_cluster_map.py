#!/usr/bin/env python
from __future__ import annotations

import argparse
from pathlib import Path

from production_ro.config import OUTPUT_DIR, PROCESSED_DIR, ensure_directories
from production_ro.map_generation import generate_cluster_map


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the clustered industrial map.")
    parser.add_argument("--companies", type=Path, default=PROCESSED_DIR / "companies.geojson")
    parser.add_argument("--roads", type=Path, default=PROCESSED_DIR / "romania_roads.geojson")
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_DIR / "maps" / "romania_industrial_cluster_map.html",
    )
    args = parser.parse_args()

    ensure_directories()
    generate_cluster_map(args.companies, args.roads, args.output)
    print(f"Saved cluster map to {args.output}")


if __name__ == "__main__":
    main()
