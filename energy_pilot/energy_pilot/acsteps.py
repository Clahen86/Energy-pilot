"""The battery's real round trip, measured on the grid.

Many inverters report the battery's power on the battery side, so what they say goes in and out misses the inverter's
own loss (a Growatt SPH: 111 % "round trip" from its own numbers). The grid meter is honest: when the battery starts
or stops, the grid jumps by what the battery really takes or gives - the house doesn't change in that same moment.
Each clean jump gives the share grid/battery for that way; the medians correct the kWh per percent point the battery
learner has seen (blend.BatteryLearner), and their ratio is the round trip from socket to socket.

Step 2 (0.127): the plan uses it, little by little - from a few jumps each way it moves from what the plan had
(the type's, or the learner's) towards the measured round trip as more jumps come, within 75-97 %.
"""

from __future__ import annotations

from statistics import median
from typing import Any

KEEP = 40  # jumps kept per way
NEED = 8  # jumps per way before a number is shown
START = 3  # jumps per way before the plan begins to lean on it
LEAN = 8  # how fast: with n jumps on the thinner side it counts n / (n + LEAN)
LOW, HIGH = 0.75, 0.97  # never outside these, whatever one odd set of jumps says
MIN_JUMP_W = 700
MAX_GAP_S = 75  # samples further apart than this don't make a jump
STEADY_BATT_W = 100
STEADY_GRID_W = 150
STEADY_OTHER_W = 100  # car and sun must stay put across the jump
HIGH_W = 2000  # a jump this big counts as "high power"
BAND_MIN = 5  # jumps of one size before that size has its own share (cycles.py)


def _steady(a: dict[str, float], b: dict[str, float]) -> bool:
    return abs(a["batt"] - b["batt"]) < STEADY_BATT_W and abs(a["grid"] - b["grid"]) < STEADY_GRID_W


class AcSteps:
    def __init__(self, state: dict[str, Any]) -> None:
        self.s = state.setdefault("ac_steps", {"in": [], "out": []})
        self.win: list[dict[str, float]] = []

    def see(self, t: float, f: dict[str, Any]) -> tuple[str, float] | None:
        """A sample of the flow (every 30 s). Returns (way, share) when a clean jump was just seen."""
        try:
            x = {"t": float(t), "grid": float(f["grid"]), "batt": float(f["battery"]),
                 "ev": float(f.get("ev") or 0.0), "pv": float(f.get("pv") or 0.0)}
        except (KeyError, TypeError, ValueError):
            self.win = []
            return None
        if self.win and x["t"] - self.win[-1]["t"] > MAX_GAP_S:
            self.win = []
        self.win = (self.win + [x])[-4:]
        if len(self.win) < 4:
            return None
        s0, s1, s2, s3 = self.win
        if not (_steady(s0, s1) and _steady(s2, s3)):
            return None
        for k in ("ev", "pv"):
            vals = [s[k] for s in self.win]
            if max(vals) - min(vals) >= STEADY_OTHER_W:
                return None
        db = (s2["batt"] + s3["batt"]) / 2 - (s0["batt"] + s1["batt"]) / 2
        dg = (s2["grid"] + s3["grid"]) / 2 - (s0["grid"] + s1["grid"]) / 2
        if abs(db) < MIN_JUMP_W:
            return None
        bs = [s["batt"] for s in self.win]
        way = "in" if min(bs) >= -50 else "out" if max(bs) <= 50 else None
        if way is None:
            return None  # from charging straight to discharging: the two losses mixed
        share = dg / db
        self.win = [s2, s3]  # the same jump isn't counted twice
        if not 0.6 <= share <= 1.4 or abs(share - 1.0) <= 0.003:
            return None  # something else in the house moved too - or exactly 1:1, a grid worked out, not measured
        lo_b = min(abs((s0["batt"] + s1["batt"]) / 2), abs((s2["batt"] + s3["batt"]) / 2))
        # [share, jump, from or to still]: only a start or a stop measures the loss at that power (cycles.py)
        self.s[way] = (self.s.get(way) or [])[-(KEEP - 1):] + [[round(share, 3), round(abs(db)), int(lo_b < 50)]]
        return way, share

    def share_out(self, power_w: float) -> float | None:
        """The share of what the battery gives that reaches the house, at this power (cycles.py): the jumps of about
        this size (below 1 kW, 1-2 kW, above 2 kW) once there are BAND_MIN of them, else all of them once NEED."""
        rows = _measured(self.s.get("out"))
        lo, hi = (0, 1000) if power_w < 1000 else (1000, 2000) if power_w < 2000 else (2000, 1e9)
        band = [r[0] for r in rows if len(r) > 2 and r[2] and lo <= r[1] < hi]  # starts and stops at this power
        if len(band) >= BAND_MIN:
            return median(band)
        return median(r[0] for r in rows) if len(rows) >= NEED else None

    def shares(self) -> tuple[float, float, int] | None:
        """(grid/battery when charging, when discharging, jumps on the thinner side), once there are enough."""
        a, b = _measured(self.s.get("in")), _measured(self.s.get("out"))
        if len(a) < NEED or len(b) < NEED:
            return None
        return median(x[0] for x in a), median(x[0] for x in b), min(len(a), len(b))

    def blended(self, base: float, pp: tuple[float, float, int] | None) -> float:
        """The round trip the plan uses: base until there are START jumps each way, then leaning towards the measured
        one with every jump (n / (n + LEAN)), kept within LOW-HIGH."""
        # (a jump of exactly 1:1 is a grid worked out from the others, not measured - never counted here)
        a, b = _measured(self.s.get("in")), _measured(self.s.get("out"))
        n = min(len(a), len(b))
        if n < START or not pp:
            return base
        rt = (pp[1] * median(x[0] for x in b)) / (pp[0] * median(x[0] for x in a))
        if not 0.5 <= rt <= 1.0:
            return base  # not a round trip at all (a computed grid, a wrong sign): not used
        w = n / (n + LEAN)
        return round(min(HIGH, max(LOW, (1 - w) * base + w * rt)), 3)

    def round_trip(self, pp: tuple[float, float, int] | None) -> float | None:
        """Socket to socket: the battery's kWh per point out (corrected) over in (corrected). pp from BatteryLearner."""
        sh = self.shares()
        if not sh or not pp:
            return None
        rt = (pp[1] * sh[1]) / (pp[0] * sh[0])
        return round(rt, 3) if 0.5 <= rt <= 1.0 else None

    def info(self, pp: tuple[float, float, int] | None) -> dict[str, Any]:
        a, b = _measured(self.s.get("in")), _measured(self.s.get("out"))
        out: dict[str, Any] = {"in": len(a), "out": len(b), "need": NEED, "round_trip": self.round_trip(pp),
                               "start": START}
        if sh := self.shares():
            out.update(share_in=round(sh[0], 3), share_out=round(sh[1], 3))
        for way, rows in (("in", a), ("out", b)):  # low and high power apart: the inverter's fixed loss weighs at low
            lo, hi = [r[0] for r in rows if r[1] < HIGH_W], [r[0] for r in rows if r[1] >= HIGH_W]
            if len(lo) >= 5:
                out[f"{way}_low"] = round(median(lo), 3)
            if len(hi) >= 5:
                out[f"{way}_high"] = round(median(hi), 3)
        return out


def _measured(jumps: list | None) -> list:
    """The jumps a grid meter measured: one of exactly 1:1 is a grid worked out from the others (from before 0.127)."""
    return [x for x in jumps or [] if abs(x[0] - 1.0) > 0.003]
