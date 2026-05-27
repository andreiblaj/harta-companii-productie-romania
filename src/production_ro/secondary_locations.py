from __future__ import annotations

from pathlib import Path
import re

import fitz
import pandas as pd
import requests
from tqdm import tqdm

from .config import RAW_DIR, PROCESSED_DIR


SECONDARY_PDFS = {
    "anaf_large_2024": "https://static.anaf.ro/static/10/Anaf/legislatie/SediiSecundareMariContribuabili1iulie2024.pdf",
    "anaf_medium_2024": "https://static.anaf.ro/static/10/Anaf/legislatie/SediiSecundareContribuabiliMijlocii1iulie2024.pdf",
}

COUNTIES = {
    "ALBA",
    "ARAD",
    "ARGEŞ",
    "ARGES",
    "BACĂU",
    "BACAU",
    "BIHOR",
    "BISTRIŢA-NĂSĂUD",
    "BISTRITA-NASAUD",
    "BOTOŞANI",
    "BOTOSANI",
    "BRAŞOV",
    "BRASOV",
    "BRĂILA",
    "BRAILA",
    "BUZĂU",
    "BUZAU",
    "CARAŞ-SEVERIN",
    "CARAS-SEVERIN",
    "CĂLĂRAŞI",
    "CALARASI",
    "CLUJ",
    "CONSTANŢA",
    "CONSTANTA",
    "COVASNA",
    "DÂMBOVIŢA",
    "DAMBOVITA",
    "DOLJ",
    "GALAŢI",
    "GALATI",
    "GIURGIU",
    "GORJ",
    "HARGHITA",
    "HUNEDOARA",
    "IALOMIŢA",
    "IALOMITA",
    "IAŞI",
    "IASI",
    "ILFOV",
    "MARAMUREŞ",
    "MARAMURES",
    "MEHEDINŢI",
    "MEHEDINTI",
    "MUREŞ",
    "MURES",
    "NEAMŢ",
    "NEAMT",
    "OLT",
    "PRAHOVA",
    "SATU MARE",
    "SĂLAJ",
    "SALAJ",
    "SIBIU",
    "SUCEAVA",
    "TELEORMAN",
    "TIMIŞ",
    "TIMIS",
    "TULCEA",
    "VASLUI",
    "VÂLCEA",
    "VALCEA",
    "VRANCEA",
    "MUNICIPIUL BUCUREŞTI",
    "MUNICIPIUL BUCURESTI",
}


def download_secondary_pdfs(force: bool = False) -> dict[str, Path]:
    paths = {}
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for source, url in SECONDARY_PDFS.items():
        path = RAW_DIR / url.split("/")[-1]
        if force or not path.exists():
            response = requests.get(url, timeout=120)
            response.raise_for_status()
            path.write_bytes(response.content)
        paths[source] = path
    return paths


def extract_secondary_locations(output_path: Path = PROCESSED_DIR / "anaf_secondary_locations.csv") -> pd.DataFrame:
    records = []
    for source, path in download_secondary_pdfs().items():
        records.extend(_parse_pdf(path, source))
    frame = pd.DataFrame(records)
    if not frame.empty:
        frame = frame.drop_duplicates(subset=["secondary_cui", "parent_cui", "secondary_name"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)
    return frame


def filter_secondary_for_companies(
    companies_csv: Path = PROCESSED_DIR / "companies_termene_top.csv",
    secondary_csv: Path = PROCESSED_DIR / "anaf_secondary_locations.csv",
    output_path: Path = PROCESSED_DIR / "companies_secondary_locations.csv",
) -> pd.DataFrame:
    if not secondary_csv.exists():
        extract_secondary_locations(secondary_csv)
    companies = pd.read_csv(companies_csv, dtype={"cui": "string"})
    secondary = pd.read_csv(secondary_csv, dtype={"parent_cui": "string", "secondary_cui": "string"})
    companies["cui_norm"] = companies["cui"].astype(str).str.replace("RO", "", regex=False).str.strip()
    secondary["parent_cui_norm"] = secondary["parent_cui"].astype(str).str.replace("RO", "", regex=False).str.strip()
    result = secondary.merge(
        companies[["cui_norm", "name", "caen", "turnover", "employees"]],
        left_on="parent_cui_norm",
        right_on="cui_norm",
        how="inner",
    )
    result = result.rename(columns={"name": "parent_name_top100"})
    result = result.drop(columns=["cui_norm"], errors="ignore")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_path, index=False)
    return result


def _parse_pdf(path: Path, source: str) -> list[dict]:
    doc = fitz.open(path)
    records = []
    for page in tqdm(doc, desc=f"Parsing {path.name}"):
        lines = [_clean_line(line) for line in page.get_text("text").splitlines()]
        lines = [line for line in lines if line and not _is_header(line)]
        i = 0
        while i < len(lines) - 4:
            if not _is_int(lines[i]) or not _is_int(lines[i + 1]):
                i += 1
                continue
            row_number = int(lines[i])
            secondary_cui = lines[i + 1]
            j = i + 2
            secondary_name_parts = []
            while j < len(lines) and _normalize_county(lines[j]) not in COUNTIES:
                secondary_name_parts.append(lines[j])
                j += 1
            if j >= len(lines) - 1:
                i += 1
                continue
            county = lines[j]
            parent_cui = lines[j + 1]
            if not _is_int(parent_cui):
                i += 1
                continue
            k = j + 2
            parent_name_parts = []
            while k < len(lines):
                if _is_int(lines[k]) and k + 1 < len(lines) and _is_int(lines[k + 1]):
                    break
                parent_name_parts.append(lines[k])
                k += 1
            records.append(
                {
                    "source": source,
                    "row_number": row_number,
                    "secondary_cui": secondary_cui,
                    "secondary_name": " ".join(secondary_name_parts).strip(),
                    "secondary_county": county,
                    "parent_cui": parent_cui,
                    "parent_name": " ".join(parent_name_parts).strip(),
                    "inferred_location": _infer_location(" ".join(secondary_name_parts)),
                    "location_confidence": "county_only" if not _infer_location(" ".join(secondary_name_parts)) else "name_inferred",
                }
            )
            i = k
    return records


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def _is_header(line: str) -> bool:
    lowered = line.lower()
    return any(
        token in lowered
        for token in [
            "numar curent",
            "cod unic de",
            "înregistrare",
            "inregistrare",
            "denumire sediu",
            "județ sediu",
            "judet sediu",
            "fiscala al sediului",
            "central",
        ]
    )


def _is_int(value: str) -> bool:
    return bool(re.fullmatch(r"\d+", str(value).strip()))


def _normalize_county(value: str) -> str:
    return _clean_line(value).upper()


def _infer_location(name: str) -> str | None:
    text = _clean_line(name)
    patterns = [
        r"PUNCT DE LUCRU(?: STABIL)?\s+(.+)$",
        r"PCT\.?LUCRU\s+(.+)$",
        r"SUCURSALA\s+(.+)$",
        r"AGEN[ŢT]IA\s+(.+)$",
        r"ENTITATE F[ĂA]R[ĂA] PERSONALITATE JURIDIC[ĂA]\s+(.+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            location = match.group(1)
            location = re.sub(r"\b(PUNCT DE LUCRU|SEDIU SECUNDAR)\b", "", location, flags=re.IGNORECASE)
            return _clean_line(location).strip(" -") or None
    return None
