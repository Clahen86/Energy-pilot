"""Energy Pilot covers the house itself - for a battery without a meter of its own (a Marstek Venus without its CT or P1
reader can't see the house, so its own self-consumption idles: #138 on the reports).

In the plan's "normal" hours the battery is told, every 10 seconds at most, to discharge what the house buys from the
grid (Home Assistant's own grid meter), less a small cushion so it never sells by mistake. Gentle on purpose: a step up
of at most 300 W a time, nothing written for a change under 50 W, a start only once the house buys 150 W, and 0 W the
moment the grid meter goes quiet. Only the power is written while it follows - the mode is set once (the Marstek's
relay clicks when it goes in and out of idle). The power registers are in the battery's RAM; its maximum-power ones
(flash) are never touched. Off by default: the user turns it on.
"""

from __future__ import annotations

from typing import Any

CUSHION_W = 100  # the house still buys this little: no export from a meter or battery lagging behind
DEADBAND_W = 50
STEP_UP_W = 300  # up at most this much a write - down at once (no export)
START_W = 150  # from standing still only when the house buys this much
EVERY_S = 10.0  # at most one write a battery in this time
STALE_S = 60.0  # a grid meter not heard from this long: the batteries to 0 W


def target(prev_w: float, grid_w: float | None, discharge_w: float, max_w: float) -> float:
    """The batteries' discharge together (W): what they give now plus what the house buys, less the cushion."""
    if grid_w is None or max_w <= 0:
        return 0.0
    want = max(0.0, discharge_w + grid_w - CUSHION_W)  # grid: + buying
    if prev_w <= 0 and want < START_W:
        return 0.0
    want = min(want, max_w)
    if want > prev_w:
        want = min(want, prev_w + STEP_UP_W)
    return float(round(want / 10) * 10)


def split(total: float, packs: list[dict[str, Any]]) -> dict[str, float]:
    """Each battery's share by the power it can give - one at its minimum gives nothing, its share goes to the others.
    One whose level can't be read gives nothing either: it stands at 0 W, never left discharging blind (#119 - a Marstek
    whose Modbus link dropped went on following the house). packs: [{"part", "max_w", "soc", "min_soc"}]."""
    ok = [p for p in packs if p["max_w"] > 0 and p.get("soc") is not None and p["soc"] > float(p.get("min_soc") or 0) + 0.5]
    out = {p["part"]: 0.0 for p in packs}
    left, pool = max(0.0, total), list(ok)
    while left > 1 and pool:
        cap = sum(p["max_w"] - out[p["part"]] for p in pool)
        if cap <= 0:
            break
        give = min(left, cap)
        for p in pool:
            room = p["max_w"] - out[p["part"]]
            out[p["part"]] += min(room, give * room / cap)
        left = max(0.0, total - sum(out.values()))
        pool = [p for p in pool if p["max_w"] - out[p["part"]] > 1]
    return {k: float(round(v / 10) * 10) for k, v in out.items()}


def write_due(prev_w: float, new_w: float, since_s: float) -> bool:
    """Write now? A change past the dead band (always to 0 - no export), and not sooner than EVERY_S."""
    if new_w == prev_w:
        return False
    if new_w <= 0 < prev_w:
        return True  # to 0 at once
    return since_s >= EVERY_S and abs(new_w - prev_w) >= DEADBAND_W
