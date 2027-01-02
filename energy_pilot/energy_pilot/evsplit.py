"""Is the car in the house's use? Many homes only have a sensor for everything, the car included.

The car is planned on its own, so it must not also be in the house's use: it would count twice, make the house
forecast high and uneven, and the battery would be saved for (and emptied into) the car.

Found from the hours the car charged: if the house's use rose by about as much as the charger took, compared
with the same hours of the day without charging, the car is in it - and is taken out, live and in the history.
"""

from __future__ import annotations

from datetime import datetime
from statistics import median
from typing import Any


def detect(house: list[tuple[datetime, float]], ev: list[tuple[datetime, float]]) -> bool | None:
    """True: the car is in the house's use; False: it isn't; None: not enough charging seen to tell."""
    ev_by = {w: kw for w, kw in ev}
    charging = [(w, kw, ev_by[w]) for w, kw in house if ev_by.get(w, 0) >= 1.0]
    quiet: dict[int, list[float]] = {}
    for w, kw in house:
        if ev_by.get(w, 0) < 0.1:
            quiet.setdefault(w.hour, []).append(kw)
    ratios = []
    for w, kw, car in charging:
        base = quiet.get(w.hour)
        if base and len(base) >= 3:
            ratios.append((kw - median(base)) / car)
    if len(ratios) < 3:
        return None
    return median(ratios) > 0.6  # the house rose by most of what the car took


def has_car(f: dict[str, Any]) -> bool | None:
    """Live, from the energy balance (#465): what comes in from sun, grid and battery is all that is used at home. While
    the car draws, a house sensor showing all of that has the car in it; one showing all but the car hasn't.
    None: can't tell (no meter, the car hardly draws, the grid meter doesn't see the car, sensors out of step)."""
    ev, house, grid = f.get("ev"), f.get("house_raw"), f.get("grid")
    if None in (ev, house, grid) or not f.get("grid_measured") or f.get("ev_est") or f.get("ev_grid_added") or float(ev) < 1500:
        return None
    ev, house = float(ev), float(house)
    watched = sum(float(x.get("power") or 0.0) for x in f.get("watched") or [])
    used = float(f.get("pv") or 0.0) + float(grid) - float(f.get("battery") or 0.0) - watched
    tol = max(300.0, 0.15 * ev)
    if abs(house - used) < tol and house >= 0.9 * ev and used >= 0.9 * ev:
        return True
    return False if abs(house + ev - used) < tol else None


LIVE_EVERY_S = 120.0  # one vote every 2 minutes ...
LIVE_CLEAR = 4  # ... and this many more for than against before the car is taken out of the house


def watch(votes: dict[str, Any], f: dict[str, Any], now: float) -> bool:
    """Votes from has_car(), so the first charge tells and not only the daily look at the hours. True: clearly in it."""
    seen = has_car(f)
    if seen is not None and not 0 <= now - float(votes.get("t") or 0.0) < LIVE_EVERY_S:
        votes["n"] = max(-LIVE_CLEAR, min(2 * LIVE_CLEAR, int(votes.get("n") or 0) + (1 if seen else -1)))
        votes["t"] = now
    return int(votes.get("n") or 0) >= LIVE_CLEAR


def subtract(house: list[tuple[datetime, float]], ev: list[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
    ev_by = {w: kw for w, kw in ev}
    return [(w, max(0.0, kw - ev_by.get(w, 0.0))) for w, kw in house]
