"""
Compute Accessibility Dimension: Density of distribution infrastructure (CSAs, Farmers Markets).

This dimension measures the availability of direct-to-consumer food distribution
channels. CSAs and farmers markets make local food more accessible to institutions
and consumers.

Input:
    - farm_points_unified.geojson
    - population_density.geojson (block groups)

Output:
    - blockgroup_accessibility.geojson

Properties added:
    - csa_count: Number of CSA operations
    - farmers_market_count: Number of farmers markets
    - accessibility_count: Total distribution points (deduplicated)
    - accessibility_density: accessibility_count / block_area_km2
    - accessibility_neighbor_aware: focal + 0.5 * mean(neighbors)
    - accessibility_raw: Raw neighbor-aware density value
    - accessibility_normalized: 0-100 score (percentile within state) [backward compat]
    - accessibility_normalized_state: Same as accessibility_normalized (explicit state label)
    - accessibility_normalized_national: 0-100 score using fixed national cap

Usage:
    python scripts/compute_accessibility.py --state massachusetts
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import argparse
from shapely.strtree import STRtree

# Import national caps for cross-state normalization
from national_caps import ACCESSIBILITY_CAP, normalize_national

ROOT = Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "data_out"


def compute_accessibility(state_name="massachusetts"):
    """
    Compute accessibility dimension for all block groups in a state.

    Args:
        state_name: State name (lowercase, used for file paths)

    Returns:
        True if successful, False otherwise
    """

    state_dir = DATA_OUT / state_name

    print(f"\n{'='*70}")
    print(f"COMPUTING ACCESSIBILITY DIMENSION: {state_name.upper()}")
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

    print(f"\n[3/4] Computing accessibility metrics for each block group...")

    # Initialize result arrays
    csa_counts = []
    market_counts = []
    accessibility_counts = []
    accessibility_densities = []

    for idx, bg_row in bg_proj.iterrows():
        bg_geom = bg_row.geometry
        bg_area_km2 = bg_areas_km2[idx]

        # Find points within block group
        points_in_bg = points_proj[points_proj.within(bg_geom)]

        # Track distribution points (avoid double-counting operations that are both CSA and market)
        distribution_point_ids = set()
        csa_count = 0
        market_count = 0

        for _, point_row in points_in_bg.iterrows():
            farm_id = point_row.get('id', '')

            # Check distribution flags
            is_csa = point_row.get('is_csa', False)
            is_market = point_row.get('is_farmers_market', False)

            # Convert string booleans if necessary
            if isinstance(is_csa, str):
                is_csa = is_csa.lower() in ['true', '1', 'yes']
            if isinstance(is_market, str):
                is_market = is_market.lower() in ['true', '1', 'yes']

            # Count
            if is_csa:
                csa_count += 1
                distribution_point_ids.add(farm_id)

            if is_market:
                market_count += 1
                distribution_point_ids.add(farm_id)

        accessibility_count = len(distribution_point_ids)

        # Calculate density (distribution points per km²)
        if bg_area_km2 > 0:
            density = accessibility_count / bg_area_km2
        else:
            density = 0.0

        csa_counts.append(csa_count)
        market_counts.append(market_count)
        accessibility_counts.append(accessibility_count)
        accessibility_densities.append(density)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups...")

    # Add to GeoDataFrame
    bg_gdf['csa_count'] = csa_counts
    bg_gdf['farmers_market_count'] = market_counts
    bg_gdf['accessibility_count'] = accessibility_counts
    bg_gdf['accessibility_density'] = np.round(accessibility_densities, 6)

    print(f"\n[4/4] Computing buffer-based neighbor-aware accessibility scores...")

    # Use 8 km (~5 mile) buffer for neighborhood definition
    BUFFER_KM = 8.0

    # Build spatial index for neighbor lookups
    # Project to equal-area CRS for accurate distance buffering
    bg_proj = bg_gdf.to_crs(5070)
    geometries_proj = bg_proj.geometry.values
    tree = STRtree(geometries_proj)

    accessibility_neighbor_aware = []

    for idx, bg_row in bg_proj.iterrows():
        focal_geom = bg_row.geometry
        focal_density = accessibility_densities[idx]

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
                neighbor_densities.append(accessibility_densities[neighbor_idx])

        # Compute neighbor-aware score
        # Focal + 50% of mean neighbor density
        if len(neighbor_densities) > 0:
            neighbor_contribution = 0.5 * np.mean(neighbor_densities)
        else:
            neighbor_contribution = 0.0

        accessibility_neighbor_aware.append(focal_density + neighbor_contribution)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups (buffer: {BUFFER_KM} km)...")

    accessibility_neighbor_aware_arr = np.array(accessibility_neighbor_aware)
    bg_gdf['accessibility_neighbor_aware'] = np.round(accessibility_neighbor_aware_arr, 6)

    # Normalize to 0-100 using percentile rank
    if accessibility_neighbor_aware_arr.max() > 0:
        try:
            from scipy.stats import rankdata
            percentile_ranks = rankdata(accessibility_neighbor_aware_arr, method='average') / len(accessibility_neighbor_aware_arr)
        except ImportError:
            sorted_indices = np.argsort(accessibility_neighbor_aware_arr)
            ranks = np.empty_like(sorted_indices)
            ranks[sorted_indices] = np.arange(len(accessibility_neighbor_aware_arr))
            percentile_ranks = (ranks + 1) / len(accessibility_neighbor_aware_arr)

        accessibility_normalized = percentile_ranks * 100
    else:
        accessibility_normalized = np.zeros(len(bg_gdf))

    bg_gdf['accessibility_normalized'] = np.round(accessibility_normalized, 2)

    # Add explicit state-normalized field (same as accessibility_normalized)
    bg_gdf['accessibility_normalized_state'] = bg_gdf['accessibility_normalized']

    # Add national-normalized field using fixed cap
    accessibility_normalized_national = normalize_national(accessibility_neighbor_aware_arr, ACCESSIBILITY_CAP)
    bg_gdf['accessibility_normalized_national'] = np.round(accessibility_normalized_national, 2)

    # Add raw field (neighbor-aware density)
    bg_gdf['accessibility_raw'] = np.round(accessibility_neighbor_aware_arr, 6)

    # Save output
    output_path = state_dir / "blockgroup_accessibility.geojson"
    bg_gdf.to_file(output_path, driver="GeoJSON")

    print(f"\n{'='*70}")
    print(f"ACCESSIBILITY DIMENSION COMPLETE")
    print(f"{'='*70}")
    print(f"\n✓ Saved to: {output_path}")
    print(f"  Block groups: {len(bg_gdf):,}")

    # Statistics
    accessibility_counts_arr = np.array(accessibility_counts)
    print(f"\nAccessibility Statistics:")
    print(f"  Total CSA operations: {sum(csa_counts):,}")
    print(f"  Total farmers markets: {sum(market_counts):,}")
    print(f"  Total unique distribution points: {sum(accessibility_counts):,}")
    print(f"  Mean distribution points per block group: {np.mean(accessibility_counts):.2f}")
    print(f"  Block groups with >0 distribution points: {np.sum(accessibility_counts_arr > 0):,} ({np.sum(accessibility_counts_arr > 0)/len(bg_gdf)*100:.1f}%)")

    print(f"\nAccessibility Score Distribution:")
    print(f"  Mean: {accessibility_normalized.mean():.2f}")
    print(f"  Median: {np.median(accessibility_normalized):.2f}")
    print(f"  Std Dev: {accessibility_normalized.std():.2f}")
    print(f"  25th percentile: {np.percentile(accessibility_normalized, 25):.2f}")
    print(f"  75th percentile: {np.percentile(accessibility_normalized, 75):.2f}")
    print(f"  95th percentile: {np.percentile(accessibility_normalized, 95):.2f}")

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Compute accessibility dimension for farmshed analysis')
    parser.add_argument('--state', default='massachusetts', help='State name (lowercase)')

    args = parser.parse_args()

    success = compute_accessibility(state_name=args.state)
    sys.exit(0 if success else 1)
