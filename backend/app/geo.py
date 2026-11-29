"""Distance calculation for candidate discovery; not a jurisdiction resolver."""
from math import asin, cos, radians, sin, sqrt

def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = radians(lat1), radians(lat2)
    dphi, dlambda = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(dlambda / 2) ** 2
    return 2 * 6_371_008.8 * asin(sqrt(min(1.0, max(0.0, a))))
