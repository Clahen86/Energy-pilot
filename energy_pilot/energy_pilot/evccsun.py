"""evcc on "smart" follows the sun's surplus by itself, by its own settings - the plan counts on what it will take.

evcc gives the car the surplus from its lowest power (min current x phases) up to its highest; below its "priority SoC"
the house battery gets the sun first. Energy Pilot reads those settings from evcc's own entities, so the battery plan
expects the same split evcc makes - not one of its own. A slot whose sun sells for more than a later car slot costs is
held from the car ("off"); a slot without a surplus big enough for evcc is a grid slot, charged with "now"."""

from __future__ import annotations

import os
import re
from typing import Any

VOLT = 230


def _num(states: dict[str, Any], entity: str | None) -> float | None:
    try:
        return float((states.get(entity) or {}).get("state")) if entity else None
    except (TypeError, ValueError):
        return None


def _norm(x: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(x or "").lower())


def loadpoint(state: dict[str, Any] | None, mode_entity: str | None) -> dict[str, Any] | None:
    """The loadpoint in evcc's /api/state that Home Assistant's mode select is for: its title in the entity's name
    ("Garage" in select.evcc_garage_mode); else the one a car is connected to; else the only one."""
    lps = [lp for lp in ((state or {}).get("loadpoints") or []) if isinstance(lp, dict)]
    if not lps:
        return None
    name = _norm(mode_entity or "")
    titled = [lp for lp in lps if _norm(lp.get("title")) and _norm(lp.get("title")) in name]
    if titled:
        return max(titled, key=lambda lp: len(_norm(lp.get("title"))))
    connected = [lp for lp in lps if lp.get("connected")]
    return connected[0] if len(connected) == 1 else lps[0] if len(lps) == 1 else None


async def fetch(session: Any, url: str, timeout: float = 10.0) -> dict[str, Any] | None:
    """evcc's own state (GET /api/state) - what Predbat reads too: the loadpoints' effective currents (the charger's
    and the connected car's limits together) and phases. Older evcc wraps it in "result". None when it can't be had."""
    import aiohttp

    try:
        async with session.get(url.rstrip("/") + "/api/state", timeout=aiohttp.ClientTimeout(total=timeout)) as r:
            if r.status != 200:
                return None
            data = await r.json(content_type=None)
    except Exception:  # noqa: BLE001 - evcc down or the address wrong: the integration's settings are used
        return None
    if isinstance(data, dict) and isinstance(data.get("result"), dict):
        data = data["result"]
    return data if isinstance(data, dict) else None


def settings(states: dict[str, Any], entities: list[str], platform: str | None,
             charger_kw: float | None = None, api: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """{"min_kw", "max_kw", "priority_soc"} for evcc - None for any other charger.
    api: evcc's own state (/api/state). Its loadpoint's effective currents carry the connected car's limits too (a
    1-phase 16 A car on a 22 kW charger), and its active phases - the integration's selects only show the charger's.
    Without it (B): the integration - the phases in use while it charges, else the configured ones. Phases 0 is evcc's
    automatic switching: 1 phase at the bottom, 3 at the top. No phases at all: 1 phase at the bottom, the charger's
    power as set at the top (11 kW from a guess would be too much for a 1-phase charger)."""
    if platform != "evcc_intg":
        return None
    pick = lambda pat: next((e for e in entities if re.search(pat, e)), None)  # noqa: E731
    mode = pick(r"^select\..*_mode$") or ""
    lp = loadpoint(api, mode)
    if lp is not None:
        f = lambda *keys: next((float(lp[k]) for k in keys if isinstance(lp.get(k), (int, float)) and lp[k] > 0), None)  # noqa: E731
        lo_a, hi_a = f("effectiveMinCurrent", "minCurrent"), f("effectiveMaxCurrent", "maxCurrent")
        if lo_a and hi_a:
            ph, active = f("phasesConfigured"), f("phasesActive")
            if ph and active and active < ph and lp.get("charging"):
                ph = active  # fewer phases than set while it charges: the car's own limit
            lo_ph, hi_ph = (int(ph), int(ph)) if ph else (1, 3)  # 0: evcc switches 1 <-> 3 itself
            # The connected car's own phases from evcc's vehicle list (a 1-phase car on a 3-phase charger) - known as
            # soon as it is plugged in, before it charges
            veh = ((api or {}).get("vehicles") or {}).get(lp.get("vehicleName") or "") if lp.get("connected") else None
            vp = (veh or {}).get("phases") if isinstance(veh, dict) else None
            if isinstance(vp, (int, float)) and 0 < vp < hi_ph:
                lo_ph, hi_ph = min(lo_ph, int(vp)), int(vp)
            prio = (api or {}).get("prioritySoc")
            return {"min_kw": lo_a * VOLT * lo_ph / 1000, "max_kw": hi_a * VOLT * hi_ph / 1000,
                    "priority_soc": float(prio) if isinstance(prio, (int, float)) else _site_prio(states, mode),
                    "source": "api"}
    lo_a = _num(states, pick(r"^select\..*_min_current$")) or 6.0
    hi_a = _num(states, pick(r"^select\..*_max_current$")) or 16.0
    ph = _num(states, pick(r"^select\..*_phases_configured$"))
    lo_ph, hi_ph = (1, 3) if ph == 0 else (1, 1) if ph is None else (int(ph), int(ph))
    # While it charges on fewer phases than set (a 1-phase car on a 3-phase charger): the car's own limit. Not on
    # automatic switching - there evcc itself drops to 1 phase on a small surplus.
    active = _num(states, pick(r"^sensor\..*_phases_active$"))
    amps = _num(states, pick(r"^sensor\..*_charge_current$"))
    if ph and active and amps and amps > 0 and active < ph:
        lo_ph = hi_ph = int(active)
    hi_kw = hi_a * VOLT * hi_ph / 1000
    if ph is None and charger_kw:
        hi_kw = float(charger_kw)
    return {"min_kw": lo_a * VOLT * lo_ph / 1000, "max_kw": hi_kw, "priority_soc": _site_prio(states, mode),
            "source": "integration"}


def _site_prio(states: dict[str, Any], mode: str) -> float | None:
    """The site's priority SoC sits on evcc's own device, not the loadpoint's: the one nearest the loadpoint's names."""
    site = sorted((e for e in states if re.search(r"^select\..*priority_soc$", e)),
                  key=lambda e: -len(os.path.commonprefix([e, mode])))
    return _num(states, site[0]) if site else None


def surplus_kw(h: Any) -> float:
    return (h.sun - h.house) / h.length if h.length else 0.0


def sun_slot(h: Any, ev: dict[str, Any]) -> bool:
    """A surplus big enough for evcc to start on."""
    return surplus_kw(h) >= ev["min_kw"]


def held(hours: list[Any], chosen: set | frozenset, h: Any, ev: dict[str, Any]) -> bool:
    """Keep the sun from the car in slot h ("off")? Only a surplus the car plan didn't pick, when a later car slot costs
    less than this sun sells for (a later sun slot costs what its sun would have sold for). No later car slot (the car
    is full, or nothing more is planned): never held - evcc's own plans are the safety net."""
    if h.start in chosen or surplus_kw(h) <= 0.1:
        return False
    later = [x.sell if sun_slot(x, ev) else x.price for x in hours if x.start in chosen and x.start > h.start]
    return bool(later) and h.sell > min(later)


def load(hours: list[Any], chosen: set | frozenset, ev: dict[str, Any], need_kwh: float, kw: float,
         soc: float | None, battery_kwh: float, battery_charge_kw: float, until: Any = None) -> dict[Any, float]:
    """kWh the car takes in each slot with evcc on "smart", until what it lacks is in or it leaves (until):
    - a held slot (the sun sells for more): nothing ("off");
    - a planned slot without sun enough for evcc, or with the house battery still below evcc's priority SoC: the
      charger's power ("now" - the controller sends it there, see smart_now);
    - any other sun slot: evcc's share of the surplus, after the house battery has had its fill up to the priority SoC."""
    out: dict[Any, float] = {}
    left = max(0.0, need_kwh)
    prio = ev.get("priority_soc")
    first = max(0.0, (prio - soc) / 100 * battery_kwh) if prio is not None and soc is not None else 0.0
    top = min(kw, ev["max_kw"])  # never more than the car was seen to take
    for h in hours:
        if left <= 0.05 or (until is not None and h.start >= until):
            break
        spare = max(0.0, surplus_kw(h) * h.length)
        room = battery_charge_kw * h.length  # what the house battery can take in the slot
        take = 0.0
        if held(hours, chosen, h, ev):
            pass
        elif h.start in chosen and (not sun_slot(h, ev) or first > 0):
            take = kw * h.length
            spare = max(0.0, spare - take)  # the sun the car leaves goes to the battery
        elif sun_slot(h, ev):
            to_batt = min(first, room, spare)
            first -= to_batt
            room -= to_batt
            spare -= to_batt
            if spare >= ev["min_kw"] * h.length:
                take = min(top * h.length, spare)
                spare -= take
        first = max(0.0, first - min(spare, room))  # the battery fills on what is left, at its own pace
        if take > 0:
            out[h.start] = min(left, take)
            left -= out[h.start]
    return out


def slot_kw(h: Any, ev: dict[str, Any], kw: float) -> float:
    """What the car plan may count on in a slot with evcc: on "smart" in a sun slot only its share of the surplus,
    else the charger's power ("now")."""
    return min(kw, ev["max_kw"], surplus_kw(h)) if sun_slot(h, ev) else kw


def smart_now(h: Any, ev: dict[str, Any], soc: float | None) -> bool:
    """A planned slot evcc covers on "smart" by itself: a surplus it starts on, and the house battery past evcc's
    priority SoC (below it the battery takes the sun first - then "now" charges it as planned)."""
    prio = ev.get("priority_soc")
    return sun_slot(h, ev) and (prio is None or soc is None or soc >= prio)
