"""A run Home Assistant starts by itself (#228): a dishwasher or washer the owner's own script starts at the time
energy_pilot.best_start gave (Home Connect, Miele …). Energy Pilot starts nothing - it only knows it is coming: it
shows the run on the Now page and counts its power in the plan, so the battery and the car don't pile onto it under
the main fuse.

settings["planned_runs"]: [{"name", "start" (ISO), "minutes", "kwh"}]. The same name again replaces the run; a run is
gone by itself once it is over.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

MIN_MIN, MAX_MIN = 5, 720
KW_GUESS = 1.0  # without anything to go by: about 1 kW while it runs


def _key(name: str) -> str:
    return str(name or "").strip().casefold()


def _end(r: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(r["start"]) + timedelta(minutes=float(r["minutes"]))


def live(runs: Any, now: datetime) -> list[dict[str, Any]]:
    """The runs not over yet (a run is dropped once start + minutes has passed)."""
    out = []
    for r in runs or []:
        try:
            if isinstance(r, dict) and r.get("name") and _end(r) > now:
                out.append(r)
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda r: r["start"])


def guess_kwh(name: str, minutes: float, things: list[dict[str, Any]] | None = None, need: Any = None) -> float:
    """What one run takes: a thing of the same name that Energy Pilot already knows (its learned run), else ~1 kW."""
    for t in things or []:
        if isinstance(t, dict) and t.get("id") and _key(t.get("name")) == _key(name) and need is not None:
            try:
                return round(float(need(t)[0]), 2)
            except Exception:  # noqa: BLE001 - a guess then
                break
    return round(KW_GUESS * minutes / 60, 2)


def put(runs: Any, name: str, start: datetime, minutes: float, kwh: float, now: datetime) -> list[dict[str, Any]]:
    """The runs with this one in - in place of an earlier run of the same name."""
    rest = [r for r in live(runs, now) if _key(r["name"]) != _key(name)]
    return live(rest + [{"name": str(name).strip(), "start": start.isoformat(), "minutes": float(minutes), "kwh": round(float(kwh), 3)}], now)


def drop(runs: Any, name: str, now: datetime) -> list[dict[str, Any]]:
    return [r for r in live(runs, now) if _key(r["name"]) != _key(name)]


def per_slot(runs: Any, slots: list[tuple[datetime, float]], now: datetime) -> dict[datetime, float]:
    """kWh each slot (start, length in hours) gets from the runs: spread evenly over each run's time, only what is
    still to come."""
    out: dict[datetime, float] = {}
    for r in live(runs, now):
        a, b = datetime.fromisoformat(r["start"]), _end(r)
        span = (b - a).total_seconds()
        if span <= 0:
            continue
        kw = float(r.get("kwh") or 0) / (span / 3600)
        for t, length in slots:
            lo, hi = max(a, t, now), min(b, t + timedelta(hours=length))
            if hi > lo:
                out[t] = out.get(t, 0.0) + kw * (hi - lo).total_seconds() / 3600
    return out


def view(runs: Any, now: datetime) -> list[dict[str, Any]]:
    """For the Now page: each run with its end and whether it is running now."""
    return [{"name": r["name"], "start": r["start"], "end": _end(r).isoformat(), "kwh": r.get("kwh"),
             "running": datetime.fromisoformat(r["start"]) <= now} for r in live(runs, now)]


def answer(body: dict[str, Any], runs: Any, now: datetime, things: list[dict[str, Any]] | None = None,
           need: Any = None) -> tuple[int, dict[str, Any], list[dict[str, Any]] | None]:
    """POST /api/planned_run: (status, reply, the runs to keep - None when nothing changes)."""
    name = str((body or {}).get("name") or "").strip()[:60]
    if not name:
        return 400, {"error": "name is needed"}, None
    if body.get("cancel"):
        runs = drop(runs, name, now)
        return 200, {"ok": True, "runs": view(runs, now)}, runs
    try:
        start = datetime.fromisoformat(str(body["start"]))
        start = start.replace(tzinfo=now.tzinfo) if start.tzinfo is None else start.astimezone(now.tzinfo)
        minutes = float(body["minutes"])
    except (KeyError, TypeError, ValueError):
        return 400, {"error": "start (date and time) and minutes"}, None
    if not MIN_MIN <= minutes <= MAX_MIN:
        return 400, {"error": f"minutes {MIN_MIN}-{MAX_MIN}"}, None
    if start + timedelta(minutes=minutes) <= now or start > now + timedelta(days=7):
        return 400, {"error": "a run that isn't over yet, starting within 7 days"}, None
    if body.get("kwh") not in (None, ""):
        try:
            kwh = float(body["kwh"])
        except (TypeError, ValueError):
            return 400, {"error": "kwh is a number"}, None
        if not 0 < kwh <= 100:
            return 400, {"error": "kwh 0-100"}, None
    else:
        kwh = guess_kwh(name, minutes, things, need)
    runs = put(runs, name, start, minutes, kwh, now)
    return 200, {"ok": True, "runs": view(runs, now)}, runs
