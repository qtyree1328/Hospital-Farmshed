#!/bin/bash
# Build farmshed data for remaining Northeast states
# This will REPLACE existing files with new versions that include national normalization fields
# Farm data is PRESERVED if cached (farm_points_unified.geojson)
# Block groups are automatically downloaded if not present

cd "$(dirname "$0")"

# Function to download block groups if not present
download_block_groups() {
    local fips="$1"
    local year="2023"
    local filename="tl_${year}_${fips}_bg"
    local bg_dir="data_raw/Block_groups/${filename}"

    if [ -d "$bg_dir" ]; then
        echo "  Block groups already cached: $bg_dir"
        return 0
    fi

    echo "  Downloading block groups for FIPS $fips..."
    mkdir -p data_raw/Block_groups

    local url="https://www2.census.gov/geo/tiger/TIGER${year}/BG/${filename}.zip"
    local zipfile="data_raw/Block_groups/${filename}.zip"

    if ! curl -s -o "$zipfile" "$url"; then
        echo "  ERROR: Failed to download $url"
        return 1
    fi

    if [ ! -f "$zipfile" ]; then
        echo "  ERROR: Download failed - file not created"
        return 1
    fi

    echo "  Extracting to ${bg_dir}/"
    unzip -q "$zipfile" -d "$bg_dir"
    rm "$zipfile"

    echo "  Block groups ready: $bg_dir"
    return 0
}

# States to process: "state_name:fips_code"
STATES="connecticut:09 maine:23 new_hampshire:33 pennsylvania:42 rhode_island:44 vermont:50"

echo "============================================================"
echo "FARMSHED PIPELINE - REMAINING NORTHEAST STATES"
echo "============================================================"
echo ""
echo "States to process:"
for entry in $STATES; do
    state="${entry%%:*}"
    fips="${entry##*:}"
    echo "  - $state (FIPS: $fips)"
done
echo ""
echo "This will:"
echo "  - DOWNLOAD block groups from Census Bureau if not cached"
echo "  - PRESERVE existing farm_points_unified.geojson (use cached farm data)"
echo "  - REPLACE dimension and farmshed output files in data_out/{state}/"
echo ""
read -p "Press Enter to continue or Ctrl+C to cancel..."
echo ""

# Track results
SUCCEEDED=""
FAILED=""

for entry in $STATES; do
    state="${entry%%:*}"
    fips="${entry##*:}"

    echo ""
    echo "============================================================"
    echo "Processing: $state (FIPS: $fips)"
    echo "Started: $(date)"
    echo "============================================================"

    # Download block groups if not present
    if ! download_block_groups "$fips"; then
        FAILED="$FAILED $state"
        echo ""
        echo "✗ $state FAILED (could not download block groups)"
        continue
    fi

    # Check if farm data is cached
    FARM_CACHE="data_out/${state}/farm_points_unified.geojson"
    if [ -f "$FARM_CACHE" ]; then
        echo "  Using cached farm data: $FARM_CACHE"
    else
        echo "  No cached farm data - will scrape fresh"
    fi

    # Delete the dimension files to force recomputation with national normalization
    echo "  Clearing dimension caches..."
    rm -f "data_out/${state}/blockgroup_scale.geojson"
    rm -f "data_out/${state}/blockgroup_diversity.geojson"
    rm -f "data_out/${state}/blockgroup_quality.geojson"
    rm -f "data_out/${state}/blockgroup_accessibility.geojson"
    rm -f "data_out/${state}/farmshed_combined.geojson"
    rm -f "data_out/${state}/hospitals_with_farmshed.geojson"

    if python3 scripts/build_state_farmshed_v2.py --state-fips "$fips" --state-name "$state"; then
        SUCCEEDED="$SUCCEEDED $state"
        echo ""
        echo "✓ $state completed successfully"
    else
        FAILED="$FAILED $state"
        echo ""
        echo "✗ $state FAILED"
    fi

    echo "Finished: $(date)"
done

echo ""
echo "============================================================"
echo "SUMMARY"
echo "============================================================"
echo ""
echo "Succeeded:$SUCCEEDED"

if [ -n "$FAILED" ]; then
    echo ""
    echo "Failed:$FAILED"
fi

echo ""
echo "Done!"
