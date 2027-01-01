"""The main fuse per phase: the house can draw unevenly, under the kW limit as a whole but over the fuse on one phase.

A meter with one current per phase (a SlimmeLezer / DSMR, HomeWizard P1, Tibber Pulse …) is found by itself: three
sensors in amps for L1, L2 and L3 of the same meter - the grid meter's own device first, or the three picked in Settings
when there are more meters than one (#453). With the fuse set (amps), the battery's grid charge and the car
give way within a minute when the busiest phase comes close - the plan still uses the kW limit.
"""

from __future__ import annotations

from datetime import datetime
import math
import re
import time
from typing import Any

VOLT = 230
MARGIN_A = 1.0  # a little under the fuse, for the next minute
FROZEN_S = 15 * 60  # all three phases unchanged this long: the meter stopped (a P1 dongle gone) - not read

_PHASE = re.compile(r"(?:^|[_.])(?:l|phase_?|fase_?)([123])(?:$|_)", re.I)
_CURRENT = re.compile(r"current|stroom|strom|ampere|courant", re.I)
# An inverter's brand: its own grid port, not the meter (unless the name says it is a meter, see _METER)
_BRANDS = re.compile(r"inverter|deye|growatt|solis|sungrow|goodwe|huawei|sofar|solax|foxess|victron|fronius|solaredge", re.I)
# Not the grid meter whatever the brand: the PV, the battery, a charger, one circuit, the inverter's output
_ROLE_NOT = re.compile(r"\bpv|_pv|solar|batt|charger|wallbox|keba|easee|zaptec|ev_|_ev\b|car|load|output|backup|eps|"
                       r"heat|pump|plug|socket|shelly_plug", re.I)
_OUT = re.compile(r"ac_?out|_out_|consumption|critical", re.I)  # on the grid meter's device: not its output side
_NOT = re.compile(_BRANDS.pattern + "|" + _ROLE_NOT.pattern, re.I)
# Clearly a grid meter, whoever made it (#453: a Victron VM-3P75CT, a Carlo Gavazzi EM24 on a Victron GX)
_METER = re.compile(r"grid_?meter|energy_?meter|smart_?meter|power_?meter|vm_?3p|em24|em340|em540|em112|dsmr|"
                    r"(?:^|[_.])p1(?:$|_)|(?:^|[_.])meter(?:$|_)", re.I)
# The words after a grid meter's own name in its power sensor's id (sensor.vm_3p75ct_x_power -> vm_3p75ct_x)
_POWER_TAIL = {"power", "vermogen", "leistung", "puissance", "effekt", "potenza", "moc", "w", "kw", "active", "total",
               "actual", "realtime", "now", "ac", "sum"}


def _groups(states: dict[str, Any], ents: Any = None) -> dict[str, dict[str, str]]:
    """Currents in amps with a phase number, grouped by the name without it: {name#: {"1": L1, "2": L2, "3": L3}}."""
    groups: dict[str, dict[str, str]] = {}
    for eid in (states if ents is None else ents):
        st = states.get(eid)
        if not str(eid).startswith("sensor.") or st is None:
            continue
        attrs = (st or {}).get("attributes") or {}
        if str(attrs.get("unit_of_measurement") or "") != "A" and attrs.get("device_class") != "current":
            continue
        if not _CURRENT.search(eid) or not (m := _PHASE.search(eid)):
            continue
        key = eid[:m.start()] + "#" + eid[m.end():]
        groups.setdefault(key, {})[m.group(1)] = eid
    return {k: g for k, g in groups.items() if len(g) == 3}


def _norm(text: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")


def _dev_of(registry: dict[str, Any] | None, eid: str) -> str | None:
    return ((registry or {}).get(eid) or {}).get("device_id") or None


def _meter_dev(registry: dict[str, Any] | None, devices: dict[str, Any] | None, eid: str) -> bool:
    """The entity's device says it is a meter (its model or name: "VM-3P75CT", "Energy Meter" …)."""
    d = (devices or {}).get(_dev_of(registry, eid) or "") or {}
    return bool(_METER.search("_".join(_norm(d.get(k)) for k in ("model", "model_id", "name", "name_by_user"))))


def _is_meter(key: str, registry: dict[str, Any] | None, devices: dict[str, Any] | None, g: dict[str, str]) -> bool:
    return bool(_METER.search(key)) or _meter_dev(registry, devices, g["1"])


def _pick(states: dict[str, Any], chosen: Any) -> list[str] | None:
    """The three phase currents picked in Settings - only when all three are there (else found as before)."""
    if not isinstance(chosen, (list, tuple)) or len(chosen) != 3:
        return None
    ids = [str(e or "") for e in chosen]
    if len(set(ids)) != 3 or not all(e.startswith("sensor.") and e in states for e in ids):
        return None
    return ids


def _base(grid: str) -> str:
    """The grid meter's own name from its power sensor's id: sensor.vm_3p75ct_x_power -> vm_3p75ct_x."""
    parts = grid.split(".", 1)[-1].split("_")
    while parts and parts[-1].lower() in _POWER_TAIL:
        parts.pop()
    return "_".join(parts)


def _closest(grid: str, cands: dict[str, dict[str, str]]) -> dict[str, str] | None:
    """Of several groups, the one named most like the grid meter's power sensor - None on a tie."""
    if len(cands) == 1:
        return next(iter(cands.values()))
    obj = grid.split(".", 1)[-1]

    def common(k: str) -> int:
        k = k.split(".", 1)[-1]
        n = 0
        while n < min(len(k), len(obj)) and k[n] == obj[n]:
            n += 1
        return n
    ranked = sorted(cands.items(), key=lambda kv: -common(kv[0]))
    if len(ranked) > 1 and common(ranked[0][0]) == common(ranked[1][0]):
        return None
    return ranked[0][1]


def _from_grid(states: dict[str, Any], grid: str, registry: dict[str, Any] | None,
               devices: dict[str, Any] | None) -> list[str] | None:
    """The phase currents of the grid meter's own device (the entity chosen as grid power) - by the device registry,
    or without it by the same name in front (sensor.vm_3p75ct_x_power -> sensor.vm_3p75ct_x_current_l1). An inverter's
    own currents only when its name says it is a meter: Energy Pilot reads the grid through the inverter for many."""
    dev = _dev_of(registry, grid)
    if dev:
        ents = [e for e, r in (registry or {}).items() if (r or {}).get("device_id") == dev and not (r or {}).get("disabled_by")]
        groups = _groups(states, ents)
    else:
        base = _base(grid)
        if len(base) < 3:
            return None
        groups = {k: g for k, g in _groups(states).items() if k.startswith("sensor." + base + "_") or k.startswith("sensor." + base + "#")}
    ok = {k: g for k, g in groups.items() if not _ROLE_NOT.search(k) and not _OUT.search(k)
          and (not _BRANDS.search(k) or _is_meter(k, registry, devices, g))}
    g = _closest(grid, ok) if ok else None
    return [g["1"], g["2"], g["3"]] if g else None


def find(states: dict[str, Any], chosen: Any = None, grid: str | None = None, registry: dict[str, Any] | None = None,
         devices: dict[str, Any] | None = None) -> list[str] | None:
    """The grid meter's three phase currents [L1, L2, L3], or None. In this order (#453): the three picked in
    Settings; the phase currents on the grid meter's own device; else found by name - same name but for the phase
    number, in amps - when only one meter has them (an inverter's brand only when it clearly is a meter)."""
    if got := _pick(states, chosen):
        return got
    if grid and (got := _from_grid(states, grid, registry, devices)):
        return got
    groups = _groups(states)
    plain = [g for k, g in groups.items() if not _NOT.search(k)]
    if len(plain) > 1:
        return None  # more meters than one: not guessed
    if not plain:
        plain = [g for k, g in groups.items() if not _ROLE_NOT.search(k) and _is_meter(k, registry, devices, g)]
    if len(plain) != 1:
        return None  # none, or more meters than one: not guessed
    g = plain[0]
    return [g["1"], g["2"], g["3"]]


def options(states: dict[str, Any]) -> list[dict[str, str]]:
    """Every sensor in amps (or of the current class), to pick the three phases from in Settings."""
    out = []
    for e, st in states.items():
        a = (st or {}).get("attributes") or {}
        if e.startswith("sensor.") and (str(a.get("unit_of_measurement") or "") == "A" or a.get("device_class") == "current"):
            out.append({"entity_id": e, "name": str(a.get("friendly_name") or e)})
    return sorted(out, key=lambda x: x["name"].lower())


def _age(st: dict[str, Any], now: float) -> float | None:
    try:
        return now - datetime.fromisoformat(str(st.get("last_updated") or st.get("last_changed"))).timestamp()
    except (TypeError, ValueError):
        return None


def worst(states: dict[str, Any], ents: list[str] | None, now: float | None = None) -> float | None:
    """The busiest phase now (A), or None when a phase isn't read - or the meter froze: all three phases unchanged
    for a quarter of an hour (Home Assistant keeps the last value when a dongle stops; the guard would go on trusting
    an old number). One phase steady (nothing on it) is normal: only all three at once count."""
    if not ents:
        return None
    now = time.time() if now is None else now
    ages = [_age(states.get(e) or {}, now) for e in ents]
    if all(a is not None and a > FROZEN_S for a in ages):
        return None
    vals = []
    for e in ents:
        try:
            v = abs(float((states.get(e) or {}).get("state")))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v):
            return None  # "nan"/"inf" from a template or MQTT sensor: not read (a NaN slipped past the fuse guard)
        vals.append(v)
    return max(vals)


def room_a(states: dict[str, Any], ents: list[str] | None, fuse_a: float | None) -> float | None:
    """Amps left on the busiest phase before the fuse (with a margin) - None without a fuse or a meter."""
    if not fuse_a:
        return None
    w = worst(states, ents)
    return None if w is None else float(fuse_a) - MARGIN_A - w


L2 = re.compile(r"(?i)(?:^|[._])(?:l2|phase_?[2b]|s_phase)(?:[._]|$)")
L3 = re.compile(r"(?i)(?:^|[._])(?:l3|phase_?[3c]|t_phase)(?:[._]|$)")


def battery_phases(max_charge_kw: float, ents: list[str] | None = None) -> int:
    """How many phases the battery's charging is spread on: three only when the inverter shows its own second and
    third phase (both an L2 and an L3 entity - one alone proves nothing) - a big battery alone says nothing either
    (single-phase hybrids go to 6-8 kW). When in doubt one: the guard is then too careful at worst, never too bold."""
    ents = ents or []
    return 3 if max_charge_kw > 3.7 and any(L2.search(e) for e in ents) and any(L3.search(e) for e in ents) else 1
