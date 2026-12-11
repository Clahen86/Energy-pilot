"""What each car charge and each machine run cost - and how much of it the own sun covered (HA's "What the heck"
threads: users want the running cost per device, and the car apart from the house).

Shares of a load from the sun, the battery and the grid, at one moment: the sun covers the load first, then the
battery, the rest is bought - the same order the house's power flows in. A run's share is its kWh weighted by them.
"""

from __future__ import annotations

from datetime import datetime
import json
import logging
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)
KEEP = 60  # runs kept
START_W, STOP_W, QUIET_S = 500.0, 100.0, 600  # a car charge: on above 0.5 kW, over after 10 minutes below 0.1 kW


def shares(flow: dict[str, Any] | None) -> tuple[float, float]:
    """(sun, battery) shares of the home's load now (0-1 each)."""
    f = flow or {}
    load = max(0.0, float(f.get("house") or 0.0)) + max(0.0, float(f.get("ev") or 0.0))
    if load <= 0:
        return 0.0, 0.0
    made = f.get("sun") if f.get("sun") is not None else f.get("pv")  # the panels' own (pv may include wind and others)
    sun = min(load, max(0.0, float(made or 0.0)))
    batt = min(load - sun, max(0.0, -float(f.get("battery") or 0.0)))  # discharging is negative
    return sun / load, batt / load


def cost_of(kwh: float, sun: float, price: float | None, sell: float | None) -> float:
    """What a kWh used now costs: the sun's share at what selling it would have paid, the rest (the grid, and the
    battery - which is filled again at the price of the day) at the price now."""
    return kwh * ((1 - sun) * (price or 0.0) + sun * (sell or 0.0))


class UseLog:
    def __init__(self, data_dir: Path) -> None:
        self.file = data_dir / "energy_pilot_runs.json"
        try:
            self.s: dict[str, Any] = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.s = {}
        if not isinstance(self.s, dict) or not isinstance(self.s.get("runs"), list):
            self.s = {"runs": []}
        self._last: datetime | None = None

    def save(self) -> None:
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.s, separators=(",", ":")))
            tmp.replace(self.file)
        except OSError:
            _LOGGER.debug("Uses not saved", exc_info=True)

    def add(self, kind: str, name: str, start: str | None, end: datetime, kwh: float, cost: float, sun_kwh: float, batt_kwh: float) -> None:
        if kwh < 0.05:
            return
        self.s["runs"] = (self.s["runs"] + [{"kind": kind, "name": name, "start": start, "end": end.isoformat(), "kwh": round(kwh, 2),
                                              "cost": round(cost, 2), "sun": round(min(1.0, sun_kwh / kwh), 2),
                                              "batt": round(min(1.0, batt_kwh / kwh), 2)}])[-KEEP:]
        self.save()

    def tick(self, now: datetime, flow: dict[str, Any], price: float | None, sell: float, car_name: str = "") -> None:
        """Every round: the car's charge measured from its power, priced as the house pays that moment."""
        prev, self._last = self._last, now
        if prev is None:
            return
        dt = (now - prev).total_seconds()
        if not 0 < dt <= 600:
            return
        w = float(flow.get("ev") or 0.0)
        cur = self.s.get("car")
        if cur is None and w >= START_W:
            cur = self.s["car"] = {"start": now.isoformat(), "kwh": 0.0, "cost": 0.0, "sun": 0.0, "batt": 0.0, "quiet": 0.0}
        if cur is None:
            return
        kwh = max(0.0, w) / 1000 * dt / 3600
        sun, batt = shares(flow)
        cur["kwh"] += kwh
        cur["cost"] += cost_of(kwh, sun, price, sell)
        cur["sun"] += kwh * sun
        cur["batt"] += kwh * batt
        cur["quiet"] = cur["quiet"] + dt if w < STOP_W else 0.0
        if now.timestamp() - float(self.s.get("_saved") or 0) > 600:  # a charge under way kept over a restart
            self.s["_saved"] = now.timestamp()
            self.save()
        if cur["quiet"] >= QUIET_S:
            self.s["car"] = None
            self.add("car", car_name, cur["start"], now, cur["kwh"], cur["cost"], cur["sun"], cur["batt"])

    def summary(self, days: int = 30, now: datetime | None = None) -> dict[str, Any] | None:
        runs = self.s.get("runs") or []
        if not runs:
            return None
        if now is not None:
            cut = now.timestamp() - days * 86400
            runs = [r for r in runs if datetime.fromisoformat(r["end"]).timestamp() >= cut]
        return {"runs": list(reversed(runs[-20:])), "kwh": round(sum(r["kwh"] for r in runs), 1),
                "cost": round(sum(r["cost"] for r in runs), 2)}
