#!/usr/bin/env python
from __future__ import annotations

import argparse

from production_ro.config import ensure_directories
from production_ro.data_gov import build_financial_top, enrich_with_onrc


def main() -> None:
    parser = argparse.ArgumentParser(description="Build top manufacturing companies from data.gov.ro.")
    parser.add_argument("--top-n", type=int, default=100)
    parser.add_argument("--year", type=int, default=2024)
    args = parser.parse_args()

    ensure_directories()
    top = build_financial_top(top_n=args.top_n, year=args.year)
    enriched = enrich_with_onrc(top)
    print(f"Saved {len(enriched)} companies to data/processed/companies_termene_top.csv")


if __name__ == "__main__":
    main()
