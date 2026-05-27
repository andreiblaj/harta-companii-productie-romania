from __future__ import annotations

from pathlib import Path
import json
import re
import time

import pandas as pd
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter
from tqdm import tqdm

from .config import CACHE_DIR, PROCESSED_DIR, Settings


def build_geocode_query(row: pd.Series) -> str:
    address = first_present(row.get("production_location_address"), row.get("address"))
    pieces = [
        address,
        row.get("locality"),
        row.get("county"),
        "Romania",
    ]
    return ", ".join(str(piece).strip() for piece in pieces if pd.notna(piece) and str(piece).strip())


def build_geocode_queries(row: pd.Series) -> list[str]:
    address = first_present(row.get("production_location_address"), row.get("address"))
    locality = clean_place(row.get("locality"))
    county = clean_place(row.get("county"))
    simple_address = clean_address(address)
    street_address = clean_street_address(address)
    name = row.get("name") if pd.notna(row.get("name")) and str(row.get("name")).strip() else None
    queries = [
        ", ".join(part for part in [street_address, locality, county, "Romania"] if part),
        ", ".join(part for part in [simple_address, locality, county, "Romania"] if part),
        build_geocode_query(row),
        ", ".join(part for part in [name, street_address, locality, county, "Romania"] if part),
        ", ".join(part for part in [name, simple_address, locality, county, "Romania"] if part),
        ", ".join(part for part in [name, locality, county, "Romania"] if part),
        ", ".join(part for part in [locality, county, "Romania"] if part),
    ]
    deduped = []
    for query in queries:
        query = re.sub(r"\s+", " ", str(query)).strip(" ,")
        if query and query not in deduped:
            deduped.append(query)
    return deduped


def first_present(*values) -> str | None:
    for value in values:
        if pd.notna(value) and str(value).strip():
            return str(value).strip()
    return None


def clean_place(value) -> str | None:
    if pd.isna(value):
        return None
    text = str(value)
    replacements = {
        r"\bMunicipiul\b": "",
        r"\bMun\.": "",
        r"\bOraş\b": "",
        r"\bOras\b": "",
        r"\bLoc\.?": "",
        r"\bSat\b": "",
        r"\bComuna\b": "",
        r"\bCom\.?": "",
        r"\bSectorul\b": "",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" ,")
    parts = []
    for part in text.split(","):
        part = re.sub(r"\s+", " ", part).strip()
        if part and part.lower() not in {existing.lower() for existing in parts}:
            parts.append(part)
    text = ", ".join(parts)
    return text or None


def clean_address(value) -> str | None:
    if pd.isna(value):
        return None
    text = str(value)
    text = re.sub(r",?\s*(România|Romania)\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(Municipiul|Oraş|Oras|Loc\.?|Sat|Comuna|Com\.?)\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(Et|Etaj|Bl|Sc|Ap|Camera|Birou|Modul)\.?\s*[^,]+,?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(Clădirea|Cladirea|corp administrativ)\b[^,]*,?", "", text, flags=re.IGNORECASE)
    replacements = {
        r"\bStr\.?\s+": "Strada ",
        r"\bB-dul\.?\s+": "Bulevardul ",
        r"\bBd\.?\s+": "Bulevardul ",
        r"\bŞos\.?\s+": "Soseaua ",
        r"\bSos\.?\s+": "Soseaua ",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    text = re.sub(r"\s*,\s*(\d+[A-Za-z]?)\b", r" \1", text)
    text = re.sub(r"\s*,\s*", ", ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,")
    return text or None


def clean_street_address(value) -> str | None:
    if pd.isna(value):
        return None
    parts = [part.strip() for part in str(value).split(",") if part.strip()]
    street_parts = []
    admin_pattern = re.compile(
        r"\b(Municipiul|Oraş|Oras|Loc\.?|Sat|Comuna|Com\.?|Jude[tț]ul|România|Romania|Bucureşti Sectorul)\b",
        flags=re.IGNORECASE,
    )
    detail_pattern = re.compile(r"\b(Et|Etaj|Bl|Sc|Ap|Camera|Birou|Modul)\.?\b", flags=re.IGNORECASE)
    for part in parts:
        if admin_pattern.search(part) or detail_pattern.search(part):
            break
        street_parts.append(part)
    if not street_parts:
        return clean_address(value)
    return clean_address(", ".join(street_parts))


def geocode_score(raw: dict | None) -> tuple[int, str]:
    if not raw:
        return 0, "not_found"
    value = str(raw.get("addresstype") or raw.get("type") or "").lower()
    if value in {"house", "building", "commercial", "industrial", "factory", "works", "office", "amenity"}:
        return 100, "address"
    if value in {"road", "tertiary", "secondary", "primary", "residential", "unclassified"}:
        return 80, "road"
    if value in {"neighbourhood", "suburb", "quarter", "industrial_area"}:
        return 60, "area"
    if value in {"city", "town", "village", "municipality"}:
        return 40, "locality"
    if value in {"tourism", "place"}:
        return 35, value
    if value in {"county", "state"}:
        return 20, "county"
    return 50, value or "unknown"


def load_geocode_cache(path: Path = CACHE_DIR / "geocode_cache.json") -> dict[str, dict]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_geocode_cache(cache: dict[str, dict], path: Path = CACHE_DIR / "geocode_cache.json") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def geocode_companies(
    companies: pd.DataFrame,
    settings: Settings,
    cache_path: Path = CACHE_DIR / "geocode_cache.json",
    output_csv: Path = PROCESSED_DIR / "companies_clean.csv",
    mode: str = "full",
) -> pd.DataFrame:
    cache = load_geocode_cache(cache_path)
    geolocator = Nominatim(user_agent=settings.nominatim_user_agent)
    geocode = RateLimiter(
        geolocator.geocode,
        min_delay_seconds=settings.nominatim_rate_limit_seconds,
        max_retries=2,
        swallow_exceptions=True,
    )

    rows = []
    for _, row in tqdm(companies.iterrows(), total=len(companies), desc="Geocoding"):
        item = row.to_dict()
        best_cached = {"latitude": None, "longitude": None, "raw": None}
        best_query = None
        best_score = -1
        best_quality = "not_found"
        queries = build_geocode_queries(row)
        if mode == "locality":
            cached_queries = [query for query in queries if query in cache]
            network_queries = queries[-1:] if queries else []
            query_plan = cached_queries + [query for query in network_queries if query not in cached_queries]
        else:
            query_plan = queries
        for query in query_plan:
            cached = cache.get(query)
            if cached is None:
                location = geocode(query, country_codes="ro", addressdetails=True, timeout=30)
                if location:
                    cached = {
                        "latitude": location.latitude,
                        "longitude": location.longitude,
                        "raw": location.raw,
                        "geocoded_at": int(time.time()),
                    }
                else:
                    cached = {"latitude": None, "longitude": None, "raw": None, "geocoded_at": int(time.time())}
                cache[query] = cached
                save_geocode_cache(cache, cache_path)
            if cached.get("latitude") is not None and cached.get("longitude") is not None:
                score, quality = geocode_score(cached.get("raw"))
                if score > best_score:
                    best_cached = cached
                    best_query = query
                    best_score = score
                    best_quality = quality
                if score >= 80:
                    break
        if mode == "locality" and best_cached.get("latitude") is None:
            for query in queries[-1:]:
                cached = cache.get(query)
                if cached is None:
                    location = geocode(query, country_codes="ro", addressdetails=True, timeout=30)
                    if location:
                        cached = {
                            "latitude": location.latitude,
                            "longitude": location.longitude,
                            "raw": location.raw,
                            "geocoded_at": int(time.time()),
                        }
                    else:
                        cached = {"latitude": None, "longitude": None, "raw": None, "geocoded_at": int(time.time())}
                    cache[query] = cached
                    save_geocode_cache(cache, cache_path)
                if cached.get("latitude") is not None and cached.get("longitude") is not None:
                    score, quality = geocode_score(cached.get("raw"))
                    best_cached = cached
                    best_query = query
                    best_score = score
                    best_quality = quality
                    break
        item["geocode_query"] = best_query
        item["geocode_quality"] = best_quality
        item["latitude"] = best_cached.get("latitude")
        item["longitude"] = best_cached.get("longitude")
        item["geocode_raw"] = json.dumps(best_cached.get("raw"), ensure_ascii=False)
        rows.append(item)

    result = pd.DataFrame(rows)
    result = validate_romania_coordinates(result)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_csv, index=False)
    return result


def validate_romania_coordinates(companies: pd.DataFrame) -> pd.DataFrame:
    result = companies.copy()
    lat_ok = result["latitude"].between(43.5, 48.5, inclusive="both")
    lon_ok = result["longitude"].between(20.0, 30.5, inclusive="both")
    result["coordinate_valid"] = lat_ok & lon_ok
    return result
