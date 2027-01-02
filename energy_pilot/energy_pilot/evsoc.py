"""The car's own battery level: charge to a target (80 % spares the battery), or 100 % for the next trip.

Two limits: from the grid up to the target, and with the sun's surplus up to its own (e.g. 80 % from the grid,
the last 20 % only when the sun gives it for free).

With the car's level known, what's missing is (target - level) x the car's battery size. The size is learned from the
charger: kWh put in against the % it rose (losses included). Without a level, the plan works on kWh as before.
"""

from __future__ import annotations

from statistics import median
from typing import Any

DEFAULT_TARGET = 80
DEFAULT_KWH = 60.0  # until it's learned or set - a middle-sized car
LOSS = 0.9  # what reaches the battery of what the charger gives, when its power isn't known
# ... and by its power (kW): the car's own electronics take about the same all along, so a slow charge loses more.
# Measured by ADAC on a Model Y (#467).
LOSS_AT = ((2.3, 0.873), (4.1, 0.906), (11.0, 0.939))
MIN_KWH = 4.0  # the smallest car battery learned: a plug-in hybrid has 8-20 kWh


def charger_kwh(states: dict[str, Any]) -> float | None:
    """The car's battery size as its charger knows it, before Energy Pilot has learned it: evcc's vehicle at the
    loadpoint (its "Vehicle" select carries the car's capacity), else evcc's one vehicle_capacity sensor."""
    for e, st in states.items():
        if e.startswith("select.") and e.endswith("_vehicle_name"):
            v = ((st or {}).get("attributes") or {}).get("vehicle") or {}
            try:
                c = float(v.get("capacity") or (v.get("originObject") or {}).get("capacity"))
            except (TypeError, ValueError):
                continue
            if 2 <= c <= 220:
                return c
    caps = []
    for e, st in states.items():
        if e.startswith("sensor.") and e.endswith("_vehicle_capacity"):
            unit = str(((st or {}).get("attributes") or {}).get("unit_of_measurement") or "kWh").lower()
            try:
                c = float((st or {}).get("state"))
            except (TypeError, ValueError):
                continue
            if unit == "kwh" and 2 <= c <= 220:
                caps.append(c)
    return caps[0] if len(caps) == 1 else None  # more cars and none at the loadpoint: no telling which


def target(settings: dict[str, Any]) -> int:
    """100 % when the next trip is long, else the everyday target."""
    if settings.get("ev_trip"):
        return 100
    try:
        return max(20, min(100, int(settings.get("ev_target") or DEFAULT_TARGET)))
    except (TypeError, ValueError):
        return DEFAULT_TARGET


def sun_target(settings: dict[str, Any]) -> int:
    """How far the sun's surplus may fill the car - never below the grid target (the same when not set)."""
    grid = target(settings)
    v = settings.get("ev_sun_target")
    try:
        return max(grid, min(100, int(v))) if v else grid
    except (TypeError, ValueError):
        return grid


def charger_kw(settings: dict[str, Any], learned: float | None) -> float:
    """The power the plan counts on for the car: the charger's as set (7.4 kW if not), but never more than the car
    was seen to take - the plan would put the charge in too few hours."""
    try:
        kw = float(settings.get("charger_kw") or 0)
    except (TypeError, ValueError):
        kw = 0.0
    if learned:
        return min(kw, learned) if kw else learned
    return kw or 7.4


def loss(kw: float | None) -> float:
    """What reaches the car's battery of each kWh from the charger, at this power."""
    if not kw or kw <= 0:
        return LOSS
    if kw <= LOSS_AT[0][0]:
        return LOSS_AT[0][1]
    for (k0, v0), (k1, v1) in zip(LOSS_AT, LOSS_AT[1:]):
        if kw <= k1:
            return v0 + (v1 - v0) * (kw - k0) / (k1 - k0)
    return LOSS_AT[-1][1]


def need_kwh(soc: float, goal: float, car_kwh: float, kw: float | None = None) -> float:
    """What the charger must give to bring the car from soc to goal."""
    return max(0.0, goal - soc) / 100 * car_kwh / loss(kw)


def num(state: dict[str, Any] | None) -> float | None:
    try:
        v = float((state or {}).get("state"))
    except (TypeError, ValueError):
        return None
    return v if 0 <= v <= 100 else None


class PowerSeen:
    """What a charger really gives, learned like the first car's (CarSize._see_power): a 3.7 kW Leaf behind a
    charger set to nothing was planned at 7.4 kW and got too few quarters (#274)."""

    def __init__(self, state: dict[str, Any], key: str) -> None:
        self.state, self.key = state, key
        self._kw: list[float] = []

    def see(self, plug: bool | None, power_w: float | None) -> None:
        if plug and power_w is not None and power_w >= 1000:
            self._kw.append(power_w / 1000)
            return
        if plug:
            return
        if len(self._kw) >= 10:
            k = sorted(self._kw)[int(0.9 * (len(self._kw) - 1))]
            seen = self.state.setdefault("charger_kw_seen", {})
            seen[self.key] = (seen.get(self.key) or [])[-5:] + [round(k, 1)]
        self._kw = []

    def kw(self) -> float | None:
        seen = (self.state.get("charger_kw_seen") or {}).get(self.key) or []
        return max(seen) if seen else None


class CarSize:
    """The car's battery size, learned: during a charge, kWh from the charger against the rise in %."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self._start: tuple[float, float] | None = None  # soc, session kWh when this charge began
        self._kw: list[float] = []  # this session's charging power (kW), one a minute
        self.model: str | None = None  # the car's make and model (control.car_model) - for the shared sizes

    def see(self, plug: bool | None, soc: float | None, session_kwh: float | None, power_w: float | None = None) -> None:
        self._see_power(plug, power_w)
        if not plug or soc is None or session_kwh is None:
            self._start = None
            return
        if self._start is None or session_kwh < self._start[1] - 0.5:  # a new session
            self._start = (soc, session_kwh)
            return
        s0, k0 = self._start
        if soc - s0 >= 15 and session_kwh - k0 >= 3:
            size = (session_kwh - k0) * loss(median(self._kw) if self._kw else None) / (soc - s0) * 100
            if MIN_KWH <= size <= 220:
                seen = (self.state.setdefault("ev_kwh_seen", []) + [round(size, 1)])[-6:]
                self.state["ev_kwh_seen"] = seen
            self._start = (soc, session_kwh)

    def _see_power(self, plug: bool | None, power_w: float | None) -> None:
        """What the car really takes: a car charging on one phase behind an 11 kW charger takes 3.7 kW. While it
        charges (over 1 kW) the power is kept a minute at a time; when the car is unplugged, a session of at least
        10 minutes gives its 90th percentile - the steady power, not the start or the taper near full."""
        if plug and power_w is not None and power_w >= 1000:
            self._kw.append(power_w / 1000)
            return
        if plug:
            return  # paused (the plan waits, or the sun is gone): the same session goes on
        if len(self._kw) >= 10:
            k = sorted(self._kw)[int(0.9 * (len(self._kw) - 1))]
            self.state["ev_kw_seen"] = (self.state.get("ev_kw_seen") or [])[-5:] + [round(k, 1)]
        self._kw = []

    def charge_kw(self) -> float | None:
        """The most the car took in its last sessions (a session charged by the sun alone takes less)."""
        seen = self.state.get("ev_kw_seen") or []
        return max(seen) if seen else None

    def kwh(self, settings: dict[str, Any]) -> tuple[float, str]:
        """(kWh, "set" | "learned" | "guess")."""
        try:
            if settings.get("ev_battery_kwh"):
                return float(settings["ev_battery_kwh"]), "set"
        except (TypeError, ValueError):
            pass
        seen = self.state.get("ev_kwh_seen") or []
        if len(seen) >= 2:
            return round(median(seen), 1), "learned"
        # Not learned yet: what other homes learned for the same make and model (common "cars", at least three agree)
        cars = ((settings.get("community") or {}).get("common") or {}).get("cars") or {}
        try:
            peers = float((cars.get(self.model or "") or {}).get("kwh") or 0)
        except (TypeError, ValueError):
            peers = 0.0
        if MIN_KWH <= peers <= 220:
            return round(peers, 1), "peers"
        return DEFAULT_KWH, "guess"


TRIP_AWAY_S = 600  # unplugged this long: the car has left - a moment to move it doesn't count


def trip_done(settings: dict[str, Any], plug: bool | None, was_plugged: bool, soc: float | None) -> bool:
    """The trip button goes off by itself when the car leaves full (unplugged at 95 % or more)."""
    return bool(settings.get("ev_trip")) and was_plugged and not plug and (soc is None or soc >= 95)


def trip_off(away: dict[str, float], part: str, trip: bool, plug: bool | None, soc: float | None, now: float) -> bool:
    """The trip button goes off when the car leaves: at once when it leaves full, else once it has been unplugged
    for 10 minutes - also when it left before it was full (#106). away keeps when each car was unplugged."""
    if plug is None:
        return False  # not known: nothing decided
    if plug:
        away.pop(part, None)
        return False
    since = away.setdefault(part, now)
    if not trip:
        return False
    if soc is not None and soc >= 95 or now - since >= TRIP_AWAY_S:
        away.pop(part, None)
        return True
    return False


def _pv(st: Any) -> Any:
    from .chargers import plug_value

    return plug_value(st)


def unplugged(state: Any) -> bool:
    """The plug sensor says the car is out - not merely unavailable or unknown for a moment."""
    from .chargers import is_plugged

    s = str(state or "").strip().lower()
    return s not in ("", "unavailable", "unknown", "none") and not is_plugged(state)


async def end_charge_now(ov: Any, ha: Any, was: bool, was_extra: dict[int, bool]) -> None:
    """"Charge now" is for one charge: off when the car is unplugged, so the next plug-in follows the plan again."""
    from .chargers import extras

    st, states = ov.settings, ha.states
    pe = ov.role("ev_plug")
    if was and pe and unplugged(_pv(states.get(pe))):
        if st.get("ev_ready_day"):
            ov.save({"ev_ready_day": None})
        if st.get("ev_pause"):
            ov.save({"ev_pause": False})  # "stop" is for this charge: the next plug-in follows the plan  # a later ready day is for one charge, like "charge now"
        me = ov.role("ev_manual")
        if me:
            if (states.get(me) or {}).get("state") == "on":
                await ha.call_service(me.split(".")[0], "turn_off", {"entity_id": me})
        elif st.get("ev_now"):
            ov.save({"ev_now": False})
    conf, changed = list(st.get("chargers") or []), False
    for i, c in enumerate(extras(st)):
        if c.get("now") and was_extra.get(i) and c.get("plug") and unplugged(_pv(states.get(c["plug"]))):
            conf[conf.index(c)] = {**c, "now": False}
            changed = True
    if changed:
        ov.save({"chargers": conf})


class SocCarry:
    """A car whose level stands still while it charges (Renault's cloud updates the Zoe now and then, #128): the
    kWh the charger gave since the level last changed are added on, by the car's size and the loss - so it stops at
    its target, not at 100 %. A new level from the car starts it again from there; unplugged, it is forgotten."""

    def __init__(self) -> None:
        self.base: dict[str, tuple[float, float]] = {}  # entity -> (level the car gave, session kWh then)

    def soc(self, entity: str, soc: float | None, session_kwh: float | None, car_kwh: float | None,
            kw: float | None = None) -> float | None:
        if soc is None or session_kwh is None or not car_kwh:
            self.base.pop(entity, None)
            return soc
        b = self.base.get(entity)
        if b is None or abs(b[0] - soc) >= 0.5 or session_kwh < b[1] - 0.5:  # a new level, or a new session
            self.base[entity] = (soc, session_kwh)
            return soc
        est = b[0] + (session_kwh - b[1]) * loss(kw) / car_kwh * 100
        return round(min(100.0, max(soc, est)), 1)


LAST_FRESH_S = 12 * 3600  # a level given before the car was plugged in counts this long: it parks, sleeps, is plugged in


def last_known(kept: dict[str, Any], entity: str, raw: float | None, soc: float | None, session_kwh: float | None,
               car_kwh: float | None, plug: bool | None, now: float, kw: float | None = None) -> float | None:
    """A car asleep gives no level (a Tesla through its cloud, #466): the last one it gave, with what was charged since
    added. Only while it stays plugged in, or when it gave it within 12 hours before it was plugged in - a car that has
    been out for longer has used some. kept is saved with the learning, so a restart doesn't forget it."""
    b = kept.get(entity)
    if raw is not None:
        # soc already has the kWh added while the car's own level stands still: that is the level now
        if not (b and b["soc"] == soc and b.get("kwh") == session_kwh and b["in"] == (plug is not False) and now - b["t"] < 600):
            kept[entity] = {"soc": soc, "kwh": session_kwh, "t": now, "in": plug is not False}
        return soc
    if not b:
        return None
    if plug is False:
        b["in"] = False
        return None
    if not b["in"]:
        if now - b["t"] > LAST_FRESH_S:
            return None
        b["in"] = True
    if session_kwh is not None:
        if b.get("kwh") is None or session_kwh < b["kwh"] - 0.5:
            b["kwh"] = 0.0 if b.get("kwh") is not None else session_kwh  # a new session, counted from nothing
        if car_kwh:
            return round(min(100.0, b["soc"] + max(0.0, session_kwh - b["kwh"]) * loss(kw) / car_kwh * 100), 1)
    return b["soc"]
