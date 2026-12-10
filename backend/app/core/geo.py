from math import asin, cos, radians, sin, sqrt

LATITUDE = 22.799534
LONGITUDE = 113.959910
EARTH_RADIUS_M = 6371000


def fixed_distance(latitude: float, longitude: float) -> float:
    a = (sin(radians(latitude - LATITUDE) / 2) ** 2
         + cos(radians(LATITUDE)) * cos(radians(latitude))
         * sin(radians(longitude - LONGITUDE) / 2) ** 2)
    return 2 * EARTH_RADIUS_M * asin(sqrt(min(1, a)))
