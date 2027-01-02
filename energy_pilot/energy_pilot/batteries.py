"""More than one home battery (a SolarEdge/BYD and a Victron, say).

The plan sees them as one battery - the capacities and powers added up, the level weighted by size. That keeps the
plan fast and is close to right; how the work is shared between them is the controller's job (shadow only for now).
Battery 1 is the one set up as before (its sensors in the same part of Settings); the others live in settings["batteries"].
"""

from __future__ import annotations

import logging
import re
from typing import Any

_LOGGER = logging.getLogger(__name__)

SOC_WORDS = ("state_of_charge", "state_of_energy", "battery_soc", "_soc", "battery_level")
NOT_A_HOME_BATTERY = ("phone", "iphone", "pixel", "ipad", "tablet", "watch", "laptop", "macbook", "car_", "_car", "tesla_model",
                      "vehicle", "ev_", "remote", "button", "sensor_battery", "mower", "vacuum", "roborock", "12v", "12_v",
                      # settings, not a level: "Home Minimum State of Charge", reserve, target, limits
                      "minimum", "maximum", "_min_", "_max_", "min_soc", "max_soc", "reserve", "target", "limit", "setpoint",
                      "cutoff", "cut_off", "backup", "discharge_depth", "end_of_discharge")


def extras(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The extra batteries that are set up (with at least a level sensor) - not one only watched."""
    return [b for b in (settings.get("batteries") or []) if isinstance(b, dict) and b.get("soc") and not b.get("watch")]


def watched(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Batteries another system steers (a Homevolt run by Tibber, #119): shown, never planned nor controlled."""
    return [b for b in (settings.get("batteries") or []) if isinstance(b, dict) and b.get("watch")
            and (b.get("soc") or b.get("power") or (b.get("power_in") and b.get("power_out")))]


def main_kw(settings: dict[str, Any], top: float | None = None,
            own: tuple[float | None, float | None] | None = None) -> tuple[float, float]:
    """(charge, discharge) kW of the main battery: as set, else what the inverter says it can (top, a Kostal's "Battery
    Max Control Power"), else the inverter's own charge/discharge limits as the owner had them (own - a Sungrow's
    10600 W, #263), else 3. Never above top - the inverter clamps to it anyway, and a value typed in watts
    (11599.9 "kW") is caught that way too."""
    own_c, own_d = own or (None, None)
    try:
        charge = float(settings.get("battery_charge_kw") or top or own_c or own_d or 3)
        discharge = float(settings.get("battery_discharge_kw") or settings.get("battery_charge_kw") or top
                          or own_d or own_c or 3)
    except (TypeError, ValueError):
        charge = discharge = float(top or 3)
    if top:
        charge, discharge = min(charge, top), min(discharge, top)
    return charge, discharge


def _num(s: dict[str, Any] | None) -> float | None:
    try:
        return float((s or {}).get("state"))
    except (TypeError, ValueError):
        return None


def _watts(s: dict[str, Any] | None) -> float | None:
    v = _num(s)
    if v is None:
        return None
    unit = str(((s or {}).get("attributes") or {}).get("unit_of_measurement") or "").lower()
    return v * 1000 if unit == "kw" else v


def read(states: dict[str, Any], b: dict[str, Any], found: int | None = None) -> dict[str, Any]:
    """One extra battery now: level (%), power (W, + = charging) and size. Its direction as chosen, else as found."""
    w = _watts(states.get(b["power"])) if b.get("power") else None
    sign = b.get("sign") if b.get("sign") in (1, -1) else found
    if w is not None and sign == -1:
        w = -w
    if not b.get("power") and (pair := power_pair(b)):
        # No power of its own, but a charge and a discharge sensor, both 0 or more (a Growatt SPH through SolaX
        # Modbus, #442): charge less discharge - never turned, the names say which way
        c, d = (_watts(states.get(x)) for x in pair)
        w = None if c is None and d is None else (c or 0.0) - (d or 0.0)
    return {"name": b.get("name") or "", "soc": _num(states.get(b.get("soc") or "")), "power": w, "kwh": float(b.get("kwh") or 10)}


def power_pair(b: dict[str, Any]) -> tuple[str, str] | None:
    """(charge, discharge) when an extra battery's power is two sensors that each show one way only (#442)."""
    i, o = b.get("power_in"), b.get("power_out")
    return (i, o) if isinstance(i, str) and i and isinstance(o, str) and o and i != o else None


# A battery power that shows one way only: "..._battery_charge_power" / "..._battery_discharge_power"
ONE_WAY = re.compile(r"(?:battery|bat)_(dis)?(charg(?:e|ing))_power$")

CONTROL_DOMAINS = ("select", "number", "switch", "button", "time")


def _kids(devs: dict[str, Any], dev: str) -> set[str]:
    return {k for k, i in devs.items() if (i or {}).get("via_device_id") == dev}


def control_near(devs: dict[str, Any], entities: list[dict[str, Any]], dev: str | None, pick: str | None = None,
                 main_devs: set[str] | frozenset[str] = frozenset()) -> set[str]:
    """The devices whose controls belong to an extra battery (#428, #442).

    Picked by the owner: that device and the devices under it. Else the device of its level sensor and the devices
    under it - and, when that device hangs under a parent of its own (SolaX Modbus puts an SPH's VPP controls on a device
    "connected via" the inverter, #442), the parent and its other devices too. Never a parent shared by more than one
    inverter (a hub, a cloud account): one where battery 1 sits, or another device under it has a battery level of its
    own, or more than one device under it has both controls and power sensors - another inverter's controls were taken
    for this one before (#428)."""
    if pick and pick in devs:
        return {pick} | _kids(devs, pick)
    if not dev:
        return set()
    near = {dev} | _kids(devs, dev)
    parent = (devs.get(dev) or {}).get("via_device_id")
    if not parent or parent not in devs or parent == dev:
        return near
    family = {parent} | _kids(devs, parent)
    if family & set(main_devs):
        return near  # battery 1's inverter (or one under the same hub)
    soc_on, ctl_on, pow_on = set(), set(), set()
    for e in entities:
        d, eid = e.get("device_id"), str(e.get("entity_id") or "")
        if d not in family or e.get("disabled_by"):
            continue
        dom, obj = eid.split(".", 1) if "." in eid else (eid, "")
        if dom == "sensor" and any(w in obj for w in SOC_WORDS) and not any(w in obj for w in NOT_A_HOME_BATTERY):
            soc_on.add(d)
        elif dom == "sensor" and "power" in obj:
            pow_on.add(d)
        elif dom in CONTROL_DOMAINS:
            ctl_on.add(d)
    others = family - {dev, parent}
    if others & soc_on:
        return near  # another battery under the same parent
    if len([d for d in family - {parent} if d in ctl_on and d in pow_on]) > 1:
        return near  # more than one inverter of its own under it
    return near | family


def _entries(devs: dict[str, Any], d: str) -> set[str]:
    x = devs.get(d) or {}
    one = x.get("config_entry_id")  # (Home Assistant 2026.8+: one config entry per device)
    return {one} if one else {e for e in (x.get("config_entries") or []) if e}


def _serial(devs: dict[str, Any], d: str) -> str:
    return str((devs.get(d) or {}).get("serial_number") or "").strip()


def inverter_of(devs: dict[str, Any], d: str) -> str:
    """The inverter a device belongs to (#444): integrations split one inverter into sub-devices - Growatt Modbus has
    "Growatt Battery" and "Growatt Grid" under "Growatt". Up the via_device chain while the parent is in the same
    config entry and the child has no serial number of its own (a second inverter in a cascade has one)."""
    k, seen = d, {d}
    while True:
        p = (devs.get(k) or {}).get("via_device_id")
        if not p or p in seen or p not in devs or not (_entries(devs, k) & _entries(devs, p)):
            return k
        if _serial(devs, k) and _serial(devs, k) != _serial(devs, p):
            return k
        seen.add(p)
        k = p


def inverters(devs: dict[str, Any], ids: Any) -> dict[str, str]:
    """device -> the inverter it belongs to (see inverter_of). Devices of one config entry where exactly one has a
    serial number are one inverter too (sub-devices without via_device) - with a serial each, or none at all, they
    stay apart (a cloud account with two inverters; two Modbus slaves on one link)."""
    key = {d: inverter_of(devs, d) for d in ids}
    by_entry: dict[str, set[str]] = {}
    for k in set(key.values()):
        es = _entries(devs, k)
        if len(es) == 1:
            by_entry.setdefault(next(iter(es)), set()).add(k)
    for ks in by_entry.values():
        if len(ks) > 1 and sum(1 for k in ks if _serial(devs, k)) == 1:
            main = next(k for k in sorted(ks) if _serial(devs, k))  # the one with the serial
            key = {d: (main if k in ks else k) for d, k in key.items()}
    return key


def control_devices(devs: dict[str, Any], entities: list[dict[str, Any]], platform: str | None,
                    near: set[str]) -> list[dict[str, Any]]:
    """The devices an extra battery's controls can be taken from (Settings → its inverter): those with controls of
    its own integration, and the ones found for it - the owner picks one when the right one wasn't found (#442)."""
    n: dict[str, int] = {}
    for e in entities:
        d, eid = e.get("device_id"), str(e.get("entity_id") or "")
        if not d or e.get("disabled_by") or eid.split(".")[0] not in CONTROL_DOMAINS:
            continue
        if d in near or (platform and e.get("platform") == platform):
            n[d] = n.get(d, 0) + 1
    name = lambda d: (devs.get(d) or {}).get("name_by_user") or (devs.get(d) or {}).get("name") or d  # noqa: E731
    return [{"id": d, "name": name(d), "n": c, "found": d in near} for d, c in sorted(n.items(), key=lambda kv: (name(kv[0]).lower(), kv[0]))]


def watch_sign(votes: dict[str, Any], prev: dict[str, Any], key: str, raw_w: float | None, soc: float | None) -> None:
    """Is positive power charging or discharging for this battery? Seen from its own level going up or down while it
    runs one way (votes kept per power sensor; prev: where the level was when the run started, in memory)."""
    if raw_w is None or soc is None or not key:
        return
    v = votes.setdefault(key, {"same": 0, "opposite": 0})
    if abs(raw_w) < 200:
        prev.pop(key, None)  # idle: start over
        return
    p = prev.get(key)
    if p is None or (p[0] > 0) != (raw_w > 0):
        prev[key] = (raw_w, soc)  # a new run in one direction: remember where the level started
        return
    d = soc - p[1]
    if abs(d) >= 1:  # the level moved a whole percent during the run
        v["same" if (d > 0) == (raw_w > 0) else "opposite"] += 1
        prev[key] = (raw_w, soc)


def sign_found(v: dict[str, Any] | None) -> int | None:
    """+1 / -1 once the votes are clear (at least 3, and three times the other way), else None."""
    same, opp = (v or {}).get("same", 0), (v or {}).get("opposite", 0)
    if opp >= 3 and opp > 3 * same:
        return -1
    if same >= 3 and same > 3 * opp:
        return 1
    return None


def combine(main: dict[str, Any], others: list[dict[str, Any]]) -> tuple[float | None, float | None]:
    """The level weighted by size, the powers added up. A battery that can't be read leaves the level unknown."""
    all_ = [main] + others
    if any(x["soc"] is None for x in all_):
        soc = None
    else:
        total = sum(x["kwh"] for x in all_)
        soc = round(sum(x["soc"] * x["kwh"] for x in all_) / total, 1) if total else None
    ws = [x["power"] for x in all_ if x["power"] is not None]
    return soc, (sum(ws) if ws else None)


SOC_GRACE_S = 600  # a battery's level not read for up to this long: its last level stands in for the plan (#119)


def hold_levels(seen: dict[str, Any], keys: list[str], packs: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    """The packs for combine(): one whose level can't be read for a moment gets its last level, up to SOC_GRACE_S old -
    a Modbus link dropping for a minute left the whole plan without a level (#119). seen: key -> (level, time), kept
    in memory and updated here. The packs given are never changed."""
    out = []
    for k, p in zip(keys, packs):
        if p.get("soc") is not None:
            seen[k] = (p["soc"], now)
            out.append(p)
            continue
        last = seen.get(k)
        if last is not None and now - last[1] <= SOC_GRACE_S:
            out.append({**p, "soc": last[0]})
        else:
            seen.pop(k, None)
            out.append(p)
    return out


# ---------- impossible readings: a level that jumps further than the battery can move, a power no battery has ----------
# A Modbus link coming back can give an all-zero read (a level of 0 %), a local API a power of billions of watts. Fed
# to the plan, a false 0 % is an empty battery to fill from the grid. Such a reading is set aside: the last good one
# stands in for a while (as for a level that can't be read, SOC_GRACE_S), then the battery is unknown.
JUMP_MARGIN = 5.0  # points a level may move beyond what the battery's power allows (a BMS's steps, rounding)
POWER_TIMES = 3.0  # a power above this many times the battery's rating is a fault, not a reading …
POWER_FLOOR_W = 30000.0  # … never below 30 kW (a rating set too low must not throw away a real discharge)
POWER_GRACE_S = 120  # a rejected power: the last good one for up to 2 minutes


def soc_allowed(kwh: float, max_kw: float, elapsed_s: float) -> float:
    """The most a level can move in elapsed_s (points): twice the battery's power for the time, plus a margin."""
    if kwh <= 0:
        return 100.0
    return max_kw * 2 * max(0.0, elapsed_s) / 3600 / kwh * 100 + JUMP_MARGIN


def screen_soc(mem: dict[str, Any], key: str, soc: float | None, kwh: Any, max_kw: float, now: float) -> float | None:
    """The level as read, or None when it can't be true: it moved further since the last good reading than the battery
    could charge or discharge in that time. The first reading (after a start, a new battery) is always taken. A new
    level that keeps reading the same for SOC_GRACE_S is taken too (a BMS that recalibrates jumps for real) - but
    never a level of 0, which waits until the battery could really have got there. mem: kept in memory, per battery.
    kwh: the size, or a function giving it (only asked when the level moved more than the margin)."""
    if soc is None:
        return None
    last = mem.get(key)
    zk = f"{key}:zero"
    if soc <= 0 and (last is None or last["soc"] <= 0):
        # A first level of 0 (the add-on started while a Victron GX / Modbus link was coming back, #254) is no level:
        # unknown until it has said so for a while - never charged at full power from the grid on a 0 that isn't true.
        since = mem.setdefault(zk, now)
        if now - since < SOC_GRACE_S:
            return None
    else:
        mem.pop(zk, None)
    if last is not None and last["soc"] <= 0 < soc:
        mem[key] = {"soc": soc, "t": now}  # back from 0: a level that comes back is taken at once
        return soc
    if last is None or abs(soc - last["soc"]) <= JUMP_MARGIN or abs(soc - last["soc"]) <= soc_allowed(
            float(kwh() if callable(kwh) else kwh), max_kw, now - last["t"]):
        mem[key] = {"soc": soc, "t": now}
        return soc
    odd = last.get("odd")
    if odd and abs(soc - odd[0]) <= 1 and soc > 0 and now - odd[1] >= SOC_GRACE_S:
        mem[key] = {"soc": soc, "t": now}  # it keeps saying so: the battery really is there
        return soc
    if not odd or abs(soc - odd[0]) > 1:
        last["odd"] = (soc, now)
        _LOGGER.info("Battery level %s: %.1f %% can't be right (%.1f %% a moment ago) - not used", key, soc, last["soc"])
    return None


def held_soc(mem: dict[str, Any], key: str, now: float) -> float | None:
    """The last good level for a rejected one, up to SOC_GRACE_S old - else None (unknown)."""
    last = mem.get(key)
    return last["soc"] if last is not None and now - last["t"] <= SOC_GRACE_S else None


def screen_power(mem: dict[str, Any], key: str, w: float | None, rated_kw: float, now: float) -> float | None:
    """The battery's power as read, or - above POWER_TIMES its rating (at least POWER_FLOOR_W) - the last good one for
    up to POWER_GRACE_S, then None."""
    if w is None:
        return None
    if abs(w) <= max(POWER_TIMES * max(0.0, rated_kw) * 1000, POWER_FLOOR_W):
        mem[key] = (w, now)
        return w
    last = mem.get(key)
    return last[0] if last is not None and now - last[1] <= POWER_GRACE_S else None


def extra_kw(b: dict[str, Any]) -> float:
    """An extra battery's largest power (kW) as set, else 2.5 (what following the house takes too)."""
    try:
        return max(float(b.get("charge_kw") or 0), float(b.get("discharge_kw") or 0)) or 2.5
    except (TypeError, ValueError):
        return 2.5


def _prefix(entity: str) -> str:
    obj = entity.split(".", 1)[1]
    for w in SOC_WORDS:
        if w in obj:
            return obj.split(w)[0].rstrip("_")
    return obj


def _device(entity: str) -> str:
    """The first word of the name - what usually tells one inverter or battery from another."""
    return re.split(r"[_.]", entity.split(".", 1)[1])[0]


def find(states: dict[str, Any], main_soc: str | None, taken: list[str], dismissed: list[str],
         phones: set[str] | frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Batteries in Home Assistant that aren't set up: a level sensor on another device than battery 1,
    with the battery power sensor beside it when there is one."""
    seen_devices = {_device(main_soc)} if main_soc else set()
    seen_devices |= {_device(e) for e in taken if e}
    out = []
    for e, s in sorted(states.items()):
        if not e.startswith("sensor.") or e in taken or e in dismissed or e == main_soc or e in phones:
            continue  # the companion app's phone battery is never a home battery
        a = s.get("attributes") or {}
        obj = e.split(".", 1)[1]
        if not any(w in obj for w in SOC_WORDS) or any(w in obj for w in NOT_A_HOME_BATTERY):
            continue
        from .detect import SOH

        if SOH.search(e):
            continue  # its health, not its level (#152)
        if str(a.get("unit_of_measurement") or "") != "%" or a.get("device_class") not in ("battery", None):
            continue
        if _num(s) is None or _device(e) in seen_devices:
            continue
        pre = _prefix(e)
        power = None
        best = 0
        for p, ps in states.items():
            pa = ps.get("attributes") or {}
            if not p.startswith("sensor.") or "batter" not in p or _device(p) != _device(e):
                continue
            if str(pa.get("unit_of_measurement") or "").lower() not in ("w", "kw"):
                continue
            pobj = p.split(".", 1)[1]
            common = len(pre) if pobj.startswith(pre) else len(_device(e))
            # (a power that shows both ways before one that shows only charging or only discharging, #442)
            if "power" in pobj and (common > best or (common == best and power and ONE_WAY.search(power) and not ONE_WAY.search(p))):
                power, best = p, common
        if power is None and not any(w in obj for w in ("state_of_charge", "state_of_energy", "_soc")):
            continue  # "battery_level" without a battery power beside it: a phone or a tablet, not a home battery
        pair = None
        if power and (m := ONE_WAY.search(power)):
            # Only "Battery Charge Power" and "Battery Discharge Power" (a Growatt SPH through SolaX Modbus, #442):
            # both taken, charge less discharge - one alone would show only one way
            other = power[:m.start(1)] + ("" if m.group(1) == "dis" else "dis") + power[m.start(1) + len(m.group(1) or ""):] \
                if m.group(1) else power[:m.start(2)] + "dis" + power[m.start(2):]
            if other in states:
                pair = (power, other) if not m.group(1) else (other, power)
        if pair:
            out.append({"soc": e, "power": None, "power_in": pair[0], "power_out": pair[1], "name": a.get("friendly_name") or e})
        else:
            out.append({"soc": e, "power": power, "name": a.get("friendly_name") or e})
        seen_devices.add(_device(e))  # one battery per device
    return out


TWIN_MIN = 120  # minutes seen together before an extra battery is taken for battery 1 seen twice
TWIN_SPAN = 8  # and battery 1's level moved this much meanwhile (two full, idle batteries prove nothing)


def watch_twin(store: dict[str, Any], key: str, main_soc: float | None, soc: float | None) -> None:
    """An extra battery whose level follows battery 1's within 2 % all the time is most likely the same battery
    through a second integration (#131: a Growatt seen by growatt_server and by its Modbus). Counted a minute at a
    time; the oldest half is let go after a day so a battery that stops matching isn't held to its past."""
    if main_soc is None or soc is None:
        return
    s = store.get(key)
    if not s or s.get("v") != 2:  # counted under the old 2 % rule: begun again
        s = store[key] = {"n": 0, "same": 0, "lo": main_soc, "hi": main_soc, "v": 2}
    s["n"] += 1
    # within 1 %: one battery through two integrations shows the same level (a rounding apart) - two equal batteries
    # side by side, steered alike, stayed within 2 % of each other and were taken for one (#153)
    s["same"] += abs(main_soc - soc) <= 1
    s["lo"], s["hi"] = min(s["lo"], main_soc), max(s["hi"], main_soc)
    if s["n"] >= 1440:
        s["n"], s["same"] = s["n"] // 2, s["same"] // 2


SUM_MIN = 120  # minutes with the batteries working before battery 1 is taken for the others added up


def watch_sum(store: dict[str, Any], main_w: float | None, others_w: list[float | None]) -> None:
    """Battery 1 whose power is the other batteries' together all the time: a helper that adds them up, left as battery 1
    after they were added one by one (#119) - every battery then counted twice. Only minutes where they work count."""
    if main_w is None or len(others_w) < 2 or any(w is None for w in others_w):
        return
    tot = sum(others_w)  # type: ignore[arg-type]
    if abs(tot) < 300:
        return  # resting: proves nothing
    store["n"] = store.get("n", 0) + 1
    store["same"] = store.get("same", 0) + (abs(main_w - tot) <= max(150.0, 0.1 * abs(tot)))
    if store["n"] >= 1440:
        store["n"], store["same"] = store["n"] // 2, store["same"] // 2


def is_sum(store: dict[str, Any] | None) -> bool:
    s = store or {}
    return s.get("n", 0) >= SUM_MIN and s.get("same", 0) >= 0.9 * s["n"]


def is_twin(store: dict[str, Any] | None, key: str) -> bool:
    s = (store or {}).get(key) or {}
    return s.get("n", 0) >= TWIN_MIN and s.get("same", 0) >= 0.98 * s["n"] and s.get("hi", 0) - s.get("lo", 0) >= TWIN_SPAN
