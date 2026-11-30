"""How much of the sun the house battery really takes - so a car on "Sun" isn't kept waiting for a battery that is full.

The battery gets the sun first (when it may not charge from the grid): the car only gets what is left after the
battery's full charge power. But near full a battery takes less and less (it tapers), and some stop at 98 % - the
sun is then sold while the car waits. What the battery takes is seen in two ways, the surest first:

- Its own limit: an inverter that tells how much the battery may take now (a BMS charge current limit) - a ceiling.
- The sun sold: with no car charging, a real grid meter showing power sold for 2 minutes while the battery is not
  emptying - the battery has been offered more than it takes. What it took then is kept for it ("full"), so the
  car gets the rest. Once the car runs, the selling stops (the car takes it), so this is remembered while the car
  charges - and forgotten when the battery starts emptying for a while (the sun no longer covers), when the
  battery's plan changes, or when the readings are gone.
"""

from __future__ import annotations

import re
from typing import Any

SELL_W = 300  # sold above the meter's noise
QUALIFY_S = 120  # sold this long (at least 3 readings) before the battery counts as full
GAP_S = 40  # readings closer than this are the same reading (the plan is looked at from several places)
EMPTY_W = 200  # the battery emptying more than this ...
EMPTY_S = 180  # ... for this long: the sun no longer covers - forgotten
CAR_ON_W = 100

LIMIT = re.compile(r"^sensor\..*(?:(?:bms|batt\w*)_?(?:max_?)?charg(?:e|ing)_?(?:current_?)?(?:limit|i_?max|max)"
                   r"|max_?charg(?:e|ing)_?current|charge_?current_?limit|_ccl)$")
HOUSE_BATTERY = re.compile(r"bms|batt|victron|goodwe|deye|sunsynk|solis|growatt|sofar|solax|fox|huawei|sungrow")
NOT_IT = re.compile(r"discharg|ev_|_ev|car|wallbox|charger|zappi|easee|ohme|ups|phone|tablet|laptop|mower|bike|scooter")
MORE_S = 120  # the battery taking clearly more for this long: it wasn't full after all


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def limit_w(states: dict[str, Any], volt: float) -> float | None:
    """What the battery may take now, from the inverter's BMS charge limit (A or W) - None when there is none."""
    best = None
    for e, s in states.items():
        if not LIMIT.search(e) or not HOUSE_BATTERY.search(e) or NOT_IT.search(e):
            continue  # the house battery's own limit - not a car's, a UPS's or a phone's
        unit = ((s or {}).get("attributes") or {}).get("unit_of_measurement")
        v = _num((s or {}).get("state"))
        if v is None or v < 0:
            continue
        w = v * volt if unit == "A" else v * 1000 if unit == "kW" else v if unit == "W" else None
        if w is not None:
            best = w if best is None else min(best, w)
    return best


class Spill:
    """Remembers that the battery takes no more of the sun (see the top) - and how much it does take."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.full = False
        self.draw = 0.0  # what the battery took when it was seen full - always kept for it
        self._seen: list[tuple[float, float, float]] = []  # (time, battery W, grid W) of the readings while selling
        self._empty_since: float | None = None
        self._more_since: float | None = None
        self._policy: Any = None

    def update(self, f: dict[str, Any], policy: Any, now: float) -> float | None:
        """The battery's own share of the sun when it is full (W), else None."""
        grid, batt = f.get("grid"), f.get("battery")
        if not f.get("grid_measured") or grid is None or batt is None:
            self.reset()
            return None
        policy = {"hold": "normal"}.get(policy, policy)  # a hold for the sun and normal both let it take the sun
        if policy != self._policy:
            self.reset()
            self._policy = policy
        cars_on = (f.get("ev") or 0.0) > CAR_ON_W
        if self.full:
            if batt < -EMPTY_W:
                self._empty_since = self._empty_since or now
                if now - self._empty_since >= EMPTY_S:
                    self.reset()
                    self._policy = policy
                    return None
            else:
                self._empty_since = None
            if batt > self.draw + SELL_W:
                # The battery takes clearly more again (after a cloud, or the car took less): it wasn't full after all.
                self._more_since = self._more_since or now
                if now - self._more_since >= MORE_S:
                    self.reset()
                    self._policy = policy
                    return None
            else:
                self._more_since = None
            return self.draw
        if cars_on or grid > -SELL_W or batt < -50:
            self._seen = []
            return None
        if not self._seen or now - self._seen[-1][0] >= GAP_S:
            self._seen.append((now, batt, grid))
        # Three readings over 2 minutes - and the meter really moved (a frozen sensor repeats its last value).
        if len(self._seen) >= 3 and now - self._seen[0][0] >= QUALIFY_S and len({g for _, _, g in self._seen}) > 1:
            self.full = True
            self.draw = max(0.0, sum(b for _, b, _ in self._seen) / len(self._seen))
            self._seen = []
            return self.draw
        return None
