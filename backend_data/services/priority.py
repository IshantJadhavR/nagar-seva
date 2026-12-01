"""Location-only priority.

A complaint is "high" priority for exactly one reason: its pin is within PUBLIC_PLACE_RADIUS_M metres of a public
place (school or college, hospital or clinic, bus station, railway station, marketplace). Everything else is
"normal" and carries no label. Nothing about the wording of the complaint, the category or the number of reports
changes it, so a judge can check the claim with one question: "is there such a place within 200 m of the pin?"

Where the answer comes from
  * "map"      OpenStreetMap (Overpass) answered. This is the normal case.
  * "form"     the map service was down, or the complaint has no pin: the citizen's ticked boxes are used instead.
  * "unknown"  nothing could be checked. The complaint stays "normal" and the record says why.

Safety emergencies (live wire, open manhole ...) are NOT a priority level. They are a separate `urgent` flag that
sends the complaint to a human; see severity.find_critical.
"""
from typing import Optional

from .. import config

PLACE_LABELS = {"school": "school or college", "hospital": "hospital or clinic", "bus_station": "bus station",
                "railway_station": "railway station", "marketplace": "marketplace"}
PLACE_KINDS = tuple(PLACE_LABELS)

# One ranking used by every list (admin queue, officer list). Older rows may still carry the legacy levels.
PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "normal": 3, "low": 3}


def rank(level: Optional[str]) -> int:
    return PRIORITY_RANK.get(level or "", 9)


def location_priority(nearby: Optional[dict], near_school: bool = False, near_hospital: bool = False,
                      radius_m: Optional[int] = None) -> dict:
    """nearby = geo.nearby_places(...) result, or None when the map could not be asked.
    Returns the values stored on the complaint: level, score (1 or 0) and a self-explaining breakdown."""
    radius = radius_m or config.PUBLIC_PLACE_RADIUS_M
    if nearby is not None:
        places = []
        for kind in PLACE_KINDS:
            p = nearby.get(kind)
            if p and p["distance_m"] <= radius:
                places.append({"kind": kind, "name": p.get("name"), "distance_m": p["distance_m"]})
        places.sort(key=lambda x: x["distance_m"])
        if places:
            first = places[0]
            label = PLACE_LABELS[first["kind"]]
            who = f"{first['name']} ({label})" if first.get("name") else f"a {label}"
            reason = f"High priority, based on location: {who} is {first['distance_m']} m from the pin (rule: within {radius} m)."
            return {"level": "high", "score": 1, "basis": "map", "radius_m": radius, "places": places, "reason": reason}
        return {"level": "normal", "score": 0, "basis": "map", "radius_m": radius, "places": [],
                "reason": f"No public place within {radius} m of the pin."}
    # the map could not be asked: fall back to what the citizen ticked, and say so
    if near_school or near_hospital:
        what = "school" if near_school else "hospital"
        return {"level": "high", "score": 1, "basis": "form", "radius_m": radius, "places": [],
                "reason": f"High priority, based on location: the citizen reported a {what} nearby (map service was unavailable)."}
    return {"level": "normal", "score": 0, "basis": "unknown", "radius_m": radius, "places": [],
            "reason": "Location could not be checked (no pin, or the map service was unavailable); no public place was reported."}


def is_high(level: Optional[str]) -> bool:
    return level == "high"
