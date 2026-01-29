"""
National Caps for Cross-State Normalization.

This module provides fixed caps for normalizing farmshed dimension scores
across all states, enabling valid cross-state comparisons.

Caps were derived from analysis of all Northeast states to capture the
reasonable upper bounds of each dimension's raw values.

Usage:
    from national_caps import SCALE_CAP, DIVERSITY_CAP, QUALITY_CAP, ACCESSIBILITY_CAP
    from national_caps import normalize_national

    national_score = normalize_national(raw_values, SCALE_CAP)
"""

import numpy as np

# National caps for each dimension (derived from Northeast state analysis)
SCALE_CAP = 2347.63155          # Max human food acres in buffer
DIVERSITY_CAP = 109.52785       # Max crop diversity score
QUALITY_CAP = 5.83221533        # Max quality score (farm points per km²)
ACCESSIBILITY_CAP = 8.887189475 # Max accessibility score

# Population density normalization divisor
# log10(pop_density + 1) / POP_DENSITY_DIVISOR
# 4.5 means ~31,600 people/km² maxes out the scale
POP_DENSITY_DIVISOR = 4.5


def normalize_national(raw_values, cap):
    """
    Normalize raw values to 0-100 scale using a fixed national cap.

    Args:
        raw_values: numpy array of raw metric values
        cap: fixed upper bound for normalization

    Returns:
        numpy array of normalized values (0-100), clipped to prevent >100
    """
    raw_arr = np.asarray(raw_values)
    normalized = (raw_arr / cap) * 100
    return np.clip(normalized, 0, 100)
