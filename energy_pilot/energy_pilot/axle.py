"""Axle Energy grid events (UK), through Home Assistant's own Axle Energy integration (2026.10): found by itself.
Axle runs the battery during an event and pays for every kWh sent out (export) - so the plan fills the battery before
an export event, and Energy Pilot lets go of the battery while the event runs, or the two would fight over it (it sets
back what it didn't write). Should Axle not drive the battery after a while, Energy Pilot does the event itself. After
the event it takes over again at once and puts its own settings back (Axle may leave its schedule on the inverter)."""
from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)
REWARD = 1.0  # £ per kWh sent out in an export event (Axle's price for home batteries)
TAKE_S = 600  # Axle hasn't moved the battery 10 minutes into the event: Energy Pilot does it


def _t(v: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def _find(states: dict[str, Any], domain: str, suffix: str) -> str | None:
    for e in states:
        if e.startswith(f"{domain}.") and "axle" in e and e.endswith(suffix):
            return e
    return None


def event(states: dict[str, Any]) -> dict[str, Any] | None:
    """The current or next event Axle has announced, when the home takes part: start, end and kind (import/export)."""
    start_e = _find(states, "sensor", "_event_start")
    end_e = _find(states, "sensor", "_event_end")
    if not start_e or not end_e:
        return None
    part_e = _find(states, "sensor", "_participation")
    if part_e and "out" in str((states.get(part_e) or {}).get("state") or "").lower():
        return None  # opted out of the event: Axle won't run the battery
    s, t = _t((states.get(start_e) or {}).get("state")), _t((states.get(end_e) or {}).get("state"))
    if not s or not t or t <= s:
        return None
    type_e = _find(states, "sensor", "_event_type")
    kind = str((states.get(type_e) or {}).get("state") or "export").lower() if type_e else "export"
    return {"start": s, "end": t, "kind": "import" if "import" in kind else "export"}


def running(states: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    ev = event(states)
    try:
        return ev if ev and ev["start"] <= now < ev["end"] else None
    except TypeError:
        return None


def apply(hours: list[Any], now: datetime, states: dict[str, Any]) -> dict[str, Any] | None:
    """An export event: every kWh sent out in its slots earns Axle's reward on top, so the battery is full for it.
    An import event: power in its slots is planned as free, so the battery takes it. Returns the event in the plan."""
    ev = event(states)
    if not ev:
        return None
    try:
        if ev["end"] <= now:
            return None
    except TypeError:
        return None
    hit = False
    for h in hours:
        end = h.start + timedelta(hours=h.length)
        inside = (min(end, ev["end"]) - max(h.start, ev["start"])).total_seconds() / 3600
        if inside <= 0:
            continue
        share = inside / h.length
        if ev["kind"] == "export":
            h.sell += REWARD * share
        else:
            if h.price > 0:  # (a price below zero stays: it pays even more)
                h.price *= max(0.0, 1 - share)
        hit = True
    return ev if hit else None


class Watch:
    """Whether Energy Pilot lets go of the battery now: during an event Axle drives it - unless it hasn't moved the
    battery its way TAKE_S into the event; then Energy Pilot does the event itself until the end."""

    def __init__(self) -> None:
        self.took: set[str] = set()  # events Energy Pilot does itself
        self.trusted: set[str] = set()  # events Axle was seen running: left to Axle to the end
        self.was = False  # let go in the last round: take over at once when the event ends

    def hands_off(self, states: dict[str, Any], now: datetime, flow: dict[str, Any]) -> bool:
        ev = running(states, now)
        if not ev:
            return False
        key = ev["start"].isoformat()
        if key in self.took:
            return False
        if key in self.trusted:
            return True
        b, g = flow.get("battery"), flow.get("grid")
        # Axle at work: an export event sends power out (the battery only covering the house isn't it); an import
        # event charges the battery (or it is full)
        if ev["kind"] == "export":
            doing = b is not None and b < -300 and g is not None and g < -300
        else:
            doing = (b is not None and b > 300) or (flow.get("soc") or 0) >= 98
        if doing and (now - ev["start"]).total_seconds() >= 120:
            # (not in the first two minutes: what runs then may still be Energy Pilot's own order, let go of at the start)
            self.trusted.add(key)  # decided once: a pause in Axle's dispatch later on isn't taken as nothing happening
            return True
        if (now - ev["start"]).total_seconds() >= TAKE_S:
            _LOGGER.info("Axle hasn't run the battery in its %s event - Energy Pilot does it", ev["kind"])
            self.took.add(key)
            return False
        return True
