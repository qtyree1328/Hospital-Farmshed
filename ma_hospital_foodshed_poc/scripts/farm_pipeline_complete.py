"""
Farm Data Pipeline - Complete State GeoJSON Generator
=====================================================
This script:
1. Scrapes LocalHarvest using minfo.jsp to get proper URLs with products
2. Merges with merged_farms.geojson (rodale + regenerative sources)
3. Filters out non-farms (processors/handlers with no real farm products)
4. Deduplicates with source priority
5. Outputs unified state GeoJSON

Requirements:
    pip install requests beautifulsoup4
"""

import re
import json
import time
import requests
from pathlib import Path
from urllib.parse import urljoin
from collections import defaultdict
from datetime import datetime

try:
    from bs4 import BeautifulSoup
except ImportError:
    raise ImportError("pip install beautifulsoup4")

# =============================================================================
# CONFIGURATION
# =============================================================================

ROOT = Path(__file__).resolve().parent.parent
STATE = "ma"
STATE_UPPER = "MA"
STATE_FULL = "Massachusetts"
INPUT_MERGED_FARMS = ROOT / "data_raw" / "Organic_farms" / "merged_farms.geojson"
OUTPUT_FILE = ROOT / f"{STATE}_farms_complete.geojson"
REQUEST_DELAY = 0.25

BASE = "https://www.localharvest.org"

# State name to code mapping
STATE_NAME_TO_CODE = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
    "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH",
    "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC"
}


def configure_state(state_name: str):
    """Configure globals for the requested state."""
    global STATE, STATE_UPPER, STATE_FULL, OUTPUT_FILE
    cleaned = (state_name or "").replace("_", " ").strip().lower()
    if len(cleaned) == 2:
        code = cleaned.upper()
        full = cleaned
    else:
        code = STATE_NAME_TO_CODE.get(cleaned, cleaned[:2].upper())
        full = cleaned.title()
    STATE = code.lower()
    STATE_UPPER = code
    STATE_FULL = full
    OUTPUT_FILE = ROOT / f"{STATE}_farms_complete.geojson"

TYPE_NAMES = {
    0: "Family Farm",
    1: "Farmers Market",
    2: "Restaurant",
    3: "Wholesale",
    4: "CSA",
    5: "Farm Stand",
    6: "U-Pick",
}

TYPES_TO_SCRAPE = [0, 1, 4, 5, 6]

# =============================================================================
# MASTER PRODUCT LIST (Food items only)
# =============================================================================

VEGETABLES = {
    "artichoke", "arugula", "asparagus", "beets", "bok choy", "broccoli",
    "brussels sprouts", "burdock", "cabbage", "carrots", "cauliflower",
    "celery", "celery root", "chard", "chinese greens", "collards",
    "corn", "sweet corn", "cucumber", "daikon", "dry beans",
    "edamame soybeans", "edamame", "eggplant", "fennel", "garlic",
    "green beans", "green onions", "hot peppers", "kale", "kohlrabi",
    "leeks", "lettuce", "mibuna", "microgreens", "mushrooms",
    "mustard greens", "okra", "onions", "parsnips", "peas", "potatoes",
    "pumpkins", "radish", "radishes", "rapini", "rutabagas", "salad greens",
    "salad mix", "sea vegetables", "shallots", "shelling beans", "spinach",
    "summer squash", "sunchokes", "sweet peppers", "sweet potato",
    "sweet potatoes", "swiss chard", "tomatillos", "tomatoes", "turnips",
    "vegetables", "produce", "crops", "winter squash", "winter-squash", "zucchini"
}

FRUITS = {
    "apples", "apricots", "asian pears", "avocados", "bananas",
    "blackberries", "blueberries", "boysenberries", "cantaloupes",
    "cherimoyas", "cherries", "cranberries", "currants", "dates", "figs",
    "grapefruits", "grapes", "guavas", "kiwis", "kumquats", "lemons",
    "limes", "longan", "lychee", "mandarins", "mangos", "marionberries",
    "melons", "nectarines", "olives", "ollalieberries", "oranges",
    "papayas", "passionfruit", "pawpaws", "peaches", "pears", "persimmons",
    "plums", "pomegranate", "pomelos", "prunes", "quince", "raisins",
    "raspberries", "rhubarb", "strawberries", "tangerines", "tropicals",
    "watermelons", "fruit", "berries"
}

MEATS_LIVESTOCK = {
    "beef", "beefalo", "bison", "calves", "cattle", "chicken", "duck", 
    "emu", "fish", "gamebird", "geese", "goat", "goats", "hogs", "jerky", 
    "kids", "lamb", "lambs", "livestock", "meat", "ostrich", "pasture-raised", 
    "piglets", "pigs", "pork", "poultry", "rabbit", "seafood", "sheep", 
    "squab", "turkey", "veal", "venison", "water buffalo"
}

DAIRY_EGGS = {
    "butter", "buttermilk", "cheese", "dairy", "eggs", "goat cheese", 
    "goat milk", "goat yogurt", "milk", "raw milk", "yogurt"
}

# Only edible grains
GRAINS = {
    "corn", "oats", "popcorn", "rice", "rye", "spelt", "wheat", 
    "grains", "millet"
}

HERBS = {
    "basil", "cilantro", "culinary herbs", "dill", "dried herbs", 
    "fresh herbs", "ginger", "herbs", "hops", "medicinal herbs", "parsley"
}

FLOWERS_EDIBLE = {
    "edible flowers"
}

NUTS_SEEDS = {
    "almonds", "chestnuts", "hazelnuts", "macadamias", "nuts", "peanuts",
    "pecans", "pistachios", "seeds", "sunflower seeds", "walnuts"
}

SPROUTS = {
    "microgreens", "sprouts", "wheat grass"
}

# Only honey and maple syrup from specialty
SPECIALTY_FOOD = {
    "honey", "maple syrup", "maple sugar", "bee pollen"
}

# Farm-processed foods (excluding soap, wine, preserves)
FARM_PROCESSED = {
    "baked goods", "bread", "butter", "cheese", "cider", "cornmeal", 
    "dried fruits", "flour", "fruit leather", "ice cream", "jams", 
    "jellies", "jerky", "pickles", "sauerkraut", "sausage", "bacon", 
    "yogurt", "mead"
}

# Combined set of all valid farm food products
ALL_FARM_PRODUCTS = (
    VEGETABLES | FRUITS | MEATS_LIVESTOCK | DAIRY_EGGS | 
    GRAINS | HERBS | FLOWERS_EDIBLE | NUTS_SEEDS | 
    SPROUTS | SPECIALTY_FOOD | FARM_PROCESSED
)

# Products that indicate a processor, not a farm
PROCESSOR_ONLY_PRODUCTS = {
    "coffee", "chocolate", "cacao", "cocoa", "beer", "spirits", "liquor", 
    "vodka", "whiskey", "gin", "wine", "candy", "confections", "sweets",
    "crackers", "chips", "snacks", "hummus", "dips", "tofu", "tempeh", 
    "seitan", "salsa", "sauce", "sauces", "hot sauce", "bbq sauce",
    "pasta", "noodles", "granola", "cereal", "pet food", "sodas", 
    "soft drinks", "kombucha", "teas", "vinegar", "condiments", "spices",
    "bath", "body", "lotion", "cream", "cosmetics", "soap",
    "clothing", "apparel", "preserves"
}

# Handling terms - don't count as farm products
HANDLING_TERMS = {
    "handling", "processing", "packing", "distribution", "wholesale"
}

# =============================================================================
# HTTP SESSION
# =============================================================================

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
})

def fetch(url):
    r = session.get(url, timeout=30, allow_redirects=True)
    r.raise_for_status()
    return r

def normalize_state(state_str):
    """Normalize state to 2-letter code."""
    if not state_str:
        return ""
    state_str = state_str.strip()
    if len(state_str) == 2:
        return state_str.upper()
    state_lower = state_str.lower().split(",")[0].strip()
    return STATE_NAME_TO_CODE.get(state_lower, state_str.upper())

# =============================================================================
# PRODUCT CATEGORIZATION AND FILTERING
# =============================================================================

def categorize_product(product_name):
    """Return category for a product, or None if not a farm product."""
    p = product_name.lower().strip()
    
    if p in VEGETABLES:
        return "vegetables"
    elif p in FRUITS:
        return "fruits"
    elif p in MEATS_LIVESTOCK:
        return "meats"
    elif p in DAIRY_EGGS:
        return "dairy_eggs"
    elif p in GRAINS:
        return "grains"
    elif p in HERBS:
        return "herbs"
    elif p in FLOWERS_EDIBLE:
        return "flowers"
    elif p in NUTS_SEEDS:
        return "nuts_seeds"
    elif p in SPROUTS:
        return "sprouts"
    elif p in SPECIALTY_FOOD:
        return "specialty"
    elif p in FARM_PROCESSED:
        return "processed"
    else:
        return None

def is_real_farm(products_list):
    """
    Determine if a listing is a real farm vs a processor/handler.
    
    Returns True if has at least one real farm food product.
    Returns False if only has handling terms or processor-only products.
    """
    if not products_list:
        return True  # No products = benefit of doubt
    
    products_lower = {p.lower().strip() for p in products_list if p}
    
    # Remove handling terms
    products_without_handling = products_lower - HANDLING_TERMS
    
    # Check if has any farm product
    has_farm_product = bool(products_without_handling & ALL_FARM_PRODUCTS)
    
    if has_farm_product:
        return True
    
    # If only handling terms, not a farm
    if not products_without_handling:
        return False
    
    # If only processor products, not a farm
    if products_without_handling <= PROCESSOR_ONLY_PRODUCTS:
        return False
    
    # Check for partial matches (e.g., "cherry tomatoes" contains "tomatoes")
    for prod in products_without_handling:
        for farm_prod in ALL_FARM_PRODUCTS:
            if farm_prod in prod or prod in farm_prod:
                return True
    
    # Default: keep it (benefit of doubt for unknown products)
    return True

def extract_and_categorize_products(products_list):
    """Extract and categorize products into dict by category."""
    categories = {
        "vegetables": [], "fruits": [], "meats": [], "dairy_eggs": [],
        "grains": [], "herbs": [], "flowers": [], "nuts_seeds": [],
        "sprouts": [], "specialty": [], "processed": [], "other": []
    }
    flat = []
    
    if not products_list:
        return categories, flat
    
    for p in products_list:
        p_clean = p.lower().strip()
        if not p_clean or p_clean in HANDLING_TERMS:
            continue
        
        cat = categorize_product(p_clean)
        if cat:
            if p_clean not in categories[cat]:
                categories[cat].append(p_clean)
            if p_clean not in flat:
                flat.append(p_clean)
        else:
            # Try partial matching
            matched = False
            for farm_prod in ALL_FARM_PRODUCTS:
                if farm_prod in p_clean:
                    cat = categorize_product(farm_prod)
                    if cat and p_clean not in categories[cat]:
                        categories[cat].append(p_clean)
                    if p_clean not in flat:
                        flat.append(p_clean)
                    matched = True
                    break
            
            if not matched and p_clean not in PROCESSOR_ONLY_PRODUCTS:
                if p_clean not in categories["other"]:
                    categories["other"].append(p_clean)
                if p_clean not in flat:
                    flat.append(p_clean)
    
    return categories, sorted(flat)

# =============================================================================
# LOCALHARVEST SCRAPING
# =============================================================================

def js_object_array_to_json(s):
    s = s.strip()
    s = re.sub(r'([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1"\2":', s)
    s = s.replace("'", '"')
    s = re.sub(r',\s*([}\]])', r'\1', s)
    return s

def extract_coords_from_html(html):
    m = re.search(r'const\s+coords\s*=\s*(\[[\s\S]*?\])\s*;', html)
    if not m:
        return []
    try:
        arr = json.loads(js_object_array_to_json(m.group(1)))
    except:
        return []
    
    out = []
    for o in arr:
        if isinstance(o, dict) and all(k in o for k in ("lt", "ln", "t", "id")):
            out.append({
                "id": int(o["id"]),
                "lat": float(o["lt"]),
                "lon": float(o["ln"]),
                "type_code": int(o["t"]),
            })
    return out

def discover_localharvest_listings():
    """Discover all listings by paginating through search results."""
    print("[Step 1] Discovering LocalHarvest listings...")
    
    all_listings = {}
    
    for type_code in TYPES_TO_SCRAPE:
        type_name = TYPE_NAMES.get(type_code, f"Type {type_code}")
        page = 1
        
        while page <= 50:
            url = f"{BASE}/search?st={STATE}&ty={type_code}&p={page}"
            try:
                r = fetch(url)
                coords = extract_coords_from_html(r.text)
                
                if not coords:
                    break
                
                new_count = 0
                for c in coords:
                    if c["id"] not in all_listings:
                        c["type_name"] = type_name
                        all_listings[c["id"]] = c
                        new_count += 1
                
                if new_count == 0 or f"p={page+1}" not in r.text:
                    break
                
                page += 1
                time.sleep(REQUEST_DELAY)
            except Exception as e:
                print(f"  Error on {type_name} page {page}: {e}")
                break
        
        count = sum(1 for v in all_listings.values() if v.get("type_code") == type_code)
        print(f"  {type_name}: {count}")
        time.sleep(REQUEST_DELAY)
    
    print(f"  Total: {len(all_listings)}")
    return list(all_listings.values())

def resolve_listing_url(loc_id):
    """Get the pretty listing URL via minfo.jsp."""
    minfo_url = f"{BASE}/ajax/minfo.jsp?id={loc_id}"
    try:
        r = fetch(minfo_url)
        soup = BeautifulSoup(r.text, "html.parser")
        a = soup.find("a", href=True)
        if a and a["href"]:
            return urljoin(BASE, a["href"])
    except:
        pass
    
    try:
        r = fetch(f"{BASE}/locations/{loc_id}")
        return r.url
    except:
        return None

def extract_products_linear_sweep(soup):
    """Extract products using linear sweep from 'Products and Crops' section."""
    products_flat = []
    
    start = soup.find(string=re.compile(r"Products and Crops", re.I))
    if not start:
        return products_flat
    
    boundaries = ["review", "contact information", "upcoming events", 
                  "quick links", "nearby cities", "farming practices"]
    
    for elem in start.find_all_next():
        if elem.name in ["h2", "h3", "footer"]:
            break
        
        elem_text = elem.get_text(strip=True).lower() if hasattr(elem, 'get_text') else ""
        if any(b in elem_text for b in boundaries) and elem.name in ["h4", "h5"]:
            break
        
        if elem.name == "li":
            raw = elem.get_text(strip=True).lower()
            clean = re.sub(r"\(.*\)", "", raw).strip()
            
            if not clean or len(clean) < 2 or len(clean) > 40:
                continue
            if clean in {"winter", "spring", "summer", "fall", "home", "csa", 
                        "farms", "events", "store", "gallery", "farmers' markets"}:
                continue
            
            if clean not in products_flat:
                products_flat.append(clean)
    
    return products_flat

def extract_market_channels(soup):
    """
    Extract market channels from the dedicated 'Market Channels' section.
    
    This section lists how the farm sells their products:
    - CSA
    - Farmers' Market
    - Farm Stand
    - U-Pick
    - etc.
    """
    channels = {
        "is_csa": False,
        "is_farmers_market": False,
        "is_farm_stand": False,
        "is_u_pick": False
    }
    
    # Find the "Market Channels" heading
    market_heading = soup.find(string=re.compile(r"^Market Channels$", re.I))
    if not market_heading:
        # Try alternate patterns
        market_heading = soup.find(string=re.compile(r"Market\s+Channels", re.I))
    
    if not market_heading:
        return channels
    
    # Collect text from elements following the heading until we hit a boundary
    boundaries = ["season:", "type:", "since:", "# of shares", "share prices:",
                  "products and crops", "review", "contact information",
                  "upcoming events", "schedule and location", "you can find us",
                  "know a market", "farming practices"]
    
    channel_text_parts = []
    
    # Get the parent element and look for siblings/children
    parent = market_heading.parent if market_heading.parent else None
    
    # Method 1: Look at list items after the heading
    for elem in market_heading.find_all_next(limit=30):
        if elem.name in ["h2", "h3", "h4", "footer"]:
            # Check if this is a section boundary
            elem_text_lower = elem.get_text(strip=True).lower()
            if any(b in elem_text_lower for b in ["products", "review", "contact", "events"]):
                break
        
        elem_text = elem.get_text(strip=True) if hasattr(elem, 'get_text') else ""
        elem_text_lower = elem_text.lower()
        
        # Stop if we hit CSA details section (these come after channel list)
        if any(elem_text_lower.startswith(b) for b in ["season:", "type:", "since:", "# of"]):
            break
        
        # Stop at other boundaries
        if any(b in elem_text_lower for b in boundaries):
            break
        
        # Capture list items - these are the channel types
        if elem.name == "li":
            channel_text_parts.append(elem_text_lower)
        # Also capture short text that might be channel names
        elif elem.name in ["p", "div", "span", "strong", "b"]:
            # Only capture short strings that look like channel names
            if elem_text and len(elem_text) < 50:
                channel_text_parts.append(elem_text_lower)
    
    # Join all captured text
    all_channel_text = " ".join(channel_text_parts)
    
    # Also check immediate siblings of parent for bullet-style lists
    if parent and parent.name:
        next_sib = parent.find_next_sibling()
        if next_sib:
            # Check if it's a list
            if next_sib.name == "ul":
                for li in next_sib.find_all("li", limit=10):
                    li_text = li.get_text(strip=True).lower()
                    if len(li_text) < 50:
                        all_channel_text += " " + li_text
    
    # Parse for specific channel types
    # CSA
    if re.search(r"\bcsa\b", all_channel_text):
        channels["is_csa"] = True
    
    # Farmers' Market (various spellings)
    if re.search(r"farmers['\s]*market", all_channel_text):
        channels["is_farmers_market"] = True
    
    # Farm Stand / Farmstand
    if re.search(r"farm\s*stand", all_channel_text):
        channels["is_farm_stand"] = True
    
    # U-Pick / Pick Your Own
    if re.search(r"u[- ]?pick|pick[- ]?your[- ]?own|pyo\b", all_channel_text):
        channels["is_u_pick"] = True
    
    return channels

def scrape_localharvest_listing(html, url):
    """Scrape all data from a LocalHarvest listing page."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    text_lower = text.lower()
    
    data = {"url": url}
    
    # Name
    if soup.title:
        title = soup.title.get_text(strip=True)
        title = re.sub(r"\s*-\s*LocalHarvest\s*$", "", title).strip()
        data["name"] = title
    
    h1 = soup.find("h1")
    if h1 and not data.get("name"):
        data["name"] = h1.get_text(strip=True)
    
    # Location
    loc_match = re.search(r"([A-Z][a-zA-Z\s]+),\s*(Massachusetts|MA)", text[:2000])
    if loc_match:
        data["city"] = loc_match.group(1).strip()
    
    # ZIP
    zip_match = re.search(r"\b(0[0-9]{4}|[1-9]\d{4})(?:-\d{4})?\b", text[:3000])
    if zip_match:
        data["zip"] = zip_match.group(0)
    
    # Description
    if h1:
        for p in h1.find_all_next("p"):
            p_text = p.get_text(strip=True)
            if len(p_text) > 50 and "copyright" not in p_text.lower():
                data["description"] = p_text[:1000]
                break
    
    # Products - linear sweep
    data["products_raw"] = extract_products_linear_sweep(soup)
    
    # === MARKET CHANNELS - extracted from dedicated section ===
    channels = extract_market_channels(soup)
    data["is_csa"] = channels["is_csa"]
    data["is_farmers_market"] = channels["is_farmers_market"]
    data["is_farm_stand"] = channels["is_farm_stand"]
    data["is_u_pick"] = channels["is_u_pick"]
    
    # CSA details (only parse if actually a CSA)
    if data["is_csa"]:
        since = re.search(r"Since:\s*(\d{4})", text)
        shares = re.search(r"# of Shares:\s*(\d+)", text)
        data["csa_details"] = {
            "since": int(since.group(1)) if since else None,
            "num_shares": int(shares.group(1)) if shares else None
        }
    else:
        data["csa_details"] = None
    
    # Other boolean flags (these search full text, which is fine for these attributes)
    data["is_organic"] = "organic" in text_lower
    data["is_certified_organic"] = "certified organic" in text_lower
    data["is_family_farm"] = bool(re.search(r"family[- ]?(owned|run|operated|farm)", text_lower))
    
    # Contact
    phone = re.search(r"(\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})", text)
    if phone:
        data["phone"] = phone.group(1)
    
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.startswith("http") and "localharvest" not in href.lower():
            if not any(x in href.lower() for x in ["facebook", "twitter", "instagram", "maps.google"]):
                data["website"] = href
                break
    
    return data

# =============================================================================
# MERGED FARMS PROCESSING
# =============================================================================

def process_merged_farms():
    """Load and process merged_farms.geojson."""
    print(f"\n[Step 3] Processing {INPUT_MERGED_FARMS}...")
    
    try:
        with open(INPUT_MERGED_FARMS) as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"  {INPUT_MERGED_FARMS} not found, skipping")
        return [], {}
    
    features = []
    source_counts = defaultdict(int)
    filtered_counts = {"kept": 0, "removed_processor": 0, "removed_handling": 0}
    
    total = len(data.get("features", []))
    print(f"  Total in file: {total}")
    
    for feat in data.get("features", []):
        props = feat.get("properties", {})
        
        # Filter by state
        state_raw = props.get("state") or ""
        state_normalized = normalize_state(state_raw)
        if state_normalized != STATE_UPPER:
            continue
        
        source = (props.get("source") or "unknown").lower()
        source_counts[source] += 1
        
        # Get products
        products_raw = props.get("products") or ""
        products_list = [p.strip() for p in products_raw.split(",") if p.strip()]
        
        # Filter out processors/handlers
        if not is_real_farm(products_list):
            if all(p.lower() in HANDLING_TERMS for p in products_list if p):
                filtered_counts["removed_handling"] += 1
            else:
                filtered_counts["removed_processor"] += 1
            continue
        
        filtered_counts["kept"] += 1
        
        # Categorize products
        products_cat, products_flat = extract_and_categorize_products(products_list)
        
        # Handle organic field (rodale uses organic_certified, regenerative uses organic)
        is_organic_certified = props.get("organic_certified", False) or props.get("organic", False)
        
        name = props.get("name") or ""
        
        new_props = {
            "id": f"{source}_{hash(name) % 100000}",
            "name": name,
            "source": source,
            "address": props.get("address"),
            "city": props.get("city"),
            "state": state_normalized,
            "zip": props.get("zip"),
            "website": props.get("website"),
            "phone": props.get("phone"),
            "email": props.get("email"),
            "contact_name": props.get("contact_name"),
            "is_organic": is_organic_certified or "organic" in (props.get("description") or "").lower(),
            "organic_certifier": props.get("certifier"),
            "is_regenerative": props.get("regenerative", False),
            "is_csa": False,
            "is_farm_stand": False,
            "is_family_farm": bool(re.search(r"family[- ]?(farm|owned|run)", name.lower())),
            "is_farmers_market": False,
            "is_u_pick": False,
            "products": products_cat,
            "products_flat": products_flat,
            "products_flat_count": len(products_flat),
            "products_raw": products_raw,
            "description": (props.get("description") or "")[:800],
            "scrape_timestamp": datetime.now().isoformat()
        }
        
        features.append({
            "type": "Feature",
            "geometry": feat.get("geometry"),
            "properties": new_props
        })
    
    print(f"  Filtered to {STATE_UPPER}: {sum(source_counts.values())}")
    print(f"  By source:")
    for src, count in sorted(source_counts.items()):
        print(f"    {src}: {count}")
    print(f"  After filtering:")
    print(f"    Kept: {filtered_counts['kept']}")
    print(f"    Removed (handling only): {filtered_counts['removed_handling']}")
    print(f"    Removed (processor): {filtered_counts['removed_processor']}")
    
    return features, source_counts

# =============================================================================
# MAIN PIPELINE
# =============================================================================

def run_pipeline(state_name: str = "massachusetts"):
    configure_state(state_name)
    print("="*60)
    print(f"Farm Data Pipeline: {STATE_UPPER} ({STATE_FULL})")
    print("="*60)
    
    all_features = []
    stats = {
        "localharvest": {"total": 0, "with_products": 0, "kept": 0, "filtered": 0},
        "merged": {"total": 0, "by_source": {}},
        "final": {"total": 0, "by_source": {}, "duplicates_removed": 0}
    }
    
    # === STEP 1 & 2: LocalHarvest ===
    listings = discover_localharvest_listings()
    
    print(f"\n[Step 2] Resolving URLs and scraping {len(listings)} listings...")
    
    lh_features = []
    with_products = 0
    all_products = defaultdict(int)
    
    # Track market channel stats
    channel_stats = {"csa": 0, "farmers_market": 0, "farm_stand": 0, "u_pick": 0}
    
    for i, listing in enumerate(listings, 1):
        loc_id = listing["id"]
        
        url = resolve_listing_url(loc_id)
        if not url:
            continue
        
        try:
            r = fetch(url)
            data = scrape_localharvest_listing(r.text, url)
            
            # Debug first listing
            if i == 1:
                print(f"\n  First: {data.get('name')} - {len(data.get('products_raw', []))} products")
                print(f"    Channels: CSA={data.get('is_csa')}, Market={data.get('is_farmers_market')}, Stand={data.get('is_farm_stand')}, U-Pick={data.get('is_u_pick')}")
            
            products_raw = data.get("products_raw", [])
            
            # Filter out processors
            if not is_real_farm(products_raw):
                stats["localharvest"]["filtered"] += 1
                continue
            
            if products_raw:
                with_products += 1
                for p in products_raw:
                    all_products[p] += 1
            
            # Track channel stats
            if data.get("is_csa"):
                channel_stats["csa"] += 1
            if data.get("is_farmers_market"):
                channel_stats["farmers_market"] += 1
            if data.get("is_farm_stand"):
                channel_stats["farm_stand"] += 1
            if data.get("is_u_pick"):
                channel_stats["u_pick"] += 1
            
            # Categorize products
            products_cat, products_flat = extract_and_categorize_products(products_raw)
            
            props = {
                "id": f"lh_{loc_id}",
                "localharvest_id": loc_id,
                "source": "localharvest",
                "name": data.get("name"),
                "city": data.get("city"),
                "state": STATE_UPPER,
                "zip": data.get("zip"),
                "url": url,
                "website": data.get("website"),
                "phone": data.get("phone"),
                "description": data.get("description"),
                "type_code": listing.get("type_code"),
                "type_name": listing.get("type_name"),
                "products": products_cat,
                "products_flat": products_flat,
                "products_flat_count": len(products_flat),
                "csa_details": data.get("csa_details"),
                "is_organic": data.get("is_organic", False) or data.get("is_certified_organic", False),
                "is_regenerative": False,
                "is_csa": data.get("is_csa", False),
                "is_farm_stand": data.get("is_farm_stand", False),
                "is_family_farm": data.get("is_family_farm", False),
                "is_farmers_market": data.get("is_farmers_market", False),
                "is_u_pick": data.get("is_u_pick", False),
                "scrape_timestamp": datetime.now().isoformat()
            }
            
            lh_features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [listing["lon"], listing["lat"]]},
                "properties": props
            })
            
        except Exception as e:
            pass
        
        if i % 50 == 0:
            print(f"  {i}/{len(listings)} ({with_products} with products)")
        
        time.sleep(REQUEST_DELAY)
    
    stats["localharvest"]["total"] = len(listings)
    stats["localharvest"]["with_products"] = with_products
    stats["localharvest"]["kept"] = len(lh_features)
    
    print(f"  Done: {with_products}/{len(listings)} with products, {len(lh_features)} kept")
    print(f"\n  LocalHarvest Market Channels:")
    print(f"    CSA: {channel_stats['csa']}")
    print(f"    Farmers Market: {channel_stats['farmers_market']}")
    print(f"    Farm Stand: {channel_stats['farm_stand']}")
    print(f"    U-Pick: {channel_stats['u_pick']}")
    
    print(f"\n  Top 15 products:")
    for p, c in sorted(all_products.items(), key=lambda x: -x[1])[:15]:
        print(f"    {p}: {c}")
    
    all_features.extend(lh_features)
    
    # === STEP 3: Merged Farms ===
    merged_features, merged_source_counts = process_merged_farms()
    stats["merged"]["total"] = len(merged_features)
    stats["merged"]["by_source"] = dict(merged_source_counts)
    all_features.extend(merged_features)
    
    # === STEP 4: Deduplicate ===
    print(f"\n[Step 4] Deduplicating...")
    
    SOURCE_PRIORITY = {"localharvest": 3, "rodale": 2, "regenerative": 1, "unknown": 0}
    
    def normalize_name(name):
        if not name:
            return ""
        return re.sub(r"[^a-z0-9]", "", name.lower())
    
    def get_product_count(feat):
        """Get number of products for comparison."""
        return len(feat.get("properties", {}).get("products_flat", []))
    
    def haversine_feet(lat1, lon1, lat2, lon2):
        """Calculate distance between two points in feet."""
        import math
        R = 20925524.9  # Earth's radius in feet
        
        lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c = 2 * math.asin(math.sqrt(a))
        
        return R * c
    
    # Step 4a: Name-based deduplication
    print("  4a. Name-based deduplication...")
    seen = {}
    dupes_removed = defaultdict(int)
    
    for f in all_features:
        props = f.get("properties", {})
        name = props.get("name") or ""
        name_norm = normalize_name(name)
        source = (props.get("source") or "unknown").lower()
        
        if not name_norm:
            continue
        
        if name_norm in seen:
            existing_feat, existing_source = seen[name_norm]
            existing_products = get_product_count(existing_feat)
            new_products = get_product_count(f)
            
            # Keep the one with more products, or higher priority source if equal
            if new_products > existing_products:
                dupes_removed[existing_source] += 1
                seen[name_norm] = (f, source)
            elif new_products == existing_products and SOURCE_PRIORITY.get(source, 0) > SOURCE_PRIORITY.get(existing_source, 0):
                dupes_removed[existing_source] += 1
                seen[name_norm] = (f, source)
            else:
                dupes_removed[source] += 1
        else:
            seen[name_norm] = (f, source)
    
    # Build list after name dedup
    after_name_dedup = [feat for feat, _ in seen.values()]
    
    # Add nameless features
    for f in all_features:
        if not normalize_name(f.get("properties", {}).get("name")):
            after_name_dedup.append(f)
    
    name_dupes = sum(dupes_removed.values())
    print(f"    Removed {name_dupes} name duplicates")
    
    # Step 4b: Spatial deduplication (50 feet)
    print("  4b. Spatial deduplication (50 ft radius)...")
    DISTANCE_THRESHOLD_FEET = 50
    
    # Sort by product count descending (keep ones with more products)
    after_name_dedup.sort(key=lambda f: get_product_count(f), reverse=True)
    
    final = []
    spatial_dupes = 0
    
    for feat in after_name_dedup:
        geom = feat.get("geometry")
        if not geom or not geom.get("coordinates"):
            final.append(feat)  # Keep features without coordinates
            continue
        
        coords = geom["coordinates"]
        lon, lat = coords[0], coords[1]
        
        # Check if too close to any existing feature
        is_duplicate = False
        for existing in final:
            existing_geom = existing.get("geometry")
            if not existing_geom or not existing_geom.get("coordinates"):
                continue
            
            existing_coords = existing_geom["coordinates"]
            existing_lon, existing_lat = existing_coords[0], existing_coords[1]
            
            distance = haversine_feet(lat, lon, existing_lat, existing_lon)
            
            if distance <= DISTANCE_THRESHOLD_FEET:
                is_duplicate = True
                spatial_dupes += 1
                break
        
        if not is_duplicate:
            final.append(feat)
    
    print(f"    Removed {spatial_dupes} spatial duplicates")
    
    total_dupes = name_dupes + spatial_dupes
    print(f"\n  Summary:")
    print(f"    Input: {len(all_features)}")
    print(f"    Name duplicates removed: {name_dupes}")
    for src, count in sorted(dupes_removed.items()):
        print(f"      {src}: {count}")
    print(f"    Spatial duplicates removed: {spatial_dupes}")
    print(f"    Final: {len(final)}")
    
    # Count by source
    final_by_source = defaultdict(int)
    for f in final:
        src = (f.get("properties", {}).get("source") or "unknown").lower()
        final_by_source[src] += 1
    
    print(f"  By source:")
    for src, count in sorted(final_by_source.items()):
        print(f"    {src}: {count}")
    
    stats["final"]["total"] = len(final)
    stats["final"]["by_source"] = dict(final_by_source)
    stats["final"]["duplicates_removed"] = total_dupes
    
    # === STEP 5: Statistics ===
    print(f"\n[Step 5] Final Statistics")
    
    classifications = defaultdict(int)
    all_final_products = defaultdict(int)
    cities = defaultdict(int)
    
    for f in final:
        props = f.get("properties", {})
        
        for key in ["is_organic", "is_regenerative", "is_csa", "is_farm_stand",
                    "is_family_farm", "is_farmers_market", "is_u_pick"]:
            if props.get(key):
                classifications[key.replace("is_", "")] += 1
        
        for p in props.get("products_flat", []):
            all_final_products[p] += 1
        
        cities[props.get("city") or "Unknown"] += 1
    
    print(f"\n  Classifications:")
    for k, v in sorted(classifications.items(), key=lambda x: -x[1]):
        print(f"    {k}: {v} ({100*v/len(final):.1f}%)")
    
    print(f"\n  Top 20 products:")
    for p, c in sorted(all_final_products.items(), key=lambda x: -x[1])[:20]:
        print(f"    {p}: {c}")
    
    print(f"\n  Top 10 cities:")
    for city, count in sorted(cities.items(), key=lambda x: -x[1])[:10]:
        print(f"    {city}: {count}")
    
    # === STEP 6: Write Output ===
    print(f"\n[Step 6] Writing output...")
    
    output = {
        "type": "FeatureCollection",
        "metadata": {
            "state": STATE_UPPER,
            "state_full": STATE_FULL,
            "generated": datetime.now().isoformat(),
            "statistics": stats,
            "top_products": dict(sorted(all_final_products.items(), key=lambda x: -x[1])[:50]),
            "classifications": dict(classifications)
        },
        "features": final
    }
    
    with open(OUTPUT_FILE, "w") as f:
        json.dump(output, f, indent=2)
    
    print(f"  Wrote {len(final)} features to {OUTPUT_FILE}")
    
    print("\n" + "="*60)
    print("DONE!")
    print("="*60)
    
    return output

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Farm data pipeline (LocalHarvest + Rodale/Regenerative)")
    parser.add_argument(
        "--state-name",
        default="massachusetts",
        help="State name (lowercase, use underscores for spaces; e.g., new_york)"
    )
    args = parser.parse_args()

    run_pipeline(state_name=args.state_name)
