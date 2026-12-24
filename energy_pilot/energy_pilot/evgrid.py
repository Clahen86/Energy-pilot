"""Does the grid meter see the car? Some chargers are wired before the inverter's own meter (a Sofar's or a Solis'
CT on the inverter's branch, #346): the meter shows 0.5 kW while the car takes 6 kW from the grid beside it. The
fuse guard took the meter's word, saw room for the car and gave it 32 A - 6.7 kW on a 6 kVA contract.

Learned from the flow itself: while the car draws a good deal, a meter showing less than the car alone takes can't
have it in it (a house never gives power back). Votes kept (one per few minutes, saved with the learning); once clear, flow() adds the car
to the grid itself. Until then the fuse guard makes the same check each minute (carspeed.py).
"""

from __future__ import annotations

from typing import Any

MIN_EV_W = 1500.0  # the car must take this much for a vote: small draws drown in the house's own ups and downs
VOTE_S = 180.0  # at most one vote every 3 minutes
CLEAR = 4  # votes needed one way, and three times the other


def missing(grid: float, ev: float, pv: float | None, batt: float | None, watched: float = 0.0) -> bool:
    """The meter can't have the car in it: what would be left for the house is well below nothing (a house never
    gives power back). Can't be fooled by a house sensor that has the car in it - that only makes the house bigger."""
    left = grid - ev - float(batt or 0.0) - watched + float(pv or 0.0)
    return ev >= MIN_EV_W and left < -max(300.0, 0.3 * ev)


def watch(votes: dict[str, Any], flow: dict[str, Any], now: float) -> None:
    """One vote from a flow (before flow() added the car to the grid): "in" the meter or "out" of it."""
    if not flow.get("grid_measured") or flow.get("ev_est") or flow.get("ev_grid_added"):
        return
    ev, grid, house, pv = flow.get("ev"), flow.get("grid"), flow.get("house"), flow.get("pv")
    if ev is None or grid is None or float(ev) < MIN_EV_W:
        return
    if now - float(votes.get("t") or 0.0) < VOTE_S:
        return
    batt = float(flow.get("battery") or 0.0)
    watched = sum(float(x.get("power") or 0.0) for x in flow.get("watched") or [])
    ev = float(ev)
    if missing(float(grid), ev, pv, batt, watched):
        votes["out"] = int(votes.get("out") or 0) + 1
    elif house is not None and abs((float(grid) - ev - batt - watched + float(pv or 0.0)) - float(house)) < 0.25 * ev:
        votes["in"] = int(votes.get("in") or 0) + 1  # with the car taken off, the meter shows the house
    else:
        return  # doesn't add up either way - another sensor is off, don't guess
    votes["t"] = now


def outside(votes: dict[str, Any] | None) -> bool:
    """The meter doesn't see the car - clear from the votes."""
    o, i = int((votes or {}).get("out") or 0), int((votes or {}).get("in") or 0)
    return o >= CLEAR and o > 3 * i
