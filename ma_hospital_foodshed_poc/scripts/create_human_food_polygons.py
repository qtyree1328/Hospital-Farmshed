"""
Create Human Food Farm Polygons from CDL + OSM Data.

This script converts CDL raster data and OSM farm features into vector polygons,
filtered to ONLY include crops grown for human consumption. It replaces the old
weighted polygon approach with binary classification.

Input:
    - State-clipped CDL raster
    - State boundary
    - OSM farmland features (fetched via Overpass API)

Output:
    - farm_polygons_human_food.geojson

Properties per polygon:
    - cdl_code: Original CDL classification code
    - crop_name: Human-readable crop name
    - source: 'cdl' or 'osm'
    - area_acres: Polygon area in acres

Usage:
    python scripts/create_human_food_polygons.py --state massachusetts --state-fips 25
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.features import shapes
from shapely.geometry import shape, box
import argparse
import requests
import time

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data_raw"
DATA_INT = ROOT / "data_intermediate"
DATA_OUT = ROOT / "data_out"

# Import human food crop filter
sys.path.insert(0, str(Path(__file__).parent))
from cdl_weights import is_human_food_crop, get_crop_name

# Constants
METERS_TO_ACRES = 0.000247105
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter"
]


def fetch_osm_farms(bbox, timeout=180):
    """
    Fetch farm features from OpenStreetMap via Overpass API.

    Args:
        bbox: (minlon, minlat, maxlon, maxlat)
        timeout: Query timeout in seconds

    Returns:
        GeoDataFrame of farm features, or None if failed
    """
    minlon, minlat, maxlon, maxlat = bbox

    # Overpass QL query for farm features
    query = f"""
    [out:json][timeout:{timeout}];
    (
      way["landuse"~"farmland|farmyard|orchard|vineyard"]({minlat},{minlon},{maxlat},{maxlon});
      relation["landuse"~"farmland|farmyard|orchard|vineyard"]({minlat},{minlon},{maxlat},{maxlon});
    );
    out geom;
    """

    print(f"  Querying Overpass API for farm features...")

    # Try each endpoint
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            print(f"    Trying {endpoint}...")
            response = requests.post(endpoint, data={'data': query}, timeout=timeout)

            if response.status_code == 200:
                data = response.json()
                elements = data.get('elements', [])
                print(f"    ✓ Retrieved {len(elements)} features from OSM")

                if len(elements) == 0:
                    return gpd.GeoDataFrame()

                # Convert to geometries
                geometries = []
                for elem in elements:
                    if elem['type'] == 'way':
                        # Build polygon from nodes
                        if 'geometry' in elem:
                            coords = [(node['lon'], node['lat']) for node in elem['geometry']]
                            if len(coords) >= 3:
                                from shapely.geometry import Polygon
                                geom = Polygon(coords)
                                geometries.append({
                                    'geometry': geom,
                                    'osm_id': elem['id'],
                                    'landuse': elem.get('tags', {}).get('landuse', 'farmland')
                                })
                    elif elem['type'] == 'relation':
                        # Relations are more complex, skip for now
                        pass

                if geometries:
                    gdf = gpd.GeoDataFrame(geometries, crs='EPSG:4326')
                    return gdf
                else:
                    return gpd.GeoDataFrame()

            else:
                print(f"    Failed: HTTP {response.status_code}")
                continue

        except Exception as e:
            print(f"    Error: {e}")
            continue

    print(f"  WARNING: All Overpass endpoints failed, continuing without OSM data")
    return None


def create_human_food_polygons(state_name="massachusetts", state_fips="25"):
    """
    Create human food farm polygons from CDL + OSM.

    Args:
        state_name: State name (lowercase)
        state_fips: 2-digit FIPS code

    Returns:
        True if successful, False otherwise
    """

    state_dir = DATA_OUT / state_name

    print(f"\n{'='*70}")
    print(f"CREATING HUMAN FOOD FARM POLYGONS: {state_name.upper()}")
    print(f"{'='*70}\n")

    # Check for CDL raster (try both naming conventions)
    cdl_clipped_path = DATA_INT / f"{state_name}_cdl_clipped.tif"
    if not cdl_clipped_path.exists():
        # Try alternate naming: cdl_{state}.tif
        cdl_clipped_path = DATA_INT / f"cdl_{state_name}.tif"
        if not cdl_clipped_path.exists():
            print(f"ERROR: Missing CDL raster")
            print(f"Tried: {DATA_INT / f'{state_name}_cdl_clipped.tif'}")
            print(f"Tried: {DATA_INT / f'cdl_{state_name}.tif'}")
            print(f"You must clip the CDL raster to the state boundary first.")
            return False

    # Load state boundary
    boundary_path = state_dir / "boundary.geojson"
    if not boundary_path.exists():
        print(f"ERROR: Missing state boundary: {boundary_path}")
        return False

    print(f"[1/4] Loading state boundary...")
    boundary = gpd.read_file(boundary_path)
    bbox = boundary.total_bounds  # minx, miny, maxx, maxy
    print(f"  ✓ Bounding box: {bbox}")

    print(f"\n[2/4] Converting CDL raster to polygons (human food crops only)...")
    print(f"  Reading {cdl_clipped_path}...")

    polygons_cdl = []

    with rasterio.open(cdl_clipped_path) as src:
        # Read raster
        raster = src.read(1)
        transform = src.transform

        print(f"  Raster shape: {raster.shape}")
        print(f"  Unique CDL codes: {len(np.unique(raster))}")

        # Create binary mask for human food crops
        human_food_mask = np.zeros_like(raster, dtype=np.uint8)
        for crop_code in np.unique(raster):
            if is_human_food_crop(int(crop_code)):
                human_food_mask[raster == crop_code] = crop_code

        # Count human food pixels
        human_food_pixels = np.sum(human_food_mask > 0)
        total_pixels = raster.size
        print(f"  Human food pixels: {human_food_pixels:,} ({human_food_pixels/total_pixels*100:.1f}% of raster)")

        # Vectorize human food crops
        print(f"  Vectorizing raster to polygons...")
        for geom, value in shapes(human_food_mask, transform=transform):
            if value > 0:  # Only human food crops
                polygon = shape(geom)
                crop_name = get_crop_name(int(value))

                polygons_cdl.append({
                    'geometry': polygon,
                    'cdl_code': int(value),
                    'crop_name': crop_name,
                    'source': 'cdl'
                })

        print(f"  ✓ Created {len(polygons_cdl):,} CDL polygons")

    # Create GeoDataFrame
    if polygons_cdl:
        gdf_cdl = gpd.GeoDataFrame(polygons_cdl, crs=src.crs)
        # Convert to WGS84
        if gdf_cdl.crs != 'EPSG:4326':
            gdf_cdl = gdf_cdl.to_crs('EPSG:4326')
    else:
        gdf_cdl = gpd.GeoDataFrame(columns=['geometry', 'cdl_code', 'crop_name', 'source'], crs='EPSG:4326')

    print(f"\n[3/4] Fetching OSM farm features...")

    # Fetch OSM farms
    osm_bbox = (bbox[0], bbox[1], bbox[2], bbox[3])  # minlon, minlat, maxlon, maxlat
    gdf_osm = fetch_osm_farms(osm_bbox)

    polygons_osm = []
    if gdf_osm is not None and len(gdf_osm) > 0:
        # Clip to state boundary
        gdf_osm_clipped = gpd.clip(gdf_osm, boundary)

        # Add metadata
        for idx, row in gdf_osm_clipped.iterrows():
            polygons_osm.append({
                'geometry': row.geometry,
                'cdl_code': None,
                'crop_name': row.get('landuse', 'farmland'),
                'source': 'osm'
            })

        print(f"  ✓ Added {len(polygons_osm):,} OSM farm polygons")
    else:
        print(f"  No OSM farms retrieved")

    print(f"\n[4/4] Merging and finalizing...")

    # Combine CDL (already converted to WGS84) and OSM
    gdf_list = []
    if len(gdf_cdl) > 0:
        gdf_list.append(gdf_cdl)
    if polygons_osm:
        gdf_osm_combined = gpd.GeoDataFrame(polygons_osm, crs='EPSG:4326')
        gdf_list.append(gdf_osm_combined)

    if gdf_list:
        gdf_combined = gpd.GeoDataFrame(pd.concat(gdf_list, ignore_index=True), crs='EPSG:4326')
    else:
        gdf_combined = gpd.GeoDataFrame(columns=['geometry', 'cdl_code', 'crop_name', 'source'], crs='EPSG:4326')

    # Calculate area in acres (project to equal-area first)
    gdf_proj = gdf_combined.to_crs(5070)  # NAD83 Albers
    area_m2 = gdf_proj.geometry.area
    gdf_combined['area_acres'] = np.round(area_m2 * METERS_TO_ACRES, 2)

    # Save
    output_path = state_dir / "farm_polygons_human_food.geojson"
    gdf_combined.to_file(output_path, driver="GeoJSON")

    print(f"\n{'='*70}")
    print(f"HUMAN FOOD POLYGONS COMPLETE")
    print(f"{'='*70}")
    print(f"\n✓ Saved to: {output_path}")
    print(f"  Total polygons: {len(gdf_combined):,}")
    print(f"    CDL: {len(polygons_cdl):,}")
    print(f"    OSM: {len(polygons_osm):,}")
    print(f"  Total area: {gdf_combined['area_acres'].sum():,.0f} acres")

    if len(gdf_combined) > 0:
        print(f"\nTop 10 crops by area:")
        crop_areas = gdf_combined.groupby('crop_name')['area_acres'].sum().sort_values(ascending=False)
        for crop, area in crop_areas.head(10).items():
            print(f"  {crop:25s}: {area:>12,.0f} acres")

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Create human food farm polygons from CDL+OSM')
    parser.add_argument('--state', required=True, help='State name (lowercase)')
    parser.add_argument('--state-fips', required=True, help='2-digit FIPS code')

    args = parser.parse_args()

    success = create_human_food_polygons(state_name=args.state, state_fips=args.state_fips)
    sys.exit(0 if success else 1)
