"""More cars than chargers: the cars are a list of their own (settings["cars"]), and each charger knows which car is in it.

A car: {"id", "name", "soc" (its battery level, from the car's integration), "plug" (the car's own "plugged in"
sensor), "car_kwh", "target", "trip", "ready", "need_kwh", "need_full" (charge until full, carfull.py)}. A car without Home Assistant has only a name and a size,
and charges "at most" kWh.

Which car is in a charger ("car" = charger 1, "car2", "car3" …), settings["car_in"]:
- picked by hand: it stays for that charge (settings["car_in_manual"]) and is forgotten when the car is unplugged;
- else the car whose own plug sensor says it is plugged in - a car whose binary sensor says it isn't, isn't;
- else the one car whose own battery level has started to rise since it was plugged in (its app says it charges) -
  two cars that charge alike are told apart this way, as long as each has its level in Home Assistant;
- else, when it can't tell, by what the car takes: each car's steady charging power is learned from charges where
  the car was sure (picked by hand or told by its own sensor). A car in the charger for a few minutes is taken for
  the car whose power matches - only when every car it could be has 3 charges behind it and they lie clearly apart
  (3.7 kW against 11 kW, say);
- else the same car as last time (else the first car that can be in it).

A guest (#352): a car not on the list ("guest"). Picked by hand ("Gæst" in the picker), or found by itself when every
car on the list has a signal of its own (its plug sensor, its location) and each one surely is elsewhere - its plug
sensor off, or away from home, or surely in another charger. A car without such a signal could be the one: then the
charger takes a car of the list as before. A guest has no known level: it charges the charger's own "at most" (else
until the car is full), at the charger's own ready time, and is counted as "Gæst". Unplugged, it is forgotten.

With a car in it, the charger takes the car's level, target, trip, ready time and "at most"; without the list
nothing changes (the charger's own settings, as before).
"""

from __future__ import annotations

from statistics import median
from typing import Any
import time
import uuid

CAR_FIELDS = ("soc", "car_kwh", "target", "trip", "ready", "need_kwh", "need_full")
MIN_W = 1000  # charging (below: waiting, or the last trickle)
MIN_SESSIONS = 3  # charges a car needs behind it before its power tells it apart
MATCH = 0.15  # the power now within 15 % of the car's
APART = 0.30  # and every other car it could be at least 30 % away


def cars(settings: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in (settings.get("cars") or []) if isinstance(c, dict) and c.get("id")]


def new_id() -> str:
    return uuid.uuid4().hex[:8]


GUEST = "guest"
GUEST_NAME = "Gæst"  # the name it is counted under (uselog: "car_month.by"); the panel shows it in its own language


def is_guest(car: dict[str, Any] | None) -> bool:
    return bool(car) and car.get("id") == GUEST


def _charger_conf(settings: dict[str, Any], part: str) -> dict[str, Any]:
    """An extra charger's own settings (car2 = the first extra), {} if it isn't there."""
    from .chargers import extras

    try:
        return extras(settings)[int(part[3:]) - 2]
    except (ValueError, IndexError):
        return {}


def guest(settings: dict[str, Any], part: str) -> dict[str, Any]:
    """The guest car in this charger: no level, no size - the charger's own "at most" and ready time (else until it is
    full)."""
    if part == "car":
        cap = settings.get("ev_need_kwh")
        has_cap = cap is not None or bool((settings.get("roles") or {}).get("ev_cap"))
        ready, full = settings.get("ev_ready_own") or settings.get("ev_ready"), settings.get("ev_need_full")
    else:
        conf = _charger_conf(settings, part)
        cap, ready, full = conf.get("need_kwh"), conf.get("ready"), conf.get("need_full")
        has_cap = cap is not None
    return {"id": GUEST, "name": GUEST_NAME, "guest": True, "soc": None, "plug": None, "car_kwh": None, "target": None,
            "trip": False, "ready": ready or None, "need_kwh": cap, "need_full": bool(full) or not has_cap}


def car_in(settings: dict[str, Any], part: str) -> dict[str, Any] | None:
    """The car in this charger (None without a list of cars)."""
    lst = cars(settings)
    if not lst:
        return None
    cid = (settings.get("car_in") or {}).get(part)
    if cid == GUEST:
        return guest(settings, part)
    return next((c for c in lst if c["id"] == cid), None) or lst[0]


def merged(settings: dict[str, Any], part: str, conf: dict[str, Any]) -> dict[str, Any]:
    """An extra charger's settings with the car in it laid over: its level sensor, size, target, trip, ready, at most."""
    car = car_in(settings, part)
    if car is None:
        return conf
    if is_guest(car):  # the charger's own ready time and "at most", but no level or size of a car on the list
        return {**conf, "soc": None, "car_kwh": None, "target": None, "trip": False, "need_full": car["need_full"],
                "car_id": GUEST, "car_name": GUEST_NAME}
    return {**conf, **{k: car.get(k) for k in CAR_FIELDS}, "car_id": car["id"], "car_name": car.get("name") or ""}


def _plugged(state: dict[str, Any] | None, entity: str) -> bool | None:
    """The car's own sensor: True plugged in, False surely not (a binary sensor that is off), None can't tell."""
    from .chargers import is_plugged

    from .chargers import plug_value

    s = str(plug_value(state) or "").strip().lower()
    if s in ("", "unknown", "unavailable", "none"):
        return None
    if is_plugged(s):
        return True
    return False if entity.startswith("binary_sensor.") else None


def car_kw(car: dict[str, Any]) -> float | None:
    """The car's steady charging power (kW), once it has MIN_SESSIONS charges behind it."""
    seen = [float(x) for x in car.get("kw_seen") or [] if isinstance(x, (int, float))]
    return round(median(seen), 1) if len(seen) >= MIN_SESSIONS else None


def by_power(lst: list[dict[str, Any]], ids: list[str], kw: float | None) -> str | None:
    """The one car (of ids) whose learned power matches kw - None unless it is clear."""
    if kw is None or not ids:
        return None
    learned = {i: car_kw(next(c for c in lst if c["id"] == i)) for i in ids}
    if any(v is None for v in learned.values()):
        return None  # a car it could be that hasn't been learned: no telling it out
    rel = sorted(((abs(kw - v) / v, i) for i, v in learned.items()))
    if rel[0][0] > MATCH or (len(rel) > 1 and rel[1][0] < APART):
        return None
    return rel[0][1]


class PowerWatch:
    """What each charger's car takes this charge (a sample each round while it charges): the power now for the
    guess, and the steady power when the car leaves - learned for the car only when it was sure which car it was."""

    def __init__(self) -> None:
        self.samples: dict[str, list[float]] = {}
        self.kwh: dict[str, float] = {}  # what the charger has given this charge (kWh), from its power over time
        self._t: dict[str, float] = {}

    def see(self, plugged: dict[str, bool], watts: dict[str, float | None]) -> dict[str, float]:
        """One round. Returns the steady kW of the charges that just ended (at least 10 samples)."""
        done = {}
        now = time.monotonic()
        for part, plug in plugged.items():
            if plug:
                w = watts.get(part)
                last = self._t.get(part)
                if w is not None and last is not None and w > 0:
                    self.kwh[part] = self.kwh.get(part, 0.0) + w / 1000 * min(now - last, 600) / 3600
                self._t[part] = now
                if w is not None and w >= MIN_W:
                    self.samples.setdefault(part, []).append(w / 1000)
                continue
            self.kwh.pop(part, None)
            self._t.pop(part, None)
            if part in self.samples:
                s = sorted(self.samples.pop(part))
                if len(s) >= 10:
                    done[part] = round(s[int(0.9 * (len(s) - 1))], 2)  # the steady power, not the taper near full
        return done

    def now_kw(self, part: str) -> float | None:
        """The power this charge, after a few minutes of charging (the last samples' middle)."""
        s = self.samples.get(part) or []
        return round(median(s[-6:]), 2) if len(s) >= 4 else None


def learn(settings: dict[str, Any], done: dict[str, float]) -> dict[str, Any] | None:
    """Charges that ended: their power is kept for the car - only when it was sure which car it was."""
    sure = {**(settings.get("car_in_sure") or {}), **(settings.get("car_in_manual") or {})}
    lst = list(settings.get("cars") or [])
    changed = False
    for part, kw in done.items():
        car = car_in(settings, part)
        if car is None or is_guest(car) or not sure.get(part) or not 1 <= kw <= 50:
            continue
        lst = [{**c, "kw_seen": ([*(c.get("kw_seen") or []), kw])[-6:]} if c.get("id") == car["id"] else c for c in lst]
        changed = True
    return {"cars": lst} if changed else None


RISE_PCT = 1.0  # a car's level this much above where it was at the plug-in: that car is charging
BEFORE_S = 1800  # a car whose level rose in the half hour before the plug-in charges somewhere else (at work)
_SEEN: dict[str, list[tuple[float, float]]] = {}  # car id -> its last levels (time, %), kept while running


def _remember(states: dict[str, Any], lst: list[dict[str, Any]], now: float) -> None:
    for c in lst:
        v = _soc(states, c)
        if v is None:
            continue
        seen = _SEEN.setdefault(c["id"], [])
        if not seen or seen[-1][1] != v:
            seen.append((now, v))
        del seen[:-20]


def _rising_before(car_id: str, now: float) -> bool:
    """Its level went up in the half hour before now: it was charging already - not in this charger."""
    recent = [v for t, v in _SEEN.get(car_id, []) if now - t <= BEFORE_S]
    return len(recent) >= 2 and recent[-1] - recent[0] >= RISE_PCT


def _soc(states: dict[str, Any], car: dict[str, Any]) -> float | None:
    try:
        return float((states.get(car.get("soc") or "") or {}).get("state"))
    except (TypeError, ValueError):
        return None


def assign(settings: dict[str, Any], states: dict[str, Any], plugged: dict[str, bool],
           kw_now: dict[str, float | None] | None = None, kwh_now: dict[str, float] | None = None,
           at: float | None = None, home: dict[str, bool | None] | None = None) -> dict[str, Any] | None:
    """Which car is in each charger now (plugged: charger part -> a car in it; kw_now: what it takes this charge;
    home: car id -> at home (True), away (False) or not known (None), from the car's own location). The settings to
    save, or None."""
    lst = cars(settings)
    if not lst:
        return None
    was, manual = dict(settings.get("car_in") or {}), dict(settings.get("car_in_manual") or {})
    was_sure = dict(settings.get("car_in_sure") or {})
    was_unsure = dict(settings.get("car_in_unsure") or {})
    now, man, sure_of, unsure = dict(was), dict(manual), dict(was_sure), dict(was_unsure)
    at = time.time() if at is None else at
    was_soc0 = {p: dict(v) for p, v in (settings.get("car_soc0") or {}).items()}
    soc0 = {p: dict(v) for p, v in was_soc0.items()}
    say = {c["id"]: _plugged(states.get(c["plug"]), c["plug"]) if c.get("plug") else None for c in lst}
    home = home or {}
    taken: set[str] = set()
    taken_sure: set[str] = set()  # cars surely in another charger (picked by hand, or told by their own sensor)
    for part in sorted(plugged, key=lambda p: (not man.get(p), p)):  # hand-picked first: their car is taken
        if not plugged[part]:
            man.pop(part, None)  # unplugged: the next car is found again
            sure_of.pop(part, None)
            unsure.pop(part, None)
            soc0.pop(part, None)
            if now.get(part) == GUEST:
                now.pop(part)  # a guest is forgotten: the next car is found again (#352)
            continue
        if man.get(part) and now.get(part) == GUEST:
            unsure.pop(part, None)
            continue  # a guest picked by hand: until it is unplugged
        if part not in soc0 and not man.get(part):  # every car's level at the plug-in: the one that rises charges here
            if levels := {c["id"]: v for c in lst if (v := _soc(states, c)) is not None}:
                # (a car already charging somewhere else is left out: "x" marks it)
                soc0[part] = {cid: ("x" if _rising_before(cid, at) else v) for cid, v in levels.items()}
        if man.get(part) and now.get(part):
            taken.add(now[part])
            taken_sure.add(now[part])
            unsure.pop(part, None)
            continue
        sure = [c["id"] for c in lst if say[c["id"]] is True and c["id"] not in taken]

        def elsewhere(c: dict[str, Any]) -> bool | None:
            """Surely not in this charger (True), could be (False) - None: the car has no signal of its own."""
            if not c.get("plug") and home.get(c["id"]) is None and c["id"] not in taken_sure:
                return None
            return say[c["id"]] is False or home.get(c["id"]) is False or c["id"] in taken_sure

        if not sure and all(elsewhere(c) for c in lst):  # every car on the list is somewhere else: a guest (#352)
            now[part] = GUEST
            sure_of.pop(part, None)
            unsure.pop(part, None)
            continue
        maybe = [c["id"] for c in lst if say[c["id"]] is not False and c["id"] not in taken]
        cand = [c for c in (sure or maybe)]
        given = (kwh_now or {}).get(part)

        def risen(cid: str) -> bool:
            start = soc0.get(part, {}).get(cid)
            car = next(c for c in lst if c["id"] == cid)
            v = _soc(states, car)
            if not isinstance(start, (int, float)) or v is None or v - start < RISE_PCT:
                return False
            if given is None:
                return True
            # no more than the charger gave (with room for losses and a late reading): more came from somewhere else
            return given >= 0.3 and (v - start) / 100 * float(car.get("car_kwh") or 60) <= given * 1.3 + 1.5

        rose = [cid for cid in cand if risen(cid)]
        if len(sure) == 1:
            pick = sure[0]
            sure_of[part] = True  # told by the car itself: its power may be learned
        elif len(rose) == 1 and len(cand) > 1:
            pick = rose[0]
            sure_of[part] = True  # its own level rose since the plug-in: that car charges here
            unsure.pop(part, None)
        else:
            sure_of.pop(part, None)
            pick = by_power(lst, sure or maybe, (kw_now or {}).get(part))
            if pick is None:
                pick = now.get(part) if now.get(part) in (sure or maybe) else (sure or maybe or [None])[0]
                cand = sure or maybe
                if len(cand) > 1 and any(c.get("plug") for c in lst if c["id"] in cand):
                    unsure[part] = True  # the cars' own sensors can't tell (asleep, #119): the card asks which one
            else:
                unsure.pop(part, None)
        if len(sure) == 1:
            unsure.pop(part, None)
        if pick:
            now[part] = pick
            taken.add(pick)
            if sure_of.get(part):
                taken_sure.add(pick)
    ids = {c["id"] for c in lst} | {GUEST}
    now = {p: c for p, c in now.items() if c in ids}
    _remember(states, lst, at)  # after the plug-in snapshot: a car's rise before it is told apart from one after
    soc0 = {p: v for p, v in soc0.items() if plugged.get(p)}
    if now == was and man == manual and sure_of == was_sure and unsure == was_unsure and soc0 == was_soc0:
        return None
    return {"car_in": now, "car_in_manual": man, "car_in_sure": sure_of, "car_in_unsure": unsure, "car_soc0": soc0}


def pick(settings: dict[str, Any], part: str, car_id: str) -> dict[str, Any]:
    """A car picked by hand for a charger: it stays for this charge - and leaves any other charger it was "in" (a
    guest can be in more than one: each charger its own guest)."""
    now = {p: c for p, c in (settings.get("car_in") or {}).items() if c != car_id or car_id == GUEST}
    now[part] = car_id
    return {"car_in": now, "car_in_manual": {**(settings.get("car_in_manual") or {}), part: True}}


def homes(settings: dict[str, Any], reg: dict[str, dict[str, Any]], states: dict[str, Any]) -> dict[str, bool | None]:
    """Each car on the list: at home, away or not known - from its own location (carhome.py)."""
    from . import carhome

    return {c["id"]: carhome.is_home(c.get("home") or carhome.find(c.get("soc"), reg, states), states) for c in cars(settings)}


def update_car(settings: dict[str, Any], car_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    return {"cars": [{**c, **fields} if c.get("id") == car_id else c for c in settings.get("cars") or []]}


def view(settings: dict[str, Any], part: str) -> dict[str, Any] | None:
    """For the card and the companion: the car in this charger, whether it was picked by hand, and the choices."""
    car = car_in(settings, part)
    if car is None:
        return None
    return {"id": car["id"], "name": car.get("name") or "", "guest": is_guest(car),
            "manual": bool((settings.get("car_in_manual") or {}).get(part)),
            "unsure": bool((settings.get("car_in_unsure") or {}).get(part)) and not (settings.get("car_in_manual") or {}).get(part),
            "choices": [{"id": c["id"], "name": c.get("name") or ""} for c in cars(settings)]}


REFRESH_AFTER_S = (300, 900)  # after the plug-in, ask the cars' integrations for a fresh level (never wakes a car)


async def refresh_levels(ha: Any, settings: dict[str, Any], plugged: dict[str, bool], holder: Any,
                         now: float | None = None) -> list[str]:
    """While it isn't sure which car is in a charger, ask Home Assistant to update the cars' levels 5 and 15 minutes
    after the plug-in - many car integrations then fetch the newest value from the car's cloud at once, instead of at
    their next poll up to an hour later. homeassistant.update_entity only reads; it never wakes a car. The entities
    asked for, or []."""
    now = time.time() if now is None else now
    lst = cars(settings)
    due: dict[str, list[float]] = holder.__dict__.setdefault("_car_refresh", {})
    asked: list[str] = []
    if len(lst) < 2:
        return asked
    sure = {**(settings.get("car_in_sure") or {}), **(settings.get("car_in_manual") or {})}
    for part, plug in plugged.items():
        if not plug:
            due.pop(part, None)
            continue
        if part not in due:
            due[part] = [now + s for s in REFRESH_AFTER_S]
            continue
        if sure.get(part) or not due[part] or now < due[part][0] or (settings.get("car_in") or {}).get(part) == GUEST:
            continue
        due[part].pop(0)
        ids = sorted({c["soc"] for c in lst if c.get("soc")})
        if ids:
            try:
                await ha.call_service("homeassistant", "update_entity", {"entity_id": ids})
                asked = ids
            except Exception:  # noqa: BLE001 - an integration that can't be asked: its next poll then
                pass
    return asked
