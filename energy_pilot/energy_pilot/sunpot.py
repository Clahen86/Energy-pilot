"""What the sun could give while it is held back (#221): selling stopped (curtail.py) or the export at its limit - the
inverter turns the panels down, and the sun's power shows only what the house, the battery and the car take. A car on
"sun only" then never sees a surplus to start on, though the sun is there for it.

From a light sensor the owner picks (lux or W/m², Settings -> Sun - optional): while the sun is NOT held back, every 5
minutes (light, the sun's elevation, the panels' power) is kept. What the panels give per unit of light is learned
per 10° of the sun's elevation - the middle value (a cloud's edge or a shadow on the sensor doesn't pull it), only
once enough is seen, and never more than the most the panels have ever given. While the sun is held back:
potential = light x that ratio, held back = potential - what the panels give now. Only 80 % of it is offered to the
car's sun charging and the sun-heated water tank - a sensor in the light while the panels are under a cloud mustn't
make them buy. No sensor, or not learned yet: nothing changes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

STEP_S = 300  # one sample every 5 minutes
MIN_PV_W = 200  # the panels must give this much for a sample (dawn and dusk are mostly noise)
MIN_ELEV = 3.0  # the sun this high at least
BUCKET_DEG = 10  # the sun's elevation in steps of 10°
MIN_SAMPLES = 12  # an hour of samples in a step before it is used
KEEP = 80  # the newest samples kept per step (the season moves, the sensor may get dirty)
USE_SHARE = 0.8  # what of the held back sun is offered to the loads
FRESH_S = 120  # an estimate older than this isn't used


def bucket(elev: float) -> str:
    return str(int(max(0.0, elev) // BUCKET_DEG) * BUCKET_DEG)


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


class SunPotential:
    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state  # the learning's state: saved with it (energy_pilot_learning.json)
        self.now: dict[str, Any] = {}  # the last round: light, elevation, the panels, held back or not, the estimate

    @property
    def m(self) -> dict[str, Any]:
        m = self.state.get("sunpot")
        if not isinstance(m, dict):
            m = self.state["sunpot"] = {"entity": None, "b": {}, "top": 0.0, "t": 0.0}
        return m

    def see(self, now: datetime, entity: str | None, light: float | None, pv: float | None, elev: float | None,
            limited: bool) -> None:
        """Every round (30 s): learn while the sun runs free, estimate while it is held back."""
        if not entity:
            self.now = {}
            return
        m = self.m
        if m.get("entity") != entity:  # another sensor: another scale - learned again from the start
            m.update(entity=entity, b={}, top=0.0, t=0.0)
        if light is None or pv is None or elev is None or light < 0:
            self.now = {}
            return
        ts = now.timestamp()
        if not limited and pv > float(m.get("top") or 0.0):
            m["top"] = round(float(pv))  # the most the panels have given (while free)
        if not limited and pv >= MIN_PV_W and light > 0 and elev >= MIN_ELEV and ts - float(m.get("t") or 0.0) >= STEP_S:
            rows = m["b"].setdefault(bucket(elev), [])
            rows.append(round(pv / light, 6))
            del rows[:-KEEP]
            m["t"] = ts
        pot = self.potential(light, elev)
        held = max(0.0, pot - pv) if pot is not None and limited else 0.0
        self.now = {"t": ts, "limited": bool(limited), "light": light, "elev": round(elev, 1), "pv": round(pv),
                    "potential_w": round(pot) if pot is not None else None, "held_back_w": round(held)}

    def ratio(self, elev: float) -> float | None:
        rows = (self.m.get("b") or {}).get(bucket(elev)) or []
        return _median(rows) if len(rows) >= MIN_SAMPLES else None

    def potential(self, light: float, elev: float) -> float | None:
        """What the panels could give in this light at this elevation - None until learned."""
        r = self.ratio(elev)
        top = float(self.m.get("top") or 0.0)
        if r is None or top <= 0 or elev < MIN_ELEV:
            return None
        return min(top, r * light)

    def active(self, ts: float) -> bool:
        """Held back now, with a learned estimate that is fresh."""
        n = self.now
        return bool(n.get("limited")) and n.get("potential_w") is not None and ts - float(n.get("t") or 0.0) <= FRESH_S

    def usable_w(self, ts: float) -> float:
        """What the loads may count on top of the surplus they see: 80 % of the held back sun - only while held back."""
        return round(USE_SHARE * float(self.now.get("held_back_w") or 0.0)) if self.active(ts) else 0.0

    def shown(self, ts: float) -> dict[str, Any] | None:
        """For the panel: what the sun could give and what is used - only while held back and learned."""
        if not self.active(ts):
            return None
        return {"potential_w": self.now["potential_w"], "pv_w": self.now["pv"], "held_back_w": self.now["held_back_w"]}

    def info(self) -> dict[str, Any]:
        """For the diagnostics: samples per step, the ratio learned there, the top and the last estimate."""
        m = self.m
        return {"entity": m.get("entity"), "top_w": m.get("top"),
                "buckets": {k: {"n": len(v), "ratio": round(_median(v), 6) if v else None, "used": len(v) >= MIN_SAMPLES}
                            for k, v in sorted((m.get("b") or {}).items(), key=lambda kv: int(kv[0]))},
                "last": dict(self.now)}
