"""
Compute Combined Farmshed Score: Weighted combination of 4 dimensions with population adjustment.

This script combines the four farmshed dimensions (Scale, Diversity, Quality,
Accessibility) into a single composite score using configurable weights, then
applies a population-aware adjustment to account for farm capacity relative to
population demand.

Methodology:
1. Calculate base farmshed score as weighted average of 4 dimensions
2. Apply population adjustment based on farm-to-population ratio
   - High ratio (plenty of farms for population) = minimal penalty
   - Low ratio (insufficient farms for population) = significant penalty
3. This ensures scores reflect actual food sourcing potential, not just raw farm capacity

Input:
    - blockgroup_scale.geojson
    - blockgroup_diversity.geojson
    - blockgroup_quality.geojson
    - blockgroup_accessibility.geojson

Output:
    - farmshed_combined.geojson

Properties added:
    - scale_score: 0-100 (acreage dimension, state-normalized)
    - diversity_score: 0-100 (product variety dimension, state-normalized)
    - quality_score: 0-100 (organic/regenerative dimension, state-normalized)
    - accessibility_score: 0-100 (CSA/market dimension, state-normalized)
    - farmshed_base_score: 0-100 (state-based weighted avg before pop adjustment) [backward compat]
    - farmshed_base_state: Same as farmshed_base_score (explicit label)
    - farmshed_base_national: 0-100 (national-based weighted avg before pop adjustment)
    - farmshed_score: 0-100 (state score with population adjustment) [backward compat]
    - farmshed_score_state: Same as farmshed_score (explicit label)
    - farmshed_score_national: 0-100 (national score with population adjustment)
    - farmshed_category: Category based on state score [backward compat]
    - farmshed_category_state: Same as farmshed_category (explicit label)
    - farmshed_category_national: Category based on national score

Usage:
    python scripts/compute_combined_farmshed.py --state massachusetts
    python scripts/compute_combined_farmshed.py --state massachusetts --weights scale=0.3,diversity=0.3,quality=0.2,accessibility=0.2
"""

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import argparse

# Import population density divisor from national caps
from national_caps import POP_DENSITY_DIVISOR

ROOT = Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "data_out"

# Default weights
DEFAULT_WEIGHTS = {
    'scale': 0.30,        # Productive capacity
    'diversity': 0.30,    # Product variety for menus
    'quality': 0.20,      # Sustainability goals
    'accessibility': 0.20 # Distribution infrastructure
}


def ensure_geoid(gdf):
    """
    Ensure a lowercase 'geoid' column exists for joins.

    Accepts GeoDataFrames that may only have 'GEOID'. Converts to string.
    """
    if 'geoid' in gdf.columns:
        gdf['geoid'] = gdf['geoid'].astype(str)
        return gdf
    if 'GEOID' in gdf.columns:
        gdf = gdf.copy()
        gdf['geoid'] = gdf['GEOID'].astype(str)
        return gdf
    return gdf


def parse_weights(weight_str):
    """
    Parse weight string like 'scale=0.4,diversity=0.2,quality=0.2,accessibility=0.2'

    Args:
        weight_str: Comma-separated key=value pairs

    Returns:
        Dictionary of weights
    """
    if not weight_str:
        return DEFAULT_WEIGHTS.copy()

    weights = {}
    for pair in weight_str.split(','):
        key, value = pair.split('=')
        weights[key.strip()] = float(value.strip())

    # Validate
    if not all(k in ['scale', 'diversity', 'quality', 'accessibility'] for k in weights.keys()):
        raise ValueError("Invalid weight keys. Must be: scale, diversity, quality, accessibility")

    total = sum(weights.values())
    if not (0.99 <= total <= 1.01):  # Allow small floating point error
        raise ValueError(f"Weights must sum to 1.0, got {total}")

    return weights


def categorize_score(score):
    """Assign category based on farmshed score."""
    if score < 10:
        return 'None'
    elif score < 30:
        return 'Low'
    elif score < 50:
        return 'Medium-Low'
    elif score < 70:
        return 'Medium'
    elif score < 85:
        return 'Medium-High'
    else:
        return 'High'


def compute_combined_farmshed(state_name="massachusetts", weights=None):
    """
    Combine all four dimensions into final farmshed score.

    Args:
        state_name: State name (lowercase, used for file paths)
        weights: Dictionary of dimension weights (optional)

    Returns:
        True if successful, False otherwise
    """

    if weights is None:
        weights = DEFAULT_WEIGHTS.copy()

    state_dir = DATA_OUT / state_name

    print(f"\n{'='*70}")
    print(f"COMPUTING COMBINED FARMSHED SCORE: {state_name.upper()}")
    print(f"{'='*70}\n")

    print(f"Weights:")
    for dim, weight in weights.items():
        print(f"  {dim:15s}: {weight:.2f} ({weight*100:.0f}%)")
    print()

    # Load all four dimension files
    scale_path = state_dir / "blockgroup_scale.geojson"
    diversity_path = state_dir / "blockgroup_diversity.geojson"
    quality_path = state_dir / "blockgroup_quality.geojson"
    accessibility_path = state_dir / "blockgroup_accessibility.geojson"

    missing_files = []
    for path, name in [(scale_path, 'scale'), (diversity_path, 'diversity'),
                        (quality_path, 'quality'), (accessibility_path, 'accessibility')]:
        if not path.exists():
            missing_files.append(name)

    if missing_files:
        print(f"ERROR: Missing dimension files: {', '.join(missing_files)}")
        print("You must run all dimension computation scripts first:")
        for name in missing_files:
            print(f"  python scripts/compute_{name}.py --state {state_name}")
        return False

    print(f"[1/5] Loading scale dimension...")
    scale_gdf = ensure_geoid(gpd.read_file(scale_path))
    # State-normalized scores (fallback to normalized for backward compat)
    scale_scores_state = scale_gdf.get('scale_normalized_state', scale_gdf.get('scale_normalized')).values
    # National-normalized scores
    scale_scores_national = scale_gdf.get('scale_normalized_national', scale_gdf.get('scale_normalized')).values
    print(f"  ✓ Loaded {len(scale_gdf):,} block groups")

    print(f"\n[2/5] Loading diversity dimension...")
    diversity_gdf = ensure_geoid(gpd.read_file(diversity_path))
    diversity_scores_state = diversity_gdf.get('diversity_normalized_state', diversity_gdf.get('diversity_normalized')).values
    diversity_scores_national = diversity_gdf.get('diversity_normalized_national', diversity_gdf.get('diversity_normalized')).values
    print(f"  ✓ Loaded {len(diversity_gdf):,} block groups")

    print(f"\n[3/5] Loading quality dimension...")
    quality_gdf = ensure_geoid(gpd.read_file(quality_path))
    quality_scores_state = quality_gdf.get('quality_normalized_state', quality_gdf.get('quality_normalized')).values
    quality_scores_national = quality_gdf.get('quality_normalized_national', quality_gdf.get('quality_normalized')).values
    print(f"  ✓ Loaded {len(quality_gdf):,} block groups")

    print(f"\n[4/5] Loading accessibility dimension...")
    accessibility_gdf = ensure_geoid(gpd.read_file(accessibility_path))
    accessibility_scores_state = accessibility_gdf.get('accessibility_normalized_state', accessibility_gdf.get('accessibility_normalized')).values
    accessibility_scores_national = accessibility_gdf.get('accessibility_normalized_national', accessibility_gdf.get('accessibility_normalized')).values
    print(f"  ✓ Loaded {len(accessibility_gdf):,} block groups")

    # Verify all have same length and geoids
    if not (len(scale_gdf) == len(diversity_gdf) == len(quality_gdf) == len(accessibility_gdf)):
        print("ERROR: Dimension files have different lengths!")
        print(f"  Scale: {len(scale_gdf)}, Diversity: {len(diversity_gdf)}, Quality: {len(quality_gdf)}, Accessibility: {len(accessibility_gdf)}")
        return False

    print(f"\n[5/5] Computing combined farmshed scores...")

    # Start with scale GeoDataFrame as base (has geometry)
    combined_gdf = scale_gdf.copy()

    # Add individual dimension scores (state-normalized for display)
    combined_gdf['scale_score'] = np.round(scale_scores_state, 2)
    combined_gdf['diversity_score'] = np.round(diversity_scores_state, 2)
    combined_gdf['quality_score'] = np.round(quality_scores_state, 2)
    combined_gdf['accessibility_score'] = np.round(accessibility_scores_state, 2)

    # Compute STATE-NORMALIZED weighted combination (base agricultural capacity score)
    base_farmshed_scores_state = (
        weights['scale'] * scale_scores_state +
        weights['diversity'] * diversity_scores_state +
        weights['quality'] * quality_scores_state +
        weights['accessibility'] * accessibility_scores_state
    )

    # Compute NATIONAL-NORMALIZED weighted combination
    base_farmshed_scores_national = (
        weights['scale'] * scale_scores_national +
        weights['diversity'] * diversity_scores_national +
        weights['quality'] * quality_scores_national +
        weights['accessibility'] * accessibility_scores_national
    )

    # Store base scores
    combined_gdf['farmshed_base_score'] = np.round(base_farmshed_scores_state, 2)  # backward compat
    combined_gdf['farmshed_base_state'] = np.round(base_farmshed_scores_state, 2)
    combined_gdf['farmshed_base_national'] = np.round(base_farmshed_scores_national, 2)

    # Merge supporting attributes from other dimensions
    diversity_cols = ['geoid', 'unique_products', 'product_list', 'diversity_neighbor_aware']
    quality_cols = ['geoid', 'quality_count', 'organic_count', 'regenerative_count', 'quality_neighbor_aware']
    accessibility_cols = ['geoid', 'csa_count', 'farmers_market_count', 'accessibility_count', 'accessibility_neighbor_aware']
    scale_cols = ['geoid', 'human_food_acres', 'human_food_area_km2', 'scale_neighbor_aware', 'scale_per_capita']

    if all(col in diversity_gdf.columns for col in diversity_cols):
        combined_gdf = combined_gdf.merge(diversity_gdf[diversity_cols], on='geoid', how='left')
    if all(col in quality_gdf.columns for col in quality_cols):
        combined_gdf = combined_gdf.merge(quality_gdf[quality_cols], on='geoid', how='left')
    if all(col in accessibility_gdf.columns for col in accessibility_cols):
        combined_gdf = combined_gdf.merge(accessibility_gdf[accessibility_cols], on='geoid', how='left')

    print(f"\n[5.5/5] Applying population-aware adjustment...")

    # Apply population-aware adjustment (farm capacity relative to population demand)
    # This adjusts scores based on farm-to-population ratio
    pop_density = combined_gdf['pop_density'].values

    # Normalize population density with log scale (prevents extreme urban areas from dominating)
    # POP_DENSITY_DIVISOR=4.5 means ~31,600 people/km² maxes out the scale
    pop_normalized = np.clip(np.log10(pop_density + 1) / POP_DENSITY_DIVISOR, 0, 1)

    def apply_population_adjustment(base_scores, pop_norm):
        """Apply population adjustment to base farmshed scores."""
        farm_normalized = base_scores / 100.0
        adjusted_scores = np.zeros(len(base_scores))

        for i in range(len(base_scores)):
            if pop_norm[i] == 0:
                # No population = maximum accessibility
                adjusted_scores[i] = base_scores[i]
            else:
                # Compute ratio of farm capacity to population demand
                ratio = farm_normalized[i] / pop_norm[i]

                # Apply population adjustment factor
                # High ratio (>2.0) = plenty of farms for population = no penalty
                # Medium ratio (0.5-2.0) = moderate adjustment
                # Low ratio (<0.5) = not enough farms for population = significant penalty
                if ratio >= 2.0:
                    adjustment = 1.0  # No penalty
                elif ratio >= 1.0:
                    adjustment = 0.9 + (ratio - 1.0) * 0.1  # 90-100%
                elif ratio >= 0.5:
                    adjustment = 0.7 + (ratio - 0.5) * 0.4  # 70-90%
                elif ratio >= 0.2:
                    adjustment = 0.5 + (ratio - 0.2) * 0.67  # 50-70%
                else:
                    adjustment = 0.3 + (ratio / 0.2) * 0.2  # 30-50%

                adjusted_scores[i] = base_scores[i] * adjustment

        return adjusted_scores

    # Apply population adjustment to BOTH state and national scores
    farmshed_scores_adjusted_state = apply_population_adjustment(base_farmshed_scores_state, pop_normalized)
    farmshed_scores_adjusted_national = apply_population_adjustment(base_farmshed_scores_national, pop_normalized)

    # Store adjusted scores
    combined_gdf['farmshed_score'] = np.round(farmshed_scores_adjusted_state, 2)  # backward compat
    combined_gdf['farmshed_score_state'] = np.round(farmshed_scores_adjusted_state, 2)
    combined_gdf['farmshed_score_national'] = np.round(farmshed_scores_adjusted_national, 2)

    # Assign categories based on adjusted scores
    combined_gdf['farmshed_category'] = [categorize_score(s) for s in farmshed_scores_adjusted_state]  # backward compat
    combined_gdf['farmshed_category_state'] = combined_gdf['farmshed_category']
    combined_gdf['farmshed_category_national'] = [categorize_score(s) for s in farmshed_scores_adjusted_national]

    # Fill NaN-friendly fields
    if 'product_list' not in combined_gdf.columns:
        combined_gdf['product_list'] = 'none'
    else:
        combined_gdf['product_list'] = combined_gdf['product_list'].fillna('none')
    for col in ['human_food_acres', 'human_food_area_km2', 'scale_neighbor_aware', 'scale_per_capita',
                'unique_products', 'diversity_neighbor_aware',
                'quality_count', 'organic_count', 'regenerative_count', 'quality_neighbor_aware',
                'csa_count', 'farmers_market_count', 'accessibility_count', 'accessibility_neighbor_aware']:
        if col in combined_gdf.columns:
            combined_gdf[col] = combined_gdf[col].fillna(0)

    # Keep essential columns from base
    columns_to_keep = [
        'geoid', 'pop', 'area_km2', 'pop_density',
        'scale_score', 'diversity_score', 'quality_score', 'accessibility_score',
        # State-based scores
        'farmshed_base_score', 'farmshed_base_state', 'farmshed_score', 'farmshed_score_state',
        'farmshed_category', 'farmshed_category_state',
        # National-based scores
        'farmshed_base_national', 'farmshed_score_national', 'farmshed_category_national',
        # Supporting attributes
        'human_food_acres', 'human_food_area_km2', 'scale_neighbor_aware', 'scale_per_capita',
        'unique_products', 'product_list', 'diversity_neighbor_aware',
        'quality_count', 'organic_count', 'regenerative_count', 'quality_neighbor_aware',
        'csa_count', 'farmers_market_count', 'accessibility_count', 'accessibility_neighbor_aware',
        'geometry'
    ]

    # Filter to existing columns
    columns_to_keep = [c for c in columns_to_keep if c in combined_gdf.columns]
    combined_gdf = combined_gdf[columns_to_keep]

    # Save output
    output_path = state_dir / "farmshed_combined.geojson"
    combined_gdf.to_file(output_path, driver="GeoJSON")

    print(f"\n{'='*70}")
    print(f"COMBINED FARMSHED COMPLETE")
    print(f"{'='*70}")
    print(f"\n✓ Saved to: {output_path}")
    print(f"  Block groups: {len(combined_gdf):,}")

    # Statistics - STATE scores
    print(f"\nSTATE-NORMALIZED Base Farmshed Score (before population adjustment):")
    print(f"  Mean: {base_farmshed_scores_state.mean():.2f}")
    print(f"  Median: {np.median(base_farmshed_scores_state):.2f}")
    print(f"  Std Dev: {base_farmshed_scores_state.std():.2f}")
    print(f"  Min: {base_farmshed_scores_state.min():.2f}")
    print(f"  Max: {base_farmshed_scores_state.max():.2f}")

    print(f"\nSTATE Final Farmshed Score (population-adjusted):")
    print(f"  Mean: {farmshed_scores_adjusted_state.mean():.2f}")
    print(f"  Median: {np.median(farmshed_scores_adjusted_state):.2f}")
    print(f"  Std Dev: {farmshed_scores_adjusted_state.std():.2f}")
    print(f"  Min: {farmshed_scores_adjusted_state.min():.2f}")
    print(f"  Max: {farmshed_scores_adjusted_state.max():.2f}")

    # Statistics - NATIONAL scores
    print(f"\nNATIONAL-NORMALIZED Base Farmshed Score (before population adjustment):")
    print(f"  Mean: {base_farmshed_scores_national.mean():.2f}")
    print(f"  Median: {np.median(base_farmshed_scores_national):.2f}")
    print(f"  Std Dev: {base_farmshed_scores_national.std():.2f}")
    print(f"  Min: {base_farmshed_scores_national.min():.2f}")
    print(f"  Max: {base_farmshed_scores_national.max():.2f}")

    print(f"\nNATIONAL Final Farmshed Score (population-adjusted):")
    print(f"  Mean: {farmshed_scores_adjusted_national.mean():.2f}")
    print(f"  Median: {np.median(farmshed_scores_adjusted_national):.2f}")
    print(f"  Std Dev: {farmshed_scores_adjusted_national.std():.2f}")
    print(f"  Min: {farmshed_scores_adjusted_national.min():.2f}")
    print(f"  Max: {farmshed_scores_adjusted_national.max():.2f}")

    # Show impact of population adjustment (using state scores)
    avg_adjustment = (farmshed_scores_adjusted_state / (base_farmshed_scores_state + 0.01)).mean()
    print(f"\nPopulation Adjustment Impact (state scores):")
    print(f"  Average adjustment factor: {avg_adjustment:.2%}")
    print(f"  Block groups with >90% retention: {np.sum(farmshed_scores_adjusted_state >= base_farmshed_scores_state * 0.9):,}")
    print(f"  Block groups with 70-90% retention: {np.sum((farmshed_scores_adjusted_state >= base_farmshed_scores_state * 0.7) & (farmshed_scores_adjusted_state < base_farmshed_scores_state * 0.9)):,}")
    print(f"  Block groups with <70% retention: {np.sum(farmshed_scores_adjusted_state < base_farmshed_scores_state * 0.7):,}")

    print(f"\nCategory Distribution (State):")
    categories = combined_gdf['farmshed_category_state'].value_counts()
    for cat in ['None', 'Low', 'Medium-Low', 'Medium', 'Medium-High', 'High']:
        count = categories.get(cat, 0)
        pct = (count / len(combined_gdf)) * 100
        print(f"  {cat:12s}: {count:5,} ({pct:5.1f}%)")

    print(f"\nCategory Distribution (National):")
    categories_nat = combined_gdf['farmshed_category_national'].value_counts()
    for cat in ['None', 'Low', 'Medium-Low', 'Medium', 'Medium-High', 'High']:
        count = categories_nat.get(cat, 0)
        pct = (count / len(combined_gdf)) * 100
        print(f"  {cat:12s}: {count:5,} ({pct:5.1f}%)")

    print(f"\nDimension Correlations (state-normalized):")
    print(f"  Scale vs Diversity: {np.corrcoef(scale_scores_state, diversity_scores_state)[0,1]:.3f}")
    print(f"  Scale vs Quality: {np.corrcoef(scale_scores_state, quality_scores_state)[0,1]:.3f}")
    print(f"  Scale vs Accessibility: {np.corrcoef(scale_scores_state, accessibility_scores_state)[0,1]:.3f}")
    print(f"  Diversity vs Quality: {np.corrcoef(diversity_scores_state, quality_scores_state)[0,1]:.3f}")
    print(f"  Diversity vs Accessibility: {np.corrcoef(diversity_scores_state, accessibility_scores_state)[0,1]:.3f}")
    print(f"  Quality vs Accessibility: {np.corrcoef(quality_scores_state, accessibility_scores_state)[0,1]:.3f}")

    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Combine farmshed dimensions into final score')
    parser.add_argument('--state', default='massachusetts', help='State name (lowercase)')
    parser.add_argument('--weights', type=str, help='Custom weights (e.g., scale=0.3,diversity=0.3,quality=0.2,accessibility=0.2)')

    args = parser.parse_args()

    # Parse weights if provided
    if args.weights:
        try:
            weights = parse_weights(args.weights)
        except ValueError as e:
            print(f"ERROR: {e}")
            sys.exit(1)
    else:
        weights = DEFAULT_WEIGHTS.copy()

    success = compute_combined_farmshed(state_name=args.state, weights=weights)
    sys.exit(0 if success else 1)
