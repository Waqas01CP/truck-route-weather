"""Place suggestions for the origin and destination fields: US places a route can
start or end at. Cross streets, states, counties and the country are left out."""
from __future__ import annotations

from . import tomtom

SUGGESTIONS = 6
_REQUESTED = 10  # more than shown, since some results are filtered out
_KEPT_TYPES = {"Point Address", "Address Range", "Street", "POI", "Geography"}
_DROPPED_GEOGRAPHY = {"Country", "CountrySubdivision", "CountrySecondarySubdivision"}


def suggest(query: str) -> list[dict]:
    payload = tomtom.search_places(query, _REQUESTED)
    places, seen = [], set()
    for r in payload.get("results", []):
        kind = r.get("type")
        entity = r.get("entityType")
        address = r.get("address", {})
        if kind not in _KEPT_TYPES or entity in _DROPPED_GEOGRAPHY:
            continue
        if address.get("countryCode") != "US":
            continue
        label = address.get("freeformAddress")
        if not label or label in seen:
            continue
        seen.add(label)
        places.append({
            "label": label,
            "lat": round(r["position"]["lat"], 5),
            "lon": round(r["position"]["lon"], 5),
            "kind": entity or kind,
        })
        if len(places) == SUGGESTIONS:
            break
    return places
