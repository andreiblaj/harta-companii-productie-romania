#!/usr/bin/env python
from __future__ import annotations

from production_ro.secondary_locations import extract_secondary_locations, filter_secondary_for_companies


def main() -> None:
    all_locations = extract_secondary_locations()
    matched = filter_secondary_for_companies()
    print(f"Saved {len(all_locations)} ANAF secondary locations to data/processed/anaf_secondary_locations.csv")
    print(f"Saved {len(matched)} locations for current companies to data/processed/companies_secondary_locations.csv")


if __name__ == "__main__":
    main()
