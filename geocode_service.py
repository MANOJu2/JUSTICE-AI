"""
geocode_service.py
-------------------
Resolves place names mentioned in an FIR (village, police station
jurisdiction, landmark, etc.) into lat/lon pairs for the MapLibre map.

Uses OpenStreetMap's Nominatim, which is free but rate-limited and requires
a descriptive User-Agent header per their usage policy -- both handled here
so callers don't need to know about it.
"""
import logging
import time

import requests

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "JusticeAI-FIR-Dashboard/1.0 (hackathon demo)"


def geocode_location(place_name: str, country_bias: str = "in"):
    """Return {'name', 'lat', 'lon', 'display_name'} or None if not found."""
    if not place_name or not place_name.strip():
        return None

    params = {
        "q": place_name,
        "format": "json",
        "limit": 1,
        "countrycodes": country_bias,
    }
    headers = {"User-Agent": USER_AGENT}

    try:
        resp = requests.get(NOMINATIM_URL, params=params, headers=headers, timeout=10)
        resp.raise_for_status()
        results = resp.json()
        if not results:
            return None
        top = results[0]
        return {
            "name": place_name,
            "lat": float(top["lat"]),
            "lon": float(top["lon"]),
            "display_name": top.get("display_name", place_name),
        }
    except Exception:
        logger.warning("Geocoding failed for %r", place_name, exc_info=True)
        return None


def geocode_many(place_names, delay=1.0):
    """
    Geocode a list of place names. Nominatim's usage policy asks for max
    1 request/second, so we deliberately throttle rather than parallelize.
    """
    results = []
    for i, name in enumerate(place_names):
        if i > 0:
            time.sleep(delay)
        hit = geocode_location(name)
        if hit:
            results.append(hit)
    return results
