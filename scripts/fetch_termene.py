#!/usr/bin/env python
from __future__ import annotations

import argparse

from production_ro.config import PROCESSED_DIR, ensure_directories, load_settings
from production_ro.termene_api import TermeneClient, fetch_top_manufacturing_companies


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch top Romanian manufacturing companies from Termene.ro.")
    parser.add_argument("--top-n", type=int, default=1000)
    parser.add_argument("--no-details", action="store_true", help="Skip per-CUI detail calls.")
    parser.add_argument("--caen-from", type=int, default=1000)
    parser.add_argument("--caen-to", type=int, default=3399)
    parser.add_argument("--stop-after-candidates", type=int, default=None)
    args = parser.parse_args()

    ensure_directories()
    client = TermeneClient(load_settings())
    caen_codes = list(range(args.caen_from, args.caen_to + 1))
    frame = fetch_top_manufacturing_companies(
        client,
        caen_codes=caen_codes,
        top_n=args.top_n,
        enrich_details=not args.no_details,
        stop_after_candidates=args.stop_after_candidates,
    )
    out = PROCESSED_DIR / "companies_termene_top.csv"
    frame.to_csv(out, index=False)
    print(f"Saved {len(frame)} companies to {out}")


if __name__ == "__main__":
    main()
