"""
CDL Crop Classification for Human Food Analysis v2.0
====================================================

This module provides crop classification for USDA Cropland Data Layer (CDL) codes.

The new approach uses binary classification to filter for crops primarily grown
for human consumption, replacing the previous weighted scoring approach.

Usage:
    from cdl_weights import is_human_food_crop, get_crop_name

    if is_human_food_crop(cdl_code):
        crop_name = get_crop_name(cdl_code)
"""

# ============================================================================
# HUMAN FOOD CROPS (Binary Classification)
# ============================================================================
# Crops in this set are primarily grown for direct human consumption.
# This excludes feed crops (corn, soybeans), fiber crops (cotton), and
# crops where >70% goes to animal feed or industrial use.

HUMAN_FOOD_CROPS = {
    # ========== VEGETABLES ==========
    42,   # Dry Beans
    43,   # Potatoes
    46,   # Sweet Potatoes
    47,   # Misc Vegs & Fruits
    48,   # Watermelons
    49,   # Onions
    50,   # Cucumbers
    53,   # Peas
    54,   # Tomatoes
    55,   # Caneberries
    57,   # Herbs
    206,  # Carrots
    207,  # Asparagus
    208,  # Garlic
    209,  # Cantaloupes
    213,  # Honeydew Melons
    214,  # Broccoli
    216,  # Peppers
    219,  # Greens
    221,  # Strawberries
    222,  # Squash
    227,  # Lettuce
    229,  # Pumpkins
    243,  # Cabbage (Note: CDL 243 is Sweet Corn in some years, Cabbage in others)
    244,  # Cauliflower
    245,  # Celery
    246,  # Radishes
    247,  # Turnips
    248,  # Eggplants
    249,  # Gourds

    # ========== FRUITS ==========
    66,   # Cherries
    67,   # Peaches
    68,   # Apples
    69,   # Grapes
    71,   # Other Tree Crops
    72,   # Citrus
    74,   # Pecans
    75,   # Almonds
    76,   # Walnuts
    77,   # Pears
    204,  # Pistachios
    210,  # Prunes
    211,  # Olives
    212,  # Oranges
    215,  # Avocados
    218,  # Nectarines
    220,  # Plums
    223,  # Apricots
    242,  # Blueberries
    250,  # Cranberries

    # ========== GRAINS FOR HUMAN CONSUMPTION ==========
    # Note: These grains have significant human food use, though some
    # also goes to animal feed. We include them because they're grown
    # with human food markets in mind.
    3,    # Rice
    21,   # Barley (bread, beer)
    22,   # Durum Wheat (pasta)
    23,   # Spring Wheat (bread)
    24,   # Winter Wheat (bread)
    27,   # Rye (bread)
    28,   # Oats (oatmeal, granola)
    29,   # Millet (cereal, grain)
    39,   # Buckwheat (flour)
    234,  # Quinoa
    235,  # Amaranth

    # ========== LEGUMES ==========
    10,   # Peanuts
    51,   # Chick Peas
    52,   # Lentils

    # ========== SPECIALTY CROPS ==========
    12,   # Sweet Corn (vs field corn)
    14,   # Mint (culinary herbs)
    56,   # Hops (beer ingredient)
    92,   # Aquaculture (fish/shellfish farming)
}

# ============================================================================
# EXCLUDED CROPS (Explicitly Not Human Food)
# ============================================================================
# These crops are primarily for animal feed, fiber, fuel, or non-food uses.

EXCLUDED_CROPS = {
    # Feed crops (>70% goes to animal feed or ethanol)
    1,    # Corn (field corn - 95% feed/ethanol)
    5,    # Soybeans (70% animal feed, 20% oil)
    4,    # Sorghum (mostly feed)
    6,    # Sunflower (mostly oil/feed)
    36,   # Alfalfa (hay/livestock feed)
    37,   # Other Hay / Non Alfalfa
    58,   # Clover / Wildflowers (cover crop)
    59,   # Sod / Grass Seed
    60,   # Switchgrass (biofuel)
    62,   # Pasture / Grass
    176,  # Grass / Pasture

    # Fiber & industrial crops
    2,    # Cotton
    31,   # Canola (oil crop)
    32,   # Flaxseed (oil/fiber)
    33,   # Safflower (oil crop)
    34,   # Rapeseed (oil crop)
    35,   # Mustard (mostly oilseed)
    38,   # Camelina (biofuel)

    # Non-food specialty
    11,   # Tobacco
    41,   # Sugarbeets (refined sugar - processed, not direct food)
    45,   # Sugarcane (refined sugar)
    70,   # Christmas Trees
    224,  # Vetch (cover crop)

    # Fallow / idle
    61,   # Fallow / Idle Cropland

    # Natural land cover (non-agricultural)
    0,    # Background / No Data
    63,   # Forest
    64,   # Shrubland
    65,   # Barren
    81,   # Clouds / No Data
    82,   # Developed
    83,   # Water
    87,   # Wetlands
    88,   # Non-ag / Undefined
    111,  # Open Water
    112,  # Perennial Ice/Snow
    121,  # Developed / Open Space
    122,  # Developed / Low Intensity
    123,  # Developed / Med Intensity
    124,  # Developed / High Intensity
    131,  # Barren
    141,  # Deciduous Forest
    142,  # Evergreen Forest
    143,  # Mixed Forest
    152,  # Shrubland
    190,  # Woody Wetlands
    195,  # Herbaceous Wetlands
    255,  # Non-ag / Unknown

    # Double-crop combinations (mostly feed crop combos)
    26,   # Dbl Crop WinWht/Soybeans
    225,  # Dbl Crop WinWht/Corn
    226,  # Dbl Crop Oats/Corn
    228,  # Dbl Crop Triticale/Corn
    230,  # Dbl Crop Lettuce/Durum
    231,  # Dbl Crop Lettuce/Cantaloupe
    232,  # Dbl Crop Lettuce/Cotton
    233,  # Dbl Crop Lettuce/Barley
    236,  # Dbl Crop WinWht/Sorghum
    237,  # Dbl Crop Barley/Corn
    238,  # Dbl Crop WinWht/Cotton
    239,  # Dbl Crop Soybeans/Cotton
    240,  # Dbl Crop Soybeans/Oats
    241,  # Dbl Crop Corn/Soybeans
    254,  # Dbl Crop Barley/Soybeans

    # Ambiguous/other
    25,   # Other Small Grains
    44,   # Other Crops
}

# ============================================================================
# CROP NAME MAPPING
# ============================================================================
# Maps CDL codes to human-readable names for diversity analysis

CDL_CROP_NAMES = {
    # Vegetables
    42: 'dry beans',
    43: 'potatoes',
    46: 'sweet potatoes',
    47: 'mixed vegetables',
    48: 'watermelons',
    49: 'onions',
    50: 'cucumbers',
    53: 'peas',
    54: 'tomatoes',
    55: 'caneberries',
    57: 'herbs',
    206: 'carrots',
    207: 'asparagus',
    208: 'garlic',
    209: 'cantaloupes',
    213: 'honeydew melons',
    214: 'broccoli',
    216: 'peppers',
    219: 'greens',
    221: 'strawberries',
    222: 'squash',
    227: 'lettuce',
    229: 'pumpkins',
    243: 'cabbage',
    244: 'cauliflower',
    245: 'celery',
    246: 'radishes',
    247: 'turnips',
    248: 'eggplants',
    249: 'gourds',

    # Fruits
    66: 'cherries',
    67: 'peaches',
    68: 'apples',
    69: 'grapes',
    71: 'tree fruits',
    72: 'citrus',
    74: 'pecans',
    75: 'almonds',
    76: 'walnuts',
    77: 'pears',
    204: 'pistachios',
    210: 'prunes',
    211: 'olives',
    212: 'oranges',
    215: 'avocados',
    218: 'nectarines',
    220: 'plums',
    223: 'apricots',
    242: 'blueberries',
    250: 'cranberries',

    # Grains
    3: 'rice',
    21: 'barley',
    22: 'durum wheat',
    23: 'spring wheat',
    24: 'winter wheat',
    27: 'rye',
    28: 'oats',
    29: 'millet',
    39: 'buckwheat',
    234: 'quinoa',
    235: 'amaranth',

    # Legumes
    10: 'peanuts',
    51: 'chickpeas',
    52: 'lentils',

    # Specialty
    12: 'sweet corn',
    14: 'mint',
    56: 'hops',
    92: 'aquaculture',
}

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def is_human_food_crop(cdl_code: int) -> bool:
    """
    Return True if CDL crop code represents a crop primarily grown for human food.

    Args:
        cdl_code: USDA CDL crop classification code

    Returns:
        Boolean indicating if crop is for human consumption

    Examples:
        >>> is_human_food_crop(54)  # Tomatoes
        True
        >>> is_human_food_crop(1)   # Corn (field corn - feed)
        False
        >>> is_human_food_crop(68)  # Apples
        True
    """
    return cdl_code in HUMAN_FOOD_CROPS


def get_crop_name(cdl_code: int) -> str:
    """
    Return human-readable crop name for diversity counting.

    Args:
        cdl_code: USDA CDL crop classification code

    Returns:
        Lowercase crop name string, or 'unknown_crop_XXX' if not mapped

    Examples:
        >>> get_crop_name(54)
        'tomatoes'
        >>> get_crop_name(68)
        'apples'
        >>> get_crop_name(999)
        'unknown_crop_999'
    """
    return CDL_CROP_NAMES.get(cdl_code, f'unknown_crop_{cdl_code}')


def get_human_food_crops():
    """Return set of all human food crop codes."""
    return HUMAN_FOOD_CROPS.copy()


def get_excluded_crops():
    """Return set of all excluded crop codes."""
    return EXCLUDED_CROPS.copy()


# ============================================================================
# LEGACY SUPPORT (v1.0 compatibility)
# ============================================================================
# Keep original CDL_WEIGHTS dict for any scripts that still reference it
# This will be deprecated in future versions

CDL_WEIGHTS = {
    0: {"ag_flag": 0, "food_weight": 0.0},
    1: {"ag_flag": 1, "food_weight": 0.25},
    2: {"ag_flag": 0, "food_weight": 0.0},
    3: {"ag_flag": 0, "food_weight": 0.0},
    4: {"ag_flag": 1, "food_weight": 0.25},
    5: {"ag_flag": 1, "food_weight": 0.35},
    6: {"ag_flag": 1, "food_weight": 0.5},
    10: {"ag_flag": 1, "food_weight": 0.6},
    11: {"ag_flag": 0, "food_weight": 0.0},
    12: {"ag_flag": 1, "food_weight": 0.8},
    13: {"ag_flag": 1, "food_weight": 0.6},
    14: {"ag_flag": 1, "food_weight": 0.4},
    21: {"ag_flag": 1, "food_weight": 0.35},
    22: {"ag_flag": 1, "food_weight": 0.35},
    23: {"ag_flag": 1, "food_weight": 0.6},
    24: {"ag_flag": 1, "food_weight": 0.6},
    25: {"ag_flag": 1, "food_weight": 0.4},
    26: {"ag_flag": 1, "food_weight": 0.35},
    27: {"ag_flag": 1, "food_weight": 0.35},
    28: {"ag_flag": 1, "food_weight": 0.35},
    29: {"ag_flag": 1, "food_weight": 0.3},
    30: {"ag_flag": 1, "food_weight": 0.3},
    31: {"ag_flag": 1, "food_weight": 0.4},
    32: {"ag_flag": 1, "food_weight": 0.4},
    33: {"ag_flag": 1, "food_weight": 0.4},
    34: {"ag_flag": 1, "food_weight": 0.4},
    35: {"ag_flag": 1, "food_weight": 0.4},
    36: {"ag_flag": 0, "food_weight": 0.0},
    37: {"ag_flag": 0, "food_weight": 0.0},
    38: {"ag_flag": 1, "food_weight": 0.2},
    39: {"ag_flag": 1, "food_weight": 0.2},
    41: {"ag_flag": 1, "food_weight": 0.5},
    42: {"ag_flag": 1, "food_weight": 0.6},
    43: {"ag_flag": 1, "food_weight": 0.8},
    44: {"ag_flag": 1, "food_weight": 0.3},
    45: {"ag_flag": 1, "food_weight": 0.2},
    46: {"ag_flag": 1, "food_weight": 0.8},
    47: {"ag_flag": 1, "food_weight": 0.65},
    48: {"ag_flag": 1, "food_weight": 0.7},
    49: {"ag_flag": 1, "food_weight": 0.75},
    50: {"ag_flag": 1, "food_weight": 0.75},
    51: {"ag_flag": 1, "food_weight": 0.6},
    52: {"ag_flag": 1, "food_weight": 0.6},
    53: {"ag_flag": 1, "food_weight": 0.6},
    54: {"ag_flag": 1, "food_weight": 0.75},
    55: {"ag_flag": 1, "food_weight": 0.8},
    56: {"ag_flag": 1, "food_weight": 0.2},
    57: {"ag_flag": 1, "food_weight": 0.6},
    58: {"ag_flag": 0, "food_weight": 0.0},
    59: {"ag_flag": 0, "food_weight": 0.0},
    60: {"ag_flag": 0, "food_weight": 0.0},
    61: {"ag_flag": 0, "food_weight": 0.0},
    63: {"ag_flag": 0, "food_weight": 0.0},
    64: {"ag_flag": 0, "food_weight": 0.0},
    65: {"ag_flag": 0, "food_weight": 0.0},
    66: {"ag_flag": 1, "food_weight": 0.75},
    67: {"ag_flag": 1, "food_weight": 0.7},
    68: {"ag_flag": 1, "food_weight": 0.8},
    69: {"ag_flag": 1, "food_weight": 0.75},
    70: {"ag_flag": 0, "food_weight": 0.0},
    71: {"ag_flag": 1, "food_weight": 0.5},
    72: {"ag_flag": 1, "food_weight": 0.5},
    74: {"ag_flag": 1, "food_weight": 0.6},
    75: {"ag_flag": 1, "food_weight": 0.6},
    76: {"ag_flag": 1, "food_weight": 0.6},
    77: {"ag_flag": 1, "food_weight": 0.7},
    81: {"ag_flag": 0, "food_weight": 0.0},
    82: {"ag_flag": 0, "food_weight": 0.0},
    83: {"ag_flag": 0, "food_weight": 0.0},
    87: {"ag_flag": 0, "food_weight": 0.0},
    88: {"ag_flag": 0, "food_weight": 0.0},
    92: {"ag_flag": 1, "food_weight": 0.8},
    111: {"ag_flag": 0, "food_weight": 0.0},
    112: {"ag_flag": 0, "food_weight": 0.0},
    121: {"ag_flag": 0, "food_weight": 0.0},
    122: {"ag_flag": 0, "food_weight": 0.0},
    123: {"ag_flag": 0, "food_weight": 0.0},
    124: {"ag_flag": 0, "food_weight": 0.0},
    131: {"ag_flag": 0, "food_weight": 0.0},
    141: {"ag_flag": 0, "food_weight": 0.0},
    142: {"ag_flag": 0, "food_weight": 0.0},
    143: {"ag_flag": 0, "food_weight": 0.0},
    152: {"ag_flag": 0, "food_weight": 0.0},
    176: {"ag_flag": 0, "food_weight": 0.0},
    190: {"ag_flag": 0, "food_weight": 0.0},
    195: {"ag_flag": 0, "food_weight": 0.0},
    204: {"ag_flag": 1, "food_weight": 0.55},
    205: {"ag_flag": 1, "food_weight": 0.3},
    206: {"ag_flag": 1, "food_weight": 0.75},
    207: {"ag_flag": 1, "food_weight": 0.7},
    208: {"ag_flag": 1, "food_weight": 0.7},
    209: {"ag_flag": 1, "food_weight": 0.7},
    210: {"ag_flag": 1, "food_weight": 0.6},
    211: {"ag_flag": 1, "food_weight": 0.6},
    212: {"ag_flag": 1, "food_weight": 0.6},
    213: {"ag_flag": 1, "food_weight": 0.6},
    214: {"ag_flag": 1, "food_weight": 0.75},
    215: {"ag_flag": 1, "food_weight": 0.65},
    216: {"ag_flag": 1, "food_weight": 0.75},
    217: {"ag_flag": 1, "food_weight": 0.6},
    218: {"ag_flag": 1, "food_weight": 0.7},
    219: {"ag_flag": 1, "food_weight": 0.75},
    220: {"ag_flag": 1, "food_weight": 0.7},
    221: {"ag_flag": 1, "food_weight": 0.8},
    222: {"ag_flag": 1, "food_weight": 0.75},
    223: {"ag_flag": 1, "food_weight": 0.6},
    224: {"ag_flag": 0, "food_weight": 0.0},
    225: {"ag_flag": 1, "food_weight": 0.3},
    226: {"ag_flag": 1, "food_weight": 0.25},
    227: {"ag_flag": 1, "food_weight": 0.75},
    228: {"ag_flag": 1, "food_weight": 0.2},
    229: {"ag_flag": 1, "food_weight": 0.75},
    230: {"ag_flag": 1, "food_weight": 0.3},
    231: {"ag_flag": 1, "food_weight": 0.35},
    232: {"ag_flag": 1, "food_weight": 0.3},
    233: {"ag_flag": 1, "food_weight": 0.35},
    234: {"ag_flag": 1, "food_weight": 0.25},
    235: {"ag_flag": 1, "food_weight": 0.25},
    236: {"ag_flag": 1, "food_weight": 0.25},
    237: {"ag_flag": 1, "food_weight": 0.25},
    238: {"ag_flag": 1, "food_weight": 0.25},
    239: {"ag_flag": 1, "food_weight": 0.3},
    240: {"ag_flag": 1, "food_weight": 0.3},
    241: {"ag_flag": 1, "food_weight": 0.3},
    242: {"ag_flag": 1, "food_weight": 0.8},
    243: {"ag_flag": 1, "food_weight": 0.7},
    244: {"ag_flag": 1, "food_weight": 0.7},
    245: {"ag_flag": 1, "food_weight": 0.7},
    246: {"ag_flag": 1, "food_weight": 0.7},
    247: {"ag_flag": 1, "food_weight": 0.6},
    248: {"ag_flag": 1, "food_weight": 0.65},
    249: {"ag_flag": 1, "food_weight": 0.6},
    250: {"ag_flag": 1, "food_weight": 0.85},
    254: {"ag_flag": 1, "food_weight": 0.25},
    255: {"ag_flag": 0, "food_weight": 0.0},
}
