"""
Compute Quality Dimension: Density of organic and regenerative farms.

This dimension measures the concentration of farms using sustainable practices
(organic certification, regenerative agriculture). It uses point data from
LocalHarvest, Rodale, and other sources.

Input:
    - farm_points_unified.geojson
    - population_density.geojson (block groups)

Output:
    - blockgroup_quality.geojson

Properties added:
    - organic_count: Number of organic farms/operations
    - regenerative_count: Number of regenerative farms
    - quality_count: Total unique sustainable operations
    - quality_density: quality_count / block_area_km2
    - quality_neighbor_aware: focal + 0.5 * mean(neighbors)
    - quality_raw: Raw neighbor-aware density value
    - quality_normalized: 0-100 score (percentile within state) [backward compat]
    - quality_normalized_state: Same as quality_normalized (explicit state label)
    - quality_normalized_national: 0-100 score using fixed national cap

Usage:
    python scripts/compute_quality.py --state massachusetts
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import argparse
from shapely.strtree import STRtree

# Import national caps for cross-state normalization
from national_caps import QUALITY_CAP, normalize_national

ROOT = Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "data_out"


def compute_quality(state_name="massachusetts"):
    """
    Compute quality dimension for all block groups in a state.

    Args:
        state_name: State name (lowercase, used for file paths)

    Returns:
        True if successful, False otherwise
    """

    state_dir = DATA_OUT / state_name

    print(f"\n{'='*70}")
    print(f"COMPUTING QUALITY DIMENSION: {state_name.upper()}")
    print(f"{'='*70}\n")

    # Load farm points
    farm_points_path = state_dir / "farm_points_unified.geojson"
    if not farm_points_path.exists():
        print(f"ERROR: Missing input file: {farm_points_path}")
        print("You must run farm_pipeline_complete.py first.")
        return False

    print(f"[1/4] Loading farm points...")
    farm_points = gpd.read_file(farm_points_path)
    print(f"  ✓ Loaded {len(farm_points):,} farm points")

    # Load block groups
    bg_path = state_dir / "population_density.geojson"
    if not bg_path.exists():
        print(f"ERROR: Missing input file: {bg_path}")
        return False

    print(f"\n[2/4] Loading block groups...")
    bg_gdf = gpd.read_file(bg_path)
    print(f"  ✓ Loaded {len(bg_gdf):,} block groups")

    # Ensure same CRS
    if farm_points.crs != bg_gdf.crs:
        farm_points = farm_points.to_crs(bg_gdf.crs)

    # Project to equal-area for density calculations
    bg_proj = bg_gdf.to_crs(5070)
    points_proj = farm_points.to_crs(5070)

    # Calculate block group areas in km²
    bg_areas_km2 = bg_proj.geometry.area / 1_000_000

    print(f"\n[3/4] Computing quality metrics for each block group...")

    # Initialize result arrays
    organic_counts = []
    regenerative_counts = []
    quality_counts = []
    quality_densities = []

    for idx, bg_row in bg_proj.iterrows():
        bg_geom = bg_row.geometry
        bg_area_km2 = bg_areas_km2[idx]

        # Find points within block group
        points_in_bg = points_proj[points_proj.within(bg_geom)]

        # Track unique quality farms (avoid double-counting)
        quality_farm_ids = set()
        organic_count = 0
        regenerative_count = 0

        for _, point_row in points_in_bg.iterrows():
            farm_id = point_row.get('id', '')

            # Check organic status
            is_organic = point_row.get('is_organic', False)
            is_regenerative = point_row.get('is_regenerative', False)

            # Convert string booleans if necessary
            if isinstance(is_organic, str):
                is_organic = is_organic.lower() in ['true', '1', 'yes']
            if isinstance(is_regenerative, str):
                is_regenerative = is_regenerative.lower() in ['true', '1', 'yes']

            # Count and track
            if is_organic:
                organic_count += 1
                quality_farm_ids.add(farm_id)

            if is_regenerative:
                regenerative_count += 1
                quality_farm_ids.add(farm_id)

        quality_count = len(quality_farm_ids)

        # Calculate density (farms per km²)
        if bg_area_km2 > 0:
            density = quality_count / bg_area_km2
        else:
            density = 0.0

        organic_counts.append(organic_count)
        regenerative_counts.append(regenerative_count)
        quality_counts.append(quality_count)
        quality_densities.append(density)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups...")

    # Add to GeoDataFrame
    bg_gdf['organic_count'] = organic_counts
    bg_gdf['regenerative_count'] = regenerative_counts
    bg_gdf['quality_count'] = quality_counts
    bg_gdf['quality_density'] = np.round(quality_densities, 6)

    print(f"\n[4/4] Computing buffer-based neighbor-aware quality scores...")

    # Use 8 km (~5 mile) buffer for neighborhood definition
    BUFFER_KM = 8.0

    # Build spatial index for neighbor lookups
    # Project to equal-area CRS for accurate distance buffering
    bg_proj = bg_gdf.to_crs(5070)
    geometries_proj = bg_proj.geometry.values
    tree = STRtree(geometries_proj)

    quality_neighbor_aware = []

    for idx, bg_row in bg_proj.iterrows():
        focal_geom = bg_row.geometry
        focal_density = quality_densities[idx]

        # Create buffer around block group centroid
        buffer_m = BUFFER_KM * 1000
        centroid = focal_geom.centroid
        buffer_geom = centroid.buffer(buffer_m)

        # Find block groups within buffer
        possible_neighbors_idx = tree.query(buffer_geom)

        neighbor_densities = []
        for neighbor_idx in possible_neighbors_idx:
            if neighbor_idx == idx:
                continue  # Skip self

            neighbor_geom = geometries_proj[neighbor_idx]

            # Check if block group intersects buffer
            if buffer_geom.intersects(neighbor_geom):
                neighbor_densities.append(quality_densities[neighbor_idx])

        # Compute neighbor-aware score
        # Focal + 50% of mean neighbor density
        if len(neighbor_densities) > 0:
            neighbor_contribution = 0.5 * np.mean(neighbor_densities)
        else:
            neighbor_contribution = 0.0

        quality_neighbor_aware.append(focal_density + neighbor_contribution)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups (buffer: {BUFFER_KM} km)...")

    quality_neighbor_aware_arr = np.array(quality_neighbor_aware)
    bg_gdf['quality_neighbor_aware'] = np.round(quality_neighbor_aware_arr, 6)

    # Normalize to 0-100 using percentile rank
    if quality_neighbor_aware_arr.max() > 0:
        try:
            from scipy.stats import rankdata
            percentile_ranks = rankdata(quality_neighbor_aware_arr, method='average') / len(quality_neighbor_aware_arr)
        except ImportError:
            sorted_indices = np.argsort(quality_neighbor_aware_arr)
            ranks = np.empty_like(sorted_indices)
            ranks[sorted_indices] = np.arange(len(quality_neighbor_aware_arr))
            percentile_ranks = (ranks + 1) / len(quality_neighbor_aware_arr)

        quality_normalized = percentile_ranks * 100
    else:
        quality_normalized = np.zeros(len(bg_gdf))

    bg_gdf['quality_normalized'] = np.round(quality_normalized, 2)

    # Add explicit state-normalized field (same as quality_normalized)
    bg_gdf['quality_normalized_state'] = bg_gdf['quality_normalized']

    # Add national-normalized field using fixed cap
    quality_normalized_national = normalize_national(quality_neighbor_aware_arr, QUALITY_CAP)
    bg_gdf['quality_normalized_national'] = np.round(quality_normalized_national, 2)

    # Add raw field (neighbor-aware density)
    bg_gdf['quality_raw'] = np.round(quality_neighbor_aware_arr, 6)

    # Save output
    output_path = state_dir / "blockgroup_quality.geojson"
    bg_gdf.to_file(output_path, driver="GeoJSON")

    print(f"\n{'='*70}")
    print(f"QUALITY DIMENSION COMPLETE")
    print(f"{'='*70}")
    print(f"\n✓ Saved to: {output_path}")
    print(f"  Block groups: {len(bg_gdf):,}")

    # Statistics
    quality_counts_arr = np.array(quality_counts)
    print(f"\nQuality Statistics:")
    print(f"  Total organic operations: {sum(organic_counts):,}")
    print(f"  Total regenerative operations: {sum(regenerative_counts):,}")
    print(f"  Total unique quality operations: {sum(quality_counts):,}")
    print(f"  Mean quality farms per block group: {np.mean(quality_counts):.2f}")
    print(f"  Block groups with >0 quality farms: {np.sum(quality_counts_arr > 0):,} ({np.sum(quality_counts_arr > 0)/len(bg_gdf)*100:.1f}%)")

    print(f"\nQuality Score Distribution:")
    print(f"  Mean: {quality_normalized.mean():.2f}")
    print(f"  Median: {np.median(quality_normalized):.2f}")
    print(f"  Std Dev: {quality_normalized.std():.2f}")
    print(f"  25th percentile: {np.percentile(quality_normalized, 25):.2f}")
    print(f"  75th percentile: {np.percentile(quality_normalized, 75):.2f}")
    print(f"  95th percentile: {np.percentile(quality_normalized, 95):.2f}")

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Compute quality dimension for farmshed analysis')
    parser.add_argument('--state', default='massachusetts', help='State name (lowercase)')

    args = parser.parse_args()

    success = compute_quality(state_name=args.state)
    sys.exit(0 if success else 1)
