"""What the power in the battery cost, and what the battery really saved - measured, not estimated.

Every half minute, from the live flow (battery, sun, house, grid):

What the battery holds and what it cost - the same way a weighted average works:
- charging from the grid: the kWh stored get the price paid (the loss in the battery is in it, as only what is
  stored counts)
- charging from the sun: free by default; or, if chosen, worth what the power could have been sold for
- discharging: kWh and cost go down in the same proportion, so the average price stands still
- an empty battery (down at its minimum) starts over at nothing
If another system already keeps this (your AppDaemon's average battery cost), its number is shown instead, so the
two never disagree.

What the battery saved: each moment, what the grid cost with the battery, against what it would have cost
without it (the same house and sun, the battery taken out). Kept per day, so today, this month, this year and in
all are measured on what was really bought and sold.
"""

from __future__ import annotations

from . import safefile

from datetime import datetime, timedelta
import json
import math
from pathlib import Path
from typing import Any

MAX_GAP_H = 0.1  # a longer gap (restart) isn't counted as one long step
MAX_BATT_W = 50_000  # a home battery never moves more - a reading above it is a wrong unit, not power


STORED_DOUBT = 0.5  # the power left in the battery at the day's end: worth its cost, give or take a half
HOURS_KEEP_D = 90  # the savings hour by hour are kept this long (the spreadsheet, #337) - days for two years

class Ledger:
    def __init__(self, data_dir: Path) -> None:
        self.file = data_dir / "energy_pilot_ledger.json"
        self.state: dict[str, Any] = {"stored_kwh": 0.0, "stored_cost": 0.0, "days": {}, "since": None}
        try:
            self.state.update(safefile.read_json(self.file))
        except (OSError, ValueError):
            pass
        self._seed_all()
        self._repair()
        self._at: datetime | None = None
        self._saved_at = 0.0

    def _seed_all(self) -> None:
        """Sun and battery came later (0.89): the days before it start with what the battery saved - the sun's own
        part wasn't measured then, so it's a little low for them, but it never shows less than the battery alone."""
        s = self.state
        if s.get("all_seeded") or not s.get("since"):
            return
        # 0.89.0 counted sun and battery only from the moment it started: that day also gets the battery's saving
        # from before (the battery's part after it is then counted twice - a little, and only for that one day)
        first = s["days"].get(s.get("all_since") or "")
        if first and "all" in first:
            first["all"] += first.get("saved", 0.0)
        for day in s["days"].values():
            if "all" not in day:
                day["all"] = day.get("saved", 0.0)
        s["older_all"] = s.get("older", 0.0)
        s["all_since"] = s["since"]
        s["all_seeded"] = True

    def _repair(self) -> None:
        """Once: a day saved far more than any other (a battery read in the wrong unit for a while - W taken as kW -
        made "without the battery" thousands) isn't a saving. Such a day counts as nothing rather than a wrong number."""
        s = self.state
        if s.get("repaired_units"):
            return
        s["repaired_units"] = True
        days = s.get("days", {})
        if len(days) < 5:
            return
        for key, day in days.items():
            others = sorted(abs(d.get("saved", 0.0)) for k, d in days.items() if k != key)
            typical = max(others[len(others) // 2], 1.0)
            if abs(day.get("saved", 0.0)) > 20 * typical:
                day["saved"] = day["all"] = 0.0
                day["repaired"] = True

    def save(self) -> None:
        try:
            safefile.write_json(self.file, self.state, backup=True, indent=1)
        except OSError:
            pass

    def tick(self, now: datetime, flow: dict[str, Any], price: float | None, sell: float, capacity_kwh: float,
             min_soc: float, efficiency: float, solar_value: str = "free", max_charge_kw: float = 3.0,
             max_discharge_kw: float = 3.0, counted: tuple[float, float] | None = None) -> None:
        """counted: kWh into and out of the battery since the last tick from its own counters (battcount.py),
        when they are trusted - then those instead of the power times the time (nothing missed in between)."""
        prev, self._at = self._at, now
        if prev is not None and getattr(prev, "tzinfo", None) is not None and now.tzinfo is not None:
            # real time between the two, in UTC: the same zone's wall clock goes back an hour at the autumn change
            from datetime import timezone as _utc

            prev = prev.astimezone(_utc.utc)  # (two zones: Python subtracts them in UTC)
        if prev is not None and (now - prev).total_seconds() > 360:
            self.state.pop("under_since", None)  # the half hour of standing still must be seen, tick by tick
        if prev is None or price is None:
            self.state.pop("under_since", None)
            return
        hours = (now - prev).total_seconds() / 3600
        if not 0 < hours <= MAX_GAP_H:
            return
        batt, pv = flow.get("battery"), flow.get("pv") or 0.0
        if batt is None or flow.get("soc") is None:
            self.state.pop("under_since", None)  # not seen: the half hour of standing still starts again
        if batt is not None and abs(batt) > max(MAX_BATT_W, 3000 * max(max_charge_kw, max_discharge_kw)):
            return  # an impossible reading (a wrong unit) - not counted
        house, ev, soc, grid = flow.get("house") or 0.0, flow.get("ev") or 0.0, flow.get("soc"), flow.get("grid")
        s = self.state
        s["since"] = s.get("since") or now.date().isoformat()
        k_in = k_out = None
        if counted is not None:
            k_in, k_out = max(0.0, counted[0]), max(0.0, counted[1])
            s["measured"] = "counters"
        else:
            s["measured"] = "power"
        if batt is not None or counted is not None:
            charging = (k_in is not None and k_in > 0.0005) or (k_in is None and batt is not None and batt > 20)
            discharging = (k_out is not None and k_out > 0.0005) or (k_out is None and batt is not None and batt < -20)
            if charging:  # charging: what the sun has left over first, the rest from the grid
                kwh = k_in if k_in is not None else batt / 1000 * hours
                # A counter measures what went into the battery itself; the power the old way (its loss on both legs)
                sun_kwh = min(kwh, max(0.0, pv - house - ev) / 1000 * hours * (math.sqrt(efficiency) if k_in is not None else 1.0))
                # (a counter's kWh are what got into the battery: the sun's share of them is what's left after its loss)
                grid_kwh = kwh - sun_kwh
                leg = math.sqrt(efficiency)
                if k_in is not None:  # in the battery already; from the grid it took a little more (the inverter's loss)
                    s["stored_kwh"] += kwh
                    s["stored_cost"] += grid_kwh / leg * price + (sun_kwh / leg * sell if solar_value == "sell" else 0.0)
                else:
                    s["stored_kwh"] += kwh * leg  # only what ends up in the battery
                    s["stored_cost"] += grid_kwh * price + (sun_kwh * sell if solar_value == "sell" else 0.0)
                into = 1.0 if k_in is not None else leg  # (a counter's kWh are in the battery already)
                s["stored_sun"] = s.get("stored_sun", 0.0) + sun_kwh * into  # how much of it is sun
                s["sun_seen"] = s.get("sun_seen", 0.0) + kwh * into  # charged since this was kept
            if discharging:
                s["out_at"] = now.isoformat()
            if discharging and s["stored_kwh"] > 0:  # discharging: the average stays
                out = k_out if k_out is not None else -batt / 1000 * hours / math.sqrt(efficiency)
                keep = max(0.0, 1 - out / s["stored_kwh"])
                s["stored_kwh"] *= keep
                s["stored_cost"] *= keep
                s["stored_sun"] = s.get("stored_sun", 0.0) * keep
                s["est_kwh"] = s.get("est_kwh", 0.0) * keep  # an estimated part goes as it is used
            if soc is not None and capacity_kwh:
                out_at = s.get("out_at")
                emptied = out_at is not None and (now - datetime.fromisoformat(out_at)).total_seconds() <= 900
                if soc <= min_soc + 1 and (emptied or s.get("low_since")):
                    # Empty: a new round - but only after a few minutes, so one wrong reading (0 % for a moment
                    # when the inverter reconnects) doesn't throw away what the power in the battery cost; and only
                    # when it got there by discharging (a reserve raised to the level now takes nothing out of it).
                    since = s.get("low_since") or now.isoformat()
                    s["low_since"] = since
                    if (now - datetime.fromisoformat(since)).total_seconds() >= 300:
                        s["stored_kwh"] = s["stored_cost"] = s["stored_sun"] = 0.0
                        s["est_kwh"] = 0.0
                        s["sun_seen"] = 1e9  # a new round: all of it is measured
                else:
                    s.pop("low_since", None)
                usable = max(0.0, soc - min_soc) / 100 * capacity_kwh
                # Less than the battery's level says (a charge it missed, power that was there before it began):
                # the gap is taken in - at the price of what is in it, or the price now - and shown as estimated.
                # Only when it has said so for half an hour, and more than a rounding of the level.
                idle = abs(batt or 0.0) < 150 and not charging and not discharging  # the level settled: no flow
                under = idle and soc > min_soc + 1 and s["stored_kwh"] < usable * 0.85 - 0.2
                if under:  # half an hour standing still with the gap, in a row (any flow starts it again)
                    since = s.get("under_since") or now.isoformat()
                    s["under_since"] = since
                    if (now - datetime.fromisoformat(since)).total_seconds() >= 1800:
                        gap = usable - s["stored_kwh"]
                        each = s["stored_cost"] / s["stored_kwh"] if s["stored_kwh"] > 0.3 else price
                        s["stored_kwh"] += gap
                        s["stored_cost"] += gap * each
                        s["est_kwh"] = s.get("est_kwh", 0.0) + gap
                        s.pop("under_since", None)
                else:
                    s.pop("under_since", None)
                over = soc > min_soc + 1 and s["stored_kwh"] > soc / 100 * capacity_kwh * 1.05
                if over:  # never more than the battery holds - when the level has said so for a few minutes
                    since = s.get("over_since") or now.isoformat()
                    s["over_since"] = since
                    if (now - datetime.fromisoformat(since)).total_seconds() >= 300:
                        keep = soc / 100 * capacity_kwh / s["stored_kwh"]
                        s["stored_kwh"] *= keep
                        s["stored_cost"] *= keep
                        s["stored_sun"] = s.get("stored_sun", 0.0) * keep
                        s["est_kwh"] = s.get("est_kwh", 0.0) * keep
                else:
                    s.pop("over_since", None)
        # Saved: the grid with the battery against the grid without it.
        if grid is None:
            grid = house + ev + (batt or 0.0) - pv
        without = grid - (batt or 0.0)

        def cost(watts: float) -> float:
            kwh = watts / 1000 * hours
            return kwh * price if kwh > 0 else kwh * sell

        day = s["days"].setdefault(now.date().isoformat(), {"saved": 0.0, "cost": 0.0, "without": 0.0, "bought": 0.0, "sold": 0.0, "split": True})
        # What the power in the battery cost when the day began - so power bought for later isn't a loss today
        day.setdefault("stored_start", round(s["stored_cost"], 4))
        c, w = cost(grid), cost(without)
        day["cost"] += c
        if grid > 0:  # bought and sold apart (the bill) - by the power's direction, so a negative price stays a purchase
            day["paid"] = day.get("paid", 0.0) + c
        else:
            day["earned"] = day.get("earned", 0.0) - c
        day["without"] += w
        day["saved"] += w - c
        # Sun and battery together: against buying all the house used (grid without battery and sun) - closer to the bill
        day["all"] = day.get("all", 0.0) + cost(without + pv) - c
        s["all_since"] = s.get("all_since") or now.date().isoformat()
        day["bought" if grid > 0 else "sold"] += abs(grid) / 1000 * hours
        # The same hour by hour, for the spreadsheet (#337): the last HOURS_KEEP_D days
        hr = s.setdefault("hours", {}).setdefault(now.strftime("%Y-%m-%dT%H:00"), {"saved": 0.0, "cost": 0.0, "without": 0.0, "bought": 0.0, "sold": 0.0})
        hr["saved"] = round(hr["saved"] + w - c, 5)
        hr["cost"] = round(hr["cost"] + c, 5)
        hr["without"] = round(hr["without"] + w, 5)
        hr["bought" if grid > 0 else "sold"] = round(hr["bought" if grid > 0 else "sold"] + abs(grid) / 1000 * hours, 5)
        # Honest: what Energy Pilot itself adds. The same battery in the inverter's own way (the house first: charged by
        # the sun's surplus, emptied into the house, never from the grid) - run beside the real one, same house and sun.
        if capacity_kwh and soc is not None:
            fresh = s.get("selfuse_day") != now.date().isoformat() or s.get("selfuse_kwh") is None
            day["selfuse"] = day.get("selfuse", 0.0) + cost(self._selfuse(soc, house + ev - pv, hours, capacity_kwh, min_soc,
                                                                          efficiency, max_charge_kw, max_discharge_kw))
            day["cost_p"] = day.get("cost_p", 0.0) + c  # the real cost over the same steps
            # Both start the day at the same level: what one holds more than the other at the end counts at what the
            # power in the battery cost - so power bought cheaply for tomorrow isn't a loss today (and the other way round).
            extra = soc / 100 * capacity_kwh - s["selfuse_kwh"]
            if fresh:  # the day's first step: the two may already differ by that one step - not counted
                s["selfuse_off"] = extra
            extra -= s.get("selfuse_off", 0.0)
            value = s["stored_cost"] / s["stored_kwh"] if s.get("stored_kwh", 0) > 0.5 else price
            day["pilot"] = day["selfuse"] - day["cost_p"] + extra * value
            # The unsure part: what the power one battery holds more than the other at the end is really worth - used
            # in a dear hour later, or a cheap one. Taken as half its cost either way, so the saving is shown as a range.
            day["pilot_spread"] = round(abs(extra * value) * STORED_DOUBT, 4)
        if now.timestamp() - self._saved_at > 300:
            self._trim(now)
            self.save()
            self._saved_at = now.timestamp()

    def _selfuse(self, soc: float, need_w: float, hours: float, capacity_kwh: float, min_soc: float, efficiency: float,
                 max_charge_kw: float, max_discharge_kw: float) -> float:
        """One step of the battery left to itself: the grid's watts then. Starts at the real level each day."""
        s, floor = self.state, capacity_kwh * min_soc / 100
        if s.get("selfuse_day") != self._at.date().isoformat() or s.get("selfuse_kwh") is None:
            s["selfuse_day"], s["selfuse_kwh"] = self._at.date().isoformat(), soc / 100 * capacity_kwh
        kwh, half = s["selfuse_kwh"], math.sqrt(max(0.5, efficiency))
        if need_w < 0:  # the sun's surplus: into the battery as far as it takes
            take = min(-need_w / 1000 * hours, max_charge_kw * hours, max(0.0, (capacity_kwh - kwh) / half))
            s["selfuse_kwh"] = kwh + take * half
            return need_w + take * 1000 / hours
        give = min(need_w / 1000 * hours, max_discharge_kw * hours, max(0.0, (kwh - floor) * half))
        s["selfuse_kwh"] = kwh - give / half
        return need_w - give * 1000 / hours

    def _trim(self, now: datetime) -> None:
        """Days older than two years are summed into one."""
        cut = (now.date() - timedelta(days=730)).isoformat()  # (not year - 2: there is no 29 February two years back)
        hcut = (now.date() - timedelta(days=HOURS_KEEP_D)).isoformat()
        for h in [h for h in self.state.get("hours") or {} if h < hcut]:
            self.state["hours"].pop(h)
        old = [d for d in self.state["days"] if d < cut]
        if old:
            gone = [self.state["days"].pop(d) for d in old]
            self.state["older"] = round(self.state.get("older", 0.0) + sum(g["saved"] for g in gone), 2)
            self.state["older_all"] = round(self.state.get("older_all", 0.0) + sum(g.get("all", 0.0) for g in gone), 2)
            # Energy Pilot's own part too, with its range - its "total" kept them out once the days were gone
            self.state["older_pilot"] = round(self.state.get("older_pilot", 0.0) + sum(g.get("pilot", 0.0) for g in gone), 2)
            self.state["older_spread"] = round(self.state.get("older_spread", 0.0) + sum(g.get("pilot_spread", 0.0) for g in gone), 2)

    def csv(self, by: str = "day", comma: bool = False) -> str:
        """The savings for a spreadsheet (#337), oldest first: one row a day (up to two years) or an hour (the last
        HOURS_KEEP_D days). Semicolons between; a decimal comma where the language writes one (Excel reads it so)."""
        def n(v: Any) -> str:
            x = f"{float(v or 0.0):.4f}".rstrip("0").rstrip(".")
            return x.replace(".", ",") if comma else x
        if by == "hour":
            rows = sorted((self.state.get("hours") or {}).items())
            lines = ["hour;saved;cost;cost_without_battery_and_plan;bought_kwh;sold_kwh"]
            lines += [";".join([k, n(r.get("saved")), n(r.get("cost")), n(r.get("without")), n(r.get("bought")), n(r.get("sold"))]) for k, r in rows]
        else:
            rows = sorted((self.state.get("days") or {}).items())
            lines = ["date;saved;saved_sun_and_battery;energy_pilot_part;cost;cost_without_battery_and_plan;bought_kwh;sold_kwh;paid;earned"]
            lines += [";".join([k, n(r.get("saved")), n(r.get("all")), n(r.get("pilot")), n(r.get("cost")), n(r.get("without")),
                                n(r.get("bought")), n(r.get("sold")), n(r.get("paid")), n(r.get("earned"))]) for k, r in rows]
        return "\n".join(lines) + "\n"

    def summary(self, now: datetime, other_avg: float | None = None) -> dict[str, Any]:
        s, days = self.state, self.state["days"]
        d, m, y = now.date().isoformat(), now.strftime("%Y-%m"), str(now.year)

        def total(prefix: str, key: str = "saved") -> float:
            return round(sum(v.get(key, 0.0) for k, v in days.items() if k.startswith(prefix)), 2)

        avg = s["stored_cost"] / s["stored_kwh"] if s["stored_kwh"] > 0.05 else None
        p_all = total("", "pilot") + s.get("older_pilot", 0.0)
        p_spread = total("", "pilot_spread") + s.get("older_spread", 0.0)
        return {
            "stored_kwh": round(s["stored_kwh"], 2), "avg_cost": round(other_avg if other_avg is not None else avg, 3) if (other_avg or avg) is not None else None,
            "avg_source": "other" if other_avg is not None else "own",
            # how much of it has an estimated price (power that was there before the ledger could follow it), and how
            # the amounts are measured: the battery's own counters, or its power
            "est_kwh": round(min(s.get("est_kwh", 0.0), s["stored_kwh"]), 2), "measured": s.get("measured", "power"),
            "today": total(d), "month": total(m),
            # Today with the power still in the battery counted at what it cost: charging for the evening isn't a loss
            # in the morning, and power bought yesterday that is used today counts at its price.
            "today_stored": round(total(d) + s["stored_cost"] - days[d]["stored_start"], 2) if "stored_start" in (days.get(d) or {}) else None, "year": total(y), "total": round(total("") + s.get("older", 0.0), 2),
            # sun vs grid only once most of what's in it was charged while this was kept
            "sun_share": round(min(1.0, s.get("stored_sun", 0.0) / s["stored_kwh"]), 2)
            if s["stored_kwh"] > 0.2 and s.get("sun_seen", 0.0) >= s["stored_kwh"] * 0.6 else None,
            # sun and battery together (kept from when this came in); today as it was really paid, like the battery's
            "all": {"today": total(d, "all"),
                    "month": total(m, "all"), "year": total(y, "all"),
                    "total": round(total("", "all") + s.get("older_all", 0.0), 2), "since": s.get("all_since")}
            if s.get("all_since") else None,
            # what Energy Pilot added against the battery left to itself (the inverter's own house-first way)
            "pilot": {"today": total(d, "pilot"), "month": total(m, "pilot"), "year": total(y, "pilot"), "total": round(p_all, 2),
                      "month_lo": round(total(m, "pilot") - total(m, "pilot_spread"), 2),
                      "month_hi": round(total(m, "pilot") + total(m, "pilot_spread"), 2),
                      "total_lo": round(p_all - p_spread, 2), "total_hi": round(p_all + p_spread, 2)}
            if any("pilot" in v for v in days.values()) else None,
            # this month day by day, for the picture to share (both views)
            # what was really paid this month, and from which day the ledger has it (the picture to share)
            "month_cost": total(m, "cost"), "month_paid": total(m, "paid"), "month_earned": total(m, "earned"),
            "month_kwh": total(m, "bought"), "month_split": all(v.get("split") for k, v in days.items() if k.startswith(m)), "month_from": min((k for k in days if k.startswith(m)), default=None),
            "month_days": {"bat": [round(days[k].get("saved", 0.0), 2) for k in sorted(days) if k.startswith(m)],
                           "all": [round(days[k].get("all", 0.0), 2) for k in sorted(days) if k.startswith(m)]},
            "since": s.get("since"), "today_detail": {k: round(v, 2) for k, v in (days.get(d) or {}).items()},
        }
