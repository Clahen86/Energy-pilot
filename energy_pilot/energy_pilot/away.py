"""Away from home (a holiday, a weekend off): the plan counts on the house using only what runs by itself (fridge,
freezer, standby) - so it doesn't buy power for a family that's away.

One way only: the "Away" button (the panel, the dashboard card, or the companion's switch and date). A period runs from
when it was turned on (or a day picked ahead) to the morning of the day you're home again - that day is planned as
normal. With no end it lasts until it's turned off. Ended periods drop out by themselves."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

OPEN_DAYS = 30  # a period with no end, as the plan sees it (it never looks that far ahead anyway)
MAX_PERIODS = 12


def standby(house: list[float]) -> float | None:
    """What the house uses by itself: its quietest hour of the coming day."""
    return min(house[:24]) if house else None


def _day(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _start(v: Any, tz: Any) -> datetime | None:
    """A period's start: a moment (turned on now) or a day (picked ahead: from its midnight)."""
    if not v:
        return None
    s = str(v)
    try:
        if len(s) <= 10:
            return datetime.combine(date.fromisoformat(s), time(0), tz)
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    return t.replace(tzinfo=tz) if t.tzinfo is None else t


def spans(settings: dict[str, Any] | None, now: datetime) -> list[tuple[datetime, datetime]]:
    """The away periods still to come or under way, as (start, end): the end is midnight of the day home again."""
    tz = now.tzinfo
    out = []
    for p in (settings or {}).get("away") or []:
        if not isinstance(p, dict) or (a := _start(p.get("from"), tz)) is None:
            continue
        home = _day(p.get("to"))
        b = datetime.combine(home, time(0), tz) if home else now + timedelta(days=OPEN_DAYS)
        if b > a and b > now:
            out.append((a, b))
    return sorted(out)


def current(settings: dict[str, Any] | None, now: datetime) -> dict[str, Any] | None:
    """The period under way, as stored ({"from", "to"}), or None."""
    tz = now.tzinfo
    for p in (settings or {}).get("away") or []:
        if not isinstance(p, dict) or (a := _start(p.get("from"), tz)) is None or a > now:
            continue
        home = _day(p.get("to"))
        if home is None or datetime.combine(home, time(0), tz) > now:
            return p
    return None


def state(settings: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    """For the panel, the card and the companion: {"on", "until" (the day home, or None), "periods" to come}."""
    cur = current(settings, now)
    live = keep(settings, now)
    return {"on": cur is not None, "until": (cur or {}).get("to") or None,
            "periods": [{"from": str(p.get("from"))[:10], "to": p.get("to") or None} for p in live
                        if cur is None or str(p["from"]) != str(cur.get("from"))]}


def keep(settings: dict[str, Any] | None, now: datetime) -> list[dict[str, Any]]:
    """The stored periods that still count (ended ones dropped)."""
    tz = now.tzinfo
    out = []
    for p in (settings or {}).get("away") or []:
        if not isinstance(p, dict) or _start(p.get("from"), tz) is None:
            continue
        home = _day(p.get("to"))
        if home is None or datetime.combine(home, time(0), tz) > now:
            out.append({"from": str(p["from"]), "to": home.isoformat() if home else None})
    return out[-MAX_PERIODS:]


def change(settings: dict[str, Any] | None, body: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """The periods after one press. {"on": true} away from now (open, or "until"), {"on": false} home again (the
    period under way ends), {"until": day} the day home for the period under way (started now if none),
    {"add": {"from", "to"}} a period ahead, {"remove": from} one taken out. Raises ValueError on a bad day."""
    periods = keep(settings, now)
    cur = current({"away": periods}, now)
    today = now.date()
    if "until" in body:
        home = _day(body.get("until"))
        if body.get("until") and home is None:
            raise ValueError("until: YYYY-MM-DD")
        if home is not None and home <= today:
            raise ValueError("until: a day after today")
        if cur is not None:
            cur["to"] = home.isoformat() if home else None
        else:
            periods.append({"from": now.isoformat(timespec="minutes"), "to": home.isoformat() if home else None})
    elif "on" in body:
        if body["on"] and cur is None:
            home = _day(body.get("until"))
            periods.append({"from": now.isoformat(timespec="minutes"), "to": home.isoformat() if home and home > today else None})
        elif not body["on"] and cur is not None:
            periods.remove(cur)
    elif isinstance(body.get("add"), dict):
        a, home = _day(body["add"].get("from")), _day(body["add"].get("to"))
        if a is None or home is None or home <= a or home <= today:
            raise ValueError("add: from and to (YYYY-MM-DD), home after leaving")
        periods.append({"from": now.isoformat(timespec="minutes") if a <= today else a.isoformat(), "to": home.isoformat()})
    elif body.get("remove"):
        periods = [p for p in periods if str(p.get("from"))[:10] != str(body["remove"])[:10]]
    return sorted(periods, key=lambda p: str(p["from"]))[-MAX_PERIODS:]


def in_spans(events: list[tuple[datetime, datetime]], start: datetime, end: datetime) -> bool:
    """The slot lies mostly in one of the periods."""
    half = (end - start) / 2
    return any(min(b, end) - max(a, start) >= half for a, b in events)


REMEMBER_DAYS = 120  # the days away are remembered this long (ended periods drop out of the settings at once)


def remember(state: dict[str, Any], settings: dict[str, Any] | None, now: datetime) -> bool:
    """Write down today as a day away while a period is under way (the day you left and the day home count too):
    the nightly review and the house forecast's learning leave those days out (#438). True when a new day was added."""
    if current(settings, now) is None and not in_spans(spans(settings, now), now, now + timedelta(minutes=1)):
        return False
    today = now.date().isoformat()
    seen = [str(d) for d in (state.get("away_days") or []) if _day(d)]
    if today in seen:
        return False
    cut = (now.date() - timedelta(days=REMEMBER_DAYS)).isoformat()
    state["away_days"] = sorted(d for d in set(seen + [today]) if d >= cut)
    return True


def days(state: dict[str, Any] | None) -> set[date]:
    """The days remembered as away (remember)."""
    return {d for v in ((state or {}).get("away_days") or []) if (d := _day(v)) is not None}
