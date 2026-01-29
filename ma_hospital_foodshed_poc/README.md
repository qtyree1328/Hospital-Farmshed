# Northeast Hospital Farmshed (v2)

Hospital-focused local food potential analysis using a 4‑dimension scoring system (Scale, Diversity, Quality, Accessibility). The v2 pipeline is orchestrated by `scripts/build_state_farmshed_v2.py` and produces per‑state GeoJSON layers consumed by the web map.

## Quick Start

```bash
cd ma_hospital_foodshed_poc
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the full pipeline for a state (example: MA)
python scripts/build_state_farmshed_v2.py --state-fips 25 --state-name massachusetts

# Serve the map
python -m http.server 8000 --directory web
# open http://localhost:8000
```

## What the Pipeline Does

`scripts/build_state_farmshed_v2.py` runs 12 cached steps and writes to `data_out/{state}/`:
- boundary.geojson, population_density.geojson, hospitals.geojson
- farm_points_unified.geojson (LocalHarvest + Rodale + regenerative)
- farm_polygons_human_food.geojson (CDL/OSM filtered to human food crops)
- blockgroup_scale/diversity/quality/accessibility.geojson (four dimensions, 0–100)
- farmshed_combined.geojson (weighted 4D score)
- hospitals_with_farmshed.geojson (hospital join with scores/metadata)
- updates `data_out/states.json` for the web app state picker

Supporting scripts (called by the orchestrator):
- `create_human_food_polygons.py` (CDL clipping + OSM farms, human-food filter)
- `farm_pipeline_complete.py` (unified farm points + products/flags)
- `compute_{scale|diversity|quality|accessibility}.py`
- `compute_combined_farmshed.py`, `compute_hospital_farmshed_v2.py`

## Scoring Dimensions (0–100 each)
- **Scale**: Human-food acreage (CDL + OSM polygons)
- **Diversity**: Unique products from crops + farm point products
- **Quality**: Organic/regenerative density
- **Accessibility**: CSA/market distribution density
- **Combined**: Weighted blend (defaults: 30/25/25/20)

## Web Map Inputs

The frontend loads only v2 outputs from `web/data_out -> ../data_out`:
- Polygon layers: `blockgroup_{scale,diversity,quality,accessibility}.geojson`, `farmshed_combined.geojson`, `population_density.geojson`
- Points: `farm_points_unified.geojson`, `hospitals_with_farmshed.geojson`
- Registry: `states.json`

## Notes
- Old v1 regular/organic/healthy scripts are deprecated; the v2 orchestrator is the supported workflow.
- To force a recompute for a layer, delete that file in `data_out/{state}/` and rerun the pipeline.
