"""Octopus Power Down (Saving) Sessions, UK: found by itself through the Octopus Energy integration, joined by itself
(joining costs nothing - only using less pays), and planned for: in a session's slots every kWh not bought (or sent
out) earns the reward on top, so the battery keeps power for it. 800 Octopoints are £1."""
from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)
POINTS_PER_POUND = 800
KINDS = (("_octoplus_power_down_events", "join_octoplus_power_down_session_event"),
         ("_octoplus_saving_session_events", "join_octoplus_saving_session_event"))


def entities(states: dict[str, Any]) -> list[tuple[str, str]]:
    """(events entity, join service) - the new Power Down one first; the old one only when there is no new."""
    for suffix, service in KINDS:
        found = [(e, service) for e in states if e.startswith("event.octopus_energy_") and e.endswith(suffix)]
        if found:
            return found
    return []


def _t(v: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def sessions(states: dict[str, Any], tz: Any = None) -> list[dict[str, Any]]:
    """The joined sessions still to come or running: start, end and the reward per kWh in pounds."""
    out = []
    for e, _ in entities(states):
        for ev in ((states.get(e) or {}).get("attributes") or {}).get("joined_events") or []:
            s, t = _t(ev.get("start")), _t(ev.get("end"))
            if s and t and s.tzinfo is None and tz is not None:
                s, t = s.replace(tzinfo=tz), t.replace(tzinfo=tz)  # a time without a zone: the home's
            if s and t:
                out.append({"start": s, "end": t, "value": float(ev.get("octopoints_per_kwh") or 0) / POINTS_PER_POUND})
    return out


def apply(hours: list[Any], now: datetime, states: dict[str, Any]) -> list[dict[str, Any]]:
    """Adds a session's reward to the slots it covers. Returns the sessions in the plan."""
    used = []
    for ss in sessions(states, now.tzinfo):
        try:
            if ss["end"] <= now or ss["value"] <= 0:
                continue
        except TypeError:
            continue  # a time without a zone against one with: never stops the plan
        hit = False
        for h in hours:
            end = h.start + timedelta(hours=h.length)
            inside = (min(end, ss["end"]) - max(h.start, ss["start"])).total_seconds() / 3600
            if inside > 0:  # the part of the slot inside the session (a session from 17:30 in an hourly slot too)
                share = inside / h.length
                h.price += ss["value"] * share
                h.sell += ss["value"] * share
                hit = True
        if hit:
            used.append(ss)
    return used


async def join(ha: Any, states: dict[str, Any], now: datetime, done: set[str]) -> list[str]:
    """Joins every session on offer that hasn't started. Returns the codes joined now."""
    joined = []
    for e, service in entities(states):
        for ev in ((states.get(e) or {}).get("attributes") or {}).get("available_events") or []:
            code, start = str(ev.get("code") or ""), _t(ev.get("start"))
            if start is not None and start.tzinfo is None:
                start = start.replace(tzinfo=now.tzinfo)  # a time without a zone: the home's
            if not code or code in done or not start or start <= now:
                continue
            done.add(code)
            try:
                await ha.call_service("octopus_energy", service, {"entity_id": e, "event_code": code})
                joined.append(code)
                _LOGGER.info("Joined the Octopus session %s at %s", code, start)
            except Exception:  # noqa: BLE001 - tried once; it may have gone
                _LOGGER.info("Could not join the Octopus session %s", code, exc_info=True)
    return joined


# Octopus Power Up (once "Free Electricity"): power is free in a session's slots, though the price sensor doesn't show
# it - found by itself the same way, and planned with the price at nothing, so the battery and the car fill up then.
FREE = ("_octoplus_power_up_events", "_octoplus_free_electricity_session_events")


WEEKS_AHEAD = 2  # a weekly free time: the one running or next, and the week after - more than the plan looks ahead


def own_free(settings: dict[str, Any] | None, tz: Any = None, now: datetime | None = None) -> list[dict[str, Any]]:
    """Free power at a time the user chose in the supplier's app and typed in (Eneco's free half hour, #248). With
    "Repeat every week" (free_weekly) the same weekday and time every week from then on - the one running now or next,
    and the week after (on the clock: the same time of day through a change to or from summer time)."""
    s = _t((settings or {}).get("free_at"))
    if not s:
        return []
    if s.tzinfo is None and tz is not None:
        s = s.replace(tzinfo=tz)
    try:
        mins = float((settings or {}).get("free_min") or 30)
    except (TypeError, ValueError):
        mins = 30.0
    length = timedelta(minutes=max(5.0, min(mins, 24 * 60)))
    if not (settings or {}).get("free_weekly"):
        return [{"start": s, "end": s + length}]
    if tz is not None and s.tzinfo is not None:
        s = s.astimezone(tz)  # (weeks added on the home's clock)
    if now is None:
        now = datetime.now(s.tzinfo)
    try:
        n = max(0, (now - s - length) // timedelta(weeks=1) + 1)  # the first week not over yet
    except TypeError:
        n = 0  # a time without a zone against one with
    out = []
    for k in range(n, n + WEEKS_AHEAD):
        start = s + timedelta(weeks=k)
        out.append({"start": start, "end": start + length})
    return out


def free_sessions(states: dict[str, Any], tz: Any = None, settings: dict[str, Any] | None = None,
                  now: datetime | None = None) -> list[dict[str, Any]]:
    """The free sessions (start, end): the user's own first, then the new Power Up entity; the old one only when there
    is no new."""
    return own_free(settings, tz, now) + _octopus_free(states, tz)


def _octopus_free(states: dict[str, Any], tz: Any = None) -> list[dict[str, Any]]:
    for suffix in FREE:
        ents = [e for e in states if e.startswith("event.octopus_energy_") and e.endswith(suffix)]
        if not ents:
            continue
        out = []
        for e in ents:
            for ev in ((states.get(e) or {}).get("attributes") or {}).get("events") or []:
                s, t = _t((ev or {}).get("start")), _t((ev or {}).get("end"))
                if s and t:
                    if s.tzinfo is None and tz is not None:
                        s, t = s.replace(tzinfo=tz), t.replace(tzinfo=tz)
                    out.append({"start": s, "end": t})
        return out
    return []


def apply_free(hours: list[Any], now: datetime, states: dict[str, Any], settings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The part of each slot inside a free session costs nothing. Returns the sessions in the plan."""
    used = []
    for ss in free_sessions(states, now.tzinfo, settings, now):
        try:
            if ss["end"] <= now:
                continue
        except TypeError:
            continue  # a time without a zone against one with
        hit = False
        for h in hours:
            end = h.start + timedelta(hours=h.length)
            inside = (min(end, ss["end"]) - max(h.start, ss["start"])).total_seconds() / 3600
            if inside > 0:
                if h.price > 0:  # (a price below zero stays: it pays even more)
                    h.price *= max(0.0, 1 - inside / h.length)
                hit = True
        if hit:
            used.append(ss)
    return used


def best_free(prices: dict[datetime, float], house: list[dict[str, Any]], now: datetime, tz: Any, mins: float = 30.0,
              batt_kwh: float = 0.0) -> dict[str, Any] | None:
    """The best time to pick for a free half hour in the supplier's app (Eneco, #248): tomorrow's (else the rest of
    today's) where the house would buy the most money's worth - the battery fills in any of them (worth what that
    power would cost at the day's cheapest), so the house's use at the price then decides. {"start", "worth"} or None."""
    if not prices or mins <= 0:
        return None
    use: dict[datetime, float] = {}
    for r in house or []:
        try:
            use[datetime.fromisoformat(str(r["t"])).astimezone(tz).replace(minute=0, second=0, microsecond=0)] = float(r["kwh"])
        except (KeyError, TypeError, ValueError):
            continue
    if not use:
        return None
    now = now.astimezone(tz)
    pts = sorted((t.astimezone(tz), float(v)) for t, v in prices.items() if isinstance(v, (int, float)))
    tomorrow = (now + timedelta(days=1)).date()
    day = [p for p in pts if p[0].date() == tomorrow] or [p for p in pts if p[0] > now and p[0].date() == now.date()]
    if not day:
        return None
    cheapest = min(v for _t, v in day)

    def price_at(t: datetime) -> float | None:
        before = [v for s, v in pts if s <= t]
        return before[-1] if before else None

    best = None
    start, end = day[0][0].replace(minute=0 if day[0][0].minute < 30 else 30), day[-1][0] + timedelta(minutes=30)
    t = start
    while t + timedelta(minutes=mins) <= end:
        worth, ok, step = 0.0, True, 15
        for k in range(int(mins // step)):
            s = t + timedelta(minutes=k * step)
            p, h = price_at(s), use.get(s.replace(minute=0))
            if p is None or h is None:
                ok = False
                break
            worth += max(0.0, p) * h * step / 60  # the house's use in this quarter, paid at its price
        if ok and t > now and (best is None or worth > best[1]):
            best = (t, worth)
        t += timedelta(minutes=30)
    if best is None:
        return None
    return {"start": best[0].isoformat(), "worth": round(best[1] + max(0.0, cheapest) * batt_kwh, 2)}
