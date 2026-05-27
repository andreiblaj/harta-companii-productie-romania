#!/usr/bin/env python
from __future__ import annotations

import argparse

from production_ro.pipeline import run_full_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the complete Romanian industrial geospatial pipeline.")
    parser.add_argument("--top-n", type=int, default=1000)
    parser.add_argument("--skip-termene", action="store_true")
    parser.add_argument("--skip-geocoding", action="store_true")
    parser.add_argument("--skip-osm", action="store_true")
    parser.add_argument("--stop-after-candidates", type=int, default=None)
    args = parser.parse_args()

    run_full_pipeline(
        top_n=args.top_n,
        skip_termene=args.skip_termene,
        skip_geocoding=args.skip_geocoding,
        skip_osm=args.skip_osm,
        stop_after_candidates=args.stop_after_candidates,
    )


if __name__ == "__main__":
    main()
