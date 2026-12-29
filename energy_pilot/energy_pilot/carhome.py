"""Where each car is: home, away or not known - for the garage on the car card (#352: a car that is home but not plugged
in stands in the third bay; one that is away leaves its bay empty).

Found by itself: the car's own location on the same Home Assistant device as its battery level (the car's integration
mostly has a device_tracker; else a binary sensor saying it is home, or a sensor whose state is "home"). Picked by hand
per car ("home" in the car's settings) wins. Nothing found: not known (None) - the card then shows the car as before.
"""

from __future__ import annotations

import re
from typing import Any

HOME_WORDS = re.compile(r"\bhome\b|hjemme|zuhause|thuis|hemma|a casa|_home$|_at_home|presence|tilstede", re.I)
AWAY = {"not_home", "away", "ude", "unterwegs"}
COLOURS = ("white", "black", "grey", "silver", "red", "blue", "green", "yellow", "lime")


def find(soc_entity: str | None, reg: dict[str, dict[str, Any]], states: dict[str, Any]) -> str | None:
    """The car's own location entity: on the device its battery level comes from."""
    dev = (reg.get(soc_entity or "") or {}).get("device_id")
    if not dev:
        return None
    mine = sorted(e for e, r in reg.items() if r.get("device_id") == dev and not r.get("disabled_by"))
    trackers = [e for e in mine if e.startswith("device_tracker.")]
    if trackers:
        return trackers[0]
    for e in mine:
        a = (states.get(e) or {}).get("attributes") or {}
        text = f"{e} {a.get('friendly_name') or ''}"
        if e.startswith("binary_sensor.") and (a.get("device_class") in ("presence", "occupancy") or HOME_WORDS.search(text)):
            return e
    for e in mine:
        if e.startswith("sensor.") and str((states.get(e) or {}).get("state") or "").lower() in ({"home"} | AWAY):
            return e
    return None


def is_home(entity: str | None, states: dict[str, Any]) -> bool | None:
    """True at home, False away (another zone, or not home), None when not known."""
    if not entity:
        return None
    s = str((states.get(entity) or {}).get("state") or "").lower()
    if s in ("", "unknown", "unavailable", "none"):
        return None
    if entity.startswith("binary_sensor."):
        return s == "on"
    if s == "home":
        return True
    return False if s in AWAY or entity.startswith(("device_tracker.", "person.")) else None


def options(reg: dict[str, dict[str, Any]], states: dict[str, Any]) -> list[dict[str, str]]:
    """For the car's settings: the entities that can say where a car is (trackers first)."""
    out = []
    for e, s in states.items():
        if e.startswith(("device_tracker.", "person.")) or (e.startswith("binary_sensor.") and (
                ((s.get("attributes") or {}).get("device_class") in ("presence", "occupancy")) or HOME_WORDS.search(e))):
            out.append({"entity_id": e, "name": str((s.get("attributes") or {}).get("friendly_name") or e)})
    out.sort(key=lambda x: (not x["entity_id"].startswith("device_tracker."), x["name"].lower()))
    return out


def view(settings: dict[str, Any], reg: dict[str, dict[str, Any]], states: dict[str, Any], first_soc: str | None = None) -> list[dict[str, Any]]:
    """Every car on the list: {id, name, home, colour}. Without a list, the one car (its level's device)."""
    cars = [c for c in (settings.get("cars") or []) if isinstance(c, dict) and c.get("id")]
    if not cars:
        ent = settings.get("car_home") or find(first_soc, reg, states)
        col = settings.get("car_colour") if settings.get("car_colour") in COLOURS else "white"
        return [{"id": "", "name": "", "home": is_home(ent, states), "colour": col}]
    out = []
    for c in cars:
        ent = c.get("home") or find(c.get("soc"), reg, states)
        col = c.get("colour") if c.get("colour") in COLOURS else "white"
        out.append({"id": c["id"], "name": c.get("name") or "", "home": is_home(ent, states), "colour": col, "soc": level(c.get("soc"), states)})
    return out


def level(entity: str | None, states: dict[str, Any]) -> float | None:
    """A car's own level (0-100 %) from its level sensor - shown for a car that isn't in a charger (#412: "–" for an
    E-3008 at 76 %). None when not read."""
    try:
        v = float(((states or {}).get(entity or "") or {}).get("state"))
    except (TypeError, ValueError):
        return None
    return round(v, 1) if 0 <= v <= 100 else None
