from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import json
import time
from typing import Any

import pandas as pd
import requests
import requests_cache
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential
from tqdm import tqdm

from .caen import caen_label, is_manufacturing_caen
from .config import CACHE_DIR, RAW_DIR, Settings


class TermeneRateLimitError(RuntimeError):
    pass


class TermeneClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        expire_after = settings.termene_cache_expire_days * 24 * 3600
        self.session = requests_cache.CachedSession(
            cache_name=str(CACHE_DIR / "termene_http_cache"),
            backend="sqlite",
            expire_after=expire_after,
            allowable_methods=("GET",),
        )
        self._last_request_at = 0.0

    def _auth_kwargs(self) -> dict[str, Any]:
        mode = self.settings.termene_auth_mode
        if mode == "basic" and self.settings.termene_username and self.settings.termene_password:
            return {"auth": (self.settings.termene_username, self.settings.termene_password)}
        if mode == "bearer" and self.settings.termene_api_key:
            return {"headers": {"Authorization": f"Bearer {self.settings.termene_api_key}"}}
        if mode == "query_key" and self.settings.termene_api_key:
            return {}
        return {}

    def _apply_auth_params(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.settings.termene_auth_mode == "query_key" and self.settings.termene_api_key:
            return {**params, "api_key": self.settings.termene_api_key}
        return params

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        wait_for = self.settings.termene_rate_limit_seconds - elapsed
        if wait_for > 0:
            time.sleep(wait_for)
        self._last_request_at = time.monotonic()

    @retry(
        retry=retry_if_exception_type((requests.RequestException, TermeneRateLimitError)),
        wait=wait_exponential(multiplier=2, min=2, max=60),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def get(self, params: dict[str, Any]) -> Any:
        self._throttle()
        request_params = self._apply_auth_params(params)
        response = self.session.get(
            self.settings.termene_base_url,
            params=request_params,
            timeout=60,
            **self._auth_kwargs(),
        )
        if response.status_code == 429:
            reset = response.headers.get("X-RateLimit-Reset")
            if reset and reset.isdigit():
                sleep_for = max(1, int(reset) - int(time.time()))
                time.sleep(min(sleep_for, 300))
            raise TermeneRateLimitError("Termene API rate limit reached")
        response.raise_for_status()
        return response.json()

    @retry(
        retry=retry_if_exception_type((requests.RequestException, TermeneRateLimitError)),
        wait=wait_exponential(multiplier=2, min=2, max=60),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def post_v2(self, cui: int | str) -> dict[str, Any]:
        if not self.settings.termene_username or not self.settings.termene_password:
            raise ValueError("Termene V2 requires TERMENE_USERNAME and TERMENE_PASSWORD")
        if not self.settings.termene_api_key:
            raise ValueError("Termene V2 requires TERMENE_API_KEY as schemaKey")
        self._throttle()
        response = self.session.post(
            self.settings.termene_v2_url,
            json={"cui": int(str(cui).replace("RO", "").strip()), "schemaKey": self.settings.termene_api_key},
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            auth=(self.settings.termene_username, self.settings.termene_password),
            timeout=60,
        )
        if response.status_code == 429:
            reset = response.headers.get("X-RateLimit-Reset")
            if reset and reset.isdigit():
                sleep_for = max(1, int(reset) - int(time.time()))
                time.sleep(min(sleep_for, 300))
            raise TermeneRateLimitError("Termene API rate limit reached")
        response.raise_for_status()
        payload = response.json()
        return payload if isinstance(payload, dict) else {}

    def search_by_caen(self, caen_code: int | str) -> list[dict[str, Any]]:
        payload = self.get({"cod_caen": caen_code})
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for value in payload.values():
                if isinstance(value, list):
                    return value
        return []

    def company_by_cui(self, cui: int | str, refresh_status: bool = False) -> dict[str, Any]:
        if self.settings.termene_api_key:
            return self.post_v2(cui)
        params = {"cui": cui}
        if refresh_status:
            params["tip"] = 1
        payload = self.get(params)
        return payload if isinstance(payload, dict) else {}

    def search_supported(self) -> bool:
        return not self.settings.termene_api_key


def _latest_numeric(value: Any) -> tuple[int | None, float | None]:
    if isinstance(value, dict) and value:
        candidates: list[tuple[int, float]] = []
        for year, raw in value.items():
            try:
                candidates.append((int(year), float(raw)))
            except (TypeError, ValueError):
                continue
        if candidates:
            year, number = sorted(candidates)[-1]
            return year, number
    try:
        return None, float(value)
    except (TypeError, ValueError):
        return None, None


def normalize_search_record(record: dict[str, Any]) -> dict[str, Any]:
    turnover_year, turnover = _latest_numeric(
        record.get("cifra_afaceri") or record.get("cifra_de_afaceri_neta")
    )
    employees_year, employees = _latest_numeric(
        record.get("numar_de_angajati") or record.get("numar_mediu_angajati")
    )
    caen = record.get("cod_caen")
    return {
        "name": record.get("nume"),
        "cui": str(record.get("cui", "")).strip(),
        "caen": str(caen).strip() if caen is not None else None,
        "industry": caen_label(caen),
        "turnover": turnover,
        "turnover_year": turnover_year,
        "employees": employees,
        "employees_year": employees_year,
        "address": record.get("adresa") or record.get("adresa_anaf"),
        "locality": record.get("localitate"),
        "county": record.get("judet"),
        "website": record.get("website") or record.get("web"),
        "source": "termene_search",
    }


def extract_work_points(details: dict[str, Any]) -> list[dict[str, Any]]:
    points = details.get("Puncte de lucru") or details.get("puncte_de_lucru") or {}
    if isinstance(points, dict):
        values = points.get("puncte_lucru") or []
    elif isinstance(points, list):
        values = points
    else:
        values = []
    return [point for point in values if isinstance(point, dict)]


def normalize_v2_details(details: dict[str, Any]) -> dict[str, Any]:
    firma = details.get("firma") or details.get("dateGenerale") or {}
    if not isinstance(firma, dict):
        firma = {}
    financiare = details.get("financiare") or details.get("bilanturi") or details.get("bilant") or {}
    if isinstance(financiare, list) and financiare:
        financiare = sorted(financiare, key=lambda item: str(item.get("an", "")))[-1]
    if not isinstance(financiare, dict):
        financiare = {}
    caen_value = (
        firma.get("cod_caen")
        or firma.get("caen")
        or firma.get("codCaen")
        or financiare.get("cod_caen")
    )
    turnover_year, turnover = _latest_numeric(
        financiare.get("cifra_de_afaceri_neta")
        or financiare.get("cifraAfaceri")
        or financiare.get("cifra_afaceri")
        or firma.get("cifra_de_afaceri_neta")
    )
    employees_year, employees = _latest_numeric(
        financiare.get("numar_mediu_angajati")
        or financiare.get("numarAngajati")
        or firma.get("numar_angajati")
    )
    address = (
        firma.get("adresa")
        or firma.get("adresa_sediu_social")
        or firma.get("adresaSediuSocial")
        or firma.get("sediu")
    )
    return {
        "name": firma.get("nume") or firma.get("nume_recom") or firma.get("denumire"),
        "cui": str(firma.get("cui") or details.get("cui") or "").strip(),
        "caen": str(caen_value).strip() if caen_value is not None else None,
        "industry": caen_label(caen_value),
        "turnover": turnover,
        "turnover_year": turnover_year,
        "employees": employees,
        "employees_year": employees_year,
        "address": address,
        "registered_address": address,
        "production_location_address": None,
        "locality": firma.get("localitate") or firma.get("oras"),
        "county": firma.get("judet"),
        "website": firma.get("website") or firma.get("web"),
        "work_points_count": len(extract_work_points(details)),
        "source": "termene_v2",
    }


def enrich_record_from_details(record: dict[str, Any], details: dict[str, Any]) -> dict[str, Any]:
    if "firma" in details or "dateGenerale" in details:
        normalized = normalize_v2_details(details)
        return {**record, **{key: value for key, value in normalized.items() if value not in [None, ""]}}

    general = details.get("Date Generale") or details.get("date_generale") or {}
    balance = details.get("Bilanturi") or details.get("bilanturi") or {}
    if isinstance(balance, list) and balance:
        balance = sorted(balance, key=lambda item: str(item.get("an", "")))[-1]
    if not isinstance(general, dict):
        general = {}
    if not isinstance(balance, dict):
        balance = {}

    work_points = extract_work_points(details)
    production_location_address = None
    for point in work_points:
        address = " ".join(
            str(point.get(key, "")).strip() for key in ["adresa", "adresa2"] if point.get(key)
        ).strip()
        label = " ".join(
            str(point.get(key, "")).lower()
            for key in ["denumire_fc", "denumire_actfc", "adresa", "adresa2"]
        )
        if address and any(token in label for token in ["fabrica", "productie", "depozit", "punct de lucru"]):
            production_location_address = address
            break

    turnover_year, turnover = _latest_numeric(
        balance.get("cifra_de_afaceri_neta") or general.get("cifra_de_afaceri_neta")
    )
    employees_year, employees = _latest_numeric(
        balance.get("numar_mediu_angajati") or general.get("numar_de_angajati")
    )

    enriched = {**record}
    enriched.update(
        {
            "name": general.get("nume") or record.get("name"),
            "caen": str(general.get("cod_caen") or balance.get("cod_caen") or record.get("caen") or "").strip(),
            "address": production_location_address or general.get("adresa_anaf") or general.get("adresa") or record.get("address"),
            "registered_address": general.get("adresa_anaf") or general.get("adresa"),
            "production_location_address": production_location_address,
            "locality": general.get("localitate") or record.get("locality"),
            "county": general.get("judet") or record.get("county"),
            "website": general.get("website") or general.get("web") or record.get("website"),
            "work_points_count": len(work_points),
            "source": "termene_details",
        }
    )
    if turnover is not None:
        enriched["turnover"] = turnover
        enriched["turnover_year"] = turnover_year
    if employees is not None:
        enriched["employees"] = employees
        enriched["employees_year"] = employees_year
    enriched["industry"] = caen_label(enriched.get("caen"))
    return enriched


def fetch_top_manufacturing_companies(
    client: TermeneClient,
    caen_codes: list[int] | None = None,
    top_n: int = 1000,
    enrich_details: bool = True,
    stop_after_candidates: int | None = None,
    checkpoint_path: Path = RAW_DIR / "termene_manufacturing_companies.jsonl",
) -> pd.DataFrame:
    if not client.search_supported():
        raise RuntimeError(
            "Termene V2 supports CUI lookups only. Provide a CUI seed file and use "
            "scripts/fetch_termene_by_cui.py, or use credentials for the legacy search endpoint."
        )
    caen_codes = caen_codes or list(range(1000, 3400))
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    seen_cui: set[str] = set()
    if checkpoint_path.exists():
        with checkpoint_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                cui = str(record.get("cui", "")).strip()
                if cui:
                    seen_cui.add(cui)
                    records.append(record)

    with checkpoint_path.open("a", encoding="utf-8") as handle:
        for caen in tqdm(caen_codes, desc="Termene CAEN search"):
            for raw in client.search_by_caen(caen):
                record = normalize_search_record(raw)
                cui = record.get("cui")
                if not cui or cui in seen_cui or not is_manufacturing_caen(record.get("caen")):
                    continue
                if enrich_details:
                    try:
                        details = client.company_by_cui(cui)
                        record = enrich_record_from_details(record, details)
                    except Exception as exc:
                        record["details_error"] = str(exc)
                seen_cui.add(cui)
                records.append(record)
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
                if stop_after_candidates and len(records) >= stop_after_candidates:
                    frame = pd.DataFrame(records)
                    frame = frame.drop_duplicates(subset=["cui"])
                    frame = frame[frame["caen"].map(is_manufacturing_caen)]
                    return frame.sort_values("turnover", ascending=False, na_position="last").head(top_n)

    frame = pd.DataFrame(records)
    if frame.empty:
        return frame
    frame = frame.drop_duplicates(subset=["cui"])
    frame = frame[frame["caen"].map(is_manufacturing_caen)]
    frame = frame.sort_values("turnover", ascending=False, na_position="last").head(top_n)
    frame.attrs["settings"] = asdict(client.settings)
    return frame
