"""
Compute Diversity Dimension: Count of unique food products available in block group.

This dimension measures the variety of food products available from local farms.
It combines product data from point sources (LocalHarvest, Rodale, regenerative farms)
with crop types from CDL polygons.

Input:
    - farm_points_unified.geojson (all point data with products_flat)
    - farm_polygons_human_food.geojson (CDL polygons with crop types)
    - population_density.geojson (block groups)

Output:
    - blockgroup_diversity.geojson

Properties added:
    - unique_products: Number of unique products
    - product_list: Comma-separated product names (truncated for display)
    - product_categories: Number of categories (vegetables, fruits, meats, dairy, etc.)
    - diversity_tier: 1 (<7 products), 2 (7-15), 3 (>15)
    - diversity_raw: Raw neighbor-aware product count (focal + 50% neighbor mean)
    - diversity_normalized: 0-100 score (log-scaled within state) [backward compat]
    - diversity_normalized_state: Same as diversity_normalized (explicit state label)
    - diversity_normalized_national: 0-100 score using fixed national cap

Usage:
    python scripts/compute_diversity.py --state massachusetts
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import argparse
import json
from collections import defaultdict

# Import national caps for cross-state normalization
from national_caps import DIVERSITY_CAP, normalize_national

ROOT = Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "data_out"

# Import CDL crop name function
sys.path.insert(0, str(Path(__file__).parent))
from cdl_weights import get_crop_name


def categorize_product(product_name):
    """
    Categorize a product into food categories.

    Args:
        product_name: Lowercase product name

    Returns:
        Category string (vegetables, fruits, meats, dairy_eggs, grains, other)
    """
    product = product_name.lower()

    # Vegetables
    if any(veg in product for veg in ['tomato', 'lettuce', 'carrot', 'potato', 'onion',
                                       'pepper', 'cucumber', 'squash', 'bean', 'pea',
                                       'broccoli', 'cauliflower', 'cabbage', 'spinach',
                                       'kale', 'green', 'beet', 'radish', 'turnip',
                                       'asparagus', 'celery', 'eggplant', 'gourd',
                                       'pumpkin', 'melon', 'garlic', 'herb', 'vegetable']):
        return 'vegetables'

    # Fruits
    if any(fruit in product for fruit in ['apple', 'berry', 'strawberry', 'blueberry',
                                           'raspberry', 'blackberry', 'grape', 'peach',
                                           'pear', 'cherry', 'plum', 'citrus', 'orange',
                                           'lemon', 'lime', 'grapefruit', 'apricot',
                                           'nectarine', 'cranberry', 'fruit']):
        return 'fruits'

    # Meats
    if any(meat in product for meat in ['beef', 'pork', 'chicken', 'poultry', 'turkey',
                                         'lamb', 'mutton', 'goat', 'duck', 'meat',
                                         'bison', 'venison', 'rabbit']):
        return 'meats'

    # Dairy & Eggs
    if any(dairy in product for dairy in ['milk', 'cheese', 'yogurt', 'butter', 'cream',
                                           'egg', 'dairy', 'ice cream']):
        return 'dairy_eggs'

    # Grains
    if any(grain in product for grain in ['wheat', 'oat', 'barley', 'rye', 'rice',
                                           'quinoa', 'millet', 'buckwheat', 'corn',
                                           'grain', 'bread', 'flour']):
        return 'grains'

    # Nuts
    if any(nut in product for nut in ['almond', 'walnut', 'pecan', 'pistachio', 'nut',
                                       'peanut']):
        return 'nuts'

    # Specialty
    if any(spec in product for spec in ['honey', 'maple', 'syrup', 'mushroom', 'flower',
                                         'hops', 'aquaculture', 'fish']):
        return 'specialty'

    return 'other'


def compute_diversity(state_name="massachusetts"):
    """
    Compute diversity dimension for all block groups in a state.

    Args:
        state_name: State name (lowercase, used for file paths)

    Returns:
        True if successful, False otherwise
    """

    state_dir = DATA_OUT / state_name

    print(f"\n{'='*70}")
    print(f"COMPUTING DIVERSITY DIMENSION: {state_name.upper()}")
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

    # Load farm polygons (for crop diversity from CDL)
    farm_polygons_path = state_dir / "farm_polygons_human_food.geojson"
    if not farm_polygons_path.exists():
        print(f"WARNING: Missing {farm_polygons_path}")
        print("  Will compute diversity from point data only.")
        farm_polygons = None
    else:
        print(f"\n[2/4] Loading farm polygons...")
        farm_polygons = gpd.read_file(farm_polygons_path)
        print(f"  ✓ Loaded {len(farm_polygons):,} polygons")

    # Load block groups
    bg_path = state_dir / "population_density.geojson"
    if not bg_path.exists():
        print(f"ERROR: Missing input file: {bg_path}")
        return False

    print(f"\n[3/4] Loading block groups...")
    bg_gdf = gpd.read_file(bg_path)
    print(f"  ✓ Loaded {len(bg_gdf):,} block groups")

    # Ensure same CRS
    if farm_points.crs != bg_gdf.crs:
        farm_points = farm_points.to_crs(bg_gdf.crs)
    if farm_polygons is not None and farm_polygons.crs != bg_gdf.crs:
        farm_polygons = farm_polygons.to_crs(bg_gdf.crs)

    print(f"\n[4/4] Computing diversity metrics for each block group...")

    # Initialize result arrays
    unique_product_counts = []
    product_lists = []
    category_counts = []
    diversity_tiers = []

    for idx, bg_row in bg_gdf.iterrows():
        bg_geom = bg_row.geometry

        # Collect products from all sources
        products_set = set()
        products_by_category = defaultdict(set)

        # From point data
        points_in_bg = farm_points[farm_points.within(bg_geom)]

        for _, point_row in points_in_bg.iterrows():
            # Get products field (may be dict or JSON string depending on how geopandas reads it)
            products_data = point_row.get('products', {})

            # Handle different data formats (dict or JSON string)
            products_dict = None
            if isinstance(products_data, dict):
                products_dict = products_data
            elif isinstance(products_data, str) and products_data.strip():
                try:
                    products_dict = json.loads(products_data)
                except json.JSONDecodeError:
                    pass  # Skip invalid JSON

            # Extract all products from all categories
            if products_dict and isinstance(products_dict, dict):
                for category, product_list in products_dict.items():
                    if isinstance(product_list, list):
                        for product in product_list:
                            if product:
                                product_lower = product.lower()
                                products_set.add(product_lower)
                                # Also track by category
                                products_by_category[category].add(product_lower)

        # From CDL polygons (if available)
        if farm_polygons is not None:
            polys_in_bg = farm_polygons[farm_polygons.intersects(bg_geom)]

            for _, poly_row in polys_in_bg.iterrows():
                # Get crop code and convert to name
                crop_code = poly_row.get('cdl_code')
                if crop_code is not None and not pd.isna(crop_code):
                    try:
                        crop_name = get_crop_name(int(crop_code))
                        if crop_name and not crop_name.startswith('unknown'):
                            products_set.add(crop_name)
                            # Categorize CDL crops
                            category = categorize_product(crop_name)
                            products_by_category[category].add(crop_name)
                    except (ValueError, TypeError):
                        pass  # Skip invalid crop codes

        # Calculate metrics
        product_count = len(products_set)
        product_list = sorted(list(products_set))

        # Count categories
        categories = set()
        for product in products_set:
            cat = categorize_product(product)
            categories.add(cat)
        category_count = len(categories)

        # Determine tier
        if product_count < 7:
            tier = 1
        elif product_count <= 15:
            tier = 2
        else:
            tier = 3

        # Store results
        unique_product_counts.append(product_count)

        # Store product list as JSON with categories
        if len(products_by_category) > 0:
            # Convert sets to sorted lists for JSON serialization
            product_dict = {}
            for category, products in products_by_category.items():
                product_dict[category] = sorted(list(products))
            product_str = json.dumps(product_dict)
        else:
            product_str = 'none'

        product_lists.append(product_str)
        category_counts.append(category_count)
        diversity_tiers.append(tier)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups...")

    # Add to GeoDataFrame
    bg_gdf['unique_products'] = unique_product_counts
    bg_gdf['product_list'] = product_lists
    bg_gdf['product_categories'] = category_counts
    bg_gdf['diversity_tier'] = diversity_tiers
    bg_gdf['diversity_raw'] = unique_product_counts

    unique_product_counts_arr = np.array(unique_product_counts)

    print(f"\n[4.5/4] Computing buffer-based neighbor-aware diversity scores...")

    # Use 8 km (~5 mile) buffer for neighborhood definition
    BUFFER_KM = 8.0

    # Build spatial index for neighbor lookups
    from shapely.strtree import STRtree

    # Project to equal-area CRS for accurate distance buffering
    bg_proj = bg_gdf.to_crs(5070)
    geometries_proj = bg_proj.geometry.values
    tree = STRtree(geometries_proj)

    diversity_neighbor_aware = []

    for idx, bg_row in bg_proj.iterrows():
        focal_geom = bg_row.geometry
        focal_count = unique_product_counts_arr[idx]

        # Create buffer around block group centroid
        buffer_m = BUFFER_KM * 1000
        centroid = focal_geom.centroid
        buffer_geom = centroid.buffer(buffer_m)

        # Find block groups within buffer
        possible_neighbors_idx = tree.query(buffer_geom)

        neighbor_counts = []
        for neighbor_idx in possible_neighbors_idx:
            if neighbor_idx == idx:
                continue  # Skip self

            neighbor_geom = geometries_proj[neighbor_idx]

            # Check if block group intersects buffer
            if buffer_geom.intersects(neighbor_geom):
                neighbor_counts.append(unique_product_counts_arr[neighbor_idx])

        # Compute neighbor-aware score
        # Focal + 50% of mean neighbor product count
        if len(neighbor_counts) > 0:
            neighbor_contribution = 0.5 * np.mean(neighbor_counts)
        else:
            neighbor_contribution = 0.0

        diversity_neighbor_aware.append(focal_count + neighbor_contribution)

        if (idx + 1) % 500 == 0:
            print(f"  Processed {idx + 1:,}/{len(bg_gdf):,} block groups (buffer: {BUFFER_KM} km)...")

    diversity_neighbor_aware_arr = np.array(diversity_neighbor_aware)
    bg_gdf['diversity_neighbor_aware'] = np.round(diversity_neighbor_aware_arr, 2)

    # Normalize to 0-100 using log scale on neighbor-aware scores (diversity is power-law distributed)
    max_count = diversity_neighbor_aware_arr.max()

    if max_count > 0:
        # Log scale normalization
        diversity_normalized = np.log1p(diversity_neighbor_aware_arr) / np.log1p(max_count) * 100
    else:
        diversity_normalized = np.zeros(len(bg_gdf))

    bg_gdf['diversity_normalized'] = np.round(diversity_normalized, 2)

    # Add explicit state-normalized field (same as diversity_normalized)
    bg_gdf['diversity_normalized_state'] = bg_gdf['diversity_normalized']

    # Add national-normalized field using fixed cap
    diversity_normalized_national = normalize_national(diversity_neighbor_aware_arr, DIVERSITY_CAP)
    bg_gdf['diversity_normalized_national'] = np.round(diversity_normalized_national, 2)

    # Update diversity_raw to use neighbor-aware value
    bg_gdf['diversity_raw'] = np.round(diversity_neighbor_aware_arr, 2)

    # Save output
    output_path = state_dir / "blockgroup_diversity.geojson"
    bg_gdf.to_file(output_path, driver="GeoJSON")

    print(f"\n{'='*70}")
    print(f"DIVERSITY DIMENSION COMPLETE")
    print(f"{'='*70}")
    print(f"\n✓ Saved to: {output_path}")
    print(f"  Block groups: {len(bg_gdf):,}")

    # Statistics
    print(f"\nDiversity Statistics:")
    print(f"  Mean products per block group: {np.mean(unique_product_counts):.2f}")
    print(f"  Median products: {np.median(unique_product_counts):.0f}")
    print(f"  Max products: {max_count}")
    print(f"  Block groups with >0 products: {np.sum(unique_product_counts_arr > 0):,} ({np.sum(unique_product_counts_arr > 0)/len(bg_gdf)*100:.1f}%)")

    print(f"\nDiversity Tier Distribution:")
    for tier in [1, 2, 3]:
        count = np.sum(np.array(diversity_tiers) == tier)
        print(f"  Tier {tier}: {count:5,} block groups ({count/len(bg_gdf)*100:.1f}%)")

    print(f"\nDiversity Score Distribution:")
    print(f"  Mean: {diversity_normalized.mean():.2f}")
    print(f"  Median: {np.median(diversity_normalized):.2f}")
    print(f"  Std Dev: {diversity_normalized.std():.2f}")
    print(f"  25th percentile: {np.percentile(diversity_normalized, 25):.2f}")
    print(f"  75th percentile: {np.percentile(diversity_normalized, 75):.2f}")
    print(f"  95th percentile: {np.percentile(diversity_normalized, 95):.2f}")

    print(f"\nCategory Statistics:")
    print(f"  Mean categories per block group: {np.mean(category_counts):.2f}")
    print(f"  Max categories: {max(category_counts) if category_counts else 0}")

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Compute diversity dimension for farmshed analysis')
    parser.add_argument('--state', default='massachusetts', help='State name (lowercase)')

    args = parser.parse_args()

    success = compute_diversity(state_name=args.state)
    sys.exit(0 if success else 1)
