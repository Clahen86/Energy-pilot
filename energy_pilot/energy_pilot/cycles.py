"""The battery's round trip from whole charges and discharges, matched per percent point.

The plan's choice to buy from the grid hangs on this number, so it must be right and steady. Short jumps (acsteps.py)
see the inverter's loss at one moment; this counts every percent point the battery really went up or down:

- charging: what came from the grid for the point, less what the house used meanwhile - its level from the still
  samples nearest before and after the point, in between by time (the house's sensor is often worked out from the
  battery's, not measured; and the house uses less at 3 than at 23);
- discharging: what the battery gave for the point, times its share that reached the house at that power (acsteps.py
  measures that share on the grid when the battery starts or stops).

Each point (42→43 %, 43→44 % …) keeps its own last readings both ways, so the round trip compares the same points up
and down - a battery whose percent is uneven (more kWh per point near full) doesn't tilt it. Only clean points count:
the battery running the same way for the whole point with no pause, no sun, no car, every sample there. The number is
used once enough points and days are seen; the last good one is kept when no new ones come.
"""

from __future__ import annotations

import math
import time
from datetime import datetime, tzinfo
from statistics import median
from typing import Any, Callable

KEEP = 12  # readings kept per point and way
MIN_EACH = 3  # readings a point needs both ways before it counts
MIN_POINTS = 30  # matched points before the number is used
MIN_DAYS = 5  # different days the matched points were seen on, each way
LOW, HIGH = 0.75, 0.97  # never outside these
MAX_GAP_S = 45  # samples come every 30 s: one missed and the point is not whole
RUN_W = 100  # the battery runs: above this
IDLE_W = 30  # the battery, the sun and the car stand still: below this
REACH_S = 4 * 3600  # the house's level: from still samples at most this far before and after a charge point
GROUP_S = 600  # ... the ten minutes of them nearest to it
GROUP_MIN = 5  # ... at least this many samples
IDLE_KEEP_S = 9 * 3600  # still samples kept
MAX_SPREAD = 0.15  # self-check: the points' middle half may differ this much
MAX_DRIFT = 0.04  # ... the older and newer days this much
MAX_APART = 0.08  # ... and the jumps' own measure (acsteps.py) this much


class CycleMeter:
    def __init__(self, state: dict[str, Any], tz: tzinfo | Callable[[], tzinfo] | None = None) -> None:
        self.s = state.setdefault("cycles", {"in": {}, "out": {}, "last": None})
        self.tz = tz
        self.other: Callable[[], float | None] | None = None  # the jumps' own round trip, to check against (engine.py)
        self._idle: list[tuple[float, float]] = []  # (t, grid) while everything stood still
        self._run: dict[str, Any] | None = None  # way, soc at the last crossing, what was counted since, clean
        self._pending: list[dict[str, Any]] = []  # charge points waiting for the house's level after them

    def reset(self) -> None:
        """A sample that can't be used (no measured grid, a sensor away): the point under way is not whole."""
        self._run = None

    # ---------- watching (every 30 s, main.py) ----------

    def see(self, t: float, f: dict[str, Any], share_out: Callable[[float], float | None]) -> str | None:
        """One sample of the flow. Returns "in"/"out" when a clean point was just counted."""
        has = f.get("has") or {}
        try:
            grid, batt, soc = float(f["grid"]), float(f["battery"]), float(f["soc"])
            # a sun or car sensor that is there but has no value right now: unknown, not zero
            if (has.get("pv") and f.get("pv") is None) or (has.get("ev") and f.get("ev") is None):
                raise ValueError
            pv, ev = float(f.get("pv") or 0.0), float(f.get("ev") or 0.0)
        except (KeyError, TypeError, ValueError):
            self._run = None
            return None
        if not all(math.isfinite(x) for x in (grid, batt, soc, pv, ev)) or not 0 <= soc <= 100:
            self._run = None
            return None
        soc_i = int(round(soc))
        if abs(batt) < IDLE_W and pv < IDLE_W and ev < IDLE_W:
            self._idle = [x for x in self._idle if t - x[0] <= IDLE_KEEP_S] + [(t, grid)]
        counted = self._settle(t)
        way = "in" if batt > RUN_W else "out" if batt < -RUN_W else None
        r = self._run
        if way is None or r is None or t - r["t"] > MAX_GAP_S or way != r["way"]:
            # Still, the first sample, a gap or the other way: a new run begins. Its first point is not whole (it
            # began somewhere inside it): only the points between two crossings it sees running count.
            self._run = {"way": way, "soc": soc_i, "kwh": 0.0, "h": 0.0, "tw": 0.0, "clean": False, "t": t} if way else None
            return counted
        dt = t - r["t"]
        r["t"] = t
        if pv >= IDLE_W or ev >= IDLE_W:
            r["clean"] = False  # the sun or the car moved the grid too: this point says nothing
        if way == "in":
            # The grid's energy while charging, and for how long: the house's share is taken off once its level
            # before and after the point is known (_settle).
            r["kwh"] += grid * dt / 3600 / 1000
            r["h"] += dt / 3600
            r["tw"] += t * dt
        else:
            sh = share_out(abs(batt))
            if sh is None:
                r["clean"] = False
            else:
                r["kwh"] += -batt * sh * dt / 3600 / 1000
        step = soc_i - r["soc"]
        if step == 0:
            return counted
        if r["clean"] and step == (1 if way == "in" else -1):
            point = str(min(soc_i, r["soc"]))  # the point between the two levels
            if way == "in":
                if r["h"] > 0:
                    self._pending.append({"t": r["tw"] / (r["h"] * 3600), "kwh": r["kwh"], "h": r["h"], "point": point})
            elif r["kwh"] > 0:
                self._add("out", point, r["kwh"], t)
                counted = "out"
        r.update(soc=soc_i, kwh=0.0, h=0.0, tw=0.0, clean=step == (1 if way == "in" else -1))
        return counted

    def _day(self, t: float) -> str:
        tz = self.tz() if callable(self.tz) else self.tz
        return datetime.fromtimestamp(t, tz).strftime("%Y-%m-%d")

    def _add(self, way: str, point: str, kwh: float, t: float) -> None:
        if round(kwh, 4) < 0.001:
            return  # a point of (nearly) nothing is a reading gone wrong, not a battery
        rows = self.s[way].setdefault(point, [])
        rows.append([round(kwh, 4), self._day(t)])  # the day the point was seen on (the house's own time zone)
        del rows[:-KEEP]
        self._remember()

    def _level(self, t: float, side: int) -> tuple[float, float] | None:
        """The house's level on one side of t: the still samples nearest to it (before: -1, after: +1) - (time, W)."""
        near = [x for x in self._idle if (x[0] < t if side < 0 else x[0] > t) and abs(x[0] - t) <= REACH_S]
        if not near:
            return None
        edge = max(near)[0] if side < 0 else min(near)[0]
        group = [g for x, g in near if abs(x - edge) <= GROUP_S]
        if len(group) < GROUP_MIN:
            return None
        return edge, median(group)

    def _settle(self, now: float) -> str | None:
        """Charge points whose house level before and after is known: the house's share (in between, by time) off."""
        done = None
        keep = []
        for pt in self._pending:
            before, after = self._level(pt["t"], -1), self._level(pt["t"], +1)
            if before and after and now - after[0] >= GROUP_S:  # the level after has had its few minutes
                (t0, g0), (t1, g1) = before, after
                ref = g0 + (g1 - g0) * (pt["t"] - t0) / (t1 - t0) if t1 > t0 else g0
                kwh = pt["kwh"] - ref * pt["h"] / 1000
                if kwh > 0:  # nothing (or less) left for the battery: the house's level was wrong - not counted
                    self._add("in", pt["point"], kwh, pt["t"])
                    done = "in"
            elif now - pt["t"] <= REACH_S + GROUP_S:
                keep.append(pt)  # still waiting for the battery to stand still after it
        self._pending = keep[-200:]
        return done

    def house_ref(self, t: float) -> float | None:
        """What the house used just before t: the grid while everything stood still."""
        lv = self._level(t, -1)
        return lv[1] if lv else None

    # ---------- the number ----------

    @staticmethod
    def _vals(rows: list) -> list[float]:
        return [float(r[0]) for r in rows]

    def estimate(self) -> dict[str, Any]:
        """{rt, points, days, spread} - rt None until there are enough matched points and days."""
        a, b = self.s.get("in") or {}, self.s.get("out") or {}
        pts = sorted((p for p in a if p in b and len(a[p]) >= MIN_EACH and len(b[p]) >= MIN_EACH
                      and median(self._vals(a[p])) > 0 and median(self._vals(b[p])) > 0), key=int)
        # days counted on the matched points only, each way
        days = min(len({r[1] for p in pts for r in a[p]}), len({r[1] for p in pts for r in b[p]})) if pts else 0
        out: dict[str, Any] = {"rt": None, "points": len(pts), "days": days, "need": MIN_POINTS, "need_days": MIN_DAYS,
                               "seen": len(set(a) & set(b)),  # points seen both ways at least once (the panel's progress)
                               # days with readings both ways - shown while no point has enough yet
                               "seen_days": min(len({r[1] for v in a.values() for r in v}), len({r[1] for v in b.values() for r in v}))}
        if not pts:
            return out
        kin = sum(median(self._vals(a[p])) for p in pts)
        kout = sum(median(self._vals(b[p])) for p in pts)
        if kin <= 0:
            return out
        rt = kout / kin
        ratios = sorted(median(self._vals(b[p])) / median(self._vals(a[p])) for p in pts)
        if len(ratios) >= 4:
            q = len(ratios) // 4
            out["spread"] = round(ratios[-q - 1] - ratios[q], 3)  # how much the points disagree (middle half)
        out["raw"] = round(rt, 3)
        if len(pts) < MIN_POINTS or days < MIN_DAYS:
            return out
        # Self-checks: a number that fails one isn't used (the last good one, or the plan's own, is) - and the reason
        # is shown and sent with the stats, so a sensor that misleads it is seen.
        check = None
        if not LOW <= rt <= HIGH:
            check = "outside"  # no real battery and inverter does this
        elif out.get("spread", 0.0) > MAX_SPREAD:
            check = "spread"  # the points disagree: something else moves the grid while it measures
        else:
            halves = self._halves(a, b, pts)
            if halves is not None:
                out["old"], out["new"] = halves
                if abs(halves[0] - halves[1]) > MAX_DRIFT:
                    check = "drift"  # the older and newer days disagree: a sensor or the battery changed
            other = self.other() if callable(self.other) else None
            if check is None and other is not None:
                out["other"] = round(other, 3)
                if abs(rt - other) > MAX_APART:
                    check = "apart"  # far from the jumps' own measure (acsteps.py): one of them is wrong
        out["check"] = check
        if check is None:
            out["rt"] = round(rt, 3)
        return out

    def _halves(self, a: dict, b: dict, pts: list[str]) -> tuple[float, float] | None:
        """The round trip from the older days and from the newer days apart - they must agree."""
        days = sorted({r[1] for p in pts for r in a[p]} | {r[1] for p in pts for r in b[p]})
        if len(days) < 4:
            return None
        cut = days[len(days) // 2]
        res = []
        for keep in (lambda d: d < cut, lambda d: d >= cut):
            kin = kout = 0.0
            n = 0
            for p in pts:
                i = [float(r[0]) for r in a[p] if keep(r[1])]
                o = [float(r[0]) for r in b[p] if keep(r[1])]
                if i and o:
                    kin, kout, n = kin + median(i), kout + median(o), n + 1
            if n < MIN_POINTS // 2 or kin <= 0:
                return None
            res.append(round(kout / kin, 3))
        return res[0], res[1]

    def _remember(self) -> None:
        e = self.estimate()
        if e["rt"] is not None:
            self.s["last"] = {"rt": e["rt"], "t": int(time.time()), "points": e["points"]}

    def round_trip(self) -> float | None:
        """The number the plan uses: the current one when there is enough, else the last good one."""
        e = self.estimate()
        if e["rt"] is not None:
            return e["rt"]
        last = self.s.get("last") or {}
        return float(last["rt"]) if last.get("rt") else None
