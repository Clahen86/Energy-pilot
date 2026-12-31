"""Your own plan against Energy Pilot's - while the battery is in shadow and something else steers it (the owner's
automations, the inverter's own schedule, another program).

Energy Pilot never needs to see that plan: it sees what it did. Every quarter hour of the day it keeps what the house
used, what the sun gave, the prices, and what the real battery cost at the grid. After midnight the day is run again
through Energy Pilot's planner - the same house, sun and prices, starting at the same level - and the two bills are
set side by side. Power one battery holds more than the other at the end counts at the day's middle price. The plan
knew the whole day in advance, more than it ever will: its advantage is taken down by a fifth (retro.py does the
same). Only whole days, all of them in shadow.
"""

from __future__ import annotations

from datetime import datetime
import json
import logging
import math
from pathlib import Path
from statistics import median
from typing import Any

_LOGGER = logging.getLogger(__name__)
SLOT_MIN = 15
MIN_SLOTS = 92  # of 96: a day with more missing is left out rather than guessed (a restart may lose a few)
KEEP_DAYS = 30
FORESIGHT = 0.8
MAX_GAP_H = 0.1  # ticks further apart: not counted (a restart, a stall)


def _slot(now: datetime) -> str:
    return now.replace(minute=now.minute - now.minute % SLOT_MIN, second=0, microsecond=0).isoformat()


class Rival:
    def __init__(self, data_dir: Path) -> None:
        self.file = data_dir / "energy_pilot_rival.json"
        try:
            self.state: dict[str, Any] = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.state = {}
        self.state.setdefault("days", {})
        self._at: datetime | None = None
        self._saved_at = 0.0

    def save(self) -> None:
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state))
            tmp.replace(self.file)
        except OSError:
            _LOGGER.debug("Rival not saved", exc_info=True)

    def tick(self, now: datetime, flow: dict[str, Any], price: float | None, sell: float, shadow: bool, b: Any) -> None:
        """One step of the real day. shadow: the battery is in shadow (else the day isn't compared)."""
        prev, self._at = self._at, now
        day = now.date().isoformat()
        cur = self.state.get("cur")
        if cur and cur.get("day") != day:
            self._close(cur, b)
            cur = None
        soc = flow.get("soc")
        if cur is None:
            cur = self.state["cur"] = {"day": day, "slots": {}, "shadow": True, "soc0": soc}
        if not shadow:
            cur["shadow"] = False  # controlled for a while: the day is Energy Pilot's own, not the owner's plan
        if prev is None or price is None or soc is None:
            return
        hours = (now - prev).total_seconds() / 3600
        if not 0 < hours <= MAX_GAP_H:
            return
        grid, house, pv = flow.get("grid"), flow.get("house"), flow.get("pv") or 0.0
        if grid is None or house is None:
            return
        use = (house + (flow.get("ev") or 0.0)) / 1000 * hours
        g = grid / 1000 * hours
        s = cur["slots"].setdefault(_slot(now), {"h": 0.0, "use": 0.0, "sun": 0.0, "pw": 0.0, "sw": 0.0, "cost": 0.0})
        s["h"] += hours
        s["use"] += use
        s["sun"] += pv / 1000 * hours
        s["pw"] += price * hours
        s["sw"] += (sell or 0.0) * hours
        s["cost"] += g * price if g > 0 else g * (sell or 0.0)
        batt = flow.get("battery")
        if batt is not None:
            # what really went into and out of the battery (AC side, + charging): its wear is counted on the own side
            # the same way the plan pays it (#237)
            s["bin"] = s.get("bin", 0.0) + max(0.0, batt) / 1000 * hours
            s["bout"] = s.get("bout", 0.0) + max(0.0, -batt) / 1000 * hours
            s["bh"] = s.get("bh", 0.0) + hours
        if cur.get("soc0") is None:
            cur["soc0"] = soc
        cur["soc1"] = soc
        if now.timestamp() - self._saved_at > 600:
            self._saved_at = now.timestamp()
            self.save()

    def _close(self, cur: dict[str, Any], b: Any) -> None:
        """The day just over: run through the plan and kept, when it was whole and in shadow."""
        self.state["cur"] = None
        try:
            res = compare(cur, b)
        except Exception:  # noqa: BLE001 - only a comparison
            _LOGGER.debug("Rival day failed", exc_info=True)
            res = None
        if res:
            self.state["days"][cur["day"]] = res
            for d in sorted(self.state["days"])[:-KEEP_DAYS]:
                self.state["days"].pop(d, None)
        self.save()

    def summary(self, since: str | None = None, skip: Any = ()) -> dict[str, Any] | None:
        """{"own", "ep", "diff", "days", "last": [...]} - the days compared so far (diff > 0: Energy Pilot cheaper).
        since: counted from this day on - the battery, prices or selling changed before it (#178); the days stay kept."""
        alldays = self.state.get("days") or {}
        days = {d: v for d, v in alldays.items() if not since or d >= since}
        if not days:
            # started again (a price setting changed, #306): said where the table was, so it isn't taken for gone
            earlier = sum(1 for d in alldays if since and d < since)
            return {"restart": since, "earlier": earlier, "last": []} if earlier else None
        # skip: days the owner left out (a setup day with wrong settings, #191) - still shown, not counted
        out = set(skip or ())
        shown = [{"day": d, **v, **({"skip": True} if d in out else {})} for d, v in sorted(days.items())]
        rows = [r for r in shown if not r.get("skip")]
        own, ep = sum(r["own"] for r in rows), sum(r["ep"] for r in rows)
        return {"own": round(own, 2), "ep": round(ep, 2), "diff": round(sum(r["diff"] for r in rows), 2),
                "days": len(rows), "last": shown[-7:],
                # the battery's wear in the two bills (#237): the same wear per kWh on both sides
                "own_wear": round(sum(r.get("own_wear") or 0.0 for r in rows), 2),
                "ep_wear": round(sum(r.get("ep_wear") or 0.0 for r in rows), 2),
                "wear_days": sum(1 for r in rows if r.get("wear") == "both")}


def compare(cur: dict[str, Any], b: Any) -> dict[str, float] | None:
    """{"own", "ep", "diff", "own_wear", "ep_wear", "own_kwh", "ep_kwh", "wear"} for one day, or None (not whole, not
    in shadow, no battery). wear: "both" - the battery's wear is in both bills; "none" - in neither (not measured)."""
    from .engine import Hour, plan_battery

    slots = cur.get("slots") or {}
    if not cur.get("shadow") or len(slots) < MIN_SLOTS or cur.get("soc0") is None or cur.get("soc1") is None:
        return None
    if not b or not getattr(b, "capacity_kwh", 0):
        return None
    hours, own, moved, measured, ticked = [], 0.0, 0.0, 0.0, 0.0
    one_way = math.sqrt(max(0.5, min(1.0, float(b.efficiency or 1.0))))
    for k, s in sorted(slots.items()):
        if s["h"] <= 0:
            continue
        # each quarter as a whole quarter: what was measured in it, scaled up when a tick or two was missed
        f = (SLOT_MIN / 60) / s["h"]
        hours.append(Hour(datetime.fromisoformat(k), s["pw"] / s["h"], s["sw"] / s["h"], max(0.0, s["use"] * f),
                          max(0.0, s["sun"] * f), SLOT_MIN / 60))
        own += s["cost"] * f
        ticked += s["h"]
        if s.get("bh"):
            # kWh in and out of the cells, as the plan counts them: in after the loss on the way in, out before it
            moved += (s.get("bin", 0.0) * one_way + s.get("bout", 0.0) / one_way) * (SLOT_MIN / 60) / s["bh"]
            measured += s["bh"]
    if not hours:
        return None
    worth = median(h.price for h in hours) * math.sqrt(max(0.5, b.efficiency))  # a kWh left at the end, used later
    start = max(float(cur["soc0"]), float(b.min_soc))
    plan = plan_battery(hours, start, b, end_value=worth)
    if not plan.steps:
        return None
    left_own = (float(cur["soc1"]) - start) / 100 * b.capacity_kwh
    left_ep = (plan.steps[-1].soc_end - start) / 100 * b.capacity_kwh
    # Battery wear counted alike on both sides (#237): the plan's cost pays every kWh in or out of the battery; the own
    # plan's measured bill paid none. With the battery's power measured (nearly) all day its kWh in and out pay the same
    # wear; without it the wear is taken out of the plan's side too, so neither side pays it.
    wear = float(getattr(b, "wear", 0.0) or 0.0)
    ep_kwh = sum(abs(st.soc_end - st.soc_start) for st in plan.steps) / 100 * b.capacity_kwh
    ep_wear = ep_kwh * wear
    both = wear > 0 and ticked > 0 and measured >= 0.9 * ticked
    own_wear = moved * wear if both else 0.0
    plan_cost = plan.cost if both or wear <= 0 else plan.cost - ep_wear
    own_net, ep_net = own + own_wear - left_own * worth, plan_cost - left_ep * worth
    diff = own_net - ep_net
    if diff > 0:
        diff *= FORESIGHT  # the plan saw the whole day: its edge counted a fifth lower
    return {"own": round(own_net, 2), "ep": round(own_net - diff, 2), "diff": round(diff, 2),
            "own_wear": round(own_wear, 2), "ep_wear": round(ep_wear if both else 0.0, 2),
            "own_kwh": round(moved, 1), "ep_kwh": round(ep_kwh, 1), "wear": "both" if both else "none"}
