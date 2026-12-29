"""Charge until full - for a car whose battery level Home Assistant can't see (an extra Easee's car, say).

With "Full" on, no kWh has to be guessed: the plan counts on what this car usually takes to get full, and the charge
goes on until the car stops taking power by itself.

Learning (per charger, or per car with a list of cars): a charge that ends with the car full gives its kWh (from the
session sensor). The last KEEP are kept and their median is "typical"; until MIN_SEEN are learned, a cautious
DEFAULT_KWH (never more than the car's size, when it is given).

"Full" means the car stopped taking power while charging was allowed:
- the charger says so: Easee's "completed", go-e's "finished", "full" …;
- or it takes nothing (under IDLE_W, or OCPP's "SuspendedEV") for IDLE_S while Energy Pilot has it charging - only once
  the car took something this plug-in (a car that refuses from the start isn't taken for full, and keeps its hours).
A charge that ended because the car was unplugged or Energy Pilot stopped it is not a full one and is not learned.

Seen full, the car needs nothing more until it is unplugged: the hours planned for it are freed. "Charge now" is the
same as before (it charges whatever the plan says).
"""

from __future__ import annotations

from statistics import median
from typing import Any

KEEP = 10  # the last charges kept
MIN_SEEN = 2  # charges learned before the median is used
DEFAULT_KWH = 40.0  # until then (or the car's size, if smaller)
MARGIN = 1.1  # planned on typical x this
IDLE_W = 100  # taking less than this: nothing
IDLE_S = 15 * 60  # for this long while charging is wanted: full
MIN_LEARN_KWH = 1.0  # a charge smaller than this teaches nothing (a car plugged in already full)
AGAIN_W = 1000  # a car seen full that takes this much again (woken by its own app): not full after all

# What a charger says when the car is done - a car that stopped by itself
DONE_WORDS = ("completed", "complete", "finished", "charging_finished", "charge_finished", "full", "charged", "end_of_charge")
# What it says when the car takes nothing though it may (OCPP): full - after IDLE_S, like no power
REST_WORDS = ("suspendedev", "suspended_ev", "suspended_by_ev")


def _word(s: Any) -> str:
    return str(s or "").strip().lower().replace(" ", "_").replace("-", "_")


def done_status(states: list[Any]) -> bool:
    return any(_word(s) in DONE_WORDS for s in states)


def rest_status(states: list[Any]) -> bool:
    return any(_word(s) in REST_WORDS for s in states)


def key(settings: dict[str, Any], part: str, conf: dict[str, Any] | None = None) -> str:
    """Where a car's full charges are kept: the car's own with a list of cars, else the charger's (its own entity -
    stays put when the chargers are listed in another order)."""
    from .carlist import car_in

    car = car_in(settings, part)
    if car is not None:
        return f"car:{car['id']}"
    if part == "car" or conf is None:
        return part
    return "chg:" + str(conf.get("power") or conf.get("plug") or conf.get("switch") or part)


def wanted(settings: dict[str, Any], part: str, conf: dict[str, Any] | None = None) -> bool:
    """Is "Full" on for this charger (the car in it, with a list of cars)?"""
    from .carlist import car_in

    car = car_in(settings, part)
    if car is not None:
        return bool(car.get("need_full"))
    if part == "car":
        return bool(settings.get("ev_need_full"))
    return bool((conf or {}).get("need_full"))


def status_states(states: dict[str, Any], plug: str | None, device: list[str] | None = None) -> list[Any]:
    """The charger's status now: its plug sensor, and any status sensor on its device (Easee's "Status")."""
    ents = [plug] if plug else []
    ents += [e for e in device or [] if e != plug and e.startswith("sensor.") and "status" in e.split(".", 1)[1]]
    return [(states.get(e) or {}).get("state") for e in ents]


class FullWatch:
    """Watches each charger for a car that is full, and learns what it took. State in the learning file."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self._idle: dict[str, float] = {}  # part -> when it began taking nothing while wanted
        self._took: dict[str, float] = {}  # part -> the most the session meter showed this plug-in
        self._learned: set[str] = set()  # parts learned this plug-in (full twice: the later, larger one counts)

    @property
    def seen(self) -> dict[str, list[float]]:
        return self.state.setdefault("car_full_kwh", {})

    @property
    def now_full(self) -> dict[str, str]:
        """part -> the key it was learned under, while that car is in and full (kept over a restart)."""
        return self.state.setdefault("car_full_now", {})

    def is_full(self, part: str) -> bool:
        return part in self.now_full

    def typical(self, k: str) -> float | None:
        """The median of the full charges learned (None: fewer than MIN_SEEN)."""
        n = [float(x) for x in self.seen.get(k) or [] if isinstance(x, (int, float))][-KEEP:]
        return round(median(n), 1) if len(n) >= MIN_SEEN else None

    def count(self, k: str) -> int:
        return len(self.seen.get(k) or [])

    def goal(self, k: str, size: float | None) -> float:
        """What a full charge is planned at (kWh from the charger): typical x MARGIN, the default until learned -
        never more than the car's size, when it is given."""
        t = self.typical(k)
        g = t * MARGIN if t is not None else (min(DEFAULT_KWH, size) if size else DEFAULT_KWH) * MARGIN
        return round(min(g, size) if size else g, 2)

    def need(self, part: str, k: str, session_kwh: float | None, size: float | None) -> float:
        """What the car still needs: nothing once seen full (until unplugged), else the goal less this session."""
        if self.is_full(part):
            return 0.0
        return max(0.0, self.goal(k, size) - float(session_kwh or 0.0))

    def see(self, part: str, k: str, plug: bool | None, power_w: float | None, session_kwh: float | None,
            status: list[Any], allowed: bool | None, now: float) -> bool:
        """Every round. allowed: Energy Pilot has it charging now (True), has it stopped (False), or doesn't steer it
        (None - then only the charger's own "done" tells). True when the car is newly seen full."""
        if plug is None:
            return False
        if not plug:
            self._idle.pop(part, None)
            self._took.pop(part, None)
            self._learned.discard(part)
            self.now_full.pop(part, None)
            return False
        took = max(self._took.get(part, 0.0), float(session_kwh or 0.0))
        self._took[part] = took
        w = float(power_w or 0.0)
        if self.is_full(part):
            if w >= AGAIN_W:
                self.now_full.pop(part, None)  # it takes power again: not full after all - planned again
            return False
        full = False
        if allowed is not False and done_status(status):
            full = True
        elif allowed and took >= MIN_LEARN_KWH and (w < IDLE_W or rest_status(status)):
            since = self._idle.setdefault(part, now)
            full = now - since >= IDLE_S
        else:
            self._idle.pop(part, None)
        if not full:
            return False
        self._idle.pop(part, None)
        self.now_full[part] = k
        if took >= MIN_LEARN_KWH and k:
            old = [float(x) for x in self.seen.get(k) or [] if isinstance(x, (int, float))]
            if part in self._learned and old:
                old = old[:-1]  # full again in the same plug-in (it woke and took more): this charge, not a new one
            self.seen[k] = old[-(KEEP - 1):] + [round(took, 1)]
            self._learned.add(part)
        return True

    def view(self, part: str, k: str) -> dict[str, Any]:
        """For the page: "Full · usually about X kWh" (or "still learning")."""
        return {"full_kwh": self.typical(k), "full_n": self.count(k), "full_now": self.is_full(part)}


def allowed(controller: Any, part: str) -> bool | None:
    """Has Energy Pilot this charger charging now? None: it doesn't steer it (shadow), or it follows the sun by its own
    surplus mode - a car taking nothing then can be the sun, not a full battery."""
    if controller is None or not hasattr(controller, "mode") or controller.mode(part) != "control":
        return None
    last = (getattr(controller, "last", None) or {}).get(part) or {}
    if last.get("blocked"):
        return False
    intent = last.get("intent")
    return True if intent == "charge" else None if intent in ("sun", "rest") else False


def watch_all(engine: Any, controller: Any, overview: Any, states: dict[str, Any], f: dict[str, Any],
              ev: dict[str, Any], own_w: float | None, plug1: bool | None, now: float) -> bool:
    """Every round, each charger with "Full" on: True when a car was newly seen full (plan again)."""
    from .chargers import live

    st = overview.settings
    w = engine.full_watch()
    ents = getattr(controller, "entities", None) or {}
    new = False
    if ev and wanted(st, "car"):
        status = status_states(states, overview.role("ev_plug"), ents.get("car"))
        new |= w.see("car", key(st, "car"), plug1, own_w, ev.get("session_kwh"), status, allowed(controller, "car"), now)
    elif "car" in w.now_full and not plug1:
        w.now_full.pop("car", None)
    for i, (c, x) in enumerate(zip(live(st), f.get("cars") or [])):
        part = f"car{i + 2}"
        if not wanted(st, part, c):
            if part in w.now_full and not x.get("plug"):
                w.now_full.pop(part, None)
            continue
        status = status_states(states, c.get("plug"), ents.get(part))
        new |= w.see(part, key(st, part, c), x.get("plug"), x.get("power"), x.get("session_kwh"), status, allowed(controller, part), now)
    return new
