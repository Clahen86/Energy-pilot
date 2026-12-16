"""The battery's own energy counters: kWh into it and out of it, as the inverter (or the Energy dashboard) counts them.

The ledger worked out what goes in and out from the battery's power, a sample about every minute - small misses add
up, and the price of the power in the battery drifted from what is really in it. A counter the inverter keeps itself
misses nothing in between. Most integrations have them (Deye/Sofar on Solarman, SolaX, Growatt, Huawei, GoodWe,
Victron, Fox ESS, Kostal, Luxpower, GivEnergy … - their names checked in each integration's own code, 28 November).

Never taken on trust: a counter is only used once it has behaved - its "in" grew while the battery charged, about as
much as the battery's power says, and stood still while it discharged (and the other way for "out"), several times
in a row. Checked all the time after: a counter that stops, jumps or no longer agrees is let go again, and the ledger
goes on from the battery's power as before. Nothing to set: the Energy dashboard's battery counters are tried first
(the owner chose them), then the inverter's own on the battery's device.
"""

from __future__ import annotations

import math
import re
from typing import Any

# The words for "into the battery" and "out of it" in the integrations' own keys and names (and in the languages
# their translations give: German, Danish, Swedish, Norwegian, Dutch, French, Spanish)
_IN = re.compile(r"(battery|batt|bat|batterie|batteri|accu)[_ ]?(energy[_ ]?)?(charge|charged|charging|input|in|import|ladung|ladning|lading|laddning|opladen|charge_totale)"
                 r"(?!.*(discharg|entlad|afladning|utlad|urladd|ontlad|power|rate|current|time|voltage|limit|cutoff|soc|max|min|mode))"
                 r"|charged_energy|battery_input_energy|(total|today|day|daily)_battery_charge(?!.*dis)"
                 r"|battery_(total|day|daily|today)_charge(?!.*dis)"
                 r"|batterieladung|batteriladning|batterilading", re.I)
_OUT = re.compile(r"(battery|batt|bat|batterie|batteri|accu)[_ ]?(energy[_ ]?)?(discharge|discharged|discharging|output|out|export|entladung|afladning|utlading|urladdning|ontladen)"
                  r"(?!.*(power|rate|current|time|voltage|limit|cutoff|soc|max|min|mode))"
                  r"|discharged_energy|battery_output_energy|(total|today|day|daily)_battery_discharge"
                  r"|battery_(total|day|daily|today)_discharge"
                  r"|batterieentladung|batteriafladning|batteriutlading", re.I)
# Only part of what goes in (a Kostal's grid charge beside its sun charge, Growatt SPF's AC charge): never "the" counter
_PART = re.compile(r"(grid|mains|utility|netz|from_grid|ac_charg|_ac_|generator|pv_charg|solar_charg|pv_batt|solar_batt"
                   r"|ac_batt|sonne|solar_ladung)", re.I)
_DAILY = re.compile(r"(today|daily|_day_|^day_|_day$|heute|i_dag|idag|dagens|vandaag|aujourd|hoy)", re.I)
_UNIT = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0}

OK_NEEDED = 3  # windows in a row each way that agree before the counters are used
WINDOW_KWH = 0.5  # how much the battery's power must have moved before a window is compared
AGREE = (0.75, 1.33)  # counter / power that counts as agreeing (a battery-side counter against an AC-side power …)


def _kwh(state: dict[str, Any] | None) -> float | None:
    if not state:
        return None
    try:
        v = float(state.get("state"))
    except (TypeError, ValueError):
        return None
    unit = str((state.get("attributes") or {}).get("unit_of_measurement") or "").lower()  # an energy unit, always
    return v * _UNIT[unit] if unit in _UNIT and math.isfinite(v) and v >= 0 else None


def candidates(entities: list[dict[str, Any]], states: dict[str, Any], soc_entity: str | None,
               energy_battery: dict[str, Any] | None = None) -> dict[str, Any]:
    """{"in", "out", "source", "daily"}: the best pair there is - the Energy dashboard's battery first, then the
    inverter's own on the battery's device (a lifetime counter before a daily one). Empty when there is none."""
    mixed = None
    if energy_battery and _kwh(states.get(energy_battery.get("stat_energy_to") or "")) is not None \
            and _kwh(states.get(energy_battery.get("stat_energy_from") or "")) is not None:
        i, o = energy_battery["stat_energy_to"], energy_battery["stat_energy_from"]
        found = {"in": i, "out": o, "source": "energy", "daily": [bool(_DAILY.search(i)), bool(_DAILY.search(o))]}
        if found["daily"][0] == found["daily"][1]:
            return found
        # A daily counter paired with a lifetime one in the Energy dashboard (#223: Huawei's "charged today" with
        # "total discharged") never verifies: the inverter's own matching pair first, this only when there is none.
        mixed = found
    by_id = {e["entity_id"]: e for e in entities}
    dev = (by_id.get(soc_entity or "") or {}).get("device_id")
    if not dev:
        return mixed or {}
    plat = (by_id.get(soc_entity or "") or {}).get("platform")
    found = _inverter_pair(entities, states, lambda e: e.get("device_id") == dev)
    if not found and plat:
        # The battery's level on one device, its counters on another of the same integration (#223: Huawei's
        # "Batteries" device has the level, the EMMA the totals). Both from one device: the integration's EV charger
        # (Huawei's SCharger) has a "total charged energy" of its own, and nothing that discharges (#223).
        devs = sorted({e.get("device_id") for e in entities if e.get("platform") == plat and e.get("device_id")})
        pairs = [p for d in devs if (p := _inverter_pair(entities, states, lambda e, d=d: e.get("device_id") == d))]
        found = sorted(pairs, key=lambda p: sum(p["daily"]))[0] if pairs else {}
    return found or mixed or {}


def _inverter_pair(entities: list[dict[str, Any]], states: dict[str, Any], keep: Any) -> dict[str, Any]:
    pool = []
    for e in entities:
        eid = e["entity_id"]
        if not eid.startswith("sensor.") or not keep(e) or e.get("disabled_by"):
            continue
        st = states.get(eid) or {}
        unit = str((st.get("attributes") or {}).get("unit_of_measurement") or "").lower()
        if unit not in _UNIT:
            continue
        text = f"{eid} {e.get('translation_key') or ''} {e.get('original_name') or ''}"
        pool.append((eid, text))

    def best(rx: re.Pattern[str], not_rx: re.Pattern[str] | None) -> str | None:
        hits = [(bool(_DAILY.search(t)), eid) for eid, t in pool
                if rx.search(t) and not (not_rx and not_rx.search(t)) and not _PART.search(t)]
        return sorted(hits)[0][1] if hits else None  # a lifetime counter first

    i, o = best(_IN, _OUT), best(_OUT, None)
    if not i or not o or i == o:
        return {}
    text = dict(pool)
    return {"in": i, "out": o, "source": "inverter", "daily": [bool(_DAILY.search(text[i])), bool(_DAILY.search(text[o]))]}


class BatteryCounters:
    def __init__(self, state: dict[str, Any]) -> None:
        self.s = state.setdefault("batt_counters", {})
        self._last: dict[str, float] = {}

    def use(self, found: dict[str, Any]) -> None:
        """The pair found now. Another pair than before starts its checking again."""
        pair = [found.get("in"), found.get("out")]
        if pair != self.s.get("pair"):
            self.s.update(pair=pair, source=found.get("source"), daily=found.get("daily", False),
                          ok_in=0, ok_out=0, verified=False, win={})
            self.s.pop("ratio_in", None)
            self.s.pop("ratio_out", None)
            self._last = {}

    @property
    def verified(self) -> bool:
        return bool(self.s.get("verified")) and bool((self.s.get("pair") or [None])[0])

    def info(self) -> dict[str, Any]:
        p = self.s.get("pair") or [None, None]
        return {"in": p[0], "out": p[1], "source": self.s.get("source"), "verified": self.verified,
                "checks": [self.s.get("ok_in", 0), self.s.get("ok_out", 0)], "need": OK_NEEDED}

    def step(self, states: dict[str, Any], batt_w: float | None, t: float, max_kw: float) -> tuple[float, float] | None:
        """kWh into and out of the battery since the last step (t: seconds) - once the counters are trusted: the
        battery's power times the time, set right by what the counters have shown it really is (their ratio to the
        power, learned window by window). Not the counters' own steps: most count in tenths of a kWh, which at low power
        come minutes apart. Every step also checks them against the battery's power."""
        pair = self.s.get("pair") or [None, None]
        if not pair[0]:
            return None
        now = {k: _kwh(states.get(eid)) for k, eid in (("in", pair[0]), ("out", pair[1]))}
        if now["in"] is None or now["out"] is None:
            self._last = {}
            return None
        last, self._last = self._last, {**now, "t": t}
        hours = (t - last["t"]) / 3600 if last else 0.0
        if not last or not 0 < hours <= 0.5:
            return None  # the first step, or a gap: nothing to compare
        daily = self.s.get("daily")
        daily = daily if isinstance(daily, list) else [bool(daily), bool(daily)]
        d = {}
        for n, k in enumerate(("in", "out")):
            delta = now[k] - last[k]
            if delta < 0:
                if daily[n]:
                    return None  # a daily counter starting over: this step isn't compared
                self._bad()  # a lifetime counter going back (or starting from nothing): trusted again only once it agrees
                return None
            if delta > max(0.5, max_kw * hours * 2):  # a jump no battery can make
                self._bad()
                return None
            d[k] = delta
        self._check(d, batt_w, hours)
        if not self.verified or batt_w is None:
            return None
        e = abs(batt_w) / 1000 * hours
        if batt_w > 20:
            return e * self.s.get("ratio_in", 1.0), 0.0
        if batt_w < -20:
            return 0.0, e * self.s.get("ratio_out", 1.0)
        return 0.0, 0.0

    def _check(self, d: dict[str, float], batt_w: float | None, hours: float) -> None:
        """Windows of about half a kWh each way: the counter against the battery's own power."""
        if batt_w is None:
            return
        w = self.s.setdefault("win", {})
        p = batt_w / 1000 * hours
        way = "in" if p > 0 else "out"
        other = "out" if way == "in" else "in"
        win = w.setdefault(way, {"p": 0.0, "c": 0.0, "other": 0.0})
        win["p"] += abs(p)
        win["c"] += d[way]
        win["other"] += d[other]
        if win["p"] < WINDOW_KWH:
            return
        ratio = win["c"] / win["p"]
        clean = win["other"] <= 0.25 * max(win["c"], 0.01)  # the other way stood (nearly) still meanwhile
        w[way] = {"p": 0.0, "c": 0.0, "other": 0.0}
        if AGREE[0] <= ratio <= AGREE[1] and clean:
            old = self.s.get(f"ratio_{way}")
            self.s[f"ratio_{way}"] = round(ratio if old is None else 0.7 * old + 0.3 * ratio, 4)  # what the power misses
            self.s[f"ok_{way}"] = min(OK_NEEDED * 3, self.s.get(f"ok_{way}", 0) + 1)
            if self.s.get("ok_in", 0) >= OK_NEEDED and self.s.get("ok_out", 0) >= OK_NEEDED:
                self.s["verified"] = True
        else:
            self._bad()

    def _bad(self) -> None:
        """A window that didn't agree: trust is earned again from the start."""
        if self.s.get("verified"):
            self.s["verified"] = False
        self.s["ok_in"] = self.s["ok_out"] = 0
        self.s.pop("ratio_in", None)
        self.s.pop("ratio_out", None)
