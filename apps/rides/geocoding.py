"""Turning addresses into map coordinates, with OpenStreetMap's Nominatim service, and
Photon (also built on OpenStreetMap data) when Nominatim refuses or fails.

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


def _get_json(url, params):
    request = urllib.request.Request(
        f"{url}?{urllib.parse.urlencode(params)}",
        headers={"User-Agent": f"Keyhouse/1.0 (+{settings.FRONTEND_URL})", "Accept-Language": "en"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 (fixed https URL)
        return json.load(response)


def _quantize(value):
    return Decimal(str(value)).quantize(Decimal("0.000001"))


def _nominatim(query, near):
    params = {"q": query, "format": "jsonv2", "limit": MAX_RESULTS}
    if near:
        lat, lon = (float(v) for v in near)
        # Prefer results within about 100 km of the stay, without excluding the rest.
        params["viewbox"] = f"{lon - 1},{lat + 1},{lon + 1},{lat - 1}"
    _wait_for_turn()
    return [
        Place(label=r["display_name"], latitude=_quantize(r["lat"]), longitude=_quantize(r["lon"]))
        for r in _get_json(settings.GEOCODER_URL, params)
        if {"display_name", "lat", "lon"} <= r.keys()
    ]


def _photon_label(props):
    street = " ".join(p for p in (props.get("street"), props.get("housenumber")) if p)
    parts = [props.get("name"), street, props.get("district"), props.get("city"), props.get("country")]
    seen = []
    for part in parts:
        if part and part not in seen:
            seen.append(part)
    return ", ".join(seen)


def _photon(query, near):
    params = {"q": query, "limit": MAX_RESULTS, "lang": "en"}
    if near:
        params["lat"], params["lon"] = (str(v) for v in near)  # Ranks nearby results higher.
    places = []
    for feature in _get_json(settings.GEOCODER_FALLBACK_URL, params).get("features", []):
        coordinates = (feature.get("geometry") or {}).get("coordinates") or []
        label = _photon_label(feature.get("properties") or {})
        # Photon can return several points with one name, such as a building's entrances; keep the first.
        if len(coordinates) == 2 and label and label not in {p.label for p in places}:
            lon, lat = coordinates
            places.append(Place(label=label, latitude=_quantize(lat), longitude=_quantize(lon)))
    return places


def _describe(exc):
    code = getattr(exc, "code", None)  # urllib's HTTPError carries the status code
    return f"HTTP {code}" if code else str(exc)


def search(query, near=None):
    """Up to five places matching `query`, nearest first when `near` (lat, lon) is given.

    Asks Nominatim first. Nominatim turns away some cloud hosts' addresses, so when it refuses
    or fails, Photon (another free search built on OpenStreetMap data) answers instead.
    Raises GeocodingUnavailable when search is off or every service failed.
    """
    providers = [
        (name, fetch)
        for name, fetch, url in (
            ("Nominatim", _nominatim, settings.GEOCODER_URL),
            ("Photon", _photon, settings.GEOCODER_FALLBACK_URL),
        )
        if url
    ]
    if not providers:
        raise GeocodingUnavailable("Address search is turned off on this server.")
    key = _cache_key(query, near)
    cached = cache.get(key)
    if cached is not None:
        return [Place(r["label"], Decimal(r["latitude"]), Decimal(r["longitude"])) for r in cached]

    for name, fetch in providers:
        try:
            places = fetch(query, near)
            break
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("Geocoding with %s failed: %s", name, _describe(exc))
    else:
        raise GeocodingUnavailable("Address search isn't responding. Try again in a moment.")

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
