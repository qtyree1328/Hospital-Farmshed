import json
import math
import os
import zipfile
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds
from shapely.geometry import shape, Polygon
from shapely.ops import transform as shapely_transform
import requests
import h3


def download_file(url: str, path: Path, max_retries: int = 2, timeout: int = 60):
    """Download a file with retries."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, max_retries + 1):
        try:
            with requests.get(url, stream=True, timeout=timeout) as r:
                r.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
            return path
        except Exception as exc:
            if attempt == max_retries:
                raise
            print(f"Download failed (attempt {attempt}) for {url}: {exc}. Retrying...")


def unzip(path: Path, dest: Path):
    """Unzip an archive into dest."""
    path = Path(path)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "r") as zf:
        zf.extractall(dest)
    return dest


def ensure_crs(gdf: gpd.GeoDataFrame, epsg: int) -> gpd.GeoDataFrame:
    """Ensure GeoDataFrame CRS."""
    if gdf.crs is None:
        raise ValueError("GeoDataFrame missing CRS")
    if gdf.crs.to_epsg() != epsg:
        return gdf.to_crs(epsg)
    return gdf


def clip_gdf(gdf: gpd.GeoDataFrame, boundary: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Clip a GeoDataFrame to the boundary geometry."""
    boundary = ensure_crs(boundary, 4326)
    gdf = ensure_crs(gdf, 4326)
    return gpd.overlay(gdf, boundary, how="intersection", keep_geom_type=True)


def area_km2(gdf: gpd.GeoDataFrame) -> np.ndarray:
    """Compute area in square kilometers using equal-area CRS."""
    projected = gdf.to_crs(5070)
    return projected.geometry.area.values / 1e6


def robust_normalize(series: np.ndarray, p: float = 95) -> np.ndarray:
    """Normalize with percentile clipping to [0,1]."""
    arr = np.asarray(series, dtype=float)
    clip_val = np.nanpercentile(arr, p)
    if clip_val == 0:
        clip_val = np.nanmax(arr) if np.nanmax(arr) != 0 else 1.0
    arr = np.clip(arr, 0, clip_val) / clip_val
    return np.nan_to_num(arr)


def h3_polyfill(boundary: gpd.GeoDataFrame, res: int):
    """Generate H3 indexes covering the boundary polygon."""
    boundary = ensure_crs(boundary, 4326)
    geom = boundary.geometry.unary_union.__geo_interface__
    if hasattr(h3, "geo_json_to_cells"):
        return list(h3.geo_json_to_cells(geom, res))
    if hasattr(h3, "polyfill"):
        return list(h3.polyfill(geom, res, geo_json_conformant=True))
    if hasattr(h3, "LatLngPoly") and hasattr(h3, "h3shape_to_cells"):
        coords_list = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        cells = []
        for coords in coords_list:
            outer = [(lat, lon) for lon, lat in coords[0]]
            holes = [[(lat, lon) for lon, lat in ring] for ring in coords[1:]] if len(coords) > 1 else []
            poly = h3.LatLngPoly(outer, *holes)
            cells.extend(h3.h3shape_to_cells(poly, res))
        return cells

    # Manual fallback: sample bounding box grid and keep cells whose centroid lies in boundary
    poly = boundary.geometry.unary_union
    step_deg = 0.05 if res >= 8 else 0.1
    minx, miny, maxx, maxy = poly.bounds
    cells = set()
    y = miny
    while y <= maxy:
        x = minx
        while x <= maxx:
            try:
                if hasattr(h3, "latlng_to_cell"):
                    cell = h3.latlng_to_cell(y, x, res)
                else:
                    cell = h3.geo_to_h3(y, x, res)
                cells.add(cell)
            except Exception:
                pass
            x += step_deg
        y += step_deg
    kept = []
    for c in cells:
        try:
            if hasattr(h3, "cell_to_latlng"):
                lat, lon = h3.cell_to_latlng(c)
            else:
                lat, lon = h3.h3_to_geo(c)
            if poly.contains(Point(lon, lat)):
                kept.append(c)
        except Exception:
            continue
    return kept


def h3_cell_polygon(h: str) -> Polygon:
    """Return shapely polygon for H3 cell."""
    if hasattr(h3, "h3_to_geo_boundary"):
        raw = h3.h3_to_geo_boundary(h)
    else:
        try:
            raw = h3.cell_to_boundary(h, geo_json=True)
        except TypeError:
            raw = h3.cell_to_boundary(h)
    coords = [(lng, lat) for lat, lng in raw]
    return shape({"type": "Polygon", "coordinates": [coords]})


def raster_zonal_histogram(raster_path: Path, polygons: gpd.GeoDataFrame, nodata=None):
    """Compute histogram of raster values within each polygon."""
    histograms = []
    with rasterio.open(raster_path) as src:
        # Reproject polygons to match raster CRS
        polygons_proj = polygons.to_crs(src.crs)
        nodata_val = nodata if nodata is not None else src.nodata
        for geom in polygons_proj.geometry:
            if geom.is_empty:
                histograms.append({})
                continue
            minx, miny, maxx, maxy = geom.bounds
            window = from_bounds(minx, miny, maxx, maxy, src.transform)
            data = src.read(1, window=window, masked=False)
            win_transform = src.window_transform(window)
            mask = geometry_mask([geom], transform=win_transform, invert=True, out_shape=data.shape)
            vals = data[mask]
            if nodata_val is not None:
                vals = vals[vals != nodata_val]
            if vals.size == 0:
                histograms.append({})
            else:
                histograms.append(dict(Counter(vals.tolist())))
    return histograms
