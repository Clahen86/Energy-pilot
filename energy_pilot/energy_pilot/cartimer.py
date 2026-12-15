"""A car charged by its own timer (#145: a BYD with "schedule on" and a start and end time, no charger to control).

Energy Pilot picks one unbroken window - the cheapest that fills the car before it must be ready - and writes its start
and end into the car's timer, with the timer on. It never turns the timer off: off, the car charges at once.
The times are written at most every 30 minutes, and not at all from 30 minutes before the window starts until it ends.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from . import adapters

SWITCH = r"switch\..*(schedule_enabled|charg\w*_schedule|scheduled_charg\w*|charg\w*_timer)$"
START = r"time\..*start_time$"
END = r"time\..*end_time$"
NOT = re.compile(r"climate|hvac|precond|heat|cabin|air_?con|_ac_|seat|defrost|discharg|export|inverter|battery_", re.I)
REWRITE_S = 30 * 60
FREEZE_S = 30 * 60


def find(entities: list[str]) -> dict[str, str] | None:
    """The car's timer among the controls on its own device: a switch and a start and end time, all three - else None."""
    ok = [e for e in entities if not NOT.search(e)]
    pick = {k: next((e for e in sorted(ok) if adapters.hit(p, e)), None) for k, p in (("switch", SWITCH), ("start", START), ("end", END))}
    return pick if all(pick.values()) else None


def window(hours: list[datetime], slot_h: float) -> tuple[datetime, datetime] | None:
    """The plan's car slots (one unbroken run when planned for a timer) as one window: first start to last end."""
    if not hours:
        return None
    hs = sorted(hours)
    return hs[0], hs[-1] + timedelta(hours=slot_h)


def calls(timer: dict[str, str], start: datetime, end: datetime, states: dict[str, Any]) -> list[dict[str, Any]]:
    """The writes that are needed: the times that differ, then the timer on (never off)."""
    out = []
    for key, t in (("start", start), ("end", end)):
        e, v = timer[key], t.strftime("%H:%M:00")
        if str((states.get(e) or {}).get("state"))[:5] != v[:5]:
            out.append({"domain": "time", "service": "set_value", "data": {"entity_id": e, "time": v}})
    if (states.get(timer["switch"]) or {}).get("state") != "on":
        out.append({"domain": "switch", "service": "turn_on", "data": {"entity_id": timer["switch"]}})
    return out


def due(last: dict[str, Any] | None, start: datetime, end: datetime, now: datetime) -> bool:
    """May the window be written now? The first time always; then not within 30 minutes of the last write, and never
    from 30 minutes before the written window starts until it ends (the car must find it as it was)."""
    if not last:
        return True
    if last.get("start") == start.isoformat() and last.get("end") == end.isoformat():
        return False
    try:
        a, b = datetime.fromisoformat(last["start"]), datetime.fromisoformat(last["end"])
    except (KeyError, TypeError, ValueError):
        return True
    if a - timedelta(seconds=FREEZE_S) <= now < b:
        return False
    return (now.timestamp() - float(last.get("t") or 0)) >= REWRITE_S
