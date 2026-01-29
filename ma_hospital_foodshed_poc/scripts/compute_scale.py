"""
Compute Scale Dimension: Total acreage of human food crops per block group.

This dimension measures the raw productive capacity for human food in each area.
It uses CDL+OSM polygons filtered to only include crops grown for direct human
consumption (vegetables, fruits, grains for human use, etc.).

Input:
    - farm_polygons_human_food.geojson (CDL+OSM filtered for human food)
    - population_density.geojson (block groups)

Output:
    - blockgroup_scale.geojson

Properties added:
    - human_food_acres: Total acres of human food crops
    - human_food_area_km2: Total km² of human food crops
    - scale_raw: Raw neighbor-aware acreage value (focal + 50% neighbor mean)
    - scale_normalized: 0-100 score (percentile-based within state) [backward compat]
    - scale_normalized_state: Same as scale_normalized (explicit state label)
    - scale_normalized_national: 0-100 score using fixed national cap
    - scale_per_capita: Acres per 1000 people (for reference)

Usage:
    python scripts/compute_scale.py --state massachusetts
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import argparse

# Import national caps for cross-state normalization
from national_caps import SCALE_CAP, normalize_national

ROOT = Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "data_out"

# Constants
METERS_TO_ACRES = 0.000247105
KM2_TO_ACRES = 247.105


def compute_scale(state_name="massachusetts"):
    """
    Compute scale dimension for all block groups in a state.

    Args:
        state_name: State name (lowercase, used for file paths)

    Returns:
        True if successful, False otherwise
    """

    state_dir = DATA_OUT / state_name

    print(f"\n{'='*70}")
    print(f"COMPUTING SCALE DIMENSION: {state_name.upper()}")
    print(f"{'='*70}\n")

    # Load farm polygons (human food only)
    farm_polygons_path = state_dir / "farm_polygons_human_food.geojson"
    if not farm_polygons_path.exists():
        print(f"ERROR: Missing input file: {farm_polygons_path}")
        print("You must run create_human_food_polygons.py first.")
        return False

    print(f"[1/4] Loading human food farm polygons...")
    farm_polygons = gpd.read_file(farm_polygons_path)
    print(f"  ✓ Loaded {len(farm_polygons):,} polygons")

    # Load block groups
    bg_path = state_dir / "population_density.geojson"
    if not bg_path.exists():
        print(f"ERROR: Missing input file: {bg_path}")
        return False

    print(f"\n[2/4] Loading block groups...")
    bg_gdf = gpd.read_file(bg_path)
    print(f"  ✓ Loaded {len(bg_gdf):,} block groups")

    # Ensure same CRS
    if farm_polygons.crs != bg_gdf.crs:
        print(f"  Reprojecting farm polygons to match block groups...")
        farm_polygons = farm_polygons.to_crs(bg_gdf.crs)

    # Project to equal-area CRS for accurate area calculations (NAD83 / Conus Albers)
    print(f"\n[3/4] Projecting to equal-area CRS for area calculations...")
    bg_proj = bg_gdf.to_crs(5070)
    polys_proj = farm_polygons.to_crs(5070)

    print(f"\n[4/4] Computing scale metrics for each block group...")

    # Initialize result arrays
    human_food_area_m2 = []

    for idx, bg_row in bg_proj.iterrows():
        bg_geom = bg_row.geometry

        # Find intersecting polygons
        intersecting = polys_proj[polys_proj.intersects(bg_geom)]

        if len(intersecting) == 0:
            human_food_area_m2.append(0.0)
            continue

        # Calculate intersection areas
        total_area_m2 = 0.0

        for _, poly_row in intersecting.iterrows():
            try:
                intersection = bg_geom.intersection(poly_row.geometry)
                if intersection.is_empty:
                    continue

                # Area in square meters
                area_m2 = intersection.area
                total_area_m2 += area_m2

            except Exception as e:
                print(f"  Warning: Intersection error at block group {idx}: {e}")
                continue

        human_food_area_m2.append(total_area_m2)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups...")

    # Convert to acres and km²
    human_food_area_m2_arr = np.array(human_food_area_m2)
    human_food_acres = human_food_area_m2_arr * METERS_TO_ACRES
    human_food_km2 = human_food_area_m2_arr / 1_000_000

    # Add to GeoDataFrame
    bg_gdf['human_food_acres'] = np.round(human_food_acres, 2)
    bg_gdf['human_food_area_km2'] = np.round(human_food_km2, 4)
    bg_gdf['scale_raw'] = np.round(human_food_acres, 2)  # Same as acres for now

    # Calculate per-capita metric (acres per 1000 people)
    population = bg_gdf['pop'].values
    scale_per_capita = np.zeros(len(bg_gdf))
    mask = population > 0
    scale_per_capita[mask] = (human_food_acres[mask] / population[mask]) * 1000
    bg_gdf['scale_per_capita'] = np.round(scale_per_capita, 4)

    print(f"\n[4.5/4] Computing buffer-based neighbor-aware scale scores...")

    # Use 8 km (~5 mile) buffer for neighborhood definition
    BUFFER_KM = 8.0

    # Build spatial index for neighbor lookups
    from shapely.strtree import STRtree

    # Project to equal-area CRS for accurate distance buffering
    bg_proj = bg_gdf.to_crs(5070)
    geometries_proj = bg_proj.geometry.values
    tree = STRtree(geometries_proj)

    scale_neighbor_aware = []

    for idx, bg_row in bg_proj.iterrows():
        focal_geom = bg_row.geometry
        focal_acres = human_food_acres[idx]

        # Create buffer around block group centroid
        buffer_m = BUFFER_KM * 1000
        centroid = focal_geom.centroid
        buffer_geom = centroid.buffer(buffer_m)

        # Find block groups within buffer
        possible_neighbors_idx = tree.query(buffer_geom)

        neighbor_acres = []
        for neighbor_idx in possible_neighbors_idx:
            if neighbor_idx == idx:
                continue  # Skip self

            neighbor_geom = geometries_proj[neighbor_idx]

            # Check if block group intersects buffer
            if buffer_geom.intersects(neighbor_geom):
                neighbor_acres.append(human_food_acres[neighbor_idx])

        # Compute neighbor-aware score
        # Focal + 50% of mean neighbor acres
        if len(neighbor_acres) > 0:
            neighbor_contribution = 0.5 * np.mean(neighbor_acres)
        else:
            neighbor_contribution = 0.0

        scale_neighbor_aware.append(focal_acres + neighbor_contribution)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups (buffer: {BUFFER_KM} km)...")

    scale_neighbor_aware_arr = np.array(scale_neighbor_aware)
    bg_gdf['scale_neighbor_aware'] = np.round(scale_neighbor_aware_arr, 2)

    # Normalize to 0-100 using percentile rank on neighbor-aware scores
    # This ensures equal distribution across the score range
    if scale_neighbor_aware_arr.max() > 0:
        # Use scipy for percentile rank if available, otherwise manual calculation
        try:
            from scipy.stats import rankdata
            percentile_ranks = rankdata(scale_neighbor_aware_arr, method='average') / len(scale_neighbor_aware_arr)
        except ImportError:
            # Manual percentile calculation
            sorted_indices = np.argsort(scale_neighbor_aware_arr)
            ranks = np.empty_like(sorted_indices)
            ranks[sorted_indices] = np.arange(len(scale_neighbor_aware_arr))
            percentile_ranks = (ranks + 1) / len(scale_neighbor_aware_arr)

        scale_normalized = percentile_ranks * 100
    else:
        scale_normalized = np.zeros(len(bg_gdf))

    bg_gdf['scale_normalized'] = np.round(scale_normalized, 2)

    # Add explicit state-normalized field (same as scale_normalized)
    bg_gdf['scale_normalized_state'] = bg_gdf['scale_normalized']

    # Add national-normalized field using fixed cap
    scale_normalized_national = normalize_national(scale_neighbor_aware_arr, SCALE_CAP)
    bg_gdf['scale_normalized_national'] = np.round(scale_normalized_national, 2)

    # Update scale_raw to use neighbor-aware value (not just focal acres)
    bg_gdf['scale_raw'] = np.round(scale_neighbor_aware_arr, 2)

    # Save output
    output_path = state_dir / "blockgroup_scale.geojson"
    bg_gdf.to_file(output_path, driver="GeoJSON")

    print(f"\n{'='*70}")
    print(f"SCALE DIMENSION COMPLETE")
    print(f"{'='*70}")
    print(f"\n✓ Saved to: {output_path}")
    print(f"  Block groups: {len(bg_gdf):,}")

    # Statistics
    print(f"\nScale Statistics:")
    print(f"  Total human food acres: {human_food_acres.sum():,.0f}")
    print(f"  Mean acres per block group: {human_food_acres.mean():,.2f}")
    print(f"  Median acres: {np.median(human_food_acres):,.2f}")
    print(f"  Max acres: {human_food_acres.max():,.2f}")
    print(f"  Block groups with >0 acres: {np.sum(human_food_acres > 0):,} ({np.sum(human_food_acres > 0)/len(bg_gdf)*100:.1f}%)")

    print(f"\nScale Score Distribution:")
    print(f"  Mean: {scale_normalized.mean():.2f}")
    print(f"  Median: {np.median(scale_normalized):.2f}")
    print(f"  Std Dev: {scale_normalized.std():.2f}")
    print(f"  25th percentile: {np.percentile(scale_normalized, 25):.2f}")
    print(f"  75th percentile: {np.percentile(scale_normalized, 75):.2f}")
    print(f"  95th percentile: {np.percentile(scale_normalized, 95):.2f}")

    print(f"\nScore Distribution by Decile:")
    for i in range(0, 100, 10):
        count = np.sum((scale_normalized >= i) & (scale_normalized < i+10))
        print(f"  {i:3d}-{i+10:3d}: {count:5,} block groups")

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Compute scale dimension for farmshed analysis')
    parser.add_argument('--state', default='massachusetts', help='State name (lowercase)')

    args = parser.parse_args()

    success = compute_scale(state_name=args.state)
    sys.exit(0 if success else 1)
