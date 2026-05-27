#!/usr/bin/env python
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from production_ro.config import PROCESSED_DIR, ensure_directories, load_settings
from production_ro.geocoding import geocode_companies


def main() -> None:
    parser = argparse.ArgumentParser(description="Geocode company addresses incrementally.")
    parser.add_argument("--input", type=Path, default=PROCESSED_DIR / "companies_termene_top.csv")
    parser.add_argument("--output", type=Path, default=PROCESSED_DIR / "companies_clean.csv")
    parser.add_argument(
        "--mode",
        choices=["full", "locality"],
        default="full",
        help="full tries address-level geocoding; locality reuses cached precise hits and otherwise geocodes locality only.",
    )
    args = parser.parse_args()

    ensure_directories()
    companies = pd.read_csv(args.input)
    result = geocode_companies(companies, load_settings(), output_csv=args.output, mode=args.mode)
    print(f"Saved {len(result)} geocoded companies to {args.output}")


if __name__ == "__main__":
    main()
