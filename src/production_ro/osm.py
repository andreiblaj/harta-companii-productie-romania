from __future__ import annotations

from pathlib import Path
import json
import time

import geopandas as gpd
import osmnx as ox
import pandas as pd
import requests
from shapely.geometry import LineString
from tqdm import tqdm

from .config import CACHE_DIR, PROCESSED_DIR

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


def extract_roads(output_path: Path = PROCESSED_DIR / "romania_roads.geojson") -> gpd.GeoDataFrame:
    cache_path = CACHE_DIR / "osm_major_roads_rows.json"
    rows_by_osmid = _load_rows_cache(cache_path)
    if not rows_by_osmid:
        for index, bbox in enumerate(tqdm(_romania_bboxes(step=2.0), desc="Overpass road bboxes")):
            query = _bbox_query(bbox)
            response = _overpass_get(query, endpoint_index=index)
            payload = response.json()
            for element in payload.get("elements", []):
                row = _element_to_row(element)
                if row is not None:
                    rows_by_osmid[row["osmid"]] = row
            _save_rows_cache(cache_path, rows_by_osmid)
            time.sleep(2.0)
    rows = list(rows_by_osmid.values())
    roads = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
    roads = _clip_to_romania(roads)
    roads["road_class"] = roads["highway"].map(_road_class)
    roads["is_express_candidate"] = roads.apply(_is_express_candidate, axis=1)
    roads = roads[
        [
            col
            for col in [
                "osmid",
                "name",
                "ref",
                "highway",
                "road_class",
                "maxspeed",
                "lanes",
                "oneway",
                "is_express_candidate",
                "geometry",
            ]
            if col in roads.columns
        ]
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    roads.to_file(output_path, driver="GeoJSON")
    return roads


def _clip_to_romania(roads: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    boundary = ox.geocode_to_gdf("Romania").to_crs(roads.crs)
    clipped = gpd.clip(roads, boundary[["geometry"]])
    return clipped.reset_index(drop=True)


def _load_rows_cache(path: Path) -> dict[int, dict]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = {}
    for osmid, row in raw.items():
        row["geometry"] = LineString(row["coordinates"])
        row.pop("coordinates", None)
        rows[int(osmid)] = row
    return rows


def _save_rows_cache(path: Path, rows: dict[int, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serializable = {}
    for osmid, row in rows.items():
        item = {key: value for key, value in row.items() if key != "geometry"}
        item["coordinates"] = list(row["geometry"].coords)
        serializable[str(osmid)] = item
    path.write_text(json.dumps(serializable, ensure_ascii=False), encoding="utf-8")


def _romania_bboxes(step: float = 1.5) -> list[tuple[float, float, float, float]]:
    south, west, north, east = 43.5, 20.0, 48.5, 30.5
    boxes = []
    lat = south
    while lat < north:
        lon = west
        while lon < east:
            boxes.append((lat, lon, min(lat + step, north), min(lon + step, east)))
            lon += step
        lat += step
    return boxes


def _bbox_query(bbox: tuple[float, float, float, float]) -> str:
    south, west, north, east = bbox
    return (
        f'[out:json][timeout:60];'
        f'way["highway"~"^(motorway|trunk)$"]({south},{west},{north},{east});'
        "out geom tags;"
    )


def _overpass_get(query: str, endpoint_index: int) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(5):
        endpoint = OVERPASS_ENDPOINTS[(endpoint_index + attempt) % len(OVERPASS_ENDPOINTS)]
        try:
            response = requests.get(
                endpoint,
                params={"data": query},
                headers={"User-Agent": "production-ro-geospatial-analysis"},
                timeout=45,
            )
            if response.status_code == 429:
                time.sleep(10 + attempt * 10)
                continue
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_error = exc
            time.sleep(5 + attempt * 5)
    if last_error:
        raise last_error
    raise RuntimeError("Overpass request failed")


def _element_to_row(element: dict) -> dict | None:
    geometry = element.get("geometry") or []
    if len(geometry) < 2:
        return None
    tags = element.get("tags") or {}
    line = LineString([(point["lon"], point["lat"]) for point in geometry])
    return {
        "osmid": element.get("id"),
        "name": tags.get("name"),
        "ref": tags.get("ref"),
        "highway": tags.get("highway"),
        "maxspeed": tags.get("maxspeed"),
        "lanes": tags.get("lanes"),
        "oneway": tags.get("oneway"),
        "geometry": line,
    }


def _first(value):
    if isinstance(value, list) and value:
        return value[0]
    return value


def _is_target_highway(value) -> bool:
    if isinstance(value, list):
        return any(item in {"motorway", "trunk"} for item in value)
    return value in {"motorway", "trunk"}


def _road_class(value) -> str:
    value = _first(value)
    if value == "motorway":
        return "motorway"
    if value == "trunk":
        return "trunk / express candidate"
    return str(value)


def _is_express_candidate(row: pd.Series) -> bool:
    refs = row.get("ref")
    names = row.get("name")
    text = " ".join(str(_first(item)) for item in [refs, names] if item is not None).upper()
    return "DX" in text or "DRUM EXPRES" in text or _first(row.get("highway")) == "trunk"
