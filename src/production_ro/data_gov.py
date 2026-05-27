from __future__ import annotations

from pathlib import Path
import re

import pandas as pd
import requests
from tqdm import tqdm

from .caen import caen_label, is_manufacturing_caen
from .config import RAW_DIR, PROCESSED_DIR


DATA_GOV_API = "https://data.gov.ro/api/3/action"
FINANCIAL_PACKAGE_2024 = "situatii_financiare_2024"
ONRC_PACKAGE_2026 = "firme-06-05-2026"


def package_show(package_id: str) -> dict:
    response = requests.get(f"{DATA_GOV_API}/package_show", params={"id": package_id}, timeout=60)
    response.raise_for_status()
    return response.json()["result"]


def resource_url(package_id: str, name_contains: str, extension: str | None = None) -> str:
    package = package_show(package_id)
    candidates = []
    for resource in package.get("resources", []):
        name = (resource.get("name") or "").lower()
        url = resource.get("url") or ""
        if name_contains.lower() in name and (extension is None or url.lower().endswith(extension.lower())):
            candidates.append(url)
    if not candidates:
        raise RuntimeError(f"No resource found in {package_id} matching {name_contains}")
    return candidates[0]


def download_file(url: str, path: Path, force: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not force:
        return path
    with requests.get(url, stream=True, timeout=120) as response:
        response.raise_for_status()
        total = int(response.headers.get("content-length") or 0)
        with path.open("wb") as handle:
            progress = tqdm(total=total, unit="B", unit_scale=True, desc=f"Downloading {path.name}")
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
                    progress.update(len(chunk))
            progress.close()
    return path


def build_financial_top(
    top_n: int = 100,
    year: int = 2024,
    output_path: Path = PROCESSED_DIR / "companies_financial_top.csv",
) -> pd.DataFrame:
    url = resource_url(FINANCIAL_PACKAGE_2024, f"WEB_BL_BS_SL_AN{year}.txt", ".txt")
    raw_path = download_file(url, RAW_DIR / f"web_bl_bs_sl_an{year}.txt")
    frame = pd.read_csv(raw_path, dtype={"CUI": "string", "CAEN": "string"})
    frame["caen"] = frame["CAEN"].str.zfill(4)
    frame = frame[frame["caen"].map(is_manufacturing_caen)].copy()
    frame["turnover"] = pd.to_numeric(frame["I13"], errors="coerce")
    frame["employees"] = pd.to_numeric(frame["I20"], errors="coerce")
    frame = frame.sort_values("turnover", ascending=False, na_position="last").head(top_n)
    result = pd.DataFrame(
        {
            "cui": frame["CUI"].astype(str).str.replace("RO", "", regex=False).str.strip(),
            "caen": frame["caen"],
            "industry": frame["caen"].map(caen_label),
            "turnover": frame["turnover"],
            "turnover_year": year,
            "employees": frame["employees"],
            "employees_year": year,
            "source": "data.gov.ro:mfinante_2024",
        }
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_path, index=False)
    return result


def enrich_with_onrc(
    companies: pd.DataFrame,
    output_path: Path = PROCESSED_DIR / "companies_termene_top.csv",
) -> pd.DataFrame:
    url = resource_url(ONRC_PACKAGE_2026, "OD_FIRME", ".csv")
    raw_path = download_file(url, RAW_DIR / "od_firme_2026.csv")
    wanted = set(companies["cui"].astype(str).str.replace("RO", "", regex=False).str.strip())
    matches = []
    usecols = [
        "DENUMIRE",
        "CUI",
        "COD_INMATRICULARE",
        "FORMA_JURIDICA",
        "ADR_TARA",
        "ADR_JUDET",
        "ADR_LOCALITATE",
        "ADR_DEN_STRADA",
        "ADR_NR_STRADA",
        "ADR_BLOC",
        "ADR_SCARA",
        "ADR_ETAJ",
        "ADR_APARTAMENT",
        "ADR_COD_POSTAL",
        "ADR_SECTOR",
        "ADR_COMPLETARE",
        "WEB",
    ]
    reader = pd.read_csv(
        raw_path,
        sep="^",
        encoding="utf-8-sig",
        dtype="string",
        usecols=lambda col: col in usecols,
        chunksize=100_000,
        low_memory=False,
    )
    for chunk in tqdm(reader, desc="Scanning ONRC OD_FIRME"):
        chunk["cui_norm"] = chunk["CUI"].astype(str).str.replace("RO", "", regex=False).str.strip()
        hit = chunk[chunk["cui_norm"].isin(wanted)].copy()
        if not hit.empty:
            matches.append(hit)
            found = set(pd.concat(matches)["cui_norm"])
            if wanted.issubset(found):
                break
    if matches:
        onrc = pd.concat(matches, ignore_index=True).drop_duplicates(subset=["cui_norm"])
        onrc = normalize_onrc(onrc)
    else:
        onrc = pd.DataFrame(columns=["cui", "name", "address", "locality", "county", "website"])

    result = companies.merge(onrc, on="cui", how="left")
    result["registered_address"] = result["address"]
    result["production_location_address"] = None
    result["work_points_count"] = None
    result["source"] = result["source"].fillna("data.gov.ro") + "+onrc_2026"
    columns = [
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
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result[columns].to_csv(output_path, index=False)
    return result[columns]


def normalize_onrc(onrc: pd.DataFrame) -> pd.DataFrame:
    result = pd.DataFrame()
    result["cui"] = onrc["cui_norm"].astype(str)
    result["name"] = onrc["DENUMIRE"].map(_clean_text)
    result["county"] = onrc["ADR_JUDET"].map(_clean_text)
    result["locality"] = onrc["ADR_LOCALITATE"].map(_clean_text)
    result["website"] = onrc["WEB"].map(_clean_text)
    result["address"] = onrc.apply(_build_address, axis=1)
    return result


def _clean_text(value) -> str | None:
    if pd.isna(value):
        return None
    text = str(value).strip()
    text = re.sub(r"\s+", " ", text)
    return text or None


def _build_address(row: pd.Series) -> str:
    parts = [
        row.get("ADR_DEN_STRADA"),
        row.get("ADR_NR_STRADA"),
        _prefix("Bl.", row.get("ADR_BLOC")),
        _prefix("Sc.", row.get("ADR_SCARA")),
        _prefix("Et.", row.get("ADR_ETAJ")),
        _prefix("Ap.", row.get("ADR_APARTAMENT")),
        row.get("ADR_COMPLETARE"),
        row.get("ADR_LOCALITATE"),
        row.get("ADR_JUDET"),
        row.get("ADR_TARA"),
    ]
    return ", ".join(part for part in (_clean_text(item) for item in parts) if part)


def _prefix(prefix: str, value) -> str | None:
    value = _clean_text(value)
    return f"{prefix} {value}" if value else None
