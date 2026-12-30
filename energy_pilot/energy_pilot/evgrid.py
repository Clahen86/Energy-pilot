"""Does the grid meter see the car? Some chargers are wired before the inverter's own meter (a Sofar's or a Solis'
CT on the inverter's branch, #346): the meter shows 0.5 kW while the car takes 6 kW from the grid beside it. The
fuse guard took the meter's word, saw room for the car and gave it 32 A - 6.7 kW on a 6 kVA contract.

Learned from the flow itself: while the car draws a good deal, a meter showing less than the car alone takes can't
have it in it (a house never gives power back). Votes kept (one per few minutes, saved with the learning); once clear, flow() adds the car
to the grid itself. Until then the fuse guard makes the same check each minute (carspeed.py).

The votes go on from the meter's own value after that, and "in" votes take a wrong "out" back (#437: a Victron
VM-3P75CT that does see the car got "out" votes while the battery started giving the car 10 kW - its power sensor a
little behind the meter - and the car was counted twice, 22 kW shown on a 16 kW limit). Only steady minutes vote.
The owner's own "Grid meter sees the car: Yes / No" (settings ev_in_grid) goes before the votes.
"""

from __future__ import annotations

from typing import Any

MIN_EV_W = 1500.0  # the car must take this much for a vote: small draws drown in the house's own ups and downs
VOTE_S = 180.0  # at most one vote every 3 minutes
CLEAR = 4  # votes needed one way, and three times the other
CAP = 12  # votes kept each way: a vote one way also takes one off the other, so a wrong side can be talked back
STEADY_S = 120.0  # battery, meter and car this long within STEADY_W of each other: a sensor behind the others can't vote
STEADY_W = 400.0


def missing(grid: float, ev: float, pv: float | None, batt: float | None, watched: float = 0.0) -> bool:
    """The meter can't have the car in it: what would be left for the house is well below nothing (a house never
    gives power back). Can't be fooled by a house sensor that has the car in it - that only makes the house bigger."""
    left = grid - ev - float(batt or 0.0) - watched + float(pv or 0.0)
    return ev >= MIN_EV_W and left < -max(300.0, 0.3 * ev)


def watch(votes: dict[str, Any], flow: dict[str, Any], now: float) -> None:
    """One vote from a flow: "in" the meter or "out" of it - from the meter's own value (grid_raw), also once flow()
    adds the car to the grid (a wrong "out" kept for good before, #437)."""
    if not flow.get("grid_measured") or flow.get("ev_est"):
        return
    ev, house, pv = flow.get("ev"), flow.get("house"), flow.get("pv")
    grid = flow.get("grid_raw") if flow.get("ev_grid_added") else flow.get("grid")
    if ev is None or grid is None or float(ev) < MIN_EV_W:
        votes.pop("p", None)
        return
    batt = float(flow.get("battery") or 0.0)
    ev, grid = float(ev), float(grid)
    # Steady first (#437): the battery starting to give the car 10 kW shows on the meter at once, on the battery's own
    # sensor a little later - in between the meter looked as if it couldn't have the car in it.
    p = votes.get("p")
    tol = max(STEADY_W, 0.1 * ev)
    if not (isinstance(p, list) and len(p) == 4 and all(abs(float(a) - b) < tol for a, b in zip(p[1:], (batt, grid, ev)))
            and now >= float(p[0])):
        votes["p"] = [now, batt, grid, ev]
        return
    if now - float(p[0]) < STEADY_S:
        return
    if now - float(votes.get("t") or 0.0) < VOTE_S:
        return
    watched = sum(float(x.get("power") or 0.0) for x in flow.get("watched") or [])
    if missing(grid, ev, pv, batt, watched):
        side, other = "out", "in"
    elif house is not None and abs((grid - ev - batt - watched + float(pv or 0.0)) - float(house)) < 0.25 * ev:
        # with the car taken off, the meter shows the house (a house sensor with the car in it is already without it
        # in the flow, when it is known to have it - ev_in_house)
        side, other = "in", "out"
    else:
        return  # doesn't add up either way - another sensor is off, don't guess
    votes[side] = min(CAP, int(votes.get(side) or 0) + 1)
    votes[other] = max(0, min(CAP, int(votes.get(other) or 0)) - 1)  # (counts from before the cap, too)
    votes["t"] = now
    votes["side"] = "out" if outside(votes) else "in"


def outside(votes: dict[str, Any] | None) -> bool:
    """The meter doesn't see the car - clear from the votes. Once "out", it stays so until "in" has as many (it takes
    clear "out" votes to go there, and a wrong "out" counts the car twice)."""
    v = votes or {}
    o, i = int(v.get("out") or 0), int(v.get("in") or 0)
    if v.get("side") == "out":
        return o > i
    return o >= CLEAR and o > 3 * i


def chosen(settings: dict[str, Any] | None) -> bool | None:
    """The owner's "Grid meter sees the car": True (yes), False (no) or None (found by itself)."""
    v = (settings or {}).get("ev_in_grid")
    return None if v is None else bool(v)


def add_car(settings: dict[str, Any] | None, votes: dict[str, Any] | None) -> bool:
    """flow() adds the car to the grid: the owner said the meter doesn't see it, or the votes say so."""
    c = chosen(settings)
    return (not c) if c is not None else outside(votes)
