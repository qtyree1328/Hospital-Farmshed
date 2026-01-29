#!/usr/bin/env python3
"""
Merge Rodale organic farms and regenerative farms datasets with spatial matching.
Enhanced version with comprehensive product parsing.
"""

import json
import re
from typing import Dict, List, Tuple, Any, Optional, Set
from collections import defaultdict
from dataclasses import dataclass, field
from rtree import index
from shapely.geometry import Point

# Comprehensive product keyword dictionary
PRODUCT_KEYWORDS = {
    # Livestock & Meat
    'beef': ['beef', 'cattle', 'cow', 'cows', 'angus', 'hereford', 'longhorn', 'brahman'],
    'pork': ['pork', 'pig', 'pigs', 'hog', 'hogs', 'swine', 'boar', 'sow'],
    'poultry': ['poultry', 'chicken', 'chickens', 'hen', 'hens', 'rooster', 'broiler'],
    'lamb': ['lamb', 'sheep', 'mutton', 'ewe', 'ram'],
    'goat': ['goat', 'goats', 'chevon', 'caprine'],
    'turkey': ['turkey', 'turkeys'],
    'duck': ['duck', 'ducks'],
    'bison': ['bison', 'buffalo'],
    'venison': ['venison', 'deer', 'elk'],
    'rabbit': ['rabbit', 'rabbits'],

    # Dairy
    'milk': ['milk', 'dairy', 'milking'],
    'cheese': ['cheese', 'cheddar', 'mozzarella', 'parmesan'],
    'yogurt': ['yogurt', 'yoghurt'],
    'butter': ['butter'],
    'cream': ['cream'],
    'ice cream': ['ice cream', 'gelato'],

    # Eggs
    'eggs': ['egg', 'eggs'],

    # Vegetables
    'vegetables': ['vegetable', 'vegetables', 'veggie', 'veggies', 'produce'],
    'tomatoes': ['tomato', 'tomatoes'],
    'lettuce': ['lettuce', 'salad greens'],
    'carrots': ['carrot', 'carrots'],
    'potatoes': ['potato', 'potatoes'],
    'onions': ['onion', 'onions'],
    'peppers': ['pepper', 'peppers', 'bell pepper', 'chili'],
    'squash': ['squash', 'zucchini', 'pumpkin'],
    'beans': ['bean', 'beans', 'green beans'],
    'peas': ['pea', 'peas'],
    'cucumbers': ['cucumber', 'cucumbers'],
    'cabbage': ['cabbage', 'sauerkraut'],
    'broccoli': ['broccoli'],
    'cauliflower': ['cauliflower'],
    'spinach': ['spinach'],
    'kale': ['kale'],
    'beets': ['beet', 'beets'],
    'radishes': ['radish', 'radishes'],
    'turnips': ['turnip', 'turnips'],

    # Fruits
    'fruit': ['fruit', 'fruits', 'orchard'],
    'apples': ['apple', 'apples'],
    'berries': ['berry', 'berries'],
    'strawberries': ['strawberry', 'strawberries'],
    'blueberries': ['blueberry', 'blueberries'],
    'raspberries': ['raspberry', 'raspberries'],
    'blackberries': ['blackberry', 'blackberries'],
    'grapes': ['grape', 'grapes', 'vineyard'],
    'peaches': ['peach', 'peaches'],
    'pears': ['pear', 'pears'],
    'cherries': ['cherry', 'cherries'],
    'plums': ['plum', 'plums'],
    'citrus': ['citrus', 'orange', 'lemon', 'lime', 'grapefruit'],
    'melons': ['melon', 'watermelon', 'cantaloupe', 'honeydew'],

    # Grains & Cereals
    'corn': ['corn', 'maize'],
    'wheat': ['wheat'],
    'oats': ['oat', 'oats'],
    'barley': ['barley'],
    'rye': ['rye'],
    'rice': ['rice'],
    'quinoa': ['quinoa'],
    'sorghum': ['sorghum'],
    'millet': ['millet'],

    # Legumes & Soybeans
    'soybeans': ['soybean', 'soybeans', 'soy'],
    'lentils': ['lentil', 'lentils'],
    'chickpeas': ['chickpea', 'chickpeas', 'garbanzo'],

    # Specialty crops
    'herbs': ['herb', 'herbs', 'basil', 'cilantro', 'parsley', 'rosemary', 'thyme', 'oregano', 'dill'],
    'mushrooms': ['mushroom', 'mushrooms', 'fungi'],
    'flowers': ['flower', 'flowers', 'floriculture', 'bouquet'],
    'nuts': ['nut', 'nuts', 'almond', 'walnut', 'pecan', 'hazelnut'],
    'honey': ['honey', 'bees', 'beekeeping', 'apiary', 'honeybee'],
    'maple syrup': ['maple syrup', 'maple', 'sugar bush', 'syrup'],
    'coffee': ['coffee'],
    'tea': ['tea'],

    # Feed & Forage
    'hay': ['hay', 'alfalfa', 'clover'],
    'silage': ['silage', 'ensilage'],
    'pasture': ['pasture', 'grazing', 'grassland'],
    'forage': ['forage', 'forageable'],

    # Processed products
    'flour': ['flour', 'milling'],
    'bread': ['bread', 'bakery', 'baked goods'],
    'pasta': ['pasta'],
    'olive oil': ['olive oil'],
    'wine': ['wine', 'winery'],
    'beer': ['beer', 'brewery', 'hops'],
    'spirits': ['spirits', 'distillery', 'whiskey', 'vodka'],
    'cider': ['cider'],
    'juice': ['juice'],
    'jams': ['jam', 'jams', 'jelly', 'preserve', 'preserves'],
    'pickles': ['pickle', 'pickles', 'pickled'],

    # Other
    'fiber': ['fiber', 'cotton', 'wool', 'alpaca', 'llama', 'hemp', 'flax'],
    'seeds': ['seed', 'seeds', 'seedstock'],
    'nursery': ['nursery', 'seedlings', 'transplants', 'plants'],
}

@dataclass
class StandardizedFarm:
    """Standardized farm data structure"""
    name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    coordinates: List[float] = field(default_factory=list)
    products: List[str] = field(default_factory=list)
    organic_certified: bool = False
    certifier: Optional[str] = None
    regenerative: bool = False
    contact_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    description: Optional[str] = None
    source: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        """Convert to dictionary for GeoJSON properties"""
        # Convert products list to comma-separated string for GeoJSON compatibility
        products_str = ', '.join(self.products) if self.products else ''

        return {
            'name': self.name,
            'address': self.address,
            'city': self.city,
            'state': self.state,
            'zip': self.zip,
            'coordinates': self.coordinates,
            'products': products_str,  # Save as comma-separated string
            'organic_certified': self.organic_certified,
            'certifier': self.certifier,
            'regenerative': self.regenerative,
            'contact_name': self.contact_name,
            'phone': self.phone,
            'email': self.email,
            'website': self.website,
            'description': self.description,
            'source': ', '.join(self.source) if self.source else ''  # Also convert source to string
        }

def clean_string(s: Any) -> Optional[str]:
    """Clean and normalize string values"""
    if s is None or s == '' or s == ' ':
        return None
    s = str(s).strip()
    return s if s else None

def extract_products_from_text(text: str) -> Set[str]:
    """Extract products from text using keyword matching"""
    if not text:
        return set()

    text_lower = text.lower()
    found_products = set()

    # Check each product category
    for product, keywords in PRODUCT_KEYWORDS.items():
        for keyword in keywords:
            # Use word boundaries to avoid partial matches
            pattern = r'\b' + re.escape(keyword) + r'\b'
            if re.search(pattern, text_lower):
                # Capitalize the product name properly
                found_products.add(product.title())
                break  # Found this product, move to next

    return found_products

def parse_rodale_products(props: Dict) -> List[str]:
    """Parse products from Rodale certification fields"""
    products = set()

    # Fields that may contain product information
    product_fields = [
        'Certified_',      # Crops
        'Certified1',      # Livestock
        'Certifie_2',      # Wild crops
        'Certifie_3',      # Handling
        'Addition_1',      # Additional livestock
        'Addition_2',      # Additional wild
        'Addition_3',      # Additional handling
    ]

    # Extract from all product fields
    for field in product_fields:
        value = props.get(field)
        if value and clean_string(value):
            # First, extract from structured format (e.g., "Other: Corn, Hay")
            value_str = str(value)

            # Remove "Other:" prefix if present
            value_str = re.sub(r'^Other:\s*', '', value_str, flags=re.IGNORECASE)

            # Split by common delimiters
            items = re.split(r'[,;]', value_str)
            for item in items:
                item = item.strip()
                if item and item.lower() not in ['none', 'n/a', 'other']:
                    # Check if it matches any keywords
                    found = extract_products_from_text(item)
                    if found:
                        products.update(found)
                    elif len(item) < 50:  # If short and not matched, include as-is
                        products.add(item.title())

    # Also check certification types for general categories
    cert_types = props.get('Certification_Types')
    if cert_types:
        if 'Crops' in cert_types:
            products.add('Crops')
        if 'Livestock' in cert_types:
            products.add('Livestock')
        if 'Handling' in cert_types:
            products.add('Handling')

    return sorted(list(products))

def parse_description_for_products(description: str) -> List[str]:
    """Extract products from description text"""
    if not description:
        return []

    found = extract_products_from_text(description)
    return sorted(list(found))

def check_regenerative_keywords(props: Dict) -> bool:
    """Check if any property contains 'regenerative' keyword"""
    for key, value in props.items():
        if value and 'regenerative' in str(value).lower():
            return True
    return False

def parse_rodale_farm(feature: Dict) -> Tuple[StandardizedFarm, Point]:
    """Parse Rodale farm feature into standardized format"""
    props = feature['properties']
    coords = feature['geometry']['coordinates']

    farm = StandardizedFarm()
    farm.coordinates = coords
    farm.source = ['rodale']

    # Name
    farm.name = clean_string(props.get('Operation1')) or clean_string(props.get('name'))

    # Address components
    street = clean_string(props.get('Physical_A'))
    farm.city = clean_string(props.get('Physical_2'))
    farm.state = clean_string(props.get('Physical_3'))
    farm.zip = clean_string(props.get('Physical_5'))

    # Build formatted address
    addr_parts = []
    if street:
        addr_parts.append(street)
    if farm.city:
        addr_parts.append(farm.city)
    if farm.state:
        addr_parts.append(farm.state)
    if farm.zip:
        addr_parts.append(farm.zip)
    farm.address = ', '.join(addr_parts) if addr_parts else None

    # Products - use enhanced parser
    farm.products = parse_rodale_products(props)

    # Organic certification
    status = clean_string(props.get('Operatio_1'))
    farm.organic_certified = status and 'certified' in status.lower()
    farm.certifier = clean_string(props.get('Certifier_'))

    # Contact info
    first_name = clean_string(props.get('Contact_Fi'))
    last_name = clean_string(props.get('Contact_La'))
    if first_name or last_name:
        farm.contact_name = f"{first_name or ''} {last_name or ''}".strip()

    farm.phone = clean_string(props.get('Phone'))
    farm.email = clean_string(props.get('Email'))
    farm.website = clean_string(props.get('Website_UR'))

    # Check for regenerative keywords
    farm.regenerative = check_regenerative_keywords(props)

    point = Point(coords)
    return farm, point

def parse_regenerative_farm(feature: Dict) -> Tuple[StandardizedFarm, Point]:
    """Parse regenerative farm feature into standardized format"""
    props = feature['properties']
    coords = feature['geometry']['coordinates']

    farm = StandardizedFarm()
    farm.coordinates = coords
    farm.source = ['regenerative']
    farm.regenerative = True  # All farms in this dataset are regenerative

    # Name and contact
    farm.name = clean_string(props.get('title'))
    farm.contact_name = clean_string(props.get('owner'))

    # Address components
    street = clean_string(props.get('address1'))
    farm.city = clean_string(props.get('city'))
    farm.state = clean_string(props.get('state'))
    farm.zip = clean_string(props.get('zip'))

    # Build formatted address
    addr_parts = []
    if street:
        addr_parts.append(street)
    if farm.city:
        addr_parts.append(farm.city)
    if farm.state:
        addr_parts.append(farm.state)
    if farm.zip:
        addr_parts.append(farm.zip)
    farm.address = ', '.join(addr_parts) if addr_parts else None

    # Contact info
    farm.phone = clean_string(props.get('phone'))
    farm.email = clean_string(props.get('email'))
    farm.website = clean_string(props.get('website'))

    # Description and products - use enhanced parser
    farm.description = clean_string(props.get('description'))
    if farm.description:
        farm.products = parse_description_for_products(farm.description)

    point = Point(coords)
    return farm, point

def merge_farms(farm1: StandardizedFarm, farm2: StandardizedFarm) -> StandardizedFarm:
    """Merge two farms that are spatially close"""
    merged = StandardizedFarm()

    # Combine sources
    merged.source = sorted(list(set(farm1.source + farm2.source)))

    # Prefer non-null values
    merged.name = farm1.name or farm2.name

    # Address - prefer most complete
    if farm1.address and farm2.address:
        merged.address = farm1.address if len(farm1.address) > len(farm2.address) else farm2.address
    else:
        merged.address = farm1.address or farm2.address

    merged.city = farm1.city or farm2.city
    merged.state = farm1.state or farm2.state
    merged.zip = farm1.zip or farm2.zip

    # Coordinates - average if different
    if farm1.coordinates and farm2.coordinates:
        merged.coordinates = [
            (farm1.coordinates[0] + farm2.coordinates[0]) / 2,
            (farm1.coordinates[1] + farm2.coordinates[1]) / 2
        ]
    else:
        merged.coordinates = farm1.coordinates or farm2.coordinates

    # Products - combine and deduplicate
    merged.products = sorted(list(set(farm1.products + farm2.products)))

    # Certifications - OR logic
    merged.organic_certified = farm1.organic_certified or farm2.organic_certified
    merged.regenerative = farm1.regenerative or farm2.regenerative
    merged.certifier = farm1.certifier or farm2.certifier

    # Contact - prefer non-null
    merged.contact_name = farm1.contact_name or farm2.contact_name
    merged.phone = farm1.phone or farm2.phone
    merged.email = farm1.email or farm2.email
    merged.website = farm1.website or farm2.website

    # Description - combine
    descriptions = []
    if farm1.description:
        descriptions.append(farm1.description)
    if farm2.description:
        descriptions.append(farm2.description)
    merged.description = ' | '.join(descriptions) if descriptions else None

    return merged

def calculate_distance_meters(point1: Point, point2: Point) -> float:
    """Calculate distance between two points in meters using Haversine formula"""
    from math import radians, cos, sin, asin, sqrt

    lon1, lat1 = point1.x, point1.y
    lon2, lat2 = point2.x, point2.y

    # Haversine formula
    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    c = 2 * asin(sqrt(a))
    r = 6371000  # Radius of earth in meters
    return c * r

def main():
    print("Loading GeoJSON files...")

    # Load Rodale farms
    with open('Rodale_organic_farms.geojson', 'r') as f:
        rodale_data = json.load(f)

    # Load regenerative farms
    with open('regenerative_farms.geojson', 'r') as f:
        regen_data = json.load(f)

    print(f"Loaded {len(rodale_data['features'])} Rodale farms")
    print(f"Loaded {len(regen_data['features'])} regenerative farms")

    # Parse all farms
    print("\nParsing farms with enhanced product extraction...")
    rodale_farms = []
    regen_farms = []

    for feature in rodale_data['features']:
        try:
            farm, point = parse_rodale_farm(feature)
            rodale_farms.append((farm, point))
        except Exception as e:
            print(f"Warning: Failed to parse Rodale farm: {e}")

    for feature in regen_data['features']:
        try:
            farm, point = parse_regenerative_farm(feature)
            regen_farms.append((farm, point))
        except Exception as e:
            print(f"Warning: Failed to parse regenerative farm: {e}")

    print(f"Parsed {len(rodale_farms)} Rodale farms")
    print(f"Parsed {len(regen_farms)} regenerative farms")

    # Build spatial index for Rodale farms
    print("\nBuilding spatial index...")
    idx = index.Index()
    for i, (farm, point) in enumerate(rodale_farms):
        idx.insert(i, point.bounds)

    # Match regenerative farms to Rodale farms
    print("Matching farms within 10 meters...")
    merged_farms = []
    matched_rodale_indices = set()
    merge_count = 0

    DISTANCE_THRESHOLD = 10  # meters

    for regen_farm, regen_point in regen_farms:
        # Query nearby Rodale farms
        nearby_indices = list(idx.intersection(regen_point.bounds))

        matched = False
        for rodale_idx in nearby_indices:
            rodale_farm, rodale_point = rodale_farms[rodale_idx]

            # Calculate actual distance
            distance = calculate_distance_meters(regen_point, rodale_point)

            if distance <= DISTANCE_THRESHOLD:
                # Merge the farms
                merged = merge_farms(rodale_farm, regen_farm)
                merged_farms.append(merged)
                matched_rodale_indices.add(rodale_idx)
                matched = True
                merge_count += 1
                break

        if not matched:
            # Add regenerative farm as standalone
            merged_farms.append(regen_farm)

    # Add unmatched Rodale farms
    for i, (rodale_farm, point) in enumerate(rodale_farms):
        if i not in matched_rodale_indices:
            merged_farms.append(rodale_farm)

    print(f"\nMerged {merge_count} farm pairs")
    print(f"Total unique farms: {len(merged_farms)}")

    # Create GeoJSON output
    print("\nCreating GeoJSON output...")
    features = []

    for farm in merged_farms:
        feature = {
            'type': 'Feature',
            'geometry': {
                'type': 'Point',
                'coordinates': farm.coordinates
            },
            'properties': farm.to_dict()
        }
        features.append(feature)

    output_geojson = {
        'type': 'FeatureCollection',
        'features': features
    }

    # Save output
    output_path = 'merged_farms.geojson'
    with open(output_path, 'w') as f:
        json.dump(output_geojson, f, indent=2)

    print(f"Saved to {output_path}")

    # Generate statistics
    print("\n" + "="*60)
    print("SUMMARY STATISTICS")
    print("="*60)

    print(f"\nTotal farms: {len(merged_farms)}")
    print(f"Farms merged from both sources: {merge_count}")
    print(f"Rodale-only farms: {len([f for f in merged_farms if f.source == ['rodale']])}")
    print(f"Regenerative-only farms: {len([f for f in merged_farms if f.source == ['regenerative']])}")

    # Product coverage stats
    farms_with_products = len([f for f in merged_farms if f.products])
    farms_without_products = len(merged_farms) - farms_with_products

    print(f"\nProduct coverage:")
    print(f"  Farms with products: {farms_with_products} ({farms_with_products/len(merged_farms)*100:.1f}%)")
    print(f"  Farms without products: {farms_without_products} ({farms_without_products/len(merged_farms)*100:.1f}%)")

    # Break down by source
    rodale_no_products = len([f for f in merged_farms if f.source == ['rodale'] and not f.products])
    regen_no_products = len([f for f in merged_farms if f.source == ['regenerative'] and not f.products])

    print(f"\n  Farms without products by source:")
    print(f"    Rodale only: {rodale_no_products}")
    print(f"    Regenerative only: {regen_no_products}")

    # Count by state
    state_counts = defaultdict(int)
    for farm in merged_farms:
        if farm.state:
            state_counts[farm.state] += 1

    print(f"\nFarms by state (top 10):")
    for state, count in sorted(state_counts.items(), key=lambda x: x[1], reverse=True)[:10]:
        print(f"  {state}: {count}")

    # Certification stats
    organic_count = len([f for f in merged_farms if f.organic_certified])
    regen_count = len([f for f in merged_farms if f.regenerative])
    both_count = len([f for f in merged_farms if f.organic_certified and f.regenerative])

    print(f"\nCertification statistics:")
    print(f"  Organic certified: {organic_count}")
    print(f"  Regenerative: {regen_count}")
    print(f"  Both organic and regenerative: {both_count}")

    # Product stats
    all_products = []
    for farm in merged_farms:
        all_products.extend(farm.products)

    product_counts = defaultdict(int)
    for product in all_products:
        product_counts[product] += 1

    print(f"\nTop 20 products:")
    for product, count in sorted(product_counts.items(), key=lambda x: x[1], reverse=True)[:20]:
        print(f"  {product}: {count}")

    print("\n" + "="*60)
    print("Merge complete!")

if __name__ == '__main__':
    main()
