# Scripts Inventory

## ACTIVE SCRIPTS (v2.0 Pipeline)

### Main Pipeline
- **build_state_farmshed_v2.py** - Main orchestrator with visual progress

### Core Utilities
- **Data_access_code.py** - Census data and boundary downloads
- **cdl_weights.py** - Crop classification (human food vs other)
- **utils.py** - Helper functions

### Data Preparation
- **farm_pipeline_complete.py** - Web-scrapes LocalHarvest + merges with Rodale & Regenerative
- **create_human_food_polygons.py** - CDL→polygons filtered for human food

### Dimension Computation (4D Scoring)
- **compute_scale.py** - Human food acreage
- **compute_diversity.py** - Product variety
- **compute_quality.py** - Organic/regenerative density
- **compute_accessibility.py** - CSA/market distribution

### Final Assembly
- **compute_combined_farmshed.py** - Weighted 4D combination
- **compute_hospital_farmshed_v2.py** - Spatial join to hospitals

## UNUSED SCRIPTS (can be removed)

- **compute_hospital_farmshed.py** - OLD v1.0 version (replaced by v2)
- **create_weighted_farm_polygons.py** - OLD v1.0 weighted scoring

## ARCHIVED SCRIPTS (v1.0)

Located in `scripts_archive_v1/`:
- compute_blockgroup_from_weighted_polygons.py
- compute_neighborhood_farm_density.py
- compute_balanced_farmshed_accessibility.py
- compute_organic_farm_density.py
- compute_organic_farmshed_accessibility.py
- compute_healthy_farmshed.py
- process_organic_farms.py
- build_state_farmshed.py
