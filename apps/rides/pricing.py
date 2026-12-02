"""Fares and journey times, worked out from straight-line distance.

There's no routing service, so road distance is estimated as the straight line times a
detour factor. That's close enough for a fixed, up-front fare on city and airport trips.
"""

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings

EARTH_RADIUS_KM = 6371.0
# Roads are rarely straight; 1.3 is a common rule of thumb for urban trips.
DETOUR_FACTOR = 1.3
AVERAGE_SPEED_KMH = 35
# Loading luggage, finding the guest at arrivals.
HANDLING_MINUTES = 10


@dataclass(frozen=True)
class Quote:
    distance_km: Decimal
    duration_minutes: int
    fare: Decimal


def straight_line_km(lat1, lon1, lat2, lon2):
    """Great-circle distance between two points, in kilometres (haversine formula)."""
    lat1, lon1, lat2, lon2 = (math.radians(float(v)) for v in (lat1, lon1, lat2, lon2))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def quote(lat1, lon1, lat2, lon2):
    road_km = straight_line_km(lat1, lon1, lat2, lon2) * DETOUR_FACTOR
    distance = Decimal(str(road_km)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    minutes = math.ceil(road_km / AVERAGE_SPEED_KMH * 60) + HANDLING_MINUTES
    fare = Decimal(settings.RIDE_BASE_FARE) + Decimal(settings.RIDE_PER_KM) * distance
    fare = max(fare, Decimal(settings.RIDE_MIN_FARE)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return Quote(distance_km=distance, duration_minutes=minutes, fare=fare)
