"""Extra use on top of the house: a forecast sensor for a load the house's forecast doesn't hold (a heat pump with its
own forecast) - added to the house forecast in the plan, the way Predbat's load_forecast does. When the house meter
has that load in, its own power meter (role extra_load_power) is taken out of the house before the house is learned,
so it isn't counted twice.

Read from the sensor's attributes:
- "external" or "results" (Predbat's format): the energy so far, rising - a list of {"last_updated"/"time", "energy"/
  "value"} or a dict {time: kWh}. What the curve climbs inside an hour is that hour's use.
- "hourly_kwh": kWh per hour from now (a list, or a dict {"0": kWh, …}).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any

CUMULATIVE = ("external", "results")


def _num(v: Any) -> float | None:
    """A number, also one written as text ("0.394") - never True/False."""
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _when(v: Any, tz: tzinfo | None) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=tz) if tz else None  # no zone written: the home's own time


def _points(a: dict[str, Any], tz: tzinfo | None = None) -> list[tuple[datetime, float]]:
    """The rising curve (time, kWh so far), oldest first."""
    for key in CUMULATIVE:
        raw = a.get(key)
        pts: list[tuple[datetime, float]] = []
        if isinstance(raw, list):
            for p in raw:
                if not isinstance(p, dict):
                    continue
                t = _when(p.get("last_updated") or p.get("time") or p.get("period_start") or p.get("start"), tz)
                v = _num(p.get("energy", p.get("value")))
                if t is not None and v is not None:
                    pts.append((t, v))
        elif isinstance(raw, dict):
            for k, v in raw.items():
                if (t := _when(k, tz)) is not None and (n := _num(v)) is not None:
                    pts.append((t, n))
        if len(pts) >= 2:
            return sorted(pts, key=lambda p: p[0])
    return []


def _climb(pts: list[tuple[datetime, float]], a: datetime, b: datetime) -> float:
    """What the curve climbs between a and b, piece by piece. A piece that falls is the curve starting over (a new
    day from 0): what it reached after the restart counts, not the fall."""
    out = 0.0
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        lo, hi = max(a, t0), min(b, t1)
        span = (t1 - t0).total_seconds()
        if hi <= lo or span <= 0:
            continue
        # Only a big fall is a restart: a wobble in the last decimals (10.5 -> 10.499) is no use, not a new day.
        rise = v1 - v0 if v1 >= v0 else v1 if v1 < 0.5 * v0 else 0.0
        out += rise * (hi - lo).total_seconds() / span
    return out


def hourly(state: dict[str, Any] | None, hours: list[datetime], now: datetime) -> dict[datetime, float]:
    """kWh in each of the hours (each a whole hour's start) - empty when the sensor carries no forecast."""
    a = (state or {}).get("attributes") or {}
    out: dict[datetime, float] = {}
    if pts := _points(a, now.tzinfo):
        for h in hours:
            end = h + timedelta(hours=1)
            a0, a1 = max(h, pts[0][0]), min(end, pts[-1][0])
            if a1 <= a0:
                continue
            kwh = _climb(pts, a0, a1)
            if a0 > h and (a1 - a0) >= timedelta(minutes=10):
                # The curve starts inside this hour (Predbat's starts at "now"): the plan takes the hour now whole,
                # like the house's, so the part known stands for the whole hour (not when only a few minutes are known:
                # one early point would be blown up many times).
                kwh *= (end - h).total_seconds() / (a1 - a0).total_seconds()
            out[h] = round(kwh, 3)
        return out
    per = a.get("hourly_kwh")
    start = now.replace(minute=0, second=0, microsecond=0).astimezone(timezone.utc)  # whole hours, also over a DST change
    rows = enumerate(per) if isinstance(per, list) else per.items() if isinstance(per, dict) else ()
    want = set(hours)
    for k, v in rows:
        try:
            t = (start + timedelta(hours=int(k))).astimezone(now.tzinfo)
        except (TypeError, ValueError):
            continue
        if t in want and (kwh := _num(v)) is not None and kwh >= 0:
            out[t] = round(kwh, 3)
    return out


def total(states: dict[str, Any], entities: list[str], hours: list[datetime], now: datetime) -> dict[datetime, float]:
    """Several extra loads added up."""
    out: dict[datetime, float] = {}
    for e in entities:
        for t, kwh in hourly(states.get(e), hours, now).items():
            out[t] = out.get(t, 0.0) + kwh
    return {t: round(v, 3) for t, v in out.items()}


def usable(state: dict[str, Any] | None) -> bool:
    """A sensor that carries a forecast in a shape read here (for the list in the settings)."""
    a = (state or {}).get("attributes") or {}
    return isinstance(a.get("hourly_kwh"), (list, dict)) or any(isinstance(a.get(k), (list, dict)) and len(a[k]) >= 2 for k in CUMULATIVE)
