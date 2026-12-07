"""Nobody home for a day or more (the people in Home Assistant): the plan counts on the house using only what runs by
itself (fridge, freezer, standby) - so it doesn't buy power for a family that's away. Back to normal the moment anyone
is home. Nothing to set: people without a tracker are left out, and with no people it never happens."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

AWAY_H = 24


def away_since(states: dict[str, Any]) -> datetime | None:
    """When the last person left - None when someone is home, or nobody is known."""
    known = [s for e, s in states.items() if e.startswith("person.") and s.get("state") not in (None, "unknown", "unavailable")]
    if not known or any(s.get("state") == "home" for s in known):
        return None
    try:
        return max(datetime.fromisoformat(str(s.get("last_changed"))) for s in known)
    except (TypeError, ValueError):
        return None


def is_away(states: dict[str, Any], now: datetime) -> bool:
    since = away_since(states)
    return since is not None and now - since >= timedelta(hours=AWAY_H)


def standby(house: list[float]) -> float | None:
    """What the house uses by itself: its quietest hour of the coming day."""
    return min(house[:24]) if house else None


# ---------- a calendar the user picks (optional) ----------
# Any calendar in Home Assistant (Google, iCloud/CalDAV, the local one …): every event in it is time with nobody home,
# known before anyone leaves - an evening out, two weeks' holiday. No calendar or no events: the learned use, as before.

def parse_events(resp: Any, tz: Any) -> list[tuple[datetime, datetime]]:
    """calendar.get_events' answer -> (start, end) spans. A whole-day event (a date alone) runs midnight to midnight."""
    out: list[tuple[datetime, datetime]] = []
    for cal in (resp or {}).values() if isinstance(resp, dict) else []:
        for ev in (cal or {}).get("events") or [] if isinstance(cal, dict) else []:
            try:
                a, b = (datetime.fromisoformat(str(ev.get(k))) for k in ("start", "end"))
            except (TypeError, ValueError):
                continue
            a, b = (x.replace(tzinfo=tz) if x.tzinfo is None else x for x in (a, b))
            if b > a:
                out.append((a, b))
    return out


def in_events(events: list[tuple[datetime, datetime]], start: datetime, end: datetime) -> bool:
    """The slot lies mostly in one of the spans (an event ending at 23:10 doesn't take the 23-24 hour)."""
    half = (end - start) / 2
    return any(min(b, end) - max(a, start) >= half for a, b in events)


def someone_home(states: dict[str, Any]) -> bool:
    return any(e.startswith("person.") and s.get("state") == "home" for e, s in states.items())
