"""How fast the car charges right now: with the sun's surplus, at full speed in the planned hours, never over the fuse.

- Follow the sun (setting, on by default with solar): the current follows what the sun has left over after the house
  and the house battery's charging, from 6 A up to the charger's setting. With a clear surplus the car also charges
  outside the planned hours, so little is sold cheaply. A small margin keeps it from switching on and off;
  below its lowest step for more than 5 minutes it stops (control.py) - a cloud is bridged, a sunset isn't. The
  house battery's sun share is what it really takes (battfull.py), so a full battery doesn't keep the car waiting.
- Planned hours without much sun (cheap night hours, or charging now): full speed. In "Sun" mode the planned
  (sunny) hours charge only on the surplus actually there - a cloud never makes it buy from the grid. "Charge now"
  still charges at full speed.
- 1 or 3 phases (setting, only for a charger with its own phase choice): on a small surplus it charges on 1 phase
  (from about 1.4 kW instead of 4.1), on 3 when the surplus is big - with a margin, and at most every 10 minutes.
- The house battery may not charge from the grid (and isn't full): it gets the sun first, the car what is left -
  turned down, never stopped in its planned hours. A charger that can't be turned down (on/off) isn't touched.
- The sun held back (selling stopped, or the export at its limit) and a light sensor picked: what the panels could
  give on top counts as surplus too (sunpot.py) - else a car on "sun only" never sees one to start on.
- Mind the main fuse (setting, on when an import limit is set): house + battery + car may not buy more than the
  limit; the car is turned down first, and stopped if even 6 A would be too much.
"""

from __future__ import annotations

from typing import Any

VOLT = 230
MIN_A = 6
MARGIN_W = 300  # start a little above, stop a little below the 6 A power - no switching on and off


def car_cap_a(max_a: int, s: dict[str, Any], phases: int) -> int:
    """The charger's top current, never above what the car can take (s["car_max_kw"], #248) on these phases. A car
    whose most comes out under 6 A on them (a 1-phase car on a 3-phase charger) limits itself: left as it is."""
    try:
        kw = float(s.get("car_max_kw") or 0)
    except (TypeError, ValueError):
        kw = 0.0
    if kw <= 0 or s.get("onoff"):
        return max_a
    a = round(kw * 1000 / (VOLT * phases))
    return min(max_a, a) if a >= MIN_A else max_a


def car_min_w(s: dict[str, Any]) -> float:
    """The least the car can charge with (W): its lowest step on its phases - on 1 phase when it can switch."""
    kw = float(s.get("charger_kw") or 7.4)
    phases = int(s.get("charger_phases") or (3 if kw > 7.5 else 1))
    if s.get("phase_switch"):
        phases = 1
    max_a = min(32, max(MIN_A, round(kw * 1000 / (VOLT * phases))))
    lo = max_a if s.get("onoff") else min(max_a, max(MIN_A, int(s.get("min_a") or MIN_A)))
    return float(lo * VOLT * phases)


def car_draw(flow: dict[str, Any], s: dict[str, Any]) -> float:
    """What the car takes now (W). A charger's own meter can lag behind (a myenergi Zappi read through its cloud):
    it shows 0 while the grid meter still has the car in it, and the fuse guard took the car's own power for the
    house's and stopped it (#241). While the car is told to charge and its meter says (almost) nothing, what the grid
    has on top of the house and the battery's charging is taken as the car's - at most the charger's power."""
    ev = max(0.0, float(flow.get("ev") or 0.0))
    if not s.get("car_on") or ev >= 300 or flow.get("grid") is None or flow.get("house") is None:
        return ev
    rest = float(flow["grid"]) + float(flow.get("pv") or 0.0) - float(flow["house"]) - max(0.0, float(flow.get("battery") or 0.0))
    top = float(s.get("charger_kw") or 7.4)
    try:
        if float(s.get("car_max_kw") or 0) > 0:
            top = min(top, float(s["car_max_kw"]))  # the car can't take more (#248)
    except (TypeError, ValueError):
        pass
    return max(ev, min(rest, top * 1000))


def _others(flow: dict[str, Any], house: float, batt_in: float, pv: float | None, car_now: float) -> float:
    """What the grid gives besides the car (W): the grid meter less the car. A meter that can't have the car in it (a
    charger wired before the inverter's own meter, #346: 0.5 kW shown while the car took 6 kW - the car was given the
    whole fuse) is passed over for the house + battery - sun. The house's main meter (a Linky),
    when there is one, sees all of it."""
    from .evgrid import missing

    grid = flow.get("grid")
    if grid is None:
        others = house + batt_in - (pv or 0.0)
    else:
        others = grid - car_now
        watched = sum(float(x.get("power") or 0.0) for x in flow.get("watched") or [])
        if missing(float(grid), car_now, pv, flow.get("battery"), watched):
            others = house + float(flow.get("battery") or 0.0) + watched - (pv or 0.0)  # the meter misses the car
    if flow.get("mains") is not None:
        others = max(others, float(flow["mains"]) - car_now)
    return others


def decide(flow: dict[str, Any], s: dict[str, Any], planned: bool, manual: bool, need_kwh: float,
           sun_was_on: bool) -> dict[str, Any]:
    """{"charge": bool, "current": A, "sun": bool, "why": str}."""
    kw = float(s.get("charger_kw") or 7.4)
    phases = int(s.get("charger_phases") or (3 if kw > 7.5 else 1))
    max_a = min(32, max(MIN_A, round(kw * 1000 / (VOLT * phases))))  # per phase - the same on 1 phase
    max_a = car_cap_a(max_a, s, phases)  # a car slower than its charger (#248)
    # A plain on/off switch (a Shelly, a smart plug): full power or nothing. A charger with fixed steps (8/10/13 A):
    # its lowest step - below it, it would still take that step and go over the fuse.
    lo = max_a if s.get("onoff") else min(max_a, max(MIN_A, int(s.get("min_a") or MIN_A)))
    # "Charge now" isn't held back by a plug no sensor tells about (#256) - a charger with no car simply draws nothing
    plug = bool(flow.get("plug")) or (manual and flow.get("plug") is None)
    if not plug or (need_kwh <= 0 and not manual):
        return {"charge": False, "current": max_a, "sun": False, "why": "no_need" if plug else "not_plugged", "phases": None}
    pv, house = flow.get("pv"), flow.get("house")
    # The house battery charging takes the sun first - unless the style is "Car first": then what goes into the battery
    # is the car's to take (the inverter gives the battery less as the car starts), so a battery soaking up the whole
    # surplus no longer keeps the car waiting until it's full.
    car_first = s.get("style") == "car_first"
    batt_in = 0.0 if car_first else max(0.0, flow.get("battery") or 0.0)
    follow = s.get("ev_follow_sun", True) and pv is not None and house is not None
    surplus = (pv - house - batt_in) if follow else 0.0
    sun_first = s.get("batt_sun_w") and pv is not None and house is not None and not car_first
    if follow and sun_first:
        # The house battery may not charge from the grid: the sun fills it first, the car gets what is left.
        surplus = pv - house - max(batt_in, float(s["batt_sun_w"]))
    if follow and s.get("sun_held_w"):
        # The sun held back (selling stopped, the export at its limit): the panels show only what is taken, so the
        # surplus is what the light sensor says they could give on top (sunpot.py, #221 - already only 80 % of it)
        surplus += float(s["sun_held_w"])
    # 1 or 3 phases: only a 3-phase charger with its own phase choice (s["phase_switch"]); held while locked.
    switch = bool(s.get("phase_switch")) and phases == 3 and not s.get("onoff")
    now_ph = int(s.get("phase_now") or 3)
    if switch and follow and not manual:
        if s.get("phase_lock"):
            phases = now_ph
        else:
            big = lo * VOLT * 3 + (-MARGIN_W if now_ph == 3 and sun_was_on else MARGIN_W)
            phases = 3 if surplus >= big else 1
    elif switch:
        phases = now_ph if s.get("phase_lock") else 3
    per_a = VOLT * phases
    min_w = lo * per_a
    sun = follow and surplus >= (min_w - MARGIN_W if sun_was_on else min_w + MARGIN_W)
    sun_only = s.get("ev_mode") == "solar"
    if manual:
        charge, amps, why = True, max_a, "manual"
    elif sun:
        charge, amps, why = True, max(lo, min(max_a, int(surplus // per_a))), "sun"
    elif planned and not sun_only:
        charge, amps, why = True, max_a, "planned"
        if sun_first and pv > house:
            # ... also in the planned hours while the sun shines: turned down (never stopped - it still gets ready)
            fit = max(lo, int(max(0.0, pv - house - float(s["batt_sun_w"])) // per_a))
            if fit < amps:
                amps, why = fit, "planned+battery"
    else:
        return {"charge": False, "current": max_a, "sun": False, "why": "sun_only" if planned else "waiting", "phases": None}
    if switch and (manual or (planned and not sun)) and not s.get("phase_lock"):
        phases, per_a = 3, VOLT * 3  # full speed: all 3 phases
    # The main fuse: what the house and battery buy, plus the car, stays under the limit.
    limit = s.get("import_limit_kw")
    if charge and limit and s.get("ev_fuse_guard", True) and house is not None:
        car_now = car_draw(flow, s)
        others = _others(flow, house, batt_in, pv, car_now)
        if car_first or why.startswith("planned"):
            # "Car first" (#171), and always in the car's planned hours (#241): the house battery's grid charging gives
            # way to the car (it turns itself down under the same limit within a minute) - it isn't counted against the
            # car, so the car isn't the one held back. A car that can only be switched on or off (a Zappi) was stopped
            # by the fuse, the battery took the room, and the car never got going again - all night.
            others -= min(max(0.0, flow.get("battery") or 0.0), max(0.0, others))
            if not car_first and not s.get("onoff"):
                # ... but what the plan gave the battery in this slot is kept for it (#346): the plan split the room
                # between them, and the car at full speed left the battery nothing - it stayed at 8 % all night. A car
                # that can only be on or off (#241) still goes first.
                others += max(0.0, float(s.get("batt_keep_w") or 0.0))
        room = float(limit) * 1000 - others
        fit = int(room // per_a)
        if fit < lo:
            return {"charge": False, "current": max_a, "sun": False, "why": "fuse", "phases": None}
        if fit < amps:
            amps, why = fit, why + "+fuse"
    # The main fuse per phase (phases.py): amps left on the busiest phase. The car's own current is in the meter's
    # reading already, so it comes back on top; on one phase it may be the busiest one, on three it is on all.
    # (Off with the fuse guard too: the owner turned it off, and it stopped a Zappi all night, #406.)
    if charge and s.get("phase_room_a") is not None and s.get("ev_fuse_guard", True):
        car_now_a = car_draw(flow, s) / per_a
        # "Car first": the battery's charging on the phases gives way too (taken as spread over three)
        batt_a = max(0.0, flow.get("battery") or 0.0) / (VOLT * 3) if (car_first or why.startswith("planned")) and (flow.get("grid") or 0) > 0 else 0.0
        fit = int(float(s["phase_room_a"]) + car_now_a + batt_a)
        if fit < lo:
            return {"charge": False, "current": max_a, "sun": False, "why": "fuse", "phases": None}
        if fit < amps:
            amps, why = fit, why + "+fuse"
    # Power tariff: keep under the month's peak so far by turning down - but never stopping for it.
    peak = s.get("peak_kw")
    if charge and peak and not manual and house is not None:
        car_now = car_draw(flow, s)
        others = _others(flow, house, batt_in, pv, car_now)
        fit = int((float(peak) * 1000 - others) // per_a)
        if fit < amps and lo < max_a:
            amps, why = max(lo, fit), why + "+peak"
    # "sun" only when it really charges on the sun (not "charge now"); "short": the sun is under its lowest step -
    # bridged by the margin for a while (a cloud), then stopped (control.py).
    on_sun = why.startswith("sun")
    return {"charge": charge, "current": amps, "sun": on_sun, "short": on_sun and surplus < min_w, "why": why,
            "phases": phases if switch else None}
