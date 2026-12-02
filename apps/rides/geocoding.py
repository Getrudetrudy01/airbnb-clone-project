"""Turning addresses into map coordinates, with OpenStreetMap's Nominatim service.

Nominatim's usage policy (https://operations.osmfoundation.org/policies/nominatim/):
at most one request per second, an identifying User-Agent, results cached, and no
search-as-you-type. Searches here run only when someone submits one, are cached for a
week, and are spaced out with a shared lock.
"""

import hashlib
import json
import logging
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

CACHE_SECONDS = 7 * 24 * 3600
TIMEOUT_SECONDS = 6
MAX_RESULTS = 5


class GeocodingUnavailable(Exception):
    """Address search is turned off, or the service didn't answer."""


@dataclass(frozen=True)
class Place:
    label: str
    latitude: Decimal
    longitude: Decimal


def _cache_key(query, near):
    raw = json.dumps([query.strip().lower(), near and [str(v) for v in near]])
    return "geocode:" + hashlib.sha256(raw.encode()).hexdigest()


def _wait_for_turn():
    """Keep to one request a second across this server's processes that share the cache."""
    for _ in range(10):
        if cache.add("geocode:lock", 1, timeout=1):
            return
        time.sleep(0.2)


def search(query, near=None):
    """Up to five places matching `query`, nearest first when `near` (lat, lon) is given.

    Raises GeocodingUnavailable when the service is off or failing.
    """
    if not settings.GEOCODER_URL:
        raise GeocodingUnavailable("Address search is turned off on this server.")
    key = _cache_key(query, near)
    cached = cache.get(key)
    if cached is not None:
        return [Place(r["label"], Decimal(r["latitude"]), Decimal(r["longitude"])) for r in cached]

    params = {"q": query, "format": "jsonv2", "limit": MAX_RESULTS}
    if near:
        lat, lon = (float(v) for v in near)
        # Prefer results within about 100 km of the stay, without excluding the rest.
        params["viewbox"] = f"{lon - 1},{lat + 1},{lon + 1},{lat - 1}"
    request = urllib.request.Request(
        f"{settings.GEOCODER_URL}?{urllib.parse.urlencode(params)}",
        headers={"User-Agent": f"Keyhouse/1.0 (+{settings.FRONTEND_URL})", "Accept-Language": "en"},
    )
    _wait_for_turn()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 (fixed https URL)
            results = json.load(response)
    except (OSError, ValueError) as exc:
        logger.warning("Geocoding failed for a query: %s", exc)
        raise GeocodingUnavailable("Address search isn't responding. Try again in a moment.") from exc

    places = [
        Place(
            label=r["display_name"],
            latitude=Decimal(r["lat"]).quantize(Decimal("0.000001")),
            longitude=Decimal(r["lon"]).quantize(Decimal("0.000001")),
        )
        for r in results
        if {"display_name", "lat", "lon"} <= r.keys()
    ]
    cache.set(
        key, [{**asdict(p), "latitude": str(p.latitude), "longitude": str(p.longitude)} for p in places], CACHE_SECONDS
    )
    return places


def locate_listing(listing):
    """Fill in a listing's coordinates from its address. Best effort: never raises.

    Returns True if coordinates were found. Clears them if the address can't be found, so a
    changed address never keeps the old place's coordinates. There's deliberately no fallback
    to the city centre: a driver would be sent to the wrong place.
    """
    try:
        places = search(f"{listing.address}, {listing.city}, {listing.country}")
    except GeocodingUnavailable:
        places = []
    if places:
        listing.latitude, listing.longitude = places[0].latitude, places[0].longitude
    else:
        listing.latitude = listing.longitude = None
    listing.save(update_fields=["latitude", "longitude", "updated_at"])
    return bool(places)
