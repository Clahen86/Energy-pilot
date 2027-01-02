"""More than one charger (two KEBA boxes, say) - each car planned on its own, all within the main fuse.

Charger 1 is the one set up as before (its sensors in the same part of Settings, its buttons on the car card); the others
live in settings["chargers"]: sensors, charger power, and the car's own "charge now", "ready at" and "at most" - or,
with the car's battery level picked ("soc"), a target in % ("target", 100 % for the next trip: "trip") and the car's
battery size ("car_kwh").
Each extra charger is a part of its own (car2, car3 …): it starts in shadow and is put in control by itself.
Charger 1 comes first: the sun's surplus and the room under the main fuse go to it, the others are turned down first.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import re

from .detect import NOT_EV_POWER, SMALL_CHARGED
from typing import Any

POWER_WORDS = ("charging_power", "charge_power", "charger_power", "wallbox_power", "ladeeffekt")
PLUG_WORDS = ("plugged", "plug", "cable", "stik")
SESSION_WORDS = ("session_energy", "energy_session", "session")


# What a charger's plug sensor says when a car is in it - a binary sensor ("on") or an enum, like VEVOR's
# "plugged_in", OCPP's "Preparing"/"SuspendedEV" or go-e's "waiting".
# Wallbox says "Ready" with no car in it (and "Locked" when it can't charge); Peblar "no_ev_connected" (#wallbox 0/3).
_UNPLUGGED = ("off", "false", "available", "disconnected", "unplugged", "fault_unplugged", "not_connected", "no_car",
              "idle", "unavailable", "unknown", "none", "", "ready", "locked")


def plug_value(st: dict[str, Any] | None) -> Any:
    """A plug sensor's state as "in"/"out" reads: a cable lock (device class lock - NexBlue's "Cable lock state", #314)
    is "off" when locked, and a locked cable is a car plugged in - turned round so the plug words read it right."""
    st = st or {}
    v = st.get("state")
    if (st.get("attributes") or {}).get("device_class") == "lock" and str(v).lower() in ("on", "off"):
        return "on" if str(v).lower() == "off" else "off"
    return v


# More than any car takes in one charge: a charger's lifetime meter chosen as the session (#314: 655 kWh "this charge")
SESSION_MAX_KWH = 150


def is_plugged(state: Any) -> bool:
    s = str(state or "").strip().lower().replace(" ", "_")
    if s in _UNPLUGGED or "unplug" in s or "disconnect" in s or "not_connected" in s or "not_plug" in s or s.startswith("no_"):
        return False
    if s == "free" or s.endswith("_free") or "_free_" in s or s.startswith("free_"):
        return False  # TOPAC EVE01 (Shelly): "charger_free" / "charger_free_fault" = no car (#195)
    return s in ("on", "true", "1") or any(w in s for w in (
        "plug", "connect", "charg", "wait", "paus", "suspend", "prepar", "finish", "complete", "occupied", "ready", "car"))


def state_plug(attrs: dict[str, Any]) -> bool:
    """A charger's status list (an enum sensor) that tells when a car is in: its options name charging and hold both a
    state with no car and one with a car - TOPAC EVE01's "charger_free" … "charger_charging" (#195)."""
    opts = [str(o) for o in (attrs.get("options") or []) if o is not None]
    return (attrs.get("device_class") == "enum" and any("charg" in o.lower() for o in opts)
            and any(not is_plugged(o) for o in opts) and any(is_plugged(o) for o in opts))


# A charger's status as plain text (OCPP's "Status Connector": Available, Preparing, Charging, SuspendedEV …, #256)
_STATUS_NAME = re.compile(r"status|state", re.I)
_STATUS_WORDS = ("available", "preparing", "charging", "suspendedev", "suspendedevse", "finishing", "faulted", "occupied",
                 "charger_free", "charger_wait", "charger_charging", "plugged", "connected", "disconnected", "waiting",
                 "ev_connected", "ev_disconnected", "waiting_for_ev", "ev_ready_to_charge")  # (the last four: a Zappi)


def text_plug(entity_id: str, st: dict[str, Any] | None) -> bool:
    """A sensor with no unit, named status/state, that shows a charger's status now - usable as the plug."""
    if not entity_id.startswith("sensor.") or not _STATUS_NAME.search(entity_id.split(".", 1)[1]):
        return False
    a = (st or {}).get("attributes") or {}
    if a.get("unit_of_measurement") or a.get("device_class") not in (None, "enum"):
        return False
    v = str((st or {}).get("state") or "").strip().lower().replace(" ", "_")
    return v in _STATUS_WORDS


def extras(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The extra chargers that are set up (with a power or a plug sensor)."""
    return [c for c in (settings.get("chargers") or []) if isinstance(c, dict) and (c.get("power") or c.get("plug"))]


def live(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The extra chargers with the car that is in each laid over (its level, target, ready …; see carlist.py)."""
    from .carlist import merged

    return [merged(settings, f"car{i + 2}", c) for i, c in enumerate(extras(settings))]


def _num(s: dict[str, Any] | None) -> float | None:
    try:
        return float((s or {}).get("state"))
    except (TypeError, ValueError):
        return None


def session(states: dict[str, Any], session_e: str | None, plug_e: str | None, mark: float | None = None) -> float | None:
    """What was charged since the car was plugged in. Many chargers (KEBA, …) keep the last session's number until
    the next one starts charging - a number older than the plug-in belongs to the previous car visit: 0.

    mark: what the meter showed when the car was plugged in (remembered by Energy Pilot, also over a restart - a
    restart gives every sensor a new "last changed", so that alone can't tell). The meter then counts from it: the
    same number is 0, a lower one is a new session that started from 0, a higher one counts on from the mark."""
    if not session_e:
        return None
    s = states.get(session_e) or {}
    v = _num(s)
    unit = str((s.get("attributes") or {}).get("unit_of_measurement") or "").strip().lower()
    if unit and unit not in ("kwh", "wh"):
        return None  # not an energy (a session's minutes): no charged kWh to read from it
    if v is not None and unit == "wh":
        v /= 1000  # a session counted in Wh: kWh here (it read 1000 times too much)
        mark = mark / 1000 if mark is not None else None  # (the plug-in mark is the meter's own number)
    if v is None or not plug_e:
        return v
    p = states.get(plug_e) or {}
    if not is_plugged(plug_value(p)):
        return 0.0 if v > SESSION_MAX_KWH else v  # a lifetime meter, the car out: nothing charged this time
    if mark is not None:
        return round(v - mark, 2) if v >= mark - 0.01 else v
    if v > SESSION_MAX_KWH:
        return None  # a lifetime meter and no mark yet: what this charge took isn't known
    try:
        if datetime.fromisoformat(s["last_changed"]) < datetime.fromisoformat(p["last_changed"]):
            return 0.0
    except (KeyError, ValueError, TypeError):
        pass
    return v


def read(states: dict[str, Any], c: dict[str, Any], marks: dict[str, float] | None = None) -> dict[str, Any]:
    """One extra charger now: power (W), plugged in, charged this session (kWh)."""
    from . import energyrate

    w = _num(states.get(c["power"])) if c.get("power") else None
    if w is not None and energyrate.is_energy(states.get(c["power"])):
        w = energyrate.watts(c["power"], states.get(c["power"]))  # a kWh counter (Monta): power from how fast it rises
    elif w is not None and str(((states.get(c["power"]) or {}).get("attributes") or {}).get("unit_of_measurement") or "").lower() == "kw":
        from .overview import watts_as_kw

        w = w if watts_as_kw(c["power"], w) else w * 1000  # "kW" but in watts (#144)
    # No plug sensor: power tells - but a plain switch (a smart plug) draws nothing while off, so it is taken as plugged in.
    plug = is_plugged(plug_value(states.get(c["plug"]))) if c.get("plug") else bool(c.get("switch")) or (w or 0) > 100
    from .evsoc import num

    return {"name": c.get("name") or "", "power": w, "plug": plug,
            "session_kwh": session(states, c.get("session"), c.get("plug"), (marks or {}).get(c.get("plug") or "")),
            "soc": num(states.get(c["soc"])) if c.get("soc") else None}


def target(c: dict[str, Any]) -> int:
    """The car's target (%): 100 for the next trip, else its everyday one (80 % spares the battery)."""
    from .evsoc import target as _target

    return _target({"ev_trip": c.get("trip"), "ev_target": c.get("target")})


def size_kwh(c: dict[str, Any] | None) -> float | None:
    """The car's battery as the user gave it (None: not given)."""
    try:
        v = float((c or {}).get("car_kwh") or 0)
    except (TypeError, ValueError):
        return None
    return v if 2 <= v <= 220 else None


def _max_kw(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if 0.5 <= f <= 400 else None


def car_max_kw(settings: dict[str, Any], part: str, conf: dict[str, Any] | None = None) -> float | None:
    """The most the car in this charger can take (kW), as the user gave it - a car slower than its charger (#248).
    With a list of cars: the car's own ("max_kw"); else charger 1's car ("ev_car_max_kw") or the extra charger's own
    ("max_kw" in its settings). None: not given - the charger's power (and what the car was seen to take) holds."""
    from .carlist import car_in

    car = car_in(settings, part)
    if car is not None:
        return _max_kw(car.get("max_kw"))
    if part == "car":
        return _max_kw(settings.get("ev_car_max_kw"))
    return _max_kw((conf or {}).get("max_kw"))


def capped(kw: float, settings: dict[str, Any], part: str, conf: dict[str, Any] | None = None) -> float:
    """The charger's power, never above what the car in it can take."""
    m = car_max_kw(settings, part, conf)
    return min(kw, m) if m else kw


def at_most(c: dict[str, Any]) -> float:
    """"At most per charge" for a car that can't tell how full it is: never more than its battery holds
    (an ID.3 of 60 kWh with the slider at 100 waited for 100 kWh and wasn't ready in time, #297)."""
    need = float(c.get("need_kwh") or 20)
    size = size_kwh(c)
    return min(need, size) if size else need


def car_kwh(c: dict[str, Any]) -> float:
    from .evsoc import DEFAULT_KWH

    try:
        v = float(c.get("car_kwh") or 0)
    except (TypeError, ValueError):
        v = 0.0
    return v if 2 <= v <= 220 else DEFAULT_KWH


def need(c: dict[str, Any], now_c: dict[str, Any], full_left: float | None = None, kw: float | None = None) -> float:
    """What this car still needs (kWh from the charger): up to its target when its level is known, else "at most"
    less what this session has given. full_left: "Full" is on - what is left of a full charge (carfull.py)."""
    from .evsoc import need_kwh

    if now_c.get("soc") is not None:
        return need_kwh(now_c["soc"], target(c), car_kwh(c), kw)
    if full_left is not None:
        return max(0.0, float(full_left))
    return max(0.0, at_most(c) - float(now_c.get("session_kwh") or 0))


def ready_at(c: dict[str, Any], now: datetime) -> datetime | None:
    if not c.get("ready"):
        return None
    hh, mm = (int(x) for x in str(c["ready"]).split(":")[:2])
    t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


def _template(obj: str, words: tuple[str, ...]) -> str | None:
    """The name with the role word cut out: keba_p30_charging_power_2 -> keba_p30_|_2 (tells two boxes apart)."""
    for w in words:
        if w in obj:
            return obj.replace(w, "|", 1)
    return None


def find(states: dict[str, Any], main_power: str | None, main_plug: str | None, taken: list[str],
         dismissed: list[str]) -> list[dict[str, Any]]:
    """Chargers in Home Assistant that aren't set up: a charging power sensor with a plug sensor of the same name."""
    plugs = {}
    sessions = {}
    for e, s in states.items():
        obj = e.split(".", 1)[1]
        if e.startswith("binary_sensor.") and (t := _template(obj, PLUG_WORDS)):
            plugs.setdefault(t, e)
        if e.startswith("sensor.") and (t := _template(obj, SESSION_WORDS)):
            sessions.setdefault(t, e)
    out = []
    for e, s in sorted(states.items()):
        if not e.startswith("sensor.") or e in (main_power,) or e in taken or e in dismissed:
            continue
        obj = e.split(".", 1)[1]
        t = _template(obj, POWER_WORDS)
        a = s.get("attributes") or {}
        if t is None or str(a.get("unit_of_measurement") or "").lower() not in ("w", "kw"):
            continue
        if NOT_EV_POWER.search(f"{obj} {a.get('friendly_name') or ''}"):
            continue  # an e-bike's or a mower's charger is no car charger
        plug = plugs.get(t)
        if plug is None or plug == main_plug or plug in taken:
            continue  # a power sensor alone could be anything - a charger has a plug
        out.append({"power": e, "plug": plug, "session": sessions.get(t), "name": a.get("friendly_name") or e})
    return out


# The switch that starts and stops a charger - only what has to do with charging is offered.
CHARGE_WORDS = re.compile(r"charg|evse|wallbox|(^|_)ev(_|$)|lader|ladebox|ladestation|laadpaal|laad|recharge|zappi|easee|"
                          r"keba|wallbox|go_?e|ohme|pod_?point|myenergi|commando|monta|"  # (Monta's "start_stop", #248 reports)
                          r"opladning|ladning|lading|laddning")  # "Emaldo bilopladning", a template switch (#321)
_T = r"(?:^|_)"  # a whole word in entity_id style
NOT_CHARGER = re.compile(r"batter|inverter|discharg|grid_charg|ac_charg|force_charg|export|solar|backup|child|display|"
                         r"bornesikring|bornelas|barnlas|barnesikring|kinderslot|kindersicherung|securite_enfant|"
                         r"buzzer|firmware|restart|reboot|identify|sentry|climate|heater|defrost|steering|precondition|"
                         r"charge_port|cable_lock|" + _T + r"(sell|eco|lock|led|leds|light|lights|lys|screen|sound|beep|"
                         r"update|ota|sleep|seat|seats|valet|window|windows|door|doors|trunk|frunk)(?:_|$)|" + SMALL_CHARGED)
CHARGER_MODEL = re.compile(r"charg|evse|wallbox|lader|laad|borne de|zappi|easee|keba|go-e|ohme|pod point|monta", re.I)


def current_options(registry: list[dict[str, Any]], states: dict[str, Any], charger_devs: set[str],
                    skip_devices: set[str]) -> list[dict[str, Any]]:
    """What can set a charger's current (Settings → Car → Current, #233): every number and list (select) on a
    charger's own device first, then numbers in amperes or named for current - never the inverter's or the battery's."""
    out = []
    for e in registry:
        eid = e["entity_id"]
        if not re.match(r"(number|select)\.", eid) or e.get("disabled_by") or eid not in states or e.get("platform") == "energy_pilot":
            continue
        dev = e.get("device_id") or ""
        if dev and dev in skip_devices:
            continue
        a = states[eid].get("attributes") or {}
        name = str(a.get("friendly_name") or eid)
        amps = str(a.get("unit_of_measurement") or "").strip().upper() == "A"
        named = re.search(r"current|ampere|amp|courant|strom", eid + " " + name.lower())
        if dev and dev in charger_devs:
            why = "charger"
        elif eid.startswith("number.") and (amps or named):
            why = "amps"
        elif eid.startswith("select.") and named:
            why = "amps"
        else:
            continue
        out.append({"entity_id": eid, "name": name, "device": dev, "why": why})
    return sorted(out, key=lambda r: (r["why"] != "charger", r["name"].lower()))


def phase_options(registry: list[dict[str, Any]], states: dict[str, Any], charger_devs: set[str]) -> list[dict[str, Any]]:
    """What can set a charger to 1 or 3 phases (Settings → Car → 1 or 3 phases, #233): a list with an option for each, or
    a "force 1 phase" switch - only those Energy Pilot can read back. The charger's own first."""
    from .adapters import phase_control

    regs = {e["entity_id"]: e for e in registry if not e.get("disabled_by") and e.get("platform") != "energy_pilot"}
    out = []
    for eid, st in states.items():  # (a YAML package's entity without a unique id is in no registry)
        if not eid.startswith(("select.", "input_select.", "switch.")):
            continue
        r = regs.get(eid) or {}
        name = str((st.get("attributes") or {}).get("friendly_name") or eid)
        own = bool(r.get("device_id")) and r["device_id"] in charger_devs
        if not re.search(r"phas|fase|faz", f"{eid} {name}", re.I) or not phase_control([eid], states, picked=True):
            continue
        out.append({"entity_id": eid, "name": name, "device": r.get("device_id") or "", "why": "charger" if own else "phase"})
    return sorted(out, key=lambda x: (x["why"] != "charger", x["name"].lower()))


def switch_options(registry: list[dict[str, Any]], devices: dict[str, dict[str, Any]], states: dict[str, Any],
                   anchors: list[str], skip_devices: set[str]) -> list[dict[str, Any]]:
    """Switches that can start and stop a charger: on a charger's own device, on the device that measures a
    charger's power (a Shelly, a smart plug), or named for charging - never the inverter's or the battery's."""
    by_id = {e["entity_id"]: e for e in registry}
    anchor_devs = {by_id[a]["device_id"] for a in anchors if a and (by_id.get(a) or {}).get("device_id")}
    current_devs = {e.get("device_id") for e in registry if e.get("device_id")
                    and re.match(r"(number|select)\..*(current|ampere|amp|courant|strom)", e["entity_id"])}
    out = []
    for e in registry:
        eid = e["entity_id"]
        if not eid.startswith("switch.") or e.get("disabled_by") or eid not in states:
            continue
        dev = e.get("device_id") or ""
        if dev and dev in skip_devices:
            continue
        if e.get("platform") == "energy_pilot":
            continue  # Energy Pilot's own "Charge now" - it would switch itself (#348)
        name = str((states[eid].get("attributes") or {}).get("friendly_name") or eid)
        text = (eid.split(".", 1)[1] + " " + name.lower().replace(" ", "_"))
        d = devices.get(dev) or {}
        # the device's own name left out of the check: a charger called "Ratio Solar Mid" isn't solar (report 370)
        bare = text
        for n in sorted({re.sub(r"\W+", "_", str(d.get(k) or "").lower()).strip("_") for k in ("name", "name_by_user")} - {""}, key=len, reverse=True):
            bare = bare.replace(n, "")
        if NOT_CHARGER.search(bare):
            continue
        model = " ".join(str(d.get(k) or "") for k in ("manufacturer", "model", "name", "name_by_user"))
        if dev in anchor_devs:
            why = "measures"
        elif CHARGE_WORDS.search(text):
            why = "name"
        elif dev and CHARGER_MODEL.search(model) and dev in current_devs:
            why = "charger"
        else:
            continue
        out.append({"entity_id": eid, "name": name, "device": dev, "why": why})
    order = {"measures": 0, "charger": 1, "name": 2}
    return sorted(out, key=lambda r: (order[r["why"]], r["name"].lower()))
