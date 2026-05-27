#!/usr/bin/env python
from __future__ import annotations

from production_ro.config import load_settings
from production_ro.termene_api import TermeneClient, normalize_v2_details


REQUIRED_FIELDS = ["name", "cui", "caen", "turnover", "employees", "address", "locality", "county"]


def main() -> None:
    client = TermeneClient(load_settings())
    sample_cuis = [160796, 1590082, 2357007, 14837428, 11201891]
    print("Testing Termene V2 schema without exposing credentials.")
    for cui in sample_cuis:
        details = client.company_by_cui(cui)
        record = normalize_v2_details(details)
        present = [field for field in REQUIRED_FIELDS if record.get(field) not in [None, ""]]
        missing = [field for field in REQUIRED_FIELDS if field not in present]
        print(f"CUI {cui}: present={present} missing={missing} top_level_keys={sorted(details.keys())}")
        if isinstance(details.get("firma"), dict):
            print(f"  firma_keys={sorted(details['firma'].keys())}")


if __name__ == "__main__":
    main()
