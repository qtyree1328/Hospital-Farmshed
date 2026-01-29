"""
Hospital Farmshed Assignment: Spatial join of farmshed scores to hospitals.

This script assigns farmshed scores to each hospital based on the block group
it's located in. It also finds the nearest farm for each hospital.

Input:
    - hospitals.geojson
    - farmshed_combined.geojson
    - blockgroup_diversity.geojson
    - blockgroup_quality.geojson
    - blockgroup_accessibility.geojson
    - farm_points_unified.geojson (optional, for nearest farm)

Output:
    - hospitals_with_farmshed.geojson

Properties added to each hospital:
    - farmshed_score: 0-100 (state-normalized, population-adjusted) [backward compat]
    - farmshed_score_state: Same as farmshed_score (explicit label)
    - farmshed_score_national: 0-100 (national-normalized, population-adjusted)
    - farmshed_category: Category string (state) [backward compat]
    - farmshed_category_state: Same as farmshed_category (explicit label)
    - farmshed_category_national: Category string (national)
    - scale_score, diversity_score, quality_score, accessibility_score (state-normalized)
    - unique_products: Number of unique products available (buffer-based)
    - product_list: JSON dict of products by category (buffer-based)
    - quality_count: Number of organic/regenerative farms (buffer-based)
    - organic_count: Number of organic farms (buffer-based)
    - regenerative_count: Number of regenerative farms (buffer-based)
    - csa_count: Number of CSA operations (buffer-based)
    - farmers_market_count: Number of farmers markets (buffer-based)
    - accessibility_count: Total distribution points (buffer-based)
    - block_group_geoid: The block group containing the hospital
    - nearest_farm_name, nearest_farm_distance_km (if points available)

Usage:
    python scripts/compute_hospital_farmshed_v2.py --state massachusetts
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import argparse
import json
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "data_out"


def parse_product_list_to_dict(product_data):
    """
    Parse product list from JSON format into a dictionary by category.

    Args:
        product_data: Product list as JSON string or dict

    Returns:
        Dictionary with categories as keys and lists of products as values
    """
    product_dict = {}

    if not product_data or product_data == 'none':
        return product_dict

    # Handle dict input (from GeoJSON native object)
    if isinstance(product_data, dict):
        for category in product_data:
            if isinstance(product_data[category], list):
                product_dict[category] = product_data[category]
        return product_dict

    # Handle string input
    try:
        product_str = str(product_data)
        # Try parsing as JSON first
        if product_str.strip().startswith('{'):
            product_dict = json.loads(product_str)
            # Ensure all values are lists
            for category in product_dict:
                if not isinstance(product_dict[category], list):
                    product_dict[category] = []
        else:
            # Fall back to comma-separated parsing - put in "products" category
            products = [p.strip() for p in product_str.split(',') if p.strip()]
            if products:
                product_dict['products'] = products
    except (json.JSONDecodeError, AttributeError):
        # If JSON parsing fails, try comma-separated
        try:
            products = [p.strip() for p in str(product_data).split(',') if p.strip()]
            if products:
                product_dict['products'] = products
        except:
            pass

    return product_dict


def compute_hospital_farmshed(state_name="massachusetts"):
    """
    Assign farmshed scores to hospitals via spatial join.

    Args:
        state_name: State name (lowercase, used for file paths)

    Returns:
        True if successful, False otherwise
    """

    state_dir = DATA_OUT / state_name

    print(f"\n{'='*70}")
    print(f"COMPUTING HOSPITAL FARMSHED SCORES: {state_name.upper()}")
    print(f"{'='*70}\n")

    # Load hospitals
    hospitals_path = state_dir / "hospitals.geojson"
    if not hospitals_path.exists():
        print(f"ERROR: Missing input file: {hospitals_path}")
        return False

    print(f"[1/4] Loading hospitals...")
    hospitals = gpd.read_file(hospitals_path)
    print(f"  ✓ Loaded {len(hospitals):,} hospitals")

    # Load combined farmshed scores
    farmshed_path = state_dir / "farmshed_combined.geojson"
    if not farmshed_path.exists():
        print(f"ERROR: Missing input file: {farmshed_path}")
        print("You must run compute_combined_farmshed.py first.")
        return False

    print(f"\n[2/4] Loading combined farmshed scores...")
    farmshed_gdf = gpd.read_file(farmshed_path)
    print(f"  ✓ Loaded {len(farmshed_gdf):,} block groups with scores")

    # Check if detailed metrics already exist in farmshed_combined (they should from compute_combined_farmshed.py)
    print(f"\n[2.5/4] Checking for detailed metrics in farmshed_combined...")

    required_columns = ['unique_products', 'product_list', 'quality_count', 'organic_count',
                       'regenerative_count', 'csa_count', 'farmers_market_count', 'accessibility_count']

    missing_columns = [col for col in required_columns if col not in farmshed_gdf.columns]

    if not missing_columns:
        print(f"  ✓ All detailed metrics already present in farmshed_combined.geojson")
    else:
        print(f"  ⚠ Missing columns: {missing_columns}")
        print(f"  Loading from dimension files...")

        # Only load and merge if columns are missing
        if 'unique_products' not in farmshed_gdf.columns or 'product_list' not in farmshed_gdf.columns:
            diversity_path = state_dir / "blockgroup_diversity.geojson"
            if diversity_path.exists():
                diversity_gdf = gpd.read_file(diversity_path)
                farmshed_gdf = farmshed_gdf.merge(
                    diversity_gdf[['geoid', 'unique_products', 'product_list']],
                    on='geoid',
                    how='left'
                )
                print(f"  ✓ Added diversity metrics (products)")
            else:
                farmshed_gdf['unique_products'] = 0
                farmshed_gdf['product_list'] = 'none'

        if any(col not in farmshed_gdf.columns for col in ['quality_count', 'organic_count', 'regenerative_count']):
            quality_path = state_dir / "blockgroup_quality.geojson"
            if quality_path.exists():
                quality_gdf = gpd.read_file(quality_path)
                farmshed_gdf = farmshed_gdf.merge(
                    quality_gdf[['geoid', 'quality_count', 'organic_count', 'regenerative_count']],
                    on='geoid',
                    how='left'
                )
                print(f"  ✓ Added quality metrics (organic/regenerative farms)")
            else:
                farmshed_gdf['quality_count'] = 0
                farmshed_gdf['organic_count'] = 0
                farmshed_gdf['regenerative_count'] = 0

        if any(col not in farmshed_gdf.columns for col in ['csa_count', 'farmers_market_count', 'accessibility_count']):
            accessibility_path = state_dir / "blockgroup_accessibility.geojson"
            if accessibility_path.exists():
                accessibility_gdf = gpd.read_file(accessibility_path)
                farmshed_gdf = farmshed_gdf.merge(
                    accessibility_gdf[['geoid', 'csa_count', 'farmers_market_count', 'accessibility_count']],
                    on='geoid',
                    how='left'
                )
                print(f"  ✓ Added accessibility metrics (CSAs/farmers markets)")
            else:
                farmshed_gdf['csa_count'] = 0
                farmshed_gdf['farmers_market_count'] = 0
                farmshed_gdf['accessibility_count'] = 0

    # Ensure same CRS
    if hospitals.crs != farmshed_gdf.crs:
        hospitals = hospitals.to_crs(farmshed_gdf.crs)

    print(f"\n[3/4] Performing spatial join (hospitals → block groups)...")

    # Spatial join: hospitals to block groups
    hospitals_with_scores = gpd.sjoin(
        hospitals,
        farmshed_gdf,
        how='left',
        predicate='within'
    )

    # Check for hospitals not in any block group
    null_scores = hospitals_with_scores['farmshed_score'].isna().sum()
    if null_scores > 0:
        print(f"  WARNING: {null_scores} hospitals not matched to block groups")
        print(f"  These will have null scores")

    # Keep relevant columns (now includes detailed metrics and state/national variants)
    score_columns = ['scale_score', 'diversity_score', 'quality_score', 'accessibility_score',
                     # State-normalized scores
                     'farmshed_base_score', 'farmshed_base_state',
                     'farmshed_score', 'farmshed_score_state',
                     'farmshed_category', 'farmshed_category_state',
                     # National-normalized scores
                     'farmshed_base_national', 'farmshed_score_national', 'farmshed_category_national',
                     # Supporting attributes
                     'unique_products', 'product_list', 'quality_count',
                     'organic_count', 'regenerative_count', 'csa_count',
                     'farmers_market_count', 'accessibility_count']

    # Rename geoid to block_group_geoid to avoid confusion
    if 'geoid' in hospitals_with_scores.columns:
        hospitals_with_scores = hospitals_with_scores.rename(columns={'geoid': 'block_group_geoid'})

    # Remove duplicate columns from join (keep right side versions)
    hospitals_with_scores = hospitals_with_scores.drop(columns=['index_right'], errors='ignore')

    # Compute buffer-based counts for display (aggregate all block groups within radius)
    # Use an 8 km (~5 mile) radius to capture relevant local food sources
    HOSPITAL_BUFFER_KM = 8.0

    print(f"\n[3.5/4] Computing buffer-based counts ({HOSPITAL_BUFFER_KM} km radius)...")

    from shapely.strtree import STRtree

    # Project to equal-area CRS for accurate distance buffering (EPSG:5070 - NAD83 / Conus Albers)
    hospitals_proj = hospitals_with_scores.to_crs(5070)
    farmshed_proj = farmshed_gdf.to_crs(5070)

    # Build spatial index for fast lookups
    farmshed_geometries_proj = farmshed_proj.geometry.values
    tree = STRtree(farmshed_geometries_proj)

    # Create aggregated count columns
    agg_unique_products = []
    agg_product_lists = []
    agg_quality_count = []
    agg_organic_count = []
    agg_regenerative_count = []
    agg_csa_count = []
    agg_market_count = []
    agg_accessibility_count = []

    for idx, hospital_row in hospitals_proj.iterrows():
        hospital_geom = hospital_row.geometry

        # Create buffer around hospital (in meters since CRS is in meters)
        buffer_m = HOSPITAL_BUFFER_KM * 1000
        buffer_geom = hospital_geom.buffer(buffer_m)

        # Find all block groups that intersect with the buffer
        possible_bg_idx = tree.query(buffer_geom)

        # Collect products and counts from all block groups in buffer
        all_products_by_category = {}
        total_quality = 0
        total_organic = 0
        total_regenerative = 0
        total_csa = 0
        total_market = 0
        total_accessibility = 0

        for bg_idx in possible_bg_idx:
            bg = farmshed_proj.iloc[bg_idx]
            bg_geom = bg.geometry

            # Check if block group actually intersects buffer
            if buffer_geom.intersects(bg_geom):
                # Add block group's products (handle JSON format with categories)
                bg_products = bg.get('product_list', 'none')
                if bg_products and bg_products != 'none':
                    product_dict = parse_product_list_to_dict(bg_products)
                    for category, items in product_dict.items():
                        if category not in all_products_by_category:
                            all_products_by_category[category] = set()
                        all_products_by_category[category].update(items)

                # Add block group's counts
                total_quality += bg.get('quality_count', 0)
                total_organic += bg.get('organic_count', 0)
                total_regenerative += bg.get('regenerative_count', 0)
                total_csa += bg.get('csa_count', 0)
                total_market += bg.get('farmers_market_count', 0)
                total_accessibility += bg.get('accessibility_count', 0)

        # Format product list as JSON with categories
        if all_products_by_category:
            # Convert sets to sorted lists
            product_json_dict = {}
            total_products = 0
            for category, products in all_products_by_category.items():
                sorted_products = sorted(products)
                product_json_dict[category] = sorted_products
                total_products += len(sorted_products)

            # Convert to JSON string
            product_str = json.dumps(product_json_dict)
        else:
            product_str = 'none'
            total_products = 0

        # Store aggregated values
        agg_unique_products.append(total_products)
        agg_product_lists.append(product_str)
        agg_quality_count.append(int(total_quality))
        agg_organic_count.append(int(total_organic))
        agg_regenerative_count.append(int(total_regenerative))
        agg_csa_count.append(int(total_csa))
        agg_market_count.append(int(total_market))
        agg_accessibility_count.append(int(total_accessibility))

        if (idx + 1) % 20 == 0:
            print(f"  Processed {idx + 1}/{len(hospitals_with_scores)} hospitals...")

    # Replace with buffer-based aggregated counts
    hospitals_with_scores['unique_products'] = agg_unique_products
    hospitals_with_scores['product_list'] = agg_product_lists
    hospitals_with_scores['quality_count'] = agg_quality_count
    hospitals_with_scores['organic_count'] = agg_organic_count
    hospitals_with_scores['regenerative_count'] = agg_regenerative_count
    hospitals_with_scores['csa_count'] = agg_csa_count
    hospitals_with_scores['farmers_market_count'] = agg_market_count
    hospitals_with_scores['accessibility_count'] = agg_accessibility_count

    print(f"  ✓ Computed buffer-based aggregated counts (radius: {HOSPITAL_BUFFER_KM} km / {HOSPITAL_BUFFER_KM*0.621371:.1f} miles)")

    print(f"\n[4/4] Finding nearest farms...")

    # Load farm points if available
    farm_points_path = state_dir / "farm_points_unified.geojson"
    if farm_points_path.exists():
        farm_points = gpd.read_file(farm_points_path)

        if farm_points.crs != hospitals_with_scores.crs:
            farm_points = farm_points.to_crs(hospitals_with_scores.crs)

        # Project to equal-area CRS for accurate distance calculation
        hospitals_proj = hospitals_with_scores.to_crs(5070)
        farms_proj = farm_points.to_crs(5070)

        nearest_farm_names = []
        nearest_farm_distances = []

        for idx, hospital_row in hospitals_proj.iterrows():
            hospital_geom = hospital_row.geometry

            # Calculate distances to all farms
            distances = farms_proj.geometry.distance(hospital_geom)

            if len(distances) > 0:
                nearest_idx = distances.idxmin()
                nearest_distance_m = distances[nearest_idx]
                nearest_distance_km = nearest_distance_m / 1000

                nearest_farm = farms_proj.loc[nearest_idx]
                nearest_farm_name = nearest_farm.get('name', 'Unknown')

                nearest_farm_names.append(nearest_farm_name)
                nearest_farm_distances.append(round(nearest_distance_km, 2))
            else:
                nearest_farm_names.append(None)
                nearest_farm_distances.append(None)

            if (idx + 1) % 20 == 0:
                print(f"  Processed {idx + 1}/{len(hospitals_proj)} hospitals...")

        hospitals_with_scores['nearest_farm_name'] = nearest_farm_names
        hospitals_with_scores['nearest_farm_distance_km'] = nearest_farm_distances

        print(f"  ✓ Found nearest farms for all hospitals")
    else:
        print(f"  Farm points not available, skipping nearest farm calculation")
        hospitals_with_scores['nearest_farm_name'] = None
        hospitals_with_scores['nearest_farm_distance_km'] = None

    # Save output
    output_path = state_dir / "hospitals_with_farmshed.geojson"
    hospitals_with_scores.to_file(output_path, driver="GeoJSON")

    print(f"\n{'='*70}")
    print(f"HOSPITAL FARMSHED ASSIGNMENT COMPLETE")
    print(f"{'='*70}")
    print(f"\n✓ Saved to: {output_path}")
    print(f"  Hospitals: {len(hospitals_with_scores):,}")

    # Statistics - STATE scores
    scores_state = hospitals_with_scores['farmshed_score'].dropna()

    if len(scores_state) > 0:
        print(f"\nHospital Farmshed Score Statistics (STATE-normalized):")
        print(f"  Mean: {scores_state.mean():.2f}")
        print(f"  Median: {scores_state.median():.2f}")
        print(f"  Std Dev: {scores_state.std():.2f}")
        print(f"  Min: {scores_state.min():.2f}")
        print(f"  Max: {scores_state.max():.2f}")

        print(f"\nCategory Distribution (State):")
        categories = hospitals_with_scores['farmshed_category'].value_counts()
        for cat in ['None', 'Low', 'Medium-Low', 'Medium', 'Medium-High', 'High']:
            count = categories.get(cat, 0)
            pct = (count / len(hospitals_with_scores)) * 100
            print(f"  {cat:12s}: {count:3,} ({pct:5.1f}%)")

    # Statistics - NATIONAL scores
    if 'farmshed_score_national' in hospitals_with_scores.columns:
        scores_national = hospitals_with_scores['farmshed_score_national'].dropna()
        if len(scores_national) > 0:
            print(f"\nHospital Farmshed Score Statistics (NATIONAL-normalized):")
            print(f"  Mean: {scores_national.mean():.2f}")
            print(f"  Median: {scores_national.median():.2f}")
            print(f"  Std Dev: {scores_national.std():.2f}")
            print(f"  Min: {scores_national.min():.2f}")
            print(f"  Max: {scores_national.max():.2f}")

            print(f"\nCategory Distribution (National):")
            categories_nat = hospitals_with_scores['farmshed_category_national'].value_counts()
            for cat in ['None', 'Low', 'Medium-Low', 'Medium', 'Medium-High', 'High']:
                count = categories_nat.get(cat, 0)
                pct = (count / len(hospitals_with_scores)) * 100
                print(f"  {cat:12s}: {count:3,} ({pct:5.1f}%)")

        # Dimension scores
        if 'scale_score' in hospitals_with_scores.columns:
            print(f"\nDimension Scores (Mean):")
            for dim in ['scale_score', 'diversity_score', 'quality_score', 'accessibility_score']:
                if dim in hospitals_with_scores.columns:
                    mean_score = hospitals_with_scores[dim].dropna().mean()
                    print(f"  {dim.replace('_score', '').title():15s}: {mean_score:.2f}")

        # Nearest farm distances
        if 'nearest_farm_distance_km' in hospitals_with_scores.columns:
            distances = hospitals_with_scores['nearest_farm_distance_km'].dropna()
            if len(distances) > 0:
                print(f"\nNearest Farm Distance:")
                print(f"  Mean: {distances.mean():.2f} km")
                print(f"  Median: {distances.median():.2f} km")
                print(f"  Min: {distances.min():.2f} km")
                print(f"  Max: {distances.max():.2f} km")
    else:
        print(f"\nWARNING: No hospitals matched to block groups!")

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Assign farmshed scores to hospitals')
    parser.add_argument('--state', default='massachusetts', help='State name (lowercase)')

    args = parser.parse_args()

    success = compute_hospital_farmshed(state_name=args.state)
    sys.exit(0 if success else 1)
