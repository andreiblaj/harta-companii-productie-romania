from __future__ import annotations

from datetime import datetime
from pathlib import Path
import json
import math
import unicodedata

import geopandas as gpd
import pandas as pd
import requests

from .config import OUTPUT_DIR, PROCESSED_DIR


COUNTY_BOUNDARIES_URL = "https://raw.githubusercontent.com/alexfromgl/Romania-GeoJSON/master/ro_judete_poly.geojson"
COUNTY_BOUNDARIES_PATH = PROCESSED_DIR / "romania_counties.geojson"

INDUSTRY_LABEL_RO = {
    "Food products": "Produse alimentare",
    "Beverages": "Băuturi",
    "Tobacco products": "Produse din tutun",
    "Textiles": "Textile",
    "Wearing apparel": "Articole de îmbrăcăminte",
    "Leather and related products": "Pielărie și produse conexe",
    "Wood products": "Prelucrarea lemnului",
    "Paper products": "Hârtie și produse din hârtie",
    "Printing and recorded media": "Tipărire și media înregistrată",
    "Coke and refined petroleum": "Cocs și produse petroliere rafinate",
    "Chemicals": "Substanțe și produse chimice",
    "Pharmaceuticals": "Produse farmaceutice",
    "Rubber and plastics": "Cauciuc și mase plastice",
    "Non-metallic mineral products": "Produse minerale nemetalice",
    "Basic metals": "Metalurgie",
    "Fabricated metal products": "Construcții metalice și produse din metal",
    "Computer, electronic and optical products": "Calculatoare, electronice și optice",
    "Electrical equipment": "Echipamente electrice",
    "Machinery and equipment": "Mașini, utilaje și echipamente",
    "Motor vehicles": "Autovehicule și componente auto",
    "Other transport equipment": "Alte mijloace de transport",
    "Furniture": "Mobilă",
    "Other manufacturing": "Alte activități manufacturiere",
    "Repair and installation": "Reparare și instalare utilaje",
    "Unknown": "Necunoscut",
}

GEOCODE_QUALITY_RO = {
    "address": "adresă",
    "road": "drum/stradă",
    "area": "zonă",
    "industrial_area": "zonă industrială",
    "man_made": "obiectiv industrial",
    "shop": "punct comercial",
    "locality": "localitate",
    "tourism": "punct de interes",
    "place": "loc",
    "railway": "zonă feroviară",
    "meadow": "zonă aproximativă",
    "country": "țară",
    "not_found": "negăsit",
    "unknown": "necunoscut",
}


def _safe_value(value):
    if value is None:
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if pd.isna(value):
        return None
    return value


def _industry_label_ro(value: str | None) -> str | None:
    value = _safe_value(value)
    if value is None:
        return None
    return INDUSTRY_LABEL_RO.get(str(value), str(value))


def _localize_industries(companies: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    result = companies.copy()
    if "industry" in result.columns:
        result["industry"] = result["industry"].map(_industry_label_ro)
    return result


def _county_key(value: str | None) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower().replace("-", " ")
    return " ".join(text.split())


def _load_counties(path: Path = COUNTY_BOUNDARIES_PATH) -> gpd.GeoDataFrame:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        response = requests.get(COUNTY_BOUNDARIES_URL, timeout=60)
        response.raise_for_status()
        path.write_bytes(response.content)
    return gpd.read_file(path).to_crs("EPSG:4326")


def _company_records(companies: gpd.GeoDataFrame) -> list[dict]:
    records = []
    for _, row in companies.iterrows():
        company_name = row.get("name")
        if not company_name and "name_left" in companies.columns:
            company_name = row.get("name_left")
        records.append(
            {
                "name": _safe_value(company_name),
                "cui": _safe_value(row.get("cui")),
                "caen": _safe_value(row.get("caen")),
                "address": _safe_value(row.get("address")),
                "employees": _safe_value(row.get("employees")),
                "distance_to_major_road_m": _safe_value(row.get("distance_to_major_road_m")),
                "location_type": _safe_value(row.get("location_type")) or "Adresa ONRC / proxy fabrica",
                "geocode_quality": _safe_value(row.get("geocode_quality")) or "unknown",
                "geocode_quality_label": GEOCODE_QUALITY_RO.get(str(row.get("geocode_quality")), "necunoscut"),
                "county": _safe_value(row.get("county")),
                "industry": _industry_label_ro(row.get("industry")),
                "turnover": _safe_value(row.get("turnover")),
                "road_class": _safe_value(row.get("road_class")),
                "road_name": _safe_value(row.get("road_name")),
                "road_ref": _safe_value(row.get("road_ref")),
                "lat": row.geometry.y,
                "lon": row.geometry.x,
            }
        )
    return records


def _format_turnover_ro(value: float | int) -> str:
    value = float(value or 0)
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.1f} mld. RON"
    if value >= 1_000_000:
        return f"{value / 1_000_000:.0f} mil. RON"
    return f"{value:,.0f} RON".replace(",", ".")


def generate_map(
    companies_geojson: Path = PROCESSED_DIR / "companies.geojson",
    roads_geojson: Path = PROCESSED_DIR / "romania_roads.geojson",
    output_html: Path = OUTPUT_DIR / "maps" / "romania_industrial_map.html",
) -> Path:
    companies = _localize_industries(gpd.read_file(companies_geojson).to_crs("EPSG:4326"))
    roads = gpd.read_file(roads_geojson).to_crs("EPSG:4326")
    counties_gdf = _load_counties()

    records = _company_records(companies)
    roads_json = json.loads(roads.to_json())
    county_totals = (
        companies.assign(county_key=companies["county"].map(_county_key))
        .groupby("county_key", dropna=False)
        .agg(turnover_total=("turnover", "sum"), companies_count=("cui", "count"))
    )
    max_county_turnover = float(county_totals["turnover_total"].max()) if len(county_totals) else 0.0
    counties_gdf = counties_gdf.copy()
    counties_gdf["county_key"] = counties_gdf["name"].map(_county_key)
    counties_gdf["turnover_total"] = counties_gdf["county_key"].map(county_totals["turnover_total"]).fillna(0)
    counties_gdf["companies_count"] = counties_gdf["county_key"].map(county_totals["companies_count"]).fillna(0).astype(int)
    counties_gdf = counties_gdf[["name", "turnover_total", "companies_count", "geometry"]]
    counties_json = json.loads(counties_gdf.to_json())
    industries = sorted(str(x) for x in companies["industry"].dropna().unique())
    counties = sorted(str(x) for x in companies["county"].dropna().unique())
    min_turnover = int(companies["turnover"].fillna(0).min()) if len(companies) else 0
    max_turnover = int(companies["turnover"].fillna(0).max()) if len(companies) else 0
    turnover_breaks = (
        companies["turnover"]
        .fillna(0)
        .quantile([0, 0.2, 0.4, 0.6, 0.8, 1.0])
        .round()
        .astype(int)
        .tolist()
        if len(companies)
        else [0, 0, 0, 0, 0, 0]
    )
    size_radii = [5, 8, 12, 17, 24]
    size_legend = "".join(
        (
            f'<span class="size-dot" style="width:{radius * 2}px;height:{radius * 2}px;"></span>'
            f'<span>Nivel {index + 1}: {_format_turnover_ro(turnover_breaks[index])} - {_format_turnover_ro(turnover_breaks[index + 1])}</span>'
        )
        for index, radius in enumerate(size_radii)
    )
    build_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    palette = [
        "#2563eb",
        "#dc2626",
        "#16a34a",
        "#9333ea",
        "#f97316",
        "#0891b2",
        "#be123c",
        "#4f46e5",
        "#65a30d",
        "#a16207",
        "#0f766e",
        "#7c3aed",
    ]
    colors = {industry: palette[index % len(palette)] for index, industry in enumerate(industries)}
    industry_legend = "".join(
        f'<div class="industry-row"><span class="swatch" style="background:{colors[industry]};"></span><span>{industry}</span></div>'
        for industry in industries
    )

    html = f"""<!doctype html>
<html lang="ro">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Harta companiilor de producție din România</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css">
  <style>
    html, body, #map {{ height: 100%; margin: 0; }}
    body {{ font: 13px/1.4 Arial, sans-serif; }}
    #panel {{
      position: fixed;
      top: 12px;
      right: 12px;
      z-index: 1000;
      width: 320px;
      background: #fff;
      border: 1px solid #d1d5db;
      border-radius: 6px;
      padding: 12px;
      box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    }}
    #view-switch {{
      position: fixed;
      top: 12px;
      left: 52px;
      z-index: 1000;
      display: flex;
      gap: 6px;
      background: #fff;
      border: 1px solid #d1d5db;
      border-radius: 6px;
      padding: 6px;
      box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    }}
    #view-switch a {{
      display: inline-block;
      padding: 6px 9px;
      border-radius: 4px;
      color: #374151;
      text-decoration: none;
      font-weight: 600;
    }}
    #view-switch a.active {{ background: #111827; color: #fff; }}
    #panel label {{ display: block; margin-top: 8px; }}
    #panel select, #panel input {{ width: 100%; box-sizing: border-box; }}
    #count {{ margin-top: 8px; color: #374151; }}
    .muted {{ color: #6b7280; font-size: 12px; }}
    .legend {{ display: flex; gap: 8px; align-items: center; margin-top: 8px; }}
    .sample {{ display: inline-block; width: 12px; height: 12px; border-radius: 50%; border: 1px solid #111827; }}
    .size-legend {{ display: grid; grid-template-columns: 54px 1fr; gap: 6px 10px; align-items: center; margin-top: 10px; color: #374151; }}
    .size-dot {{ display: inline-block; border-radius: 50%; background: rgba(37, 99, 235, .42); border: 1px solid #2563eb; justify-self: center; }}
    .industry-legend {{
      display: grid;
      grid-template-columns: 1fr;
      gap: 3px;
      margin-top: 10px;
      max-height: 132px;
      overflow: auto;
      padding-right: 4px;
      color: #374151;
    }}
    .industry-row {{ display: grid; grid-template-columns: 14px 1fr; gap: 6px; align-items: center; }}
    .swatch {{ width: 11px; height: 11px; border-radius: 50%; border: 1px solid rgba(17, 24, 39, .35); }}
    #caen-chart {{
      position: fixed;
      right: 12px;
      bottom: 18px;
      z-index: 1000;
      width: min(420px, 34vw);
      height: 40vh;
      background: rgba(255, 255, 255, .70);
      border: 1px solid #d1d5db;
      border-radius: 6px;
      padding: 12px;
      box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
      backdrop-filter: blur(2px);
      box-sizing: border-box;
    }}
    #caen-chart-title {{ font-weight: 700; margin-bottom: 2px; }}
    #caen-chart-body {{
      display: grid;
      grid-template-rows: minmax(0, 1fr) auto;
      gap: 8px;
      height: calc(100% - 36px);
    }}
    #caen-pie {{
      width: min(100%, 23vh, 220px);
      height: min(100%, 23vh, 220px);
      justify-self: center;
      align-self: center;
    }}
    #caen-pie-list {{ max-height: 12vh; overflow: auto; }}
    .pie-row {{ display: grid; grid-template-columns: 12px minmax(0, 1fr) auto; gap: 6px; align-items: center; margin: 3px 0; }}
    .pie-label {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    @media (max-width: 900px) {{
      #caen-chart {{
        left: 12px;
        right: 12px;
        width: auto;
        height: 40vh;
      }}
      #caen-pie {{
        width: min(100%, 22vh, 170px);
        height: min(100%, 22vh, 170px);
      }}
    }}
    .popup-title {{ font-weight: 700; font-size: 14px; }}
    .popup-metric {{ margin: 6px 0; padding: 6px 8px; background: #f3f4f6; border-radius: 4px; }}
    .county-legend {{ margin-top: 10px; color: #374151; }}
    .opacity-ramp {{
      height: 10px;
      border: 1px solid #d1d5db;
      background: linear-gradient(to right, rgba(245, 158, 11, 0), rgba(245, 158, 11, .8));
      margin: 4px 0;
    }}
    .ramp-labels {{ display: flex; justify-content: space-between; font-size: 11px; color: #6b7280; }}
  </style>
</head>
<body>
  <div id="map"></div>
  <nav id="view-switch" aria-label="Vizualizări hartă">
    <a class="active" href="romania_industrial_map_clean.html?v=view">Județe</a>
    <a href="romania_industrial_cluster_map.html?v=view">Clustere</a>
  </nav>
  <div id="panel">
    <strong>Companii / locații estimate</strong>
    <div class="muted">Versiune {build_id}. Punctele pline sunt geocodate la adresă/drum/zonă. Punctele punctate sunt aproximări la localitate sau punct de interes.</div>
    <label for="county-filter">Județ</label>
    <select id="county-filter">
      <option value="">Toate</option>
      {''.join(f'<option value="{county}">{county}</option>' for county in counties)}
    </select>
    <label for="industry-filter">Industrie CAEN</label>
    <select id="industry-filter">
      <option value="">Toate</option>
      {''.join(f'<option value="{industry}">{industry}</option>' for industry in industries)}
    </select>
    <label for="turnover-filter">Cifră de afaceri minimă</label>
    <input id="turnover-filter" type="range" min="0" max="100" value="0" step="1">
    <div class="legend"><span class="sample" style="background:#2563eb;"></span> precis <span class="sample" style="background:#2563eb; opacity:.35; border-style:dashed;"></span> aproximativ</div>
    <div class="size-legend">
      {size_legend}
    </div>
    <div class="industry-legend">
      {industry_legend}
    </div>
    <div class="county-legend">
      <strong>Județ după CA totală</strong>
      <div class="opacity-ramp"></div>
      <div class="ramp-labels"><span>0%</span><span>{_format_turnover_ro(max_county_turnover)}</span></div>
    </div>
    <div id="count"></div>
  </div>
  <div id="caen-chart">
    <div id="caen-chart-title">Distribuție CAEN după cifra de afaceri</div>
    <div class="muted">Se actualizează după filtre.</div>
    <div id="caen-chart-body">
      <svg id="caen-pie" viewBox="-1 -1 2 2"></svg>
      <div id="caen-pie-list"></div>
    </div>
  </div>
  <script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const companies = {json.dumps(records, ensure_ascii=False, allow_nan=False)};
    const roads = {json.dumps(roads_json, ensure_ascii=False, allow_nan=False)};
    const countiesGeo = {json.dumps(counties_json, ensure_ascii=False, allow_nan=False)};
    const colors = {json.dumps(colors, ensure_ascii=False, allow_nan=False)};
    const minTurnoverAll = {min_turnover};
    const turnoverValues = companies
      .map((item) => Number(item.turnover || 0))
      .filter((value) => value > 0)
      .sort((a, b) => a - b);
    const maxCountyTurnover = {max_county_turnover};
    const turnoverBreaks = {json.dumps(turnover_breaks)};
    const sizeRadii = {json.dumps(size_radii)};
    const map = L.map('map', {{ preferCanvas: true }}).setView([45.94, 24.97], 7);
    map.createPane('countyPane');
    map.createPane('roadsPane');
    map.createPane('companiesPane');
    map.getPane('countyPane').style.zIndex = 300;
    map.getPane('roadsPane').style.zIndex = 450;
    map.getPane('companiesPane').style.zIndex = 500;
    L.tileLayer('https://{{s}}.basemaps.cartocdn.com/light_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
      attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
      subdomains: 'abcd',
      maxZoom: 20
    }}).addTo(map);

    const countyLayer = L.geoJSON(countiesGeo, {{
      pane: 'countyPane',
      style: (feature) => {{
        const turnover = Number(feature.properties.turnover_total || 0);
        const opacity = maxCountyTurnover > 0 ? Math.min(0.8, Math.max(0, turnover / maxCountyTurnover * 0.8)) : 0;
        return {{
          color: '#6b7280',
          weight: 1,
          opacity: 0.35,
          fillColor: '#f59e0b',
          fillOpacity: opacity
        }};
      }},
      onEachFeature: (feature, layer) => {{
        const p = feature.properties || {{}};
        layer.bindTooltip(`${{p.name || ''}}: ${{formatTurnover(p.turnover_total)}} / ${{p.companies_count || 0}} companii`);
      }}
    }}).addTo(map);

    const roadsLayer = L.geoJSON(roads, {{
      pane: 'roadsPane',
      style: (feature) => {{
        const cls = feature.properties.road_class;
        return {{
          color: cls === 'motorway' ? '#111827' : '#2563eb',
          weight: cls === 'motorway' ? 3 : 2,
          opacity: 0.85
        }};
      }},
      onEachFeature: (feature, layer) => {{
        const p = feature.properties || {{}};
        layer.bindTooltip([p.ref, p.name, roadClassLabel(p.road_class)].filter(Boolean).join(' | '));
      }}
    }}).addTo(map);

    const companyLayer = L.layerGroup().addTo(map);
    const countyFilter = document.getElementById('county-filter');
    const industryFilter = document.getElementById('industry-filter');
    const turnoverFilter = document.getElementById('turnover-filter');
    const count = document.getElementById('count');
    const pie = document.getElementById('caen-pie');
    const pieList = document.getElementById('caen-pie-list');

    function preciseQuality(q) {{
      return ['address', 'road', 'area', 'industrial_area', 'man_made', 'shop'].includes(q);
    }}
    function turnoverLevel(turnover) {{
      const value = Number(turnover || 0);
      for (let i = 1; i < turnoverBreaks.length; i += 1) {{
        if (value <= turnoverBreaks[i]) return i;
      }}
      return 5;
    }}
    function radius(turnover) {{
      return sizeRadii[turnoverLevel(turnover) - 1] || sizeRadii[0];
    }}
    function formatNumber(value) {{
      return Number(value || 0).toLocaleString('ro-RO', {{ maximumFractionDigits: 0 }});
    }}
    function formatTurnover(value) {{
      const amount = Number(value || 0);
      if (amount >= 1000000000) return `${{(amount / 1000000000).toLocaleString('ro-RO', {{ maximumFractionDigits: 2 }})}} mld. RON`;
      if (amount >= 1000000) return `${{(amount / 1000000).toLocaleString('ro-RO', {{ maximumFractionDigits: 1 }})}} mil. RON`;
      return `${{formatNumber(amount)}} RON`;
    }}
    function selectedMinTurnover() {{
      if (!turnoverValues.length) return 0;
      const percentile = Number(turnoverFilter.value || 0) / 100;
      const index = Math.min(turnoverValues.length - 1, Math.floor(percentile * (turnoverValues.length - 1)));
      return turnoverValues[index];
    }}
    function roadClassLabel(value) {{
      if (value === 'motorway') return 'autostradă';
      if (value === 'trunk / express candidate') return 'drum expres / drum național major';
      return value || '';
    }}
    function piePath(start, end) {{
      const startX = Math.cos(start);
      const startY = Math.sin(start);
      const endX = Math.cos(end);
      const endY = Math.sin(end);
      const largeArc = end - start > Math.PI ? 1 : 0;
      return `M 0 0 L ${{startX}} ${{startY}} A 1 1 0 ${{largeArc}} 1 ${{endX}} ${{endY}} Z`;
    }}
    function renderPie(filtered) {{
      const totals = new Map();
      filtered.forEach((item) => {{
        const key = item.industry || 'Necunoscut';
        totals.set(key, (totals.get(key) || 0) + Number(item.turnover || 0));
      }});
      const slices = Array.from(totals.entries())
        .map(([industry, turnover]) => ({{ industry, turnover }}))
        .filter((item) => item.turnover > 0)
        .sort((a, b) => b.turnover - a.turnover);
      const total = slices.reduce((sum, item) => sum + item.turnover, 0);
      pie.innerHTML = '';
      pieList.innerHTML = '';
      if (!total) {{
        pieList.textContent = 'Nu există date pentru filtrul curent.';
        return;
      }}
      let angle = -Math.PI / 2;
      slices.forEach((item) => {{
        const sliceAngle = (item.turnover / total) * Math.PI * 2;
        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('d', piePath(angle, angle + sliceAngle));
        path.setAttribute('fill', colors[item.industry] || '#6b7280');
        path.setAttribute('stroke', '#ffffff');
        path.setAttribute('stroke-width', '0.012');
        path.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'title')).textContent =
          `${{item.industry}}: ${{formatTurnover(item.turnover)}}`;
        pie.appendChild(path);
        angle += sliceAngle;
      }});
      const topSlices = slices.slice(0, 8);
      topSlices.forEach((item) => {{
        const pct = (item.turnover / total) * 100;
        const row = document.createElement('div');
        row.className = 'pie-row';
        row.innerHTML = `
          <span class="swatch" style="background:${{colors[item.industry] || '#6b7280'}};"></span>
          <span class="pie-label" title="${{item.industry}}">${{item.industry}}</span>
          <span>${{pct.toLocaleString('ro-RO', {{ maximumFractionDigits: 1 }})}}%</span>
        `;
        pieList.appendChild(row);
      }});
    }}
    function renderCompanies() {{
      const county = countyFilter.value;
      const industry = industryFilter.value;
      const minTurnover = selectedMinTurnover();
      const filtered = companies.filter((item) =>
        (!county || item.county === county) &&
        (!industry || item.industry === industry) &&
        Number(item.turnover || 0) >= minTurnover
      );
      companyLayer.clearLayers();
      filtered.forEach((item) => {{
        const precise = preciseQuality(item.geocode_quality);
        const color = colors[item.industry] || '#6b7280';
        const level = turnoverLevel(item.turnover);
        const marker = L.circleMarker([item.lat, item.lon], {{
          pane: 'companiesPane',
          radius: radius(item.turnover),
          color,
          fillColor: color,
          fillOpacity: precise ? 0.72 : 0.34,
          opacity: precise ? 1 : 0.72,
          weight: precise ? 1 : 2,
          dashArray: precise ? null : '4 4'
        }});
        marker.bindTooltip(item.name || '');
        marker.bindPopup(`
          <div class="popup-title">${{item.name || ''}}</div>
          <div class="popup-metric">
            <b>Cifra de afaceri:</b> ${{formatNumber(item.turnover)}} RON<br>
            <b>Volum activitate:</b> ${{formatTurnover(item.turnover)}}<br>
            <b>Nivel CA:</b> ${{level}} / 5
          </div>
          CUI: ${{item.cui || ''}}<br>
          CAEN: ${{item.caen || ''}} - ${{item.industry || ''}}<br>
          Angajați: ${{formatNumber(item.employees)}}<br>
          Calitate geocodare: ${{item.geocode_quality_label || 'necunoscut'}}<br>
          Adresa: ${{item.address || ''}}<br>
          Cel mai apropiat drum major: ${{[item.road_ref, item.road_name, roadClassLabel(item.road_class)].filter(Boolean).join(' / ') || 'indisponibil'}}<br>
          Distanță drum major: ${{formatNumber(item.distance_to_major_road_m)}} m
        `);
        companyLayer.addLayer(marker);
      }});
      count.textContent = `${{filtered.length}} companii; CA minimă: ${{minTurnover.toLocaleString('ro-RO')}} RON`;
      renderPie(filtered);
    }}

    countyFilter.addEventListener('change', renderCompanies);
    industryFilter.addEventListener('change', renderCompanies);
    turnoverFilter.addEventListener('input', renderCompanies);
    renderCompanies();
    const bounds = L.latLngBounds(companies.map((item) => [item.lat, item.lon]));
    map.fitBounds(bounds.pad(0.15));
    L.control.layers(null, {{
      'Strat 1: Județe după CA': countyLayer,
      'Strat 2: Drumuri majore': roadsLayer,
      'Strat 3: Companii': companyLayer
    }}, {{ collapsed: false }}).addTo(map);
  </script>
</body>
</html>
"""
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(html, encoding="utf-8")
    return output_html


def generate_cluster_map(
    companies_geojson: Path = PROCESSED_DIR / "companies.geojson",
    roads_geojson: Path = PROCESSED_DIR / "romania_roads.geojson",
    output_html: Path = OUTPUT_DIR / "maps" / "romania_industrial_cluster_map.html",
) -> Path:
    companies = _localize_industries(gpd.read_file(companies_geojson).to_crs("EPSG:4326"))
    roads = gpd.read_file(roads_geojson).to_crs("EPSG:4326")

    records = _company_records(companies)
    roads_json = json.loads(roads.to_json())
    industries = sorted(str(x) for x in companies["industry"].dropna().unique())
    counties = sorted(str(x) for x in companies["county"].dropna().unique())
    min_turnover = int(companies["turnover"].fillna(0).min()) if len(companies) else 0
    max_turnover = int(companies["turnover"].fillna(0).max()) if len(companies) else 0
    total_turnover = float(companies["turnover"].fillna(0).sum()) if len(companies) else 0.0
    turnover_breaks = (
        companies["turnover"]
        .fillna(0)
        .quantile([0, 0.2, 0.4, 0.6, 0.8, 1.0])
        .round()
        .astype(int)
        .tolist()
        if len(companies)
        else [0, 0, 0, 0, 0, 0]
    )
    size_radii = [5, 8, 12, 17, 24]
    build_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    palette = [
        "#2563eb",
        "#dc2626",
        "#16a34a",
        "#9333ea",
        "#f97316",
        "#0891b2",
        "#be123c",
        "#4f46e5",
        "#65a30d",
        "#a16207",
        "#0f766e",
        "#7c3aed",
    ]
    colors = {industry: palette[index % len(palette)] for index, industry in enumerate(industries)}

    html = f"""<!doctype html>
<html lang="ro">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Harta clusterelor industriale din România</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css">
  <style>
    html, body, #map {{ height: 100%; margin: 0; }}
    body {{ font: 13px/1.4 Arial, sans-serif; }}
    #panel {{
      position: fixed;
      top: 12px;
      right: 12px;
      z-index: 1000;
      width: 320px;
      background: #fff;
      border: 1px solid #d1d5db;
      border-radius: 6px;
      padding: 12px;
      box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    }}
    #view-switch {{
      position: fixed;
      top: 12px;
      left: 52px;
      z-index: 1000;
      display: flex;
      gap: 6px;
      background: #fff;
      border: 1px solid #d1d5db;
      border-radius: 6px;
      padding: 6px;
      box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    }}
    #view-switch a {{
      display: inline-block;
      padding: 6px 9px;
      border-radius: 4px;
      color: #374151;
      text-decoration: none;
      font-weight: 600;
    }}
    #view-switch a.active {{ background: #111827; color: #fff; }}
    #panel label {{ display: block; margin-top: 8px; }}
    #panel select, #panel input {{ width: 100%; box-sizing: border-box; }}
    .muted {{ color: #6b7280; font-size: 12px; }}
    #count {{ margin-top: 8px; color: #374151; }}
    .legend {{ display: grid; gap: 6px; margin-top: 10px; color: #374151; }}
    .legend-row {{ display: grid; grid-template-columns: 34px 1fr; gap: 8px; align-items: center; }}
    .cluster-sample, .company-sample {{ display: inline-grid; place-items: center; border-radius: 50%; color: #fff; font-weight: 700; justify-self: center; }}
    .cluster-sample {{ width: 28px; height: 28px; background: rgba(180, 83, 9, .82); border: 2px solid #92400e; font-size: 11px; }}
    .company-sample {{ width: 14px; height: 14px; background: rgba(37, 99, 235, .72); border: 1px solid #2563eb; }}
    .cluster-icon {{
      display: grid;
      place-items: center;
      border-radius: 50%;
      background: rgba(180, 83, 9, .82);
      border: 2px solid #7c2d12;
      color: white;
      font-weight: 700;
      box-shadow: 0 6px 16px rgba(15, 23, 42, .24);
    }}
    .popup-title {{ font-weight: 700; font-size: 14px; }}
    .popup-metric {{ margin: 6px 0; padding: 6px 8px; background: #f3f4f6; border-radius: 4px; }}
  </style>
</head>
<body>
  <div id="map"></div>
  <nav id="view-switch" aria-label="Vizualizări hartă">
    <a href="romania_industrial_map_clean.html?v=view">Județe</a>
    <a class="active" href="romania_industrial_cluster_map.html?v=view">Clustere</a>
  </nav>
  <div id="panel">
    <strong>Clustere industriale</strong>
    <div class="muted">Versiune {build_id}. La depărtare vezi clustere; la apropiere apar companiile individuale.</div>
    <label for="county-filter">Județ</label>
    <select id="county-filter">
      <option value="">Toate</option>
      {''.join(f'<option value="{county}">{county}</option>' for county in counties)}
    </select>
    <label for="industry-filter">Industrie CAEN</label>
    <select id="industry-filter">
      <option value="">Toate</option>
      {''.join(f'<option value="{industry}">{industry}</option>' for industry in industries)}
    </select>
    <label for="turnover-filter">Cifră de afaceri minimă</label>
    <input id="turnover-filter" type="range" min="0" max="100" value="0" step="1">
    <div class="legend">
      <div class="legend-row"><span class="cluster-sample">12</span><span>Cluster: număr companii, mărime după CA cumulată</span></div>
      <div class="legend-row"><span class="company-sample"></span><span>Companie individuală, mărime pe 5 niveluri CA</span></div>
    </div>
    <div id="count"></div>
  </div>
  <script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/supercluster@8.0.1/dist/supercluster.min.js"></script>
  <script>
    const companies = {json.dumps(records, ensure_ascii=False, allow_nan=False)};
    const roads = {json.dumps(roads_json, ensure_ascii=False, allow_nan=False)};
    const colors = {json.dumps(colors, ensure_ascii=False, allow_nan=False)};
    const maxTurnoverAll = {max_turnover};
    const turnoverValues = companies
      .map((item) => Number(item.turnover || 0))
      .filter((value) => value > 0)
      .sort((a, b) => a - b);
    const totalTurnoverAll = {total_turnover};
    const turnoverBreaks = {json.dumps(turnover_breaks)};
    const sizeRadii = {json.dumps(size_radii)};
    const map = L.map('map', {{ preferCanvas: true }}).setView([45.94, 24.97], 7);
    map.createPane('roadsPane');
    map.createPane('clusterPane');
    map.getPane('roadsPane').style.zIndex = 430;
    map.getPane('clusterPane').style.zIndex = 520;
    L.tileLayer('https://{{s}}.basemaps.cartocdn.com/light_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
      attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
      subdomains: 'abcd',
      maxZoom: 20
    }}).addTo(map);

    const roadsLayer = L.geoJSON(roads, {{
      pane: 'roadsPane',
      style: (feature) => {{
        const cls = feature.properties.road_class;
        return {{
          color: cls === 'motorway' ? '#111827' : '#2563eb',
          weight: cls === 'motorway' ? 3 : 2,
          opacity: 0.72
        }};
      }}
    }}).addTo(map);

    const clusterLayer = L.layerGroup().addTo(map);
    const countyFilter = document.getElementById('county-filter');
    const industryFilter = document.getElementById('industry-filter');
    const turnoverFilter = document.getElementById('turnover-filter');
    const count = document.getElementById('count');
    let index = null;
    let currentFeatures = [];

    function preciseQuality(q) {{
      return ['address', 'road', 'area', 'industrial_area', 'man_made', 'shop'].includes(q);
    }}
    function turnoverLevel(turnover) {{
      const value = Number(turnover || 0);
      for (let i = 1; i < turnoverBreaks.length; i += 1) {{
        if (value <= turnoverBreaks[i]) return i;
      }}
      return 5;
    }}
    function companyRadius(turnover) {{
      return sizeRadii[turnoverLevel(turnover) - 1] || sizeRadii[0];
    }}
    function clusterDiameter(turnover, points) {{
      const turnoverPart = totalTurnoverAll > 0 ? Math.sqrt(Number(turnover || 0) / totalTurnoverAll) * 92 : 0;
      const countPart = Math.log(Math.max(1, points)) * 8;
      return Math.max(28, Math.min(82, 22 + turnoverPart + countPart));
    }}
    function formatNumber(value) {{
      return Number(value || 0).toLocaleString('ro-RO', {{ maximumFractionDigits: 0 }});
    }}
    function formatTurnover(value) {{
      const amount = Number(value || 0);
      if (amount >= 1000000000) return `${{(amount / 1000000000).toLocaleString('ro-RO', {{ maximumFractionDigits: 2 }})}} mld. RON`;
      if (amount >= 1000000) return `${{(amount / 1000000).toLocaleString('ro-RO', {{ maximumFractionDigits: 1 }})}} mil. RON`;
      return `${{formatNumber(amount)}} RON`;
    }}
    function selectedMinTurnover() {{
      if (!turnoverValues.length) return 0;
      const percentile = Number(turnoverFilter.value || 0) / 100;
      const index = Math.min(turnoverValues.length - 1, Math.floor(percentile * (turnoverValues.length - 1)));
      return turnoverValues[index];
    }}
    function filteredCompanies() {{
      const county = countyFilter.value;
      const industry = industryFilter.value;
      const minTurnover = selectedMinTurnover();
      return companies.filter((item) =>
        (!county || item.county === county) &&
        (!industry || item.industry === industry) &&
        Number(item.turnover || 0) >= minTurnover
      );
    }}
    function buildIndex() {{
      const filtered = filteredCompanies();
      currentFeatures = filtered.map((item, idx) => ({{
        type: 'Feature',
        geometry: {{ type: 'Point', coordinates: [item.lon, item.lat] }},
        properties: {{ ...item, originalIndex: idx, turnover_sum: Number(item.turnover || 0), employees_sum: Number(item.employees || 0) }}
      }}));
      index = new Supercluster({{
        radius: 70,
        maxZoom: 13,
        minPoints: 3,
        map: (props) => ({{
          turnover_sum: Number(props.turnover || props.turnover_sum || 0),
          employees_sum: Number(props.employees || props.employees_sum || 0)
        }}),
        reduce: (accumulated, props) => {{
          accumulated.turnover_sum += Number(props.turnover_sum || 0);
          accumulated.employees_sum += Number(props.employees_sum || 0);
        }}
      }});
      index.load(currentFeatures);
      count.textContent = `${{filtered.length}} companii; CA minimă: ${{selectedMinTurnover().toLocaleString('ro-RO')}} RON; nivel hartă ${{map.getZoom()}}`;
      renderClusters();
    }}
    function renderClusters() {{
      if (!index) return;
      const bounds = map.getBounds();
      const bbox = [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()];
      const zoom = Math.round(map.getZoom());
      const clusters = index.getClusters(bbox, zoom);
      clusterLayer.clearLayers();
      clusters.forEach((feature) => {{
        const [lon, lat] = feature.geometry.coordinates;
        const props = feature.properties || {{}};
        if (props.cluster) {{
          const points = props.point_count;
          const turnover = Number(props.turnover_sum || 0);
          const diameter = clusterDiameter(turnover, points);
          const marker = L.marker([lat, lon], {{
            pane: 'clusterPane',
            icon: L.divIcon({{
              className: '',
              html: `<div class="cluster-icon" style="width:${{diameter}}px;height:${{diameter}}px;font-size:${{diameter > 52 ? 14 : 12}}px;">${{points}}</div>`,
              iconSize: [diameter, diameter],
              iconAnchor: [diameter / 2, diameter / 2]
            }})
          }});
          marker.bindTooltip(`${{points}} companii / ${{formatTurnover(turnover)}}`);
          marker.bindPopup(`
            <div class="popup-title">Cluster industrial</div>
            <div class="popup-metric">
              <b>Companii:</b> ${{points}}<br>
              <b>CA cumulată:</b> ${{formatTurnover(turnover)}}<br>
              <b>Angajați:</b> ${{formatNumber(props.employees_sum)}}
            </div>
            Apasă pe cluster pentru apropiere.
          `);
          marker.on('click', () => {{
            const expansionZoom = Math.min(index.getClusterExpansionZoom(props.cluster_id), 14);
            map.setView([lat, lon], expansionZoom);
          }});
          clusterLayer.addLayer(marker);
        }} else {{
          const item = props;
          const precise = preciseQuality(item.geocode_quality);
          const color = colors[item.industry] || '#6b7280';
          const marker = L.circleMarker([lat, lon], {{
            pane: 'clusterPane',
            radius: companyRadius(item.turnover),
            color,
            fillColor: color,
            fillOpacity: precise ? 0.72 : 0.34,
            opacity: precise ? 1 : 0.72,
            weight: precise ? 1 : 2,
            dashArray: precise ? null : '4 4'
          }});
          marker.bindTooltip(item.name || '');
          marker.bindPopup(`
            <div class="popup-title">${{item.name || ''}}</div>
            <div class="popup-metric">
              <b>Cifra de afaceri:</b> ${{formatNumber(item.turnover)}} RON<br>
              <b>Volum activitate:</b> ${{formatTurnover(item.turnover)}}<br>
              <b>Nivel CA:</b> ${{turnoverLevel(item.turnover)}} / 5
            </div>
            Județ: ${{item.county || ''}}<br>
            CAEN: ${{item.caen || ''}} - ${{item.industry || ''}}<br>
            Angajați: ${{formatNumber(item.employees)}}<br>
            Calitate geocodare: ${{item.geocode_quality_label || 'necunoscut'}}<br>
            Adresa: ${{item.address || ''}}
          `);
          clusterLayer.addLayer(marker);
        }}
      }});
    }}

    countyFilter.addEventListener('change', buildIndex);
    industryFilter.addEventListener('change', buildIndex);
    turnoverFilter.addEventListener('input', buildIndex);
    map.on('moveend zoomend', renderClusters);
    buildIndex();
    const bounds = L.latLngBounds(companies.map((item) => [item.lat, item.lon]));
    map.fitBounds(bounds.pad(0.15));
    L.control.layers(null, {{
      'Drumuri majore': roadsLayer,
      'Clustere / companii': clusterLayer
    }}, {{ collapsed: false }}).addTo(map);
  </script>
</body>
</html>
"""
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(html, encoding="utf-8")
    return output_html
