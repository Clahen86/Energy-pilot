"""Two ways of forecasting, blended by how well each one has really hit - simple first, ML as it earns it.

For each thing forecast (house use, sun, tomorrow's prices before they're out) there is a simple way that works from
day one, and an ML model trained every night on the home's own data. Every night both are checked against what
really happened, and the ML model's share moves towards what it has earned:

- it gets nothing until it has enough data (house and sun: three weeks)
- the share follows the two errors (equal errors: half each), and moves a third of the way per night
- if it starts to miss (a new heat pump, a new car), its share goes down again by itself

Learned values (the car's habits, the battery's real efficiency) are blended with the setting or the datasheet in
the same spirit: the more they have seen, the more they count. What the user sets themselves always wins.
"""

from __future__ import annotations

import time

from datetime import datetime, timedelta
import json
import logging
import math
from pathlib import Path
from statistics import median
from typing import Any

from . import safefile
from .sources import is_day_off

_LOGGER = logging.getLogger(__name__)
MIN_DAYS = {"house": 21, "sun": 21, "price": 14}
STEP = 1 / 3


class Mixer:
    """The ML share per kind, from the errors measured night by night."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state.setdefault("blend", {})

    def share(self, kind: str) -> float:
        return float((self.state.get(kind) or {}).get("w", 0.0))

    def info(self, kind: str) -> dict[str, Any]:
        return dict(self.state.get(kind) or {"w": 0.0})

    def common_share(self, kind: str) -> float:
        return float((self.state.get(kind) or {}).get("wc", 0.0))

    def update(self, kind: str, err_simple: float | None, err_ml: float | None, ml_days: int) -> None:
        """Each way's error smoothed night by night; the shares move a third of the way towards inverse squared error."""
        s = self.state.setdefault(kind, {"w": 0.0, "simple": None, "ml": None, "days": 0})
        smooth = lambda old, new: new if old is None else round(0.8 * old + 0.2 * new, 4)  # noqa: E731
        if err_simple is not None:
            s["simple"] = smooth(s.get("simple"), err_simple)
        if err_ml is not None:
            s["ml"] = smooth(s.get("ml"), err_ml)
            s["days"] = int(s.get("days", 0)) + 1
        s["ml_days"] = ml_days
        inv = {}
        if s.get("simple") is not None:
            inv["simple"] = 1 / max(1e-6, s["simple"]) ** 2
            if ml_days >= MIN_DAYS[kind] and s.get("ml") is not None:
                inv["ml"] = 1 / max(1e-6, s["ml"]) ** 2
        total = sum(inv.values())
        target_ml = inv.get("ml", 0.0) / total if total and "ml" in inv else 0.0  # two ways, equal errors: half each
        s["w"] = round(s["w"] + STEP * (target_ml - s["w"]), 3)

    def update_common(self, kind: str, err_own: float | None, err_moved: float | None, alpha: float) -> None:
        """The shared model (sharedmodel.py) as a small correction of the home's own forecast, not a way of its own:
        the own forecast and the own moved `alpha` towards the shared one, scored on the same hours each night. The
        move gets its say only after MIN_DAYS such nights and only while it hits better here; the share follows a
        third of the way per night - and back to nothing by itself when it stops helping."""
        if err_own is None or err_moved is None:
            return
        s = self.state.setdefault(kind, {"w": 0.0, "simple": None, "ml": None, "days": 0})
        if "own" not in s:  # the first night under this rule: nothing carried over from the old third way
            s.pop("common", None)
            s["cdays"], s["wc"] = 0, 0.0
        smooth = lambda old, new: new if old is None else round(0.8 * old + 0.2 * new, 4)  # noqa: E731
        s["own"] = smooth(s.get("own"), err_own)
        s["moved"] = smooth(s.get("moved"), err_moved)
        s["cdays"] = int(s.get("cdays", 0)) + 1
        earned = s["cdays"] >= MIN_DAYS[kind] and s["moved"] < s["own"]
        s["wc"] = round(float(s.get("wc", 0.0)) + STEP * ((alpha if earned else 0.0) - float(s.get("wc", 0.0))), 3)

    def zone_share(self, kind: str) -> float:
        return float((self.state.get(kind) or {}).get("wz", 0.0))

    def update_zone(self, kind: str, err_base: float | None, err_zone: float | None, days: int) -> None:
        """The guess from the zone's own wind and sun (zonewx.py) against the guess as it was, scored on the same hours
        each night. A say only after MIN_DAYS such nights and only while it hits better here - then a share by inverse
        squared error, moved a third of the way a night; back to nothing by itself when it stops helping. So it can
        never make the guess worse than before."""
        if err_base is None or err_zone is None:
            return
        s = self.state.setdefault(kind, {"w": 0.0, "simple": None, "ml": None, "days": 0})
        smooth = lambda old, new: new if old is None else round(0.8 * old + 0.2 * new, 4)  # noqa: E731
        s["zbase"] = smooth(s.get("zbase"), err_base)
        s["zone"] = smooth(s.get("zone"), err_zone)
        s["zdays"] = int(s.get("zdays", 0)) + 1
        target = 0.0
        if s["zdays"] >= MIN_DAYS[kind] and days >= MIN_DAYS[kind] and s["zone"] < s["zbase"]:
            ib, iz = 1 / max(1e-6, s["zbase"]) ** 2, 1 / max(1e-6, s["zone"]) ** 2
            target = iz / (ib + iz)
        s["wz"] = round(float(s.get("wz", 0.0)) + STEP * (target - float(s.get("wz", 0.0))), 3)

    @staticmethod
    def mix(simple: float | None, ml: float | None, w: float) -> float | None:
        if ml is None or w <= 0:
            return simple
        if simple is None:
            return ml
        return round((1 - w) * simple + w * ml, 3)

    @staticmethod
    def toward(own: float | None, shared: float | None, a: float) -> float | None:
        """The home's own forecast moved `a` of the way towards the shared one (no shared number: the own as it is)."""
        if own is None or shared is None or a <= 0:
            return own
        return round(own + a * (shared - own), 3)


def mae(pairs: list[tuple[float, float]]) -> float | None:
    return round(sum(abs(a - b) for a, b in pairs) / len(pairs), 4) if pairs else None


# ---------- the sun ----------

class SolarModel:
    """kWh per hour from sunlight, cloud, temperature, hour and time of year - this home's panels, shade and all."""

    def __init__(self) -> None:
        self.model: Any = None
        self.days = 0
        self.seen = 0  # days of sun seen so far, also before there are enough to train on (the "learning" count)
        self.top = 0.0

    @staticmethod
    def features(when: datetime, w: dict[str, float]) -> list[float]:
        doy = when.timetuple().tm_yday / 365.25 * 2 * math.pi
        return [when.hour, math.sin(doy), math.cos(doy), float(w.get("sun") or 0), float(w.get("cloud") or 0), float(w.get("temp") or 10)]

    def train(self, pv: dict[datetime, float], weather: Any) -> bool:
        X, y, days = [], [], set()
        for when, kw in pv.items():
            w = weather.at(when)
            if not w or w.get("sun") is None or kw is None or kw < 0:
                continue
            if (w.get("sun") or 0) < 5 and kw < 0.05:
                continue  # night
            X.append(self.features(when, w))
            y.append(kw)
            days.add(when.date())
        self.seen = len(days)
        if len(days) < 7:
            return False
        from . import mlcheck

        if not mlcheck.ok():
            return False
        from sklearn.ensemble import HistGradientBoostingRegressor

        model = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06, max_depth=4, min_samples_leaf=8)
        model.fit(X, y)
        self.model, self.days, self.top = model, len(days), max(y)
        return True

    def predict(self, hours: list[datetime], weather: Any) -> dict[datetime, float]:
        if self.model is None:
            return {}
        rows = [(h, weather.at(h)) for h in hours]
        rows = [(h, w) for h, w in rows if w and w.get("sun") is not None]
        if not rows:
            return {}
        out = self.model.predict([self.features(h, w) for h, w in rows])
        return {h: (0.0 if (w.get("sun") or 0) < 3 else round(min(self.top * 1.1, max(0.0, float(v))), 3)) for (h, w), v in zip(rows, out)}


# ---------- tomorrow's prices, before they're out ----------

class PriceModel:
    """Tomorrow's prices before they're published (around 13:00): estimated, and replaced when the real ones come.

    Simple: the shape of the last two weeks (per hour, weekday or day off) at the level of the last day.
    ML: hour, weekday, day off, wind, sun and temperature, yesterday's price for the hour and the last day's level.
    """

    def __init__(self, data_dir: Path) -> None:
        self.file = data_dir / "energy_pilot_prices.json"
        self.hist: dict[str, float] = {}
        self.made: dict[str, dict[str, float]] = {}  # forecasts made before the real prices: {hour: {simple, ml}}
        self.scale: float | None = None  # the price scale the history was kept at
        try:
            d = json.loads(self.file.read_text())
            self.hist, self.made, self.scale = d.get("hist", {}), d.get("made", {}), d.get("scale")
            if not self.hist and isinstance(d.get("prices"), dict):
                # 1.47.0-1.48.2 kept the price memory (pricememo.py) in this same file, each save wiping the other's:
                # the history taken back from the memory's week (each hour's first slot, as remember() keeps it)
                for k, v in d["prices"].items():
                    try:
                        t = datetime.fromisoformat(k)
                    except ValueError:
                        continue
                    if t.minute == 0 and isinstance(v, (int, float)):
                        self.hist[self.key(t)] = round(float(v), 4)
        except (OSError, ValueError):
            pass
        self.model: Any = None
        self.zone_model: Any = None  # the same, with the zone's wind and sun (zonewx.py) - only where it hits better
        self.zone_wx: Any = None
        self.zone_days = 0
        self.zone_score: tuple[float | None, float | None] = (None, None)

    def save(self) -> None:
        try:
            safefile.write_json(self.file, {"hist": self.hist, "made": self.made, "scale": self.scale})
        except OSError:
            pass

    @staticmethod
    def key(when: datetime) -> str:
        return when.strftime("%Y-%m-%dT%H")

    def remember(self, prices: dict[datetime, float], now: datetime, scale: float | None = None) -> bool:
        """Real prices, kept 120 days. True when the history was thrown out: kept at another price scale (cents read as
        euros before the scale was put right, #223 reports: "± 6.34 €/kWh" for weeks) - its errors must go too."""
        changed = reset = False
        if scale is not None and self.scale != scale:
            if self.scale is not None:
                reset = bool(self.hist or self.made)
                self.hist, self.made = {}, {}
            elif self.hist:
                # Kept before the scale was written down: hours far off the rest were read at another scale
                vals = sorted(abs(v) for v in self.hist.values())
                mid = vals[len(vals) // 2]
                odd = [k for k, v in self.hist.items() if mid > 0 and abs(v) > 20 * mid]
                if odd:
                    for k in odd:
                        self.hist.pop(k)
                    self.made, reset = {}, True
            self.scale, changed = scale, True
        for when, p in prices.items():
            if when.minute == 0 or self.key(when) not in self.hist:
                k = self.key(when)
                if self.hist.get(k) != round(p, 4):
                    self.hist[k], changed = round(p, 4), True
        if changed:
            cut = self.key(now - timedelta(days=120))
            self.hist = {k: v for k, v in self.hist.items() if k >= cut}
            self.save()
        return reset

    def _level(self, before: datetime) -> float | None:
        day = [v for k, v in list(self.hist.items()) if self.key(before - timedelta(hours=24)) <= k < self.key(before)]
        return sum(day) / len(day) if len(day) >= 12 else None

    def simple(self, when: datetime) -> float | None:
        level = self._level(when.replace(hour=0))
        if level is None:
            return None
        off = is_day_off(when.date())
        same, all_ = [], []
        for k, v in list(self.hist.items()):
            t = datetime.fromisoformat(k + ":00")
            if (when.replace(tzinfo=None) - t).days > 14:
                continue
            all_.append(v)
            if t.hour == when.hour and is_day_off(t.date()) == off:
                same.append(v)
        if not same or not all_:
            return None
        return round(level * (sum(same) / len(same)) / max(1e-6, sum(all_) / len(all_)), 4)

    def _features(self, when: datetime, w: dict[str, float] | None) -> list[float] | None:
        y = self.hist.get(self.key(when - timedelta(days=1)))
        level = self._level(when.replace(hour=0))
        if y is None or level is None:
            return None
        w = w or {}
        return [when.hour, when.weekday(), float(is_day_off(when.date())), float(w.get("wind") or 0), float(w.get("sun") or 0),
                float(w.get("temp") or 10), y, level]

    def _zfeatures(self, when: datetime, w: dict[str, float] | None) -> list[float] | None:
        base = self._features(when, w)
        z = self.zone_wx.at(self.key(when)) if self.zone_wx is not None else None
        return base + z if base is not None and z is not None and len(z) == self.zone_wx.width else None

    def _train_zone(self, tz: Any) -> None:
        """The zone model - on the hours with the zone's weather (it learns as the archive and the days fill in)."""
        self.zone_model, self.zone_days = None, 0
        if self.zone_wx is None:
            return
        X, y, days = [], [], set()
        for k, v in list(self.hist.items()):
            when = datetime.fromisoformat(k + ":00").replace(tzinfo=tz)
            if (f := self._zfeatures(when, None)) is not None:
                X.append(f)
                y.append(v)
                days.add(when.date())
        self.zone_days = len(days)
        if len(days) < 7:
            return
        from sklearn.ensemble import HistGradientBoostingRegressor

        self.zone_model = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06, max_depth=4, min_samples_leaf=6).fit(X, y)

    def train(self, weather: Any, tz: Any) -> int:
        X, y, days = [], [], set()
        for k, v in list(self.hist.items()):  # a copy: trained in a thread while new prices come in (#389, "dictionary changed size")
            when = datetime.fromisoformat(k + ":00").replace(tzinfo=tz)
            f = self._features(when, weather.at(when) if weather else None)
            if f is not None:
                X.append(f)
                y.append(v)
                days.add(when.date())
        if len(days) < 7:
            return len(days)
        from . import mlcheck

        if not mlcheck.ok():
            return len(days)
        from sklearn.ensemble import HistGradientBoostingRegressor

        self.model = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06, max_depth=4, min_samples_leaf=6).fit(X, y)
        try:
            self._train_zone(tz)
        except Exception:  # noqa: BLE001 - the guess as before
            self.zone_model = None
        return len(days)

    def ml(self, when: datetime, weather: Any) -> float | None:
        if self.model is None:
            return None
        f = self._features(when, weather.at(when) if weather else None)
        # Tomorrow: "yesterday" for tomorrow's hours is today - known.
        return round(float(self.model.predict([f])[0]), 4) if f else None

    def _ml_many(self, hours: list[datetime], weather: Any) -> dict[datetime, float | None]:
        """The model's guess for many hours at once: one predict for all (one per hour held the app up seconds)."""
        if self.model is None:
            return {}
        rows = [(h, f) for h in hours if (f := self._features(h, weather.at(h) if weather else None))]
        if not rows:
            return {}
        return {h: round(float(v), 4) for (h, _), v in zip(rows, self.model.predict([f for _, f in rows]))}

    def _zone_many(self, hours: list[datetime]) -> dict[datetime, float]:
        if self.zone_model is None:
            return {}
        rows = [(h, f) for h in hours if (f := self._zfeatures(h, None))]
        if not rows:
            return {}
        return {h: round(float(v), 4) for (h, _), v in zip(rows, self.zone_model.predict([f for _, f in rows]))}

    def estimate(self, hours: list[datetime], weather: Any, share: float, zshare: float = 0.0) -> dict[datetime, float]:
        # The same hours asked again within 10 minutes (every answer to the app and the companion plans): the last
        # answer - the guess for prices not out yet doesn't change that fast (it held the app up 4 s at night, #216)
        key = (tuple(hours), id(self.model), id(self.zone_model), round(share, 3), round(zshare, 3), int(time.time() // 600))
        if (memo := getattr(self, "_memo", None)) and memo[0] == key:
            return dict(memo[1])
        out = {}
        mls, zs = self._ml_many(hours, weather), self._zone_many(hours)
        for h in hours:
            s, m, z = self.simple(h), mls.get(h), zs.get(h)
            base = Mixer.mix(s, m, share)
            v = Mixer.toward(base, z, zshare)  # the zone guess only as far as it has earned here
            if v is not None:
                out[h] = v
                k = self.key(h)
                if k not in self.hist and k not in self.made:
                    self.made[k] = {"simple": s, "ml": m, "base": base, "zone": z}
        self._memo = (key, dict(out))
        return out

    def score(self, now: datetime) -> tuple[float | None, float | None]:
        """The forecasts made earlier, against the real prices that came since (the zone guess's: self.zone_score)."""
        ps, pm, pb, pz = [], [], [], []
        for k in [k for k in self.made if k in self.hist]:
            f, real = self.made.pop(k), self.hist[k]
            if f.get("simple") is not None:
                ps.append((f["simple"], real))
            if f.get("ml") is not None:
                pm.append((f["ml"], real))
            if f.get("base") is not None and f.get("zone") is not None:  # the same hours for both: a fair match
                pb.append((f["base"], real))
                pz.append((f["zone"], real))
        self.zone_score = (mae(pb), mae(pz))
        cut = self.key(now - timedelta(days=3))
        self.made = {k: v for k, v in self.made.items() if k >= cut}
        self.save()
        return mae(ps), mae(pm)


# ---------- the car's habits ----------

class Habits:
    """When the car leaves (per weekday) and how much it takes - learned from plugging in and out."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.s = state.setdefault("habits", {"leave": {}, "need": [], "plug": None, "session": 0.0})

    def see(self, now: datetime, plugged: bool | None, session_kwh: float | None) -> None:
        if plugged is None:
            return
        was = self.s.get("plug")
        if session_kwh is not None:
            self.s["session"] = max(float(self.s.get("session") or 0), session_kwh)
        if was and not plugged:  # left
            lv = self.s["leave"].setdefault(str(now.weekday()), [])
            lv.append(now.hour * 60 + now.minute)
            self.s["leave"][str(now.weekday())] = lv[-8:]
            if self.s.get("session"):
                self.s["need"] = (self.s.get("need") or [])[-19:] + [round(self.s["session"], 1)]
            self.s["session"] = 0.0
        self.s["plug"] = bool(plugged)

    def leave(self, weekday: int) -> tuple[int, int] | None:
        """Usual leaving time (h, m) for the weekday, once it has seen it 4 times."""
        lv = self.s["leave"].get(str(weekday)) or []
        if len(lv) < 4:
            return None
        m = int(median(lv))
        return m // 60, m % 60

    def need(self, setting: float) -> float:
        n = self.s.get("need") or []
        if not n:
            return setting
        w = min(1.0, len(n) / 10)
        return round((1 - w) * setting + w * median(n), 1)

    def info(self) -> dict[str, Any]:
        return {"leave": {d: self.leave(int(d)) for d in self.s["leave"]}, "need_seen": len(self.s.get("need") or [])}


# ---------- the battery's real efficiency ----------

def temp_band(temp: float) -> str:
    return "cold" if temp < 5 else "cool" if temp < 15 else "warm"


TEMP_KEY = "temp_w2"  # full-power charging per temperature band: [[time, W], ...]
TEMP_KEPT = 60
TEMP_SURE = 15  # full-power charges in a band (and warm) before it is believed
TEMP_DAYS = 30  # older ones are let go: a band proven slow is looked at again at full power
FULL_ASK = 0.9  # asked for at least this share of the uncapped charge power: the battery, not we, set the pace


def full_ask(intent: str | None, ctx: dict[str, Any] | None, full_kw: float | None, mode: str | None,
             pv: float | None, house: float | None) -> bool:
    """Was the battery free to charge as hard as it can (#452)? Energy Pilot controlling it and asking a grid charge
    of (nearly) the whole uncapped power - or more sun over the house than that power, with no limit of ours on the
    charging. A slow charge the plan asked for, a calm ramp, a fuse or import limit, the sun falling short: the
    battery's own limit isn't what was seen."""
    if not full_kw or full_kw <= 0:
        return False
    full_w = full_kw * 1000
    ctx = ctx or {}
    if ctx.get("no_charge") or ctx.get("sell_sun") or ctx.get("sun_car"):
        return False
    mc = ctx.get("max_charge_w")
    if mc is not None and float(mc) < FULL_ASK * full_w:
        return False  # a charge limit of ours below its power
    if mode == "control" and intent == "charge":
        try:
            return float(ctx.get("power_kw") or 0) * 1000 >= FULL_ASK * full_w
        except (TypeError, ValueError):
            return False
    if mode == "control" and intent not in ("normal", "charge"):
        return False  # held, selling: what it takes is ours
    # The sun: only a clear surplus over the charge power - the battery's own pace, whatever the mode
    return pv is not None and house is not None and float(pv) - float(house) >= 1.1 * full_w


TAPER_BANDS = (98, 95, 90, 85)  # levels where charging is watched on its own (highest first)


RUN_MIN = 25  # points a run must move to count as a long one
RUNS_KEPT = 20
RUNS_SURE = 10  # long runs each way before a size is suggested
FULL_WEIGHT = 3.0  # a run that starts or ends full counts this many times
FULL_DAYS = 14  # full within this many days, or the level may have drifted


class BatteryLearner:
    """The battery's real usable capacity and efficiency - from what goes in and out against what the level shows.

    Each run of charging (or discharging) of at least 10 points is written down as kWh per percent point:
    charging takes capacity/100 / charge-efficiency per point, discharging gives capacity/100 x discharge-efficiency.
    So their ratio is the round trip, and their geometric mean the capacity - neither needs the other to be known.
    Many write the label's kWh (13), while the level only spans what is usable (~11.5); and batteries wear.
    """

    def __init__(self, state: dict[str, Any]) -> None:
        self.s = state.setdefault("battery_learned", {})
        self.s.setdefault("in_pp", [])
        self.s.setdefault("out_pp", [])
        self.s.setdefault("seg", None)
        # temp_w (before 1.69) counted every charge, Energy Pilot's own slow ones too - it taught itself a cold battery
        self.s.pop("temp_w", None)

    def see(self, batt_w: float | None, soc: float | None, hours: float, capacity: float | None = None,
            packs: list[dict[str, Any]] | None = None, ratio: tuple[float, float] | None = None) -> None:
        """ratio: the battery's own kWh counters against its power (battcount.py), when they are trusted - what
        really went in and out per kWh the power says."""
        if batt_w is None or soc is None:
            return
        seg = self.s.get("seg")
        way = "in" if batt_w > 50 else "out" if batt_w < -50 else None
        if seg and way != seg["way"]:
            moved = abs(soc - seg["soc"])
            if moved >= 10 and seg["kwh"] > 0.5:
                per = seg["kwh"] / moved  # kWh per percent point
                if 0.02 <= per <= 1.0:  # 2 - 100 kWh batteries
                    key = seg["way"] + "_pp"
                    self.s[key] = (self.s.get(key) or [])[-19:] + [round(per, 4)]
                    if moved >= RUN_MIN:
                        # A long run (#214): the level shows whole percents, so a 10-point run can be 10 % off - long
                        # ones are added up, and those that start or end full (where the battery sets its level
                        # right) count the most.
                        full = max(float(seg["soc"]), float(soc), float(seg.get("top") or 0)) >= 99
                        rk = seg["way"] + "_runs"
                        self.s[rk] = (self.s.get(rk) or [])[-(RUNS_KEPT - 1):] + [[round(seg["kwh"], 3), round(moved, 1), full]]
            seg = None
        if way and seg is None:
            seg = {"way": way, "soc": soc, "kwh": 0.0, "top": soc}
        if seg:
            r = (ratio[0] if way == "in" else ratio[1]) if ratio and way else 1.0
            seg["kwh"] += abs(batt_w) / 1000 * hours * (r if 0.8 <= r <= 1.25 else 1.0)
            seg["top"] = max(float(seg.get("top") or soc), soc)
        self.s["seg"] = seg
        if packs and len(packs) > 1:
            # More than one battery (#192): the level the plan sees is theirs together, and one battery full with the
            # other lower never shows 99 %. Each counts on its own; it was full when every one of them has been since.
            now = time.time()
            seen = self.s.get("pack_full") if isinstance(self.s.get("pack_full"), dict) else {}
            seen = {k: v for k, v in seen.items() if int(k) < len(packs)}
            self.s.setdefault("pack_since", now)  # each battery's "not seen full since" counts from here
            for i, p in enumerate(packs):
                if isinstance(p, dict) and p.get("soc") is not None and float(p["soc"]) >= 99:
                    seen[str(i)] = now
            self.s["pack_full"] = seen
            if len(seen) == len(packs) and min(seen.values()) > float(self.s.get("last_full") or 0):
                self.s["last_full"] = min(seen.values())  # all balanced: from when the first of them was
                self.s.pop("full_unseen", None)
        elif soc >= 99:
            self.s["last_full"] = time.time()  # full: the cells have been balanced
            self.s.pop("full_unseen", None)
        if batt_w > 300:  # charging: how hard it charges at which level (most batteries slow down when nearly full)
            band = next((b for b in TAPER_BANDS if soc >= b), 0)
            key = str(band)
            self.s.setdefault("charge_w", {})
            self.s["charge_w"][key] = (self.s["charge_w"].get(key) or [])[-59:] + [round(batt_w)]

    def see_temp(self, batt_w: float | None, soc: float | None, temp: float | None, full: bool = False,
                 now: float | None = None) -> None:
        """How hard it charges when cold, cool and warm (below the levels where it slows down when nearly full).
        Only a charge nothing of ours or the sun's held back counts (full, see full_ask): Energy Pilot's own slower
        charging - asked for because of what was learned - was learned again as a battery that can't, and a cool
        battery ended at a fifth of its power (#452)."""
        if not full or batt_w is None or soc is None or temp is None or batt_w <= 300 or soc >= 85:
            return
        band = temp_band(temp)
        tw = self.s.setdefault(TEMP_KEY, {})
        t = time.time() if now is None else now
        tw[band] = (tw.get(band) or [])[-(TEMP_KEPT - 1):] + [[round(t), round(batt_w)]]

    def _temp_seen(self, band: str, now: float | None = None) -> list[float]:
        """The full-power charging seen in this band in the last TEMP_DAYS days (older ones may be another season)."""
        t = time.time() if now is None else now
        return sorted(float(x[1]) for x in (self.s.get(TEMP_KEY) or {}).get(band) or []
                      if isinstance(x, (list, tuple)) and len(x) == 2 and t - float(x[0]) <= TEMP_DAYS * 86400)

    def cold_share(self, temp: float | None, now: float | None = None) -> float:
        """The share of its charge power it really takes at this temperature - from the hardest full-power charging
        seen warm against seen this cold. 1 when warm, unknown, or not proven yet. An indoor battery stays at 1."""
        if temp is None or (band := temp_band(temp)) == "warm":
            return 1.0
        warm, here = self._temp_seen("warm", now), self._temp_seen(band, now)
        if len(warm) < TEMP_SURE or len(here) < TEMP_SURE:
            return 1.0
        return round(max(0.2, min(1.0, here[int(len(here) * 0.9)] / warm[int(len(warm) * 0.9)])), 2)

    def temp_info(self, now: float | None = None) -> dict[str, Any]:
        """For the diagnostics: per band how many full-power charges were seen, and why its share is what it is."""
        out = {}
        for band in ("cold", "cool", "warm"):
            n = len(self._temp_seen(band, now))
            if band == "warm":
                why = "reference"
            elif n < TEMP_SURE:
                why = "few"
            elif len(self._temp_seen("warm", now)) < TEMP_SURE:
                why = "few_warm"
            else:
                why = "learned"
            out[band] = {"n": n, "why": why}
        out["need"] = TEMP_SURE
        return out

    def days_since_full(self) -> float:
        """Days since the battery was last full - 0 until it has been watched for a while (no full charge at once)."""
        if "last_full" not in self.s:
            self.s["last_full"] = time.time()
            self.s["full_unseen"] = True  # counted from when it started watching, not from a full battery seen
        return (time.time() - float(self.s["last_full"])) / 86400

    def pack_days(self, n: int) -> list[dict[str, Any]]:
        """Each battery's days since it was last at 99 % or more (#192) - "unseen" when not since it was first watched."""
        seen = self.s.get("pack_full") if isinstance(self.s.get("pack_full"), dict) else {}
        since, now = float(self.s.get("pack_since") or time.time()), time.time()
        return [{"days": round((now - float(seen[str(i)])) / 86400, 1), "unseen": False} if str(i) in seen
                else {"days": round((now - since) / 86400, 1), "unseen": True} for i in range(n)]

    def taper(self) -> tuple[tuple[float, float], ...]:
        """How much of its charge power the battery really takes near full, as (from level, share) - learned by
        comparing the hardest charging seen high up with the hardest seen below 85 %. Nothing until it has seen enough."""
        cw = self.s.get("charge_w") or {}
        low = sorted(cw.get("0") or [])
        if len(low) < 20:
            return ()
        ref = low[int(len(low) * 0.9)]
        seen = {}
        for band in sorted(TAPER_BANDS):
            vals = sorted(cw.get(str(band)) or [])
            if len(vals) >= 10:
                seen[band] = max(0.2, min(1.0, vals[int(len(vals) * 0.9)] / ref))
        # A battery never charges faster higher up: what was seen at 90 % it can do at 85 % too. Slow charging that
        # was asked for (the plan's last half hour, a little sun) would otherwise look like a battery that can't.
        out, best = [], 0.0
        for band in sorted(seen, reverse=True):
            best = max(best, seen[band])
            seen[band] = best
        for band in sorted(seen):
            if seen[band] < 0.95:
                out.append((float(band), round(seen[band], 2)))
        return tuple(out)

    def _medians(self) -> tuple[float, float, int] | None:
        a, b = self.s.get("in_pp") or [], self.s.get("out_pp") or []
        if len(a) < 3 or len(b) < 3:
            return None
        return median(a), median(b), min(len(a), len(b))

    def _runs_pp(self, way: str) -> tuple[float, int] | None:
        """kWh per point from the long runs one way: added up, a run touching full counting FULL_WEIGHT times."""
        runs = [r for r in self.s.get(way + "_runs") or [] if isinstance(r, list) and len(r) == 3 and r[1] > 0]
        if len(runs) < 3:
            return None
        w = [FULL_WEIGHT if r[2] else 1.0 for r in runs]
        return sum(x * r[0] for x, r in zip(w, runs)) / sum(x * r[1] for x, r in zip(w, runs)), len(runs)

    def capacity(self) -> float | None:
        """Usable kWh: from the long runs once there are three each way, else from the short ones (three each way)."""
        a, b = self._runs_pp("in"), self._runs_pp("out")
        if a and b:
            cap = (a[0] * b[0]) ** 0.5 * 100
            return round(cap, 1) if 2 <= cap <= 100 else None
        m = self._medians()
        if not m:
            return None
        cap = (m[0] * m[1]) ** 0.5 * 100
        return round(cap, 1) if 2 <= cap <= 100 else None

    def reliable(self) -> bool:
        """Sure enough to suggest it (#214): RUNS_SURE long runs each way, and full within FULL_DAYS - a level that
        hasn't been set right at full for long drifts, and the size with it."""
        a, b = self._runs_pp("in"), self._runs_pp("out")
        if not (a and b and a[1] >= RUNS_SURE and b[1] >= RUNS_SURE):
            return False
        if self.s.get("full_unseen") or "last_full" not in self.s:
            return False
        return (time.time() - float(self.s["last_full"])) / 86400 <= FULL_DAYS

    def efficiency(self, datasheet: float) -> float:
        m = self._medians()
        if not m:
            return datasheet
        learned = min(0.95, max(0.7, m[1] / m[0]))  # the battery's own meter misses the inverter's loss: never above 95 %
        w = min(1.0, m[2] / 10)
        return round((1 - w) * datasheet + w * learned, 3)

    def info(self, datasheet: float) -> dict[str, Any]:
        m = self._medians()
        return {"efficiency": self.efficiency(datasheet), "capacity": self.capacity(), "seen": m[2] if m else 0}
