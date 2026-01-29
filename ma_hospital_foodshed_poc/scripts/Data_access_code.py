#### Filtering from Local Harvest by state

import re
import json
import time
import requests
from urllib.parse import urljoin

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except Exception:
    HAS_BS4 = False

BASE = "https://www.localharvest.org"
STATE = "ma"

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
})

# ----------------------------
# Helpers
# ----------------------------
def fetch(url: str) -> requests.Response:
    r = session.get(url, timeout=30, allow_redirects=True)
    r.raise_for_status()
    return r

def strip_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()

def parse_listing_link_from_minfo(html: str):
    """
    minfo.jsp often contains an <a href="...">Name</a>
    Return absolute URL if found.
    """
    if HAS_BS4:
        soup = BeautifulSoup(html, "html.parser")
        a = soup.find("a", href=True)
        if a and a["href"]:
            return urljoin(BASE, a["href"])
        return None
    # regex fallback
    m = re.search(r'<a[^>]+href="([^"]+)"', html, re.IGNORECASE)
    if m:
        return urljoin(BASE, m.group(1))
    return None

def parse_name_from_listing(html: str):
    """
    Use <title> minus '- LocalHarvest', fallback to <h1>
    """
    if HAS_BS4:
        soup = BeautifulSoup(html, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else None
        if title:
            title = re.sub(r"\s*-\s*LocalHarvest\s*$", "", title).strip()
            if title:
                return title
        h1 = soup.find("h1")
        if h1:
            return strip_ws(h1.get_text(" ", strip=True))
        return None

    m = re.search(r"<title>\s*(.*?)\s*</title>", html, re.IGNORECASE | re.DOTALL)
    if m:
        title = strip_ws(m.group(1))
        title = re.sub(r"\s*-\s*LocalHarvest\s*$", "", title).strip()
        if title:
            return title
    m = re.search(r"<h1[^>]*>\s*(.*?)\s*</h1>", html, re.IGNORECASE | re.DOTALL)
    if m:
        return strip_ws(re.sub(r"<[^>]+>", "", m.group(1)))
    return None

def parse_category_label(html: str):
    """
    On many LocalHarvest pages, near the top it shows something like:
      'Dalton, Massachusetts   Local Food Business'
    or 'Family Farm', 'Farmers Market', etc.
    This is heuristic: pull a short label near the location icon area.
    """
    if not HAS_BS4:
        return None

    soup = BeautifulSoup(html, "html.parser")

    # Grab a small chunk of visible text near top of page
    body_text = soup.get_text("\n", strip=True)
    lines = [strip_ws(x) for x in body_text.split("\n") if strip_ws(x)]

    # Look for known labels
    known = [
        "Family Farm", "Farmers Market", "CSA", "Restaurant", "Wholesale",
        "Local Food Business", "Grocery / Store", "Food Co-op", "Farm Stand"
    ]
    for ln in lines[:120]:  # only scan top-ish
        for k in known:
            if k.lower() in ln.lower():
                return k
    return None

# Keyword-based inference (you asked: “scrape key words like farm, farmers market, or csa”)
KEYWORD_RULES = [
    ("Farmers Market", [
        r"\bfarmers[' ]market\b", r"\bfarmers market\b", r"\bmarket\b.*\bfarmers\b"
    ]),
    ("CSA", [
        r"\bcsa\b", r"\bcommunity supported agriculture\b", r"\bshares?\b.*\b(csa|community supported)\b"
    ]),
    ("Farm", [
        r"\bfarm\b", r"\borganic farm\b", r"\bfarm stand\b", r"\bproduce\b.*\bfarm\b"
    ]),
    ("Wholesale", [
        r"\bwholesale\b", r"\bdistributor\b", r"\bbulk\b.*\borders?\b"
    ]),
    ("Restaurant", [
        r"\brestaurant\b", r"\bcafe\b", r"\bbistro\b", r"\bdiner\b"
    ]),
]

NEGATIVE_HINTS = [
    # prevent classifying every listing as a farm just because the word appears in a random phrase
    r"\bfarmers market\b",  # if it’s a farmers market, don't also call it "Farm"
]

def infer_type_from_text(html: str):
    """
    Score types by keyword hits across visible page text.
    Returns (best_type, hits_dict)
    """
    text = html
    if HAS_BS4:
        soup = BeautifulSoup(html, "html.parser")
        text = soup.get_text(" ", strip=True)

    text_l = text.lower()

    # If we see explicit farmers market, that dominates over generic farm mentions
    scores = {}
    hits = {}

    for label, patterns in KEYWORD_RULES:
        scores[label] = 0
        hits[label] = []
        for pat in patterns:
            m = re.search(pat, text_l, re.IGNORECASE)
            if m:
                scores[label] += 1
                hits[label].append(pat)

    # basic dominance rules
    if scores.get("Farmers Market", 0) > 0:
        # reduce Farm if the only reason is "farmers market"
        for pat in NEGATIVE_HINTS:
            if re.search(pat, text_l, re.IGNORECASE):
                scores["Farm"] = max(0, scores.get("Farm", 0) - 1)

    best = None
    best_score = 0
    for k, v in scores.items():
        if v > best_score:
            best = k
            best_score = v

    return best, {k: hits[k] for k in hits if hits[k]}

def resolve_listing_url(loc_id: int):
    """
    Prefer minfo.jsp because it often links to the “pretty” listing page.
    Fallback to /locations/{id}
    """
    minfo_url = f"{BASE}/ajax/minfo.jsp?id={loc_id}"
    try:
        r = fetch(minfo_url)
        link = parse_listing_link_from_minfo(r.text)
        if link:
            return link
    except Exception:
        pass

    # fallback (will redirect sometimes)
    try:
        r = fetch(f"{BASE}/locations/{loc_id}")
        return r.url  # final URL after redirects
    except Exception:
        return f"{BASE}/locations/{loc_id}"

# ----------------------------
# Load your existing GeoJSON (recommended)
# ----------------------------
# NOTE: This code only runs if this script is executed directly,
# not when imported as a module
if __name__ == "__main__":
    IN_GEOJSON = "massachusetts_localharvest.geojson"
    with open(IN_GEOJSON, "r", encoding="utf-8") as f:
        gj = json.load(f)

    features = gj["features"]
    print(f"Loaded features: {len(features)}")

    # ----------------------------
    # Enrich by scraping listing pages
    # ----------------------------
    for i, feat in enumerate(features, 1):
        props = feat.get("properties", {})
        loc_id = props.get("id")
        if loc_id is None:
            continue

        # Skip if already has name AND you trust it
        # (you probably don't; so we refresh everything)
        url = resolve_listing_url(int(loc_id))
        props["resolved_url"] = url

        try:
            r = fetch(url)
            html = r.text
        except Exception:
            props["scrape_error"] = True
            continue

        # Name
        name = parse_name_from_listing(html)
        if name:
            props["name"] = name

        # Category label (what LocalHarvest shows near top)
        cat = parse_category_label(html)
        if cat:
            props["category_label"] = cat

        # Keyword-based inferred type (your ask)
        inferred, hit_patterns = infer_type_from_text(html)
        if inferred:
            props["inferred_type"] = inferred
            props["inferred_type_hits"] = hit_patterns

        # Optional: override "type_name" if inferred conflicts
        # Keep raw map code in 'type' but make a "best_type" for your use.
        # Priority: category_label (if it is one of the main ones) > inferred_type > existing type_name
        main = {"Family Farm", "Farmers Market", "CSA", "Restaurant", "Wholesale", "Farm"}
        if props.get("category_label") in main:
            props["best_type"] = props["category_label"]
        elif props.get("inferred_type") in main:
            props["best_type"] = props["inferred_type"]
        else:
            props["best_type"] = props.get("type_name")

        feat["properties"] = props

        if i % 25 == 0:
            print(f"Scraped {i}/{len(features)}")
        time.sleep(0.25)

    # ----------------------------
    # Write enriched GeoJSON
    # ----------------------------
    OUT_GEOJSON = "massachusetts_localharvest_enriched.geojson"
    with open(OUT_GEOJSON, "w", encoding="utf-8") as f:
        json.dump(gj, f, ensure_ascii=False, indent=2)

    print(f"Wrote: {OUT_GEOJSON}")


##### Filtering hospitals from OSM with overpass for Northeast states

# ------------------------------------------------------------
# OSM Hospitals: Northeast US -> single GeoJSON (with hospital_type)
# ------------------------------------------------------------
import requests
import pandas as pd
import json
import time
from pathlib import Path

OUT_DIR = Path("out"); OUT_DIR.mkdir(exist_ok=True)

# Northeast states (US Census Bureau region definition)
NORTHEAST_STATES = [
    "Connecticut", "Maine", "Massachusetts", "New Hampshire",
    "Rhode Island", "Vermont", "New Jersey", "New York", "Pennsylvania"
]

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
]
TIMEOUT_S = 240

def classify_hospital(tags: dict) -> str:
    name = (tags.get("name") or "").lower()
    speciality = (tags.get("healthcare:speciality") or tags.get("healthcare:specialty") or "").lower()
    emergency = (tags.get("emergency") or "").lower()
    operator = (tags.get("operator") or "").lower()

    if "psychiatr" in speciality or "psychiatr" in name:
        return "psychiatric"
    if "paediatr" in speciality or "pediatric" in name or "paediatric" in name or "children" in name:
        return "children"
    if "oncolog" in speciality or "cancer" in name:
        return "oncology"
    if "rehabil" in speciality or "rehab" in name:
        return "rehabilitation"
    if "matern" in speciality or "women" in name or "obstetric" in name:
        return "maternity"
    if "cardiol" in speciality:
        return "cardiology"
    if name.startswith("va ") or "veterans" in name or "dept of veterans" in operator:
        return "veterans"
    if emergency == "yes":
        return "general_acute"
    if "general hospital" in name or name.endswith(" hospital") or "medical center" in name:
        return "general"
    return "hospital_unspecified"

def overpass_post(query: str, timeout=TIMEOUT_S):
    last_err = None
    for url in OVERPASS_URLS:
        try:
            r = requests.post(url, data=query.encode("utf-8"), timeout=timeout, headers={"User-Agent":"osm-hospitals-ne/1.0"})
            r.raise_for_status()
            return r.json()
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"All Overpass endpoints failed. Last error: {last_err}")

def fetch_state_hospitals(state_name: str) -> list[dict]:
    # admin_level=4 works for most US states; name match must be exact
    query = f"""
    [out:json][timeout:180];
    area["name"="{state_name}"]["admin_level"="4"]["boundary"="administrative"]->.a;
    (
      node["amenity"="hospital"](area.a);
      way["amenity"="hospital"](area.a);
      relation["amenity"="hospital"](area.a);
    );
    out center tags;
    """
    data = overpass_post(query)

    feats = []
    for el in data.get("elements", []):
        tags = el.get("tags", {}) or {}
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue

        # keep a compact but useful set of properties + full tags blob
        props = {
            "state": state_name,
            "hospital_type": classify_hospital(tags),
            "osm_type": el.get("type"),
            "osm_id": el.get("id"),
            "name": tags.get("name"),
            "operator": tags.get("operator"),
            "operator_type": tags.get("operator:type"),
            "ownership": tags.get("ownership"),
            "emergency": tags.get("emergency"),
            "speciality": tags.get("healthcare:speciality") or tags.get("healthcare:specialty"),
            "website": tags.get("website"),
            "phone": tags.get("phone"),
            "addr_housenumber": tags.get("addr:housenumber"),
            "addr_street": tags.get("addr:street"),
            "addr_city": tags.get("addr:city"),
            "addr_state": tags.get("addr:state"),
            "addr_postcode": tags.get("addr:postcode"),
            "tags": tags,  # keep full OSM tags for downstream enrichment
        }

        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [float(lon), float(lat)]},
            "properties": props,
        })
    return feats

if __name__ == "__main__":
    all_features = []
    for i, st in enumerate(NORTHEAST_STATES, 1):
        print(f"[{i}/{len(NORTHEAST_STATES)}] Fetching hospitals for {st} ...")
        feats = fetch_state_hospitals(st)
        print(f"  -> {len(feats)} features")
        all_features.extend(feats)
        time.sleep(1.0)  # be polite to Overpass

    # Optional: de-dupe by osm_type+osm_id across state boundary quirks
    seen = set()
    deduped = []
    for f in all_features:
        k = (f["properties"]["osm_type"], f["properties"]["osm_id"])
        if k in seen:
            continue
        seen.add(k)
        deduped.append(f)

    out_path = OUT_DIR / "osm_hospitals_northeast.geojson"
    out_path.write_text(json.dumps({"type":"FeatureCollection","features":deduped}, ensure_ascii=False))

    print(f"\nTotal features (raw): {len(all_features)}")
    print(f"Total features (deduped): {len(deduped)}")
    print(f"Wrote: {out_path}")


##### Filtering orgainc farms from rodale institute
import requests
import json
import pandas as pd
import geopandas as gpd
try:
    import folium
except ImportError:
    folium = None

# ==========================================
# PART 1: Harvest Rodale (Direct ArcGIS REST Layer)
# ==========================================
def get_rodale_arcgis_data():
    print("Fetching Rodale Institute data from ArcGIS...")
    base_url = "https://services6.arcgis.com/m4tZqgNyzTdjY9jG/arcgis/rest/services/All_Organic/FeatureServer/0/query"
    
    all_features = []
    offset = 0
    limit = 1000 
    
    while True:
        params = {
            "f": "json",
            "where": "1=1",
            "returnGeometry": "true",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*", # Request ALL fields
            "outSR": "4326",
            "resultOffset": offset,
            "resultRecordCount": limit
        }
        
        try:
            r = requests.get(base_url, params=params)
            r.raise_for_status()
            data = r.json()
            
            features = data.get('features', [])
            if not features:
                break
                
            all_features.extend(features)
            print(f"  Fetched {len(features)} Rodale records...")
            
            if len(features) < limit:
                break
            offset += limit
            
        except Exception as e:
            print(f"  Error fetching Rodale batch: {e}")
            break

    # Process Data
    clean_data = []
    for f in all_features:
        try:
            attrs = f.get('attributes', {})
            geom = f.get('geometry', {})
            
            if geom and 'y' in geom and 'x' in geom:
                # COPY attributes so we don't lose phone, email, etc.
                props = attrs.copy()
                
                # Normalize keys for the map loop
                props['source'] = 'Rodale Institute'
                props['latitude'] = geom['y']
                props['longitude'] = geom['x']
                props['name'] = attrs.get('Operation1') or attrs.get('Name') or attrs.get('Company') or "Unknown"
                props['url'] = "https://rodaleinstitute.org/consulting/organic-farm-search-tool/"
                
                clean_data.append(props)
        except:
            continue

    return pd.DataFrame(clean_data)


##### Get Census Block Groups with Population Data
def get_block_groups_with_population(state_fips, year=2023):
    """
    Download Census block groups with population data for a given state.

    Args:
        state_fips (str): 2-digit state FIPS code
        year (int): Census year (default 2023)

    Returns:
        geopandas.GeoDataFrame: Block groups with population data
    """
    import geopandas as gpd
    from pathlib import Path

    # First check for locally cached block groups
    script_dir = Path(__file__).resolve().parent
    data_raw = script_dir.parent / "data_raw"

    # Check multiple possible locations for cached block groups
    local_paths = [
        data_raw / "Block_groups" / f"tl_{year}_{state_fips}_bg",
        data_raw / f"tl_{year}_{state_fips}_bg",
    ]

    bg_gdf = None
    for local_dir in local_paths:
        if local_dir.exists():
            shp_files = list(local_dir.glob("*.shp"))
            if shp_files:
                print(f"Loading block groups from local cache: {local_dir}")
                bg_gdf = gpd.read_file(shp_files[0])
                bg_gdf = bg_gdf.to_crs(4326)  # WGS84
                break

    # If no local cache, download from Census
    if bg_gdf is None:
        bg_url = f"https://www2.census.gov/geo/tiger/TIGER{year}/BG/tl_{year}_{state_fips}_bg.zip"
        print(f"Downloading block groups from: {bg_url}")
        bg_gdf = gpd.read_file(bg_url)
        bg_gdf = bg_gdf.to_crs(4326)  # WGS84

    # Download population data from Census API
    # Note: This requires a Census API key, but for now we'll add a placeholder
    # You can get a free key at https://api.census.gov/data/key_signup.html
    try:
        import requests
        census_url = f"https://api.census.gov/data/{year}/acs/acs5"
        params = {
            'get': 'B01003_001E',  # Total population variable
            'for': 'block group:*',
            'in': f'state:{state_fips} county:*',  # Must include county:* for block group queries
        }

        response = requests.get(census_url, params=params)
        if response.ok:
            data = response.json()

            # Convert to DataFrame
            import pandas as pd
            pop_df = pd.DataFrame(data[1:], columns=data[0])
            pop_df.rename(columns={'B01003_001E': 'population'}, inplace=True)
            pop_df['population'] = pd.to_numeric(pop_df['population'], errors='coerce')

            # Create GEOID for joining
            pop_df['GEOID'] = pop_df['state'] + pop_df['county'] + pop_df['tract'] + pop_df['block group']

            # Join with geometries
            bg_gdf = bg_gdf.merge(pop_df[['GEOID', 'population']], on='GEOID', how='left')
        else:
            print(f"Warning: Could not fetch population data from Census API")
            bg_gdf['population'] = 0

    except Exception as e:
        print(f"Warning: Error fetching population data: {e}")
        bg_gdf['population'] = 0

    # Fill NaN with 0
    bg_gdf['population'] = bg_gdf['population'].fillna(0)

    # Compute area and density
    try:
        bg_proj = bg_gdf.to_crs(5070)  # Albers equal-area
        bg_gdf['area_km2'] = bg_proj.geometry.area / 1_000_000
    except Exception as e:
        print(f"Warning: Could not compute area_km2: {e}")
        bg_gdf['area_km2'] = 0

    bg_gdf['pop'] = bg_gdf['population']
    bg_gdf['pop_density'] = bg_gdf.apply(
        lambda r: r['pop'] / r['area_km2'] if r.get('area_km2', 0) not in [0, None] else 0,
        axis=1
    )

    return bg_gdf
