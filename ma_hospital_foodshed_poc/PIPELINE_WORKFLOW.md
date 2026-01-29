# Hospital Farmshed Pipeline v2.0 Workflow

## Visual Progress Output

When you run the pipeline, you'll see clear step-by-step progress:

```
══════════════════════════════════════════════════════════════════════
║ HOSPITAL FARMSHED ANALYSIS v2.0
║ State: MASSACHUSETTS (FIPS: 25)
══════════════════════════════════════════════════════════════════════

Running 12-step pipeline...

[1/12] State Boundary
──────────────────────────────────────────────────────────────────────
  ✓ Cached: boundary.geojson

[2/12] Hospitals
──────────────────────────────────────────────────────────────────────
  ✓ Cached: 66 hospitals

... etc
```

## Complete 12-Step Workflow

### STEP 1: State Boundary
- Downloads TIGER state boundaries (Census Bureau)
- Clips to target state using FIPS code
- **Output**: `boundary.geojson`
- **Status indicators**: `→ Downloading...` or `✓ Cached`

### STEP 2: Hospitals
- Loads OSM hospitals for Northeast US
- Clips to state boundary
- **Output**: `hospitals.geojson`
- **Shows count**: e.g., "✓ Cached: 66 hospitals"

### STEP 3: Block Groups & Population
- Downloads TIGER block group boundaries
- Fetches Census ACS 5-year population data
- **Output**: `population_density.geojson`
- **Shows count**: e.g., "✓ Cached: 5,114 block groups"

### STEP 4: CDL Raster Clipping
- Clips national Cropland Data Layer (CDL) to state
- Converts from national raster to state-specific raster
- **Output**: `cdl_{state}.tif`
- **Shows dimensions**: e.g., "✓ Complete: 1024 x 768 pixels"

### STEP 5: Farm Points (Rodale + Regenerative)
- Loads merged farm database (Rodale + Regenerative)
- Copies to unified farm points format
- **Output**: `farm_points_unified.geojson`
- **Shows count**: e.g., "✓ Complete: 31,135 farm points"

### STEP 6: Farm Polygons (CDL Human Food)
- **→ Converting CDL raster to polygons...**
- **→ Filtering for human food crops only...**
  - Uses `cdl_weights.py` to identify 76 human food crops
  - Excludes corn (field), soybeans, hay, cotton
- **→ Fetching OSM farm polygons...**
- **Output**: `farm_polygons_human_food.geojson`
- **Shows count**: e.g., "✓ Complete: 112,554 farm polygons"

### STEP 7: SCALE Dimension
- Calculates total human food acreage per block group
- Uses equal-area projection (EPSG:5070) for accuracy
- Percentile normalization (0-100)
- **Progress**: Shows "Processed 3,000/5,114..." every 3000 blocks
- **Output**: `blockgroup_scale.geojson`
- **Properties**: `human_food_acres`, `scale_normalized`

### STEP 8: DIVERSITY Dimension
- Counts unique food products per block group
- Combines point data products + CDL crop types
- Log-scale normalization
- **Output**: `blockgroup_diversity.geojson`
- **Properties**: `unique_products`, `diversity_normalized`

### STEP 9: QUALITY Dimension
- Counts organic/regenerative farms per block group
- Neighbor-aware scoring (10% weight from adjacent blocks)
- **Progress**: Shows "Processed 500/5,114..." every 500 blocks
- **Output**: `blockgroup_quality.geojson`
- **Properties**: `quality_farm_count`, `quality_normalized`

### STEP 10: ACCESSIBILITY Dimension
- Counts CSA/farmers market distribution points
- Neighbor-aware scoring (15% weight - wider service area)
- **Progress**: Shows progress bars
- **Output**: `blockgroup_accessibility.geojson`
- **Properties**: `accessibility_count`, `accessibility_normalized`

### STEP 11: COMBINED Farmshed
- Weighted combination of all 4 dimensions
- **Default weights**:
  - Scale: 30%
  - Diversity: 25%
  - Quality: 25%
  - Accessibility: 20%
- **Output**: `farmshed_combined.geojson`
- **Properties**: `farmshed_combined` (0-100 score)

### STEP 12: Hospital Assignment
- Spatial join: hospitals → block groups
- Each hospital gets nearest block group's scores
- **Output**: `hospitals_with_farmshed.geojson`
- **Properties**: `scale`, `diversity`, `quality`, `accessibility`, `farmshed_combined`

## Run the Pipeline

```bash
python3 scripts/build_state_farmshed_v2.py --state-fips 25 --state-name massachusetts
```

## Cache Behavior

- All steps check if output already exists
- If found: Shows "✓ Cached: {details}"
- If not found: Runs computation and shows progress
- **To force recompute**: Delete the specific output file

## Error Handling

- **Critical errors** (steps 1-6): Pipeline stops immediately
- **Non-critical errors** (steps 7-12): Shows warning but continues
- **Clear error messages**: Shows which file is missing or what failed
