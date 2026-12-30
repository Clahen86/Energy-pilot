"""Learning from its own results, every night - no dice, just looking back at yesterday with the real numbers.

Every hour the engine writes down what it expected (house use, sun, price). After midnight it compares yesterday's
expectations with what really happened and adjusts:

- sun: how much the solar forecast is usually off, apart for cloudy and clear hours
- house margin: how much the house's use varies from the forecast - added in the expensive hours, so the battery
  doesn't run dry just before they end
- end value: what a kWh left in the battery at the end of the plan is worth - yesterday is planned again with
  the real numbers for a few values, and the one that would have cost least is moved towards
- a report: what the battery saved yesterday and how good the forecasts were

All of it is kept in Energy Pilot's own folder.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
from statistics import mean
from typing import Any

from . import safefile
from .engine import Battery, Hour, plan_battery

_LOGGER = logging.getLogger(__name__)
FACTORS = (0.6, 0.75, 0.9, 1.0, 1.1, 1.25)
END_LEARN = 3  # how the end factor is learned: 2 = with what the battery holds at the day's end (see review),
# 3 = equal days pick 1.0, not the lowest factor


class Learning:
    def __init__(self, data_dir: Path) -> None:
        self.file = data_dir / "energy_pilot_learning.json"
        self.log_file = data_dir / "energy_pilot_expected.jsonl"
        self.state: dict[str, Any] = {"solar_bias": {"cloudy": 1.0, "clear": 1.0}, "house_margin": 0.0, "end_factor": 1.0,
                                      "reports": [], "reviewed": None}
        try:
            self.state.update(safefile.read_json(self.file))
        except (OSError, ValueError):
            pass
        old_learn = self.state.get("end_learn")
        if old_learn != END_LEARN:
            # The end value was learned on the day's cost alone - emptying the battery looked free, so it slid towards
            # the lowest factor (and until 3, a tie between factors went to the lowest too). Start again from the
            # neutral value, once; before 2 the nightly test as well (its own choice already keeps ties where they are).
            self.state["end_factor"] = 1.0
            tune = self.state.get("tune")
            if isinstance(tune, dict) and not (isinstance(old_learn, int) and old_learn >= 2):
                tune.update(f=1.0, log=[])
            self.state["end_learn"] = END_LEARN
        # Shared knowledge (common.py): the sun's bias other installations like this one have learned. Set by the
        # engine; leaned on while this one has few days of its own.
        self.shared_sun: Any = None
        self.where: Any = None  # () -> (lat, lon) of the house, for the panels' direction (sunshape.py)
        self.tune_on: Any = None  # () -> bool: the nightly test of its own settings (tune.py) is switched on

    def save(self) -> None:
        safefile.write_json(self.file, self.state, backup=True, indent=1, default=str)

    # ---------- what the engine uses ----------

    def sun(self, kwh: float, cloud: float | None, hour: int | None = None) -> float:
        """The forecast with its usual error taken out - and, given the hour, bent to the panels' own shape over the day."""
        kind = "cloudy" if (cloud or 0) >= 60 else "clear"
        bias = self.state["solar_bias"][kind]
        shared = self.shared_sun() if callable(self.shared_sun) else None
        if shared:
            from .common import blend

            bias = blend(bias, shared.get(kind), len(self.state.get("reports") or []))
        if hour is not None:
            from . import sunshape

            bias *= sunshape.factor(self.state, hour, cloud)
        return kwh * bias

    def tuned(self) -> bool:
        return bool(self.tune_on()) if callable(self.tune_on) else False

    def plan_settings(self) -> tuple[float, float]:
        """(end factor, margin) for the plan. The margin starts at nothing: replaying 341 real days of 100+ homes, adding
        the house's usual error in the dear hours cost 3.6 % more (the battery kept power for use that didn't come, and
        lost it in the round trip) - the plan is redone every few minutes, so use above the forecast is met as it comes.
        Only the nightly test of this home's own days may add a margin, and only when it clearly pays here."""
        if not self.tuned():
            return self.end_factor, 0.0
        t = self.state.get("tune") or {}
        return self.end_factor * float(t.get("f", 1.0)), max(0.0, float(t.get("m", 0.0)))

    @property
    def end_factor(self) -> float:
        return float(self.state.get("end_factor", 1.0))

    @property
    def margin(self) -> float:
        return float(self.state.get("house_margin", 0.0))

    # ---------- writing down what was expected ----------

    def expect(self, rows: list[dict[str, Any]]) -> None:
        """rows: [{t, house, sun, price, cloud}] for the coming hours - the first is kept (this hour's best guess)."""
        if not rows:
            return
        try:
            with self.log_file.open("a") as f:
                f.write(json.dumps(rows[0]) + "\n")
        except OSError:
            pass

    def _expected(self, day: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        try:
            for row in _rows(self.log_file):
                if str(row.get("t", "")).startswith(day):
                    hour = out.setdefault(row["t"][:13], {})
                    for k, v in row.items():
                        hour.setdefault(k, v)  # the first guess for each hour (house and sun, the battery apart)
        except (OSError, ValueError):
            pass
        return out

    # ---------- the nightly review ----------

    def sun_low(self) -> float | None:
        """How low a poor day comes against the forecast (the 10th percentile of the last 30 days' actual/forecast),
        once 10 days are seen - None before, or when the forecast isn't too high on its poor days."""
        days = sorted(self.state.get("sun_days") or [])
        if len(days) < 10:
            return None
        low = days[int(len(days) * 0.1)]
        return low if low < 0.95 else None

    def review(self, day: datetime, house: dict[str, float], pv: dict[str, float], battery: Battery,
               prices: dict[str, float], soc_start: float | None, soc: dict[str, float] | None = None,
               extra: dict[str, float] | None = None) -> dict[str, Any] | None:
        """Yesterday with the real numbers. house/pv/prices: {"YYYY-MM-DDTHH": kWh or price}."""
        key = day.strftime("%Y-%m-%d")
        if self.state.get("reviewed") == key:
            return None
        exp = self._expected(key)
        report: dict[str, Any] = {"day": key}
        # A day the "Away" button was on (away.remember): the house used only what runs by itself, against a forecast
        # of a normal day - no measure of the house forecast, and nothing it learns from (#438).
        away = key in {str(d) for d in (self.state.get("away_days") or [])}
        if away:
            report["away"] = True
        # How good were the forecasts?
        h_err = [abs(exp[h]["house"] - house[h]) for h in exp if h in house and exp[h].get("house") is not None]
        if h_err and not away:
            report["house_error"] = round(mean(h_err), 3)
            margin = sorted(h_err)[int(len(h_err) * 0.7)] if len(h_err) > 3 else mean(h_err)
            self.state["house_margin"] = round(0.8 * self.margin + 0.2 * margin, 3)
        # Hours the sun was held back (selling stopped, the export limit reached): what came is no measure of the sun.
        real_pv, pv = pv, self.unlimited(pv)
        for kind in ("cloudy", "clear"):
            pairs = [(exp[h]["sun"], pv[h]) for h in exp if h in pv and (exp[h].get("sun") or 0) > 0.2
                     and ((exp[h].get("cloud") or 0) >= 60) == (kind == "cloudy")]
            if len(pairs) >= 3:
                ratio = sum(a for _, a in pairs) / max(0.01, sum(f for f, _ in pairs))
                ratio = min(2.0, max(0.3, ratio))
                b = self.state["solar_bias"]
                b[kind] = round(0.8 * b[kind] * 1 + 0.2 * b[kind] * ratio, 3)  # moves a fifth of the way
                report[f"sun_{kind}"] = round(ratio, 2)
        # The day's sun against what was foreseen (whole days) - its poor days give a forecast without Solcast's "poor
        # day" (pv_estimate10) a poor day of its own (sun_low), as Predbat weighs its PV10 case.
        f_day = sum((exp[h].get("sun") or 0) for h in exp if h in pv)
        if f_day >= 1.0 and len(pv) == len(real_pv):  # a day held back in some hours isn't one of the sun's poor days
            ratios = (self.state.get("sun_days") or []) + [round(min(2.0, sum(pv[h] for h in exp if h in pv) / f_day), 3)]
            self.state["sun_days"] = ratios[-30:]
        # The panels' shape: the spread over clear hours, and the clear days for which way they face. Never stops the review.
        if pv:
            self._panels(exp, pv, key, day)
        pv = real_pv  # what really came, for the rest (the day replayed, plan against real)
        # What would each end value have cost, planning yesterday with the real numbers?
        # The battery served the extra load too (a heat pump on its own meter - extraload.py): in the replay, not in
        # the house's error above.
        extra = extra or {}
        # What selling paid that hour, as the plan knew it then (0 only where nothing is sold): replayed at 0, keeping
        # power looked better than the live plan - which can sell it - finds it (a dynamic export tariff).
        hours = [Hour(datetime.fromisoformat(h + ":00:00").replace(tzinfo=day.tzinfo), prices[h],
                      float((exp.get(h) or {}).get("sell") or 0.0), house[h] + extra.get(h, 0.0), pv.get(h, 0.0))
                 for h in sorted(house) if h in prices]
        if len(hours) >= 18 and soc_start is not None:
            from .engine import end_price

            base = end_price(hours, battery)

            def scored(f: float) -> float:
                # The day's cost, with what the battery holds more (or less) at the end at what refilling it costs:
                # cost alone always picks the lowest factor - emptying the battery looks free.
                p = plan_battery(hours, soc_start, battery, end_value=base * f)
                end = p.steps[-1].soc_end if p.steps else soc_start
                return p.cost - (end - soc_start) / 100 * battery.capacity_kwh * base

            costs = {f: scored(f) for f in FACTORS}
            # equal days (the battery empties the same way) keep the plain refill value, not the lowest factor - and
            # a few øre on a day's bill (under 0.1 %) is equal too: it moved the factor for nothing
            tol = max(0.01, abs(costs.get(1.0, 0.0)) * 0.001)
            low = min(costs.values())
            best = min((f for f in costs if costs[f] <= low + tol), key=lambda f: abs(f - 1.0))
            self.state["end_factor"] = round(0.75 * self.end_factor + 0.25 * best, 3)
            p = plan_battery(hours, soc_start, battery, end_value=base * self.end_factor)
            # What the battery holds more (or less) at the end of the day counts at what refilling it costs: power
            # bought for tomorrow isn't lost (a day ending at 30 % from 8 % showed a saving below nothing)
            end = p.steps[-1].soc_end if p.steps else soc_start
            stored = round((end - soc_start) / 100 * battery.capacity_kwh * base, 2)
            report.update(saving=round(p.saving + stored, 2), stored=stored, cost=p.cost, cost_without=p.cost_without, best_factor=best)
        # Both ways of forecasting, each against what really happened (for the blend).
        for kind, real in (("house", house), ("sun", self.unlimited(pv))):
            if kind == "house" and away:
                continue
            for way, col in (("simple", f"{kind}_s"), ("ml", f"{kind}_m")):
                pairs = [(exp[h][col], real[h]) for h in exp if h in real and exp[h].get(col) is not None
                         and (kind == "house" or (exp[h].get("sun_s") or 0) > 0.05 or real[h] > 0.05)]
                if len(pairs) >= 6:
                    report[f"{kind}_err_{way}"] = round(mean(abs(a - b) for a, b in pairs), 3)
        # The shared model's move (sharedmodel.py): the own forecast and the own moved towards the shared one, on the
        # very same hours - the move earns its say only by hitting better here (blend.Mixer.update_common).
        both = [(exp[h]["house_l"], exp[h]["house_cb"], house[h]) for h in exp if h in house
                and exp[h].get("house_l") is not None and exp[h].get("house_cb") is not None]
        if len(both) >= 6 and not away:
            report["house_err_own"] = round(mean(abs(o - r) for o, _m, r in both), 3)
            report["house_err_moved"] = round(mean(abs(m - r) for _o, m, r in both), 3)
        # Plan against what happened, hour by hour - the "Plan vs. real" chart. Only the newest day keeps them.
        rows = []
        for h in sorted(set(exp) | set(house)):
            e = exp.get(h) or {}
            rows.append({"h": int(h[11:13]), "house": [_r(e.get("house")), _r(house.get(h))], "sun": [_r(e.get("sun")), _r(pv.get(h)) if pv else None],
                         "soc": [_r(e.get("soc_plan"), 0), _r((soc or {}).get(h), 0)], "price": _r(prices.get(h), 3),
                         "hl": _r(e.get("house_l"))})  # the own forecast without the shared model (the training's measure)
        report["hours"] = rows
        from . import tune

        if not away:  # (the nightly test replays the house's real days - a day away isn't one)
            tune.keep(self.state, key, rows)
        report["accuracy"] = accuracy(rows)
        if away:
            report["accuracy"]["house"] = None
        old = [{k: v for k, v in r.items() if k != "hours"} for r in (self.state.get("reports") or [])[-29:]]
        self.state["reports"] = old + [report]
        self.state["reviewed"] = key
        self.save()
        self._trim(day)
        return report

    def _panels(self, exp: dict[str, dict[str, Any]], pv: dict[str, float], key: str, day: datetime) -> None:
        from . import sunshape

        try:
            sunshape.learn_hours(self.state, exp, pv, key)
            where = self.where() if callable(self.where) else None
            if where and day.tzinfo is not None:
                sunshape.add_day(self.state, sunshape.clear_day(exp, pv, key, day.tzinfo, *where))
                self.state["panels"] = sunshape.panels(self.state, day.tzinfo, *where)
        except Exception:  # noqa: BLE001 - a learning extra, never worth losing the night's review over
            _LOGGER.debug("panel shape skipped", exc_info=True)

    def _tune_info(self) -> dict[str, Any]:
        from . import tune

        return tune.info(self.state, self.tuned())

    LIMITED_DAYS = 70  # as far back as the solar models learn

    def mark_limited(self, when: datetime) -> None:
        """This hour the sun was held back - selling stopped (curtail.py) or the export limit reached: the solar models
        don't learn from it (a sunny hour cut to the limit looked like a cloudy one, and the forecast sank)."""
        lim = self.state.setdefault("limited", {})
        key = when.strftime("%Y-%m-%dT%H")
        if key not in lim:
            lim[key] = 1
            cut = (when - timedelta(days=self.LIMITED_DAYS)).strftime("%Y-%m-%dT%H")
            for k in [k for k in lim if k < cut]:
                lim.pop(k)

    def unlimited(self, pv: dict[Any, float]) -> dict[Any, float]:
        """The production hours the sun wasn't held back in (keys "YYYY-MM-DDTHH" or datetimes)."""
        lim = self.state.get("limited") or {}
        if not lim:
            return pv
        key = lambda k: k.strftime("%Y-%m-%dT%H") if isinstance(k, datetime) else str(k)[:13]  # noqa: E731
        return {k: v for k, v in pv.items() if key(k) not in lim}

    def _trim(self, day: datetime) -> None:
        """Keep two weeks of expectations."""
        cut = (day - timedelta(days=14)).strftime("%Y-%m-%d")
        try:
            lines = [json.dumps(r) for r in _rows(self.log_file) if str(r.get("t", "")) >= cut]
            self.log_file.write_text("\n".join(lines) + ("\n" if lines else ""))
        except (OSError, ValueError):
            pass

    def summary(self) -> dict[str, Any]:
        reports = self.state.get("reports") or []
        week = reports[-7:]
        return {
            "yesterday": reports[-1] if reports else None,
            "week_saving": round(sum(r.get("saving", 0) for r in week), 2) if any("saving" in r for r in week) else None,
            "solar_bias": self.state["solar_bias"], "house_margin": self.margin, "end_factor": self.end_factor,
            "days": len(reports), "panels": self.state.get("panels"), "tune": self._tune_info(),
        }


def _r(v: Any, nd: int = 2) -> float | None:
    return round(float(v), nd) if isinstance(v, (int, float)) else None


def accuracy(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    """How close the plan came, 0-100 %: 100 minus the hourly misses against the real total (house, sun);
    the battery: 100 minus the mean miss in percentage points."""
    out: dict[str, float | None] = {}
    for kind in ("house", "sun"):
        pairs = [r[kind] for r in rows if r[kind][0] is not None and r[kind][1] is not None]
        real = sum(b for _, b in pairs)
        out[kind] = round(max(0.0, 100 - 100 * sum(abs(a - b) for a, b in pairs) / real)) if pairs and real > 0.5 else None
    pairs = [r["soc"] for r in rows if r["soc"][0] is not None and r["soc"][1] is not None]
    out["soc"] = round(max(0.0, 100 - mean(abs(a - b) for a, b in pairs))) if len(pairs) >= 6 else None
    return out


def _rows(path: Any) -> list[dict[str, Any]]:
    """The file's rows, one JSON object a line - a broken line (half written when the power went, or zeros) is
    skipped, never the end of reading: one bad line once hid every plan after it from "Plan vs. real"."""
    out = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out
