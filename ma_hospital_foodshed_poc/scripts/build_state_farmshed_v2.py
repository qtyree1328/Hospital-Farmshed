"""
Hospital Farmshed Analysis v2.0 - Main Pipeline
================================================

Single-function workflow with 4-dimensional scoring:
  - Scale: Raw productive capacity for human food
  - Diversity: Variety of food products available
  - Quality: Sustainable production density (organic/regenerative)
  - Accessibility: Distribution infrastructure (CSAs/markets)

This script orchestrates the entire pipeline from raw data to hospital scores.

Usage:
    python scripts/build_state_farmshed_v2.py --state-fips 25 --state-name massachusetts

Outputs (in data_out/{state_name}/):
    - boundary.geojson
    - hospitals.geojson
    - population_density.geojson
    - farm_points_unified.geojson         # All point data
    - farm_polygons_human_food.geojson    # CDL+OSM filtered
    - blockgroup_scale.geojson            # Scale dimension
    - blockgroup_diversity.geojson        # Diversity dimension
    - blockgroup_quality.geojson          # Quality dimension
    - blockgroup_accessibility.geojson    # Accessibility dimension
    - farmshed_combined.geojson           # All 4 scores combined
    - hospitals_with_farmshed.geojson     # Final output
"""

import sys
import subprocess
from pathlib import Path
import argparse
import geopandas as gpd
import pandas as pd
import requests
import rasterio
from rasterio.mask import mask as rio_mask
import numpy as np
from tqdm import tqdm
import time

# Add scripts directory to path
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from utils import download_file, unzip
from Data_access_code import get_block_groups_with_population
import json

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data_raw"
DATA_INT = ROOT / "data_intermediate"
DATA_OUT = ROOT / "data_out"

# State FIPS codes (reference only - pipeline works for ALL U.S. states)
STATE_FIPS_REFERENCE = {
    # Northeast
    "09": "connecticut", "10": "delaware", "23": "maine", "25": "massachusetts",
    "33": "new_hampshire", "34": "new_jersey", "36": "new_york",
    "42": "pennsylvania", "44": "rhode_island", "50": "vermont",
    # Any other state works too - just provide FIPS and name!
    # Examples: "06": "california", "48": "texas", "12": "florida"
}

# Two-letter state codes (REQUIRED for correct hospital filtering and farm output naming)
STATE_ABBR = {
    "connecticut": "ct", "delaware": "de", "maine": "me", "maryland": "md",
    "massachusetts": "ma", "new_hampshire": "nh", "new_jersey": "nj",
    "new_york": "ny", "new york": "ny", "ohio": "oh", "pennsylvania": "pa",
    "rhode_island": "ri", "vermont": "vt", "west_virginia": "wv",
}


def update_states_json(state_fips, state_name):
    """
    Add a state to data_out/states.json if not already present.

    Args:
        state_fips: 2-digit FIPS code (e.g., "39")
        state_name: State name in lowercase with underscores (e.g., "ohio")

    Returns:
        True if updated or already present, False on error
    """
    states_file = DATA_OUT / "states.json"

    # Generate display name: "new_hampshire" -> "New Hampshire"
    display_name = state_name.replace("_", " ").title()

    # Load existing states.json or create new structure
    if states_file.exists():
        try:
            with open(states_file, 'r') as f:
                data = json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            print(f"  Warning: Could not read states.json, creating new: {e}")
            data = {"states": []}
    else:
        data = {"states": []}

    # Check if state already exists (by FIPS code)
    existing_fips = {s.get("fips") for s in data.get("states", [])}

    if state_fips in existing_fips:
        print(f"  ✓ State already in states.json: {display_name}")
        return True

    # Add new state entry
    new_entry = {
        "fips": state_fips,
        "name": state_name,
        "display_name": display_name
    }
    data["states"].append(new_entry)

    # Sort alphabetically by display_name
    data["states"] = sorted(data["states"], key=lambda x: x.get("display_name", ""))

    # Write back
    try:
        with open(states_file, 'w') as f:
            json.dump(data, f, indent=2)
        print(f"  ✓ Added to states.json: {display_name}")
        return True
    except IOError as e:
        print(f"  ✗ Failed to update states.json: {e}")
        return False


def ensure_dirs(state_name):
    """Create necessary directories."""
    state_dir = DATA_OUT / state_name
    for p in [DATA_RAW, DATA_INT, DATA_OUT, state_dir]:
        p.mkdir(parents=True, exist_ok=True)
    return state_dir


def get_state_boundary(state_fips, state_name):
    """Download and extract state boundary."""
    state_dir = DATA_OUT / state_name
    out_path = state_dir / "boundary.geojson"

    if out_path.exists():
        print(f"  ✓ Cached: boundary.geojson")
        return gpd.read_file(out_path)

    url = "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_state_500k.zip"
    zip_path = DATA_RAW / "cb_us_state.zip"
    shp_dir = DATA_RAW / "cb_us_state"

    if not shp_dir.exists():
        print(f"  → Downloading TIGER state boundaries...")
        download_file(url, zip_path)
        print(f"  → Extracting...")
        unzip(zip_path, shp_dir)

    print(f"  → Loading state boundary (FIPS {state_fips})...")
    shapefile = next(shp_dir.glob("*.shp"))
    states = gpd.read_file(shapefile)
    state = states[states["STATEFP"] == state_fips].copy()
    state = state.to_crs(4326)
    state.to_file(out_path, driver="GeoJSON")

    print(f"  ✓ Complete: {len(state)} features")
    return state


def get_hospitals(state_boundary, state_name):
    """Extract hospitals from CMS Hospital General Information dataset."""
    state_dir = DATA_OUT / state_name
    out_path = state_dir / "hospitals.geojson"

    if out_path.exists():
        hospitals = gpd.read_file(out_path)
        print(f"  ✓ Cached: {len(hospitals)} hospitals")
        return hospitals

    # CMS Hospital dataset (geocoded)
    cms_path = DATA_RAW / "Hospital_General_Information_Geocoded.csv"
    if not cms_path.exists():
        print(f"  ✗ ERROR: CMS hospital file not found")
        print(f"    Expected: {cms_path}")
        return None

    # Get state abbreviation for filtering
    state_abbr = STATE_ABBR.get(state_name, state_name[:2].upper()).upper()

    print(f"  → Loading CMS hospitals for state: {state_abbr}...")

    # Load CSV
    df = pd.read_csv(cms_path, dtype=str)

    # Filter by state
    df_state = df[df['State'] == state_abbr].copy()

    if len(df_state) == 0:
        print(f"  ✗ ERROR: No hospitals found for state {state_abbr}")
        return None

    # Convert coordinates to float
    df_state['Latitude'] = pd.to_numeric(df_state['Latitude'], errors='coerce')
    df_state['Longitude'] = pd.to_numeric(df_state['Longitude'], errors='coerce')

    # Drop rows with missing coordinates
    df_state = df_state.dropna(subset=['Latitude', 'Longitude'])

    # Create GeoDataFrame
    from shapely.geometry import Point
    geometry = [Point(xy) for xy in zip(df_state['Longitude'], df_state['Latitude'])]

    # Map CMS fields to standardized property names
    hospitals = gpd.GeoDataFrame({
        'facility_id': df_state['Facility ID'],
        'name': df_state['Facility Name'],
        'address': df_state['Address'],
        'city': df_state['City/Town'],
        'state': df_state['State'],
        'zip_code': df_state['ZIP Code'],
        'county': df_state['County/Parish'],
        'phone': df_state['Telephone Number'],
        'hospital_type': df_state['Hospital Type'],
        'ownership': df_state['Hospital Ownership'],
        'emergency': df_state['Emergency Services'],
        'birthing_friendly': df_state['Meets criteria for birthing friendly designation'],
        'rating': df_state['Hospital overall rating'],
    }, geometry=geometry, crs="EPSG:4326")

    # Clip to state boundary (in case coordinates are slightly off)
    hospitals = gpd.clip(hospitals, state_boundary)

    hospitals.to_file(out_path, driver="GeoJSON")

    print(f"  ✓ Complete: {len(hospitals)} hospitals")
    return hospitals


def get_population_density(state_fips, state_name):
    """Download block groups with population data."""
    state_dir = DATA_OUT / state_name
    out_path = state_dir / "population_density.geojson"

    if out_path.exists():
        bg_gdf = gpd.read_file(out_path)
        print(f"  ✓ Cached: {len(bg_gdf):,} block groups")
        return bg_gdf

    print(f"  → Downloading TIGER block groups (FIPS {state_fips})...")
    print(f"  → Fetching Census population data (ACS 5-year)...")
    bg_gdf = get_block_groups_with_population(state_fips, year=2023)

    if bg_gdf is None or len(bg_gdf) == 0:
        print(f"  ✗ ERROR: Failed to get block groups")
        return None

    # Validate population fields
    if 'pop' not in bg_gdf.columns or 'pop_density' not in bg_gdf.columns:
        print(f"  ✗ ERROR: Population fields missing (pop/pop_density)")
        return None

    # If population is all zeros, fail fast (better to retry than propagate bad scores)
    if bg_gdf['pop'].fillna(0).sum() == 0:
        print(f"  ✗ ERROR: Population data appears empty (total pop = 0).")
        return None

    bg_gdf.to_file(out_path, driver="GeoJSON")
    print(f"  ✓ Complete: {len(bg_gdf):,} block groups")
    return bg_gdf


def clip_cdl_raster(state_boundary, state_name):
    """Clip CDL raster to state boundary."""
    # Check both naming conventions
    cdl_clipped = DATA_INT / f"{state_name}_cdl_clipped.tif"
    cdl_alternate = DATA_INT / f"cdl_{state_name}.tif"

    if cdl_clipped.exists() or cdl_alternate.exists():
        print(f"  ✓ Cached: CDL raster")
        return True

    # Path to national CDL raster
    cdl_national = DATA_RAW / "2024_10m_cdls" / "2024_10m_cdls.tif"

    if not cdl_national.exists():
        print(f"  ✗ ERROR: CDL raster not found")
        print(f"    Expected: {cdl_national}")
        return False

    print(f"  → Clipping national CDL to state boundary...")

    with rasterio.open(cdl_national) as src:
        # Project boundary to match CDL CRS (usually EPSG:5070 Albers Equal Area)
        boundary_proj = state_boundary.to_crs(src.crs)
        # Clip
        out_image, out_transform = rio_mask(src, boundary_proj.geometry, crop=True)
        out_meta = src.meta.copy()
        out_meta.update({
            "driver": "GTiff",
            "height": out_image.shape[1],
            "width": out_image.shape[2],
            "transform": out_transform,
            "compress": "lzw"
        })

        with rasterio.open(cdl_clipped, "w", **out_meta) as dest:
            dest.write(out_image)

    print(f"  ✓ Complete: {out_image.shape[2]} x {out_image.shape[1]} pixels")
    return True


def run_farm_pipeline(state_name):
    """Run farm_pipeline_complete.py to create unified farm points."""
    state_dir = DATA_OUT / state_name
    out_path = state_dir / "farm_points_unified.geojson"

    if out_path.exists():
        with open(out_path) as f:
            import json
            data = json.load(f)
            count = len(data.get('features', []))
        print(f"  ✓ Cached: {count:,} farm points")
        return True

    # Run farm_pipeline_complete.py
    pipeline_script = SCRIPT_DIR / "farm_pipeline_complete.py"

    if not pipeline_script.exists():
        print(f"  ✗ ERROR: farm_pipeline_complete.py not found")
        return False

    print(f"  → Running farm_pipeline_complete.py")
    print(f"  → Web-scraping LocalHarvest + merging with Rodale & Regenerative")
    print()

    try:
        result = subprocess.run(
            ["python3", str(pipeline_script), "--state-name", state_name],
            cwd=str(ROOT),
            timeout=600
        )

        if result.returncode == 0:
            # Look for output file (e.g., ma_farms_complete.geojson)
            state_key = state_name.replace("_", " ").lower()
            state_code = STATE_ABBR.get(state_key, STATE_ABBR.get(state_key.replace(" ", "_"), state_name[:2].lower()))
            output_file = ROOT / f"{state_code}_farms_complete.geojson"

            if output_file.exists():
                import shutil
                shutil.move(str(output_file), str(out_path))
                with open(out_path) as f:
                    import json
                    data = json.load(f)
                    count = len(data.get('features', []))
                print(f"\n  ✓ Complete: {count:,} farm points")
                return True
            else:
                print(f"\n  ✗ ERROR: Expected output not found: {output_file}")
                return False
        else:
            print(f"\n  ✗ ERROR: farm_pipeline_complete.py failed")
            return False

    except subprocess.TimeoutExpired:
        print(f"\n  ✗ ERROR: Pipeline timed out (>10 minutes)")
        return False
    except Exception as e:
        print(f"\n  ✗ ERROR: {e}")
        return False


def create_human_food_polygons_wrapper(state_name, state_fips):
    """Run create_human_food_polygons.py."""
    state_dir = DATA_OUT / state_name
    out_path = state_dir / "farm_polygons_human_food.geojson"

    if out_path.exists():
        with open(out_path) as f:
            import json
            data = json.load(f)
            count = len(data.get('features', []))
        print(f"  ✓ Cached: {count:,} farm polygons")
        return True

    print(f"  → Converting CDL raster to polygons...")
    print(f"  → Filtering for human food crops only...")
    print(f"  → Fetching OSM farm polygons...")
    from create_human_food_polygons import create_human_food_polygons
    result = create_human_food_polygons(state_name, state_fips)

    if result and out_path.exists():
        with open(out_path) as f:
            import json
            data = json.load(f)
            count = len(data.get('features', []))
        print(f"  ✓ Complete: {count:,} farm polygons")

    return result


def run_dimension_script(script_name, state_name, description):
    """Run a dimension computation script."""
    script_path = SCRIPT_DIR / script_name

    if not script_path.exists():
        print(f"ERROR: Script not found: {script_path}")
        return False

    print(f"\nRunning {description}...")

    try:
        result = subprocess.run(
            ["python3", str(script_path), "--state", state_name],
            capture_output=False,  # Show output in real-time
            timeout=600
        )

        if result.returncode == 0:
            return True
        else:
            print(f"ERROR: {script_name} failed with code {result.returncode}")
            return False

    except subprocess.TimeoutExpired:
        print(f"ERROR: {script_name} timed out")
        return False
    except Exception as e:
        print(f"ERROR: {script_name} failed: {e}")
        return False


def build_state_farmshed_v2(state_fips, state_name):
    """
    Complete farmshed analysis pipeline for a state.

    Args:
        state_fips: 2-digit FIPS code
        state_name: State name (lowercase)

    Returns:
        True if successful, False otherwise
    """

    print(f"\n{'═'*70}")
    print(f"║ HOSPITAL FARMSHED ANALYSIS v2.0")
    print(f"║ State: {state_name.upper()} (FIPS: {state_fips})")
    print(f"{'═'*70}\n")

    # Create directories
    state_dir = ensure_dirs(state_name)

    # Define all steps
    steps = [
        ("State Boundary", lambda: get_state_boundary(state_fips, state_name)),
        ("Hospitals", lambda: get_hospitals(get_state_boundary(state_fips, state_name), state_name)),
        ("Block Groups & Population", lambda: get_population_density(state_fips, state_name)),
        ("CDL Raster Clipping", lambda: clip_cdl_raster(get_state_boundary(state_fips, state_name), state_name)),
        ("Farm Points (Rodale + Regenerative)", lambda: run_farm_pipeline(state_name)),
        ("Farm Polygons (CDL Human Food)", lambda: create_human_food_polygons_wrapper(state_name, state_fips)),
        ("SCALE Dimension", lambda: run_dimension_script("compute_scale.py", state_name, "Scale")),
        ("DIVERSITY Dimension", lambda: run_dimension_script("compute_diversity.py", state_name, "Diversity")),
        ("QUALITY Dimension", lambda: run_dimension_script("compute_quality.py", state_name, "Quality")),
        ("ACCESSIBILITY Dimension", lambda: run_dimension_script("compute_accessibility.py", state_name, "Accessibility")),
        ("COMBINED Farmshed", lambda: run_dimension_script("compute_combined_farmshed.py", state_name, "Combined")),
        ("Hospital Assignment", lambda: run_dimension_script("compute_hospital_farmshed_v2.py", state_name, "Hospital"))
    ]

    # Run pipeline with progress bar
    print(f"Running {len(steps)}-step pipeline...\n")

    for idx, (step_name, step_func) in enumerate(steps, 1):
        print(f"[{idx}/{len(steps)}] {step_name}")
        print(f"{'─'*70}")

        result = step_func()

        # Check if step failed (only fail on critical steps)
        if result is False and idx <= 6:  # Steps 1-6 are critical
            print(f"\n✗ PIPELINE FAILED at step {idx}: {step_name}")
            return False

        print()  # Blank line between steps

    # Success!
    print(f"{'═'*70}")
    print(f"✓ PIPELINE COMPLETE")
    print(f"{'═'*70}\n")

    final_output = state_dir / "hospitals_with_farmshed.geojson"
    print(f"Output directory: {state_dir}")
    print(f"Final file: {final_output.name}\n")

    # Auto-register state in states.json for web app
    print(f"Updating web app registry...")
    update_states_json(state_fips, state_name)
    print()

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description='Hospital Farmshed Analysis v2.0 - Complete pipeline',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python scripts/build_state_farmshed_v2.py --state-fips 25 --state-name massachusetts
    python scripts/build_state_farmshed_v2.py --state-fips 36 --state-name new_york
    python scripts/build_state_farmshed_v2.py --state-fips 50 --state-name vermont

Northeast States:
    09: connecticut
    23: maine
    25: massachusetts
    33: new_hampshire
    34: new_jersey
    36: new_york
    42: pennsylvania
    44: rhode_island
    50: vermont
        """
    )
    parser.add_argument('--state-fips', required=True, help='2-digit state FIPS code')
    parser.add_argument('--state-name', required=True, help='State name (lowercase, use _ for spaces)')

    args = parser.parse_args()

    success = build_state_farmshed_v2(args.state_fips, args.state_name)
    sys.exit(0 if success else 1)
