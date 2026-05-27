from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN

from .config import PROCESSED_DIR, OUTPUT_DIR


WGS84 = "EPSG:4326"
METRIC_CRS = "EPSG:3844"  # Stereo 70 / Romania, meters.


def companies_to_gdf(companies: pd.DataFrame) -> gpd.GeoDataFrame:
    valid = companies.dropna(subset=["latitude", "longitude"]).copy()
    if "coordinate_valid" in valid.columns:
        valid = valid[valid["coordinate_valid"] == True]  # noqa: E712
    return gpd.GeoDataFrame(
        valid,
        geometry=gpd.points_from_xy(valid["longitude"], valid["latitude"]),
        crs=WGS84,
    )


def add_road_proximity(
    companies_gdf: gpd.GeoDataFrame,
    roads_gdf: gpd.GeoDataFrame,
) -> gpd.GeoDataFrame:
    companies_metric = companies_gdf.to_crs(METRIC_CRS)
    roads_metric = roads_gdf.to_crs(METRIC_CRS).rename(
        columns={"name": "road_name", "ref": "road_ref"}
    )
    road_union = roads_metric.geometry.union_all()
    result = companies_metric.copy()
    result["distance_to_major_road_m"] = result.geometry.distance(road_union)
    nearest = gpd.sjoin_nearest(
        result,
        roads_metric[["road_class", "road_name", "road_ref", "geometry"]],
        how="left",
        distance_col="nearest_join_distance_m",
    )
    nearest = nearest.drop(columns=["index_right"], errors="ignore")
    if "cui" in nearest.columns:
        nearest = nearest.sort_values("nearest_join_distance_m").drop_duplicates(subset=["cui"], keep="first")
    nearest = nearest.to_crs(WGS84)
    return nearest


def add_industrial_clusters(
    companies_gdf: gpd.GeoDataFrame,
    eps_km: float = 25.0,
    min_samples: int = 5,
) -> gpd.GeoDataFrame:
    metric = companies_gdf.to_crs(METRIC_CRS).copy()
    coords = np.column_stack([metric.geometry.x, metric.geometry.y])
    if len(coords) == 0:
        companies_gdf["cluster_id"] = pd.Series(dtype=int)
        return companies_gdf
    labels = DBSCAN(eps=eps_km * 1000, min_samples=min_samples).fit_predict(coords)
    result = companies_gdf.copy()
    result["cluster_id"] = labels
    return result


def corridor_summary(companies_gdf: gpd.GeoDataFrame, output_csv: Path = OUTPUT_DIR / "reports" / "corridor_summary.csv") -> pd.DataFrame:
    frame = companies_gdf.copy()
    corridor_col = "road_ref" if "road_ref" in frame.columns else "ref"
    if corridor_col not in frame.columns:
        frame[corridor_col] = "Unknown"
    summary = (
        frame.assign(corridor=frame[corridor_col].fillna("Unknown").astype(str))
        .groupby("corridor", dropna=False)
        .agg(
            companies=("cui", "count"),
            turnover_total=("turnover", "sum"),
            employees_total=("employees", "sum"),
            avg_distance_to_road_m=("distance_to_major_road_m", "mean"),
        )
        .sort_values(["turnover_total", "companies"], ascending=False)
        .reset_index()
    )
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(output_csv, index=False)
    return summary


def run_analytics(
    companies_csv: Path = PROCESSED_DIR / "companies_clean.csv",
    roads_geojson: Path = PROCESSED_DIR / "romania_roads.geojson",
    companies_geojson: Path = PROCESSED_DIR / "companies.geojson",
) -> gpd.GeoDataFrame:
    companies = pd.read_csv(companies_csv)
    roads = gpd.read_file(roads_geojson)
    gdf = companies_to_gdf(companies)
    gdf = add_road_proximity(gdf, roads)
    gdf = add_industrial_clusters(gdf)
    companies_geojson.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(companies_geojson, driver="GeoJSON")
    corridor_summary(gdf)
    return gdf
