from __future__ import annotations

from pathlib import Path
import json
from typing import Any

import geopandas as gpd
import pandas as pd


def read_table(path: Path) -> pd.DataFrame:
    if path.suffix.lower() in {".geojson", ".json"}:
        try:
            return gpd.read_file(path)
        except Exception:
            return pd.read_json(path)
    return pd.read_csv(path)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_incremental_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
