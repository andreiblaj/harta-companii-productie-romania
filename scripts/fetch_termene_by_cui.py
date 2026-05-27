#!/usr/bin/env python
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from production_ro.caen import is_manufacturing_caen
from production_ro.config import PROCESSED_DIR, ensure_directories, load_settings
from production_ro.termene_api import TermeneClient, normalize_v2_details


CANONICAL_COLUMNS = [
    "name",
    "cui",
    "caen",
    "industry",
    "turnover",
    "turnover_year",
    "employees",
    "employees_year",
    "address",
    "registered_address",
    "production_location_address",
    "locality",
    "county",
    "website",
    "work_points_count",
    "source",
]


SEED_COLUMN_ALIASES = {
    "nume companie": "name",
    "nume": "name",
    "companie": "name",
    "cifra de afaceri": "turnover",
    "cifra_afaceri": "turnover",
    "ca": "turnover",
    "numar angajati": "employees",
    "angajati": "employees",
    "adresa": "address",
    "localitate": "locality",
    "judet": "county",
}


def normalize_seed_columns(seed: pd.DataFrame) -> pd.DataFrame:
    renamed = {}
    for column in seed.columns:
        normalized = column.strip().lower().replace("_", " ")
        renamed[column] = SEED_COLUMN_ALIASES.get(normalized, column.strip())
    result = seed.rename(columns=renamed)
    if "cui" not in result.columns:
        raise ValueError("Input CSV must contain a `cui` column")
    result["cui"] = result["cui"].astype(str).str.replace("RO", "", regex=False).str.strip()
    return result


def merge_seed_and_termene(seed_row: pd.Series, termene_record: dict) -> dict:
    seed_record = {key: value for key, value in seed_row.to_dict().items() if pd.notna(value)}
    merged = {**termene_record}
    for key, value in seed_record.items():
        if key in CANONICAL_COLUMNS and (merged.get(key) in [None, ""] or pd.isna(merged.get(key))):
            merged[key] = value
    if seed_record:
        merged["source"] = "seed+termene_v2" if termene_record else "seed"
    return merged


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Termene V2 details for a seed list of CUIs.")
    parser.add_argument("--input", type=Path, required=True, help="CSV with a `cui` column.")
    parser.add_argument("--output", type=Path, default=PROCESSED_DIR / "companies_termene_top.csv")
    parser.add_argument("--top-n", type=int, default=1000)
    parser.add_argument("--all", action="store_true", help="Do not filter to manufacturing CAEN section C.")
    args = parser.parse_args()

    ensure_directories()
    seed = normalize_seed_columns(pd.read_csv(args.input))
    if seed["cui"].dropna().astype(str).str.strip().eq("").all() or seed["cui"].dropna().empty:
        raise SystemExit(f"No CUI values found in {args.input}. Fill the seed CSV before running.")
    client = TermeneClient(load_settings())
    records = []
    for _, seed_row in tqdm(seed.dropna(subset=["cui"]).drop_duplicates(subset=["cui"]).iterrows(), total=seed["cui"].nunique(), desc="Termene V2 CUI"):
        cui = seed_row["cui"]
        details = client.company_by_cui(cui)
        record = merge_seed_and_termene(seed_row, normalize_v2_details(details))
        if not args.all and not is_manufacturing_caen(record.get("caen")):
            continue
        records.append(record)
    frame = pd.DataFrame(records)
    if not frame.empty:
        for column in CANONICAL_COLUMNS:
            if column not in frame.columns:
                frame[column] = None
        frame = frame[[column for column in CANONICAL_COLUMNS if column in frame.columns]]
        frame = frame.sort_values("turnover", ascending=False, na_position="last").head(args.top_n)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output, index=False)
    print(f"Saved {len(frame)} companies to {args.output}")


if __name__ == "__main__":
    main()
