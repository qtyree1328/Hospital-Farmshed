#!/bin/bash
# Download TIGER block groups for a given state FIPS code
# Usage: ./download_block_groups.sh <FIPS_CODE>
# Example: ./download_block_groups.sh 10  (Delaware)

if [ -z "$1" ]; then
    echo "Usage: $0 <STATE_FIPS_CODE>"
    echo ""
    echo "Common FIPS codes:"
    echo "  09 - Connecticut"
    echo "  10 - Delaware"
    echo "  23 - Maine"
    echo "  25 - Massachusetts"
    echo "  33 - New Hampshire"
    echo "  34 - New Jersey"
    echo "  36 - New York"
    echo "  42 - Pennsylvania"
    echo "  44 - Rhode Island"
    echo "  50 - Vermont"
    exit 1
fi

FIPS="$1"
YEAR="2023"

cd "$(dirname "$0")"

# Create directory if needed
mkdir -p data_raw/Block_groups

cd data_raw/Block_groups

FILENAME="tl_${YEAR}_${FIPS}_bg"
URL="https://www2.census.gov/geo/tiger/TIGER${YEAR}/BG/${FILENAME}.zip"

if [ -d "$FILENAME" ]; then
    echo "Directory $FILENAME already exists. Skipping download."
    exit 0
fi

echo "Downloading: $URL"
curl -O "$URL"

if [ ! -f "${FILENAME}.zip" ]; then
    echo "ERROR: Download failed"
    exit 1
fi

echo "Extracting to ${FILENAME}/"
unzip -q "${FILENAME}.zip" -d "$FILENAME"

echo "Cleaning up zip file..."
rm "${FILENAME}.zip"

echo "Done! Block groups saved to data_raw/Block_groups/${FILENAME}/"
