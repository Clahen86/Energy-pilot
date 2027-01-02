"""Energy Pilot's own engine - for homes that don't have a system of their own (and to compare with one that does).

1. House forecast: what the house uses, hour by hour, learned from its own history (recent weeks weigh most,
   weekdays and weekends apart).
2. Battery plan: dynamic programming over the hours prices are known - for each hour and battery level, the
   cheapest way on to the end, so the battery is filled when power is cheap or the sun gives too much, and used
   when power is dear. The energy left at the end is valued at what it will likely be worth later.
3. Car plan: the energy the car needs by the time it must be ready - sun first, then the cheapest hours.

Pure functions here (testable without Home Assistant); Engine at the bottom collects the numbers and runs them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import asyncio
import copy
import logging
import bisect
import math
import re
from statistics import median
import time
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

_LOGGER = logging.getLogger(__name__)


CAR_WAIT_MIN = 20  # % - a car below this never waits for a later day's prices
CAR_MARGIN_H, CAR_MARGIN_SHARE = 1.0, 0.1  # spare charging planned before a ready time: up to an hour, 10 % of the need (#395)


def ready_day(value: Any, now: datetime) -> Any:
    """The later day the car is to be ready on (#152), as a date - None when unset, unreadable, or not after today."""
    from datetime import date

    try:
        d = date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None
    return d if d > now.date() else None


def ready_time(value: Any, now: datetime | None = None) -> tuple[int, int] | None:
    """The car's "ready at" as (hour, minute), whatever the helper gives: "07:00", "07:00:00", "7:00 AM", a date and
    time ("2026-11-16T07:00:00+01:00", shown in local time) - None when unset ("00:00:00" is a helper left empty) or
    unreadable."""
    import re

    v = str(value or "").strip()
    if not v or v == "00:00:00" or v.lower() in ("unknown", "unavailable", "none"):
        return None
    if re.match(r"\d{4}-\d{2}-\d{2}[T ]", v):
        try:
            t = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        if t.tzinfo and now is not None and now.tzinfo:
            t = t.astimezone(now.tzinfo)
        hm = (t.hour, t.minute)
    else:
        m = re.match(r"^(\d{1,2})[:.](\d{2})(?::\d{2}(?:\.\d+)?)?\s*([ap]\.?m\.?)?$", v, re.I)
        if not m:
            return None
        h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
        if ap.startswith("p") and h < 12:
            h += 12
        elif ap.startswith("a") and h == 12:
            h = 0
        if h > 23 or mi > 59:
            return None
        hm = (h, mi)
    return hm


# ---------- house forecast ----------


def over_cap(hours: list[Hour], p: Plan, cap: float) -> list[Hour]:
    """The paid slots past the day's feed-in cap: per day the best-paid exports are kept up to the cap."""
    by_day: dict[Any, list[tuple[Hour, float]]] = {}
    for h, st in zip(hours, p.steps):
        if h.sell > 0 and st.grid_kwh < 0:
            by_day.setdefault(h.start.date(), []).append((h, -st.grid_kwh))
    out = []
    for rows in by_day.values():
        sold = 0.0
        for h, kwh in sorted(rows, key=lambda r: (-r[0].sell, r[0].start)):
            if sold >= cap - 1e-9:
                out.append(h)
            sold += kwh
    return out


def shortfall(hours: list[Hour], chosen: list[datetime], kw: float, need: float, ready: datetime | None,
              now: datetime | None = None, kw_of: Any = None) -> dict[str, Any]:
    """When the car must be ready: what the planned hours won't get it (kWh) - said, not hidden. Nothing when it
    gets there, or when no time is set (it then simply charges within the day). Only the time of each slot between
    now and leaving counts (a slot half gone, or running past the time it leaves, gives that much less)."""
    if not ready or need <= 0:
        return {}
    at = set(chosen)
    got = 0.0
    for h in hours:
        if h.start in at:
            a, b = max(h.start, now or h.start), min(h.start + timedelta(hours=h.length), ready)
            got += (kw_of(h) if kw_of else kw) * max(0.0, (b - a).total_seconds() / 3600)
    short = need - got
    return {"short_kwh": round(short, 1), "ready": ready.isoformat()} if short > 0.5 else {"ready": ready.isoformat()}


GUESS_SHARE = 0.6  # of a guessed price above the dearest known one, this much counts in the plan


def known_first(rows: list[dict]) -> list[float]:
    """The prices the plan counts on: a guessed one ("est": tomorrow's before they're out) above the dearest known price
    ahead counts with only part of the difference. A wrong guess that tomorrow is dear then costs little (tonight's dear
    hours are still mostly covered), but a dearer tomorrow is no longer hidden: capped at the dearest known price, a
    weekend's cheap prices made Monday look as cheap, and a near-empty battery stayed at its minimum at 0.08 EUR (#223).
    The guess is still shown as it is."""
    known = [r["price"] for r in rows if not r.get("est")]
    top = max(known) if known else None
    return [top + GUESS_SHARE * (r["price"] - top) if r.get("est") and top is not None and r["price"] > top else r["price"]
            for r in rows]


def computed_house(grid: dict, pv: dict, batt: dict, ev: dict, grid_sign: int = 1, batt_sign: int = 1) -> list[tuple[datetime, float]]:
    """kW per hour: grid (buying +) + sun - battery (charging +) - car; never below 0.
    An hour the battery has no history for is left out: counted as 0 its charging would look like house use
    (a battery sensor made lately, or one that was unavailable for a while)."""
    out = []
    for t in sorted(set(grid) & set(pv)):
        if batt and t not in batt:
            continue
        kw = pv[t] + grid[t] * grid_sign - batt.get(t, 0.0) * batt_sign - ev.get(t, 0.0)
        out.append((t, round(max(0.0, kw), 3)))
    return out


def solar_hours(fc: Any, ids: list[str]) -> dict[datetime, float]:
    """Home Assistant's energy/solar_forecast answer -> kWh per hour, the arrays (config entries) added up."""
    out: dict[datetime, float] = {}
    for i in ids:
        for t, wh in (((fc or {}).get(i) or {}).get("wh_hours") or {}).items():
            try:
                dt = datetime.fromisoformat(str(t)).replace(minute=0, second=0, microsecond=0)
                out[dt] = round(out.get(dt, 0.0) + float(wh) / 1000, 3)
            except (TypeError, ValueError):
                continue
    return out

def house_profile(rows: list[tuple[datetime, float]], now: datetime) -> dict[tuple[bool, int], float]:
    """{(weekend, hour): kWh} from hourly means (kW) - the last weeks weigh most."""
    sums: dict[tuple[bool, int], float] = {}
    weights: dict[tuple[bool, int], float] = {}
    for when, kw in rows:
        if kw is None or kw < 0 or kw > 50:
            continue
        age_days = max(0.0, (now - when).total_seconds() / 86400)
        w = 0.5 ** (age_days / 10)  # half the weight every 10 days
        key = (when.weekday() >= 5, when.hour)
        sums[key] = sums.get(key, 0.0) + kw * w
        weights[key] = weights.get(key, 0.0) + w
    return {k: sums[k] / weights[k] for k in sums if weights[k] > 0}


def house_forecast(profile: dict[tuple[bool, int], float], hours: list[datetime], fallback: float = 0.6) -> list[float]:
    out = []
    for h in hours:
        v = profile.get((h.weekday() >= 5, h.hour))
        if v is None:
            v = profile.get((not (h.weekday() >= 5), h.hour), fallback)
        out.append(round(v, 3))
    return out


# ---------- battery plan ----------

FULL_EVERY_D = 14  # days without a full battery before it may go to 100 % once (cell balancing)
CARE = {"spare": 1.0, "balanced": 0.5, "most": 0.2}  # share of the battery's wear a move must pay for


def tibber_home(homes: dict[str, Any], entity: str, name: str | None) -> list[dict[str, Any]]:
    """The price list of the Tibber home the chosen sensor belongs to (#119): tibber.get_prices gives every home on
    the account, keyed by its name - the one whose name is in the sensor's, else the only or first one."""
    if not homes:
        return []
    if len(homes) > 1:
        hay = " ".join([re.sub(r"[^a-z0-9]", "", str(name or "").lower()), re.sub(r"[^a-z0-9]", "", entity.lower())])
        for k, v in sorted(homes.items(), key=lambda kv: -len(str(kv[0]))):
            key = re.sub(r"[^a-z0-9]", "", str(k).lower())
            if key and key in hay:
                return v or []
    return next(iter(homes.values()), []) or []


@dataclass
class Battery:
    capacity_kwh: float = 10.0
    max_charge_kw: float = 3.0
    max_discharge_kw: float = 3.0
    min_soc: float = 10.0  # %
    max_soc: float = 100.0
    grid_max_soc: float = 100.0  # charging from the grid stops here (the last % wear most); the sun may fill it up
    efficiency: float = 0.92  # round trip
    grid_charge: bool = True  # may charge from the grid when it pays
    import_limit_kw: float | None = None  # main fuse: never buy more than this in an hour
    quiet: frozenset = frozenset()  # hours (0-23) the battery must not charge from the grid (the sun still fills it)
    export: bool = False  # may sell from the battery when it pays (off unless the user turns it on)
    # A hold keeps the sun's surplus out of the battery (it is sold): only an inverter whose hold sets the charge limit,
    # and only with "sell the sun" on. Otherwise a hold still takes the sun, and the plan must count it so (#85).
    sun_blockable: bool = True
    wear: float = 0.0  # what one kWh into or out of the battery wears it (money per kWh) - a move must beat it
    ac_kw: float | None = None  # the inverter's AC power (invpower.py): grid charging and discharging go through it
    ac_sun: bool = False  # a hybrid: the sun goes out through the same AC side as the battery (counts against ac_kw)
    export_limit_kw: float | None = None  # what may be sent to the grid
    taper: tuple = ()  # (from level, share of the charge power it really takes) - learned; most slow down near full
    no_discharge: frozenset = frozenset()  # slots the battery must not discharge in (the car charges on cheap power)
    no_export: frozenset = frozenset()  # slots the battery must not sell in (the user keeps the cheap hours for charging)
    peak_kw: float | None = None  # power tariff: the month's peak so far - buying more costs peak_price per kW
    peak_price: float = 0.0
    peak_free: frozenset = frozenset()  # slots that don't count toward the power tariff (nights, weekends …)
    # The average of the highest days (Norway, Sweden): this month's days so far, how many count, and what an unknown
    # day is taken to be - so a new day that would push into the top three is priced, not only one above the average
    peak_days: tuple = ()  # (("05", 3.4), …)
    peak_n: int = 1
    peak_month: str = ""
    peak_guide: float = 0.0
    peak_tiers: tuple = ()  # Norway: ((from kW, to kW, price a month), …) - the step the peak lands in is the price
    peak_window_min: int = 60  # the metering window: 60 (Norway, Sweden), 15 (Belgium)
    peak_floor: float = 0.0  # billed at least this (Flanders: 2.5 kW) - a peak under it is free
    peak_nth: bool = False  # the bill is the month's peak_n-th highest hour, any hours (Helen, #335) - not days' average
    peak_night: frozenset = frozenset()  # slots where only peak_share of what is bought counts (Helen's nights: 80 %)
    peak_share: float = 1.0
    cover: frozenset = frozenset()  # slots the battery covers the house in rather than holding (the user's high-tariff hours)
    targets: tuple = ()  # (hour, minute, soc %): the user wants at least this much in the battery at that time, every day
    at: tuple = ()  # (datetime, soc %): at least this much at that very time (a storm coming: storm.py)
    force: dict = field(default_factory=dict)  # "YYYY-MM-DDTHH" -> "charge" / "sell" / "hold": the user's own hours
    calm: bool = False  # the charge power is set by Energy Pilot (not only on and off): charge calmly (CALM)
    full_charge_kw: float | None = None  # the charge power before the cold's share (blend.full_ask, #452); None = max_charge_kw


GENTLE = 0.0015  # gentle charging: the extra per kWh is 2 x GENTLE x kW of the typical price (1.8 % at 6 kW)
# Calm charging (#279), for a battery whose charge power Energy Pilot sets: the extra per kWh is 2 x CALM x the share of
# full power, of the typical price - 20 % at full power, 10 % at half. Slots within about a tenth of each other's price
# share the charge at a low, steady power instead of a few at full power (easier on the battery); where one slot is
# clearly cheaper it still wins. One that only turns charging on and off charges as before.
CALM = 0.1
STEP_KWH = 0.5  # the largest 2 % step the hourly plan takes (a 25 kWh battery); bigger ones step 1 %
SUN_DOUBT = 0.15  # share of the way from the expected sun towards the poor day the battery plan counts on


def doubt_sun(sun: float, raw: float | None, low: float | None) -> float:
    """The sun the battery plan counts on: a little less when the forecast is unsure (its poor day far below what it
    expects), the same when it is sure or has no poor day. sun is the learned figure; raw and low the forecast's own."""
    if low is None or not raw or raw <= low:
        return sun
    return max(0.0, sun * (1 - SUN_DOUBT * (raw - low) / raw))


@dataclass
class Hour:
    start: datetime
    price: float  # buy, per kWh
    sell: float  # sell, per kWh (0 when export isn't paid)
    house: float  # kWh
    sun: float  # kWh
    length: float = 1.0  # hours: 0.25 with quarter-hour prices (Europe since Oct 2025), 0.5 half-hour (UK Agile)


@dataclass
class Step:
    start: datetime
    action: str  # "charge_grid", "charge_sun", "discharge", "hold"
    soc_start: float
    soc_end: float
    grid_kwh: float  # + bought, - sold
    cost: float
    # What one more kWh in the battery after this slot is worth to the rest of the plan (money per stored kWh): what
    # the "why" weighs a move against - kept is worth this, used now saves the price after the loss and wear.
    worth: float | None = None


@dataclass
class Plan:
    steps: list[Step] = field(default_factory=list)
    cost: float = 0.0
    cost_without: float = 0.0  # the same hours without a battery

    @property
    def saving(self) -> float:
        return round(self.cost_without - self.cost, 2)


END_KEEP = 0.95  # what a kWh left at the plan's end is worth against one used now (#319)


def end_price(hours: list[Hour], b: Battery) -> float:
    """What a kWh still in the battery when the plan ends is worth (per kWh stored).

    It's what filling it again costs: the cheap hours, not the average of an expensive day - else the plan keeps
    power it could use in the morning, and even buys at 21:00 to have some left. Only when the plan sees at least
    18 hours (a night with its cheap hours) and the battery may charge from the grid; otherwise the median as before."""
    prices = sorted(h.price for h in hours)
    if not prices:
        return 0.0
    eff = math.sqrt(b.efficiency)
    span = (hours[-1].start - hours[0].start).total_seconds() / 3600 if len(hours) > 1 else 0
    if span < 18 or not b.grid_charge:
        return median(prices) * eff
    # Filling it again costs the cheap price after the loss on the way in, and the wear of that kWh going in.
    return prices[int(len(prices) * 0.1)] / eff + b.wear


def use_value(hours: list[Hour], b: Battery) -> float:
    """The most a kWh kept at the plan's end can be worth to the plan: what it saves used in a dear hour (the top
    tenth of the prices), after the loss on the way out and the wear. The plan's end value never goes above it (#184:
    a Huawei at ~85 % round trip valued its kWh at 0.34 to refill, used at 0.38 it saved only 0.32 - so it held all the
    time, never using what it had, and even bought to keep it full)."""
    prices = sorted(h.price for h in hours)
    if not prices:
        return 0.0
    return max(0.0, prices[min(len(prices) - 1, int(len(prices) * 0.9))] * math.sqrt(b.efficiency) - b.wear)


def sell_bonus(st: dict[str, Any], lat: float | None = None, lon: float | None = None):
    """The supplier's bonus on top of the market price for what is sent out (the Netherlands from 2027): a percentage
    of the price, only in the hours set (none set: all day), and only when the price is above 0. "sell_bonus_sun":
    from sunrise to sunset instead, at the home (#132 - a "solar bonus" in daylight). -> f(time or hour, price)."""
    try:
        pct = float(st.get("sell_bonus_pct") or 0) / 100
        f, to = int(st.get("sell_bonus_from") or 0), int(st.get("sell_bonus_to") or 0)
    except (TypeError, ValueError):
        return lambda _h, _v: 0.0
    if not pct:
        return lambda _h, _v: 0.0

    sun = bool(st.get("sell_bonus_sun")) and lat is not None and lon is not None

    def inside(t: Any) -> bool:
        if sun and isinstance(t, datetime) and t.tzinfo is not None:
            from .sunshape import sun_pos

            return sun_pos(t + timedelta(minutes=7), float(lat), float(lon))[0] > 0  # the sun up in the slot
        h = t.hour if isinstance(t, datetime) else int(t)
        if f == to:
            return True  # no window: all day
        return (h >= f or h < to) if f > to else f <= h < to

    return lambda t, v: v * pct if v > 0 and inside(t) else 0.0


TARGET_PENALTY = 1000.0  # per % short of a target, times the dearest price: a target wins over any saving


def peak_margin(hours: list[Hour], b: "Battery", soc: float | None, err_kwh: float | None, now: datetime) -> tuple:
    """A small reserve over the minimum at the end of each run of hours the battery covers the house in (a power
    tariff's 07-20 the user chose to cover), so a surprise late in it - two big appliances in the last hour - doesn't
    empty it before 20:00 (#260). The plan keeps it; the battery may still use it down to the minimum when the house
    needs more than forecast: it is kept until the run's last hour, which may use it. Its size: twice how much the
    house's use usually misses the forecast in an hour, 3-10 % of the battery. ((time, %), …) for Battery.at - nothing
    without such hours."""
    if not b.cover or len(hours) < 2 or not b.capacity_kwh or soc is None:
        return ()
    pct = min(10.0, max(3.0, 2 * (err_kwh or 0.0) / b.capacity_kwh * 100))
    if b.min_soc + pct >= b.max_soc:
        return ()
    out = []
    for i, h in enumerate(hours):
        if h.start not in b.cover or (i + 1 < len(hours) and hours[i + 1].start in b.cover):
            continue
        end = h.start + timedelta(hours=h.length)
        first = i
        while first > 0 and hours[first - 1].start in b.cover:
            first -= 1
        # kept until the last hour of the run starts - then it is free for what comes (else a surprise in the last hour
        # would make the plan hold and buy in the dear hour instead); in the run and already inside it: used now
        keep = max(hours[first].start, end - timedelta(hours=1))
        if keep <= now or (hours[first].start <= now and soc < b.min_soc + pct):
            continue
        out.append((keep, round(b.min_soc + pct, 1)))
    return tuple(out)


def target_levels(hours: list[Hour], targets: tuple, at: tuple = (), pct_per_h: float | None = None,
                  cap: float = 100.0, sun_reach: Any = None) -> dict[int, float]:
    """Slot boundary (index i = before slot i, n = after the last) -> the least % the user wants there.

    A target at a given time (a storm, "charge to X % by then") counts at the last boundary before it - reached in
    time, not a slot late. One past the known prices: by their end, what can't still go in after them (pct_per_h:
    how fast it charges) - so it isn't left too late when the next prices come."""
    if not hours or not (targets or at):
        return {}
    start, end = hours[0].start, hours[-1].start + timedelta(hours=hours[-1].length)
    bounds = [h.start for h in hours] + [end]
    req: dict[int, float] = {}
    for t, soc in at:
        if not isinstance(t, datetime):
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=start.tzinfo)  # a time without its zone (a storm warning's "from"): the home's (#102)
        elif start.tzinfo is None:
            continue  # a zone on the time but none on the hours (a replay): nothing to set it against (#326)
        if start < t <= end:
            i = max(1, max(x for x in range(len(bounds)) if bounds[x] <= t))
            req[i] = max(req.get(i, 0.0), float(soc))
        elif t > end and pct_per_h:
            need = min(float(soc) - pct_per_h * (t - end).total_seconds() / 3600, cap)  # (not past the grid limit yet)
            if need > 0:
                req[len(bounds) - 1] = max(req.get(len(bounds) - 1, 0.0), need)
    # A daily target is a time on the home's clock: matched against each slot's own clock time (the slots carry their
    # own UTC offset), so 07:00 stays 07:00 across a clock change - not 08:00 from the first slot's offset.
    wall = [(b.date(), b.hour * 60 + b.minute) for b in bounds]
    for t in targets:
        hh, mm, soc = t[:3]
        sun_only = len(t) > 3 and bool(t[3])
        tm = int(hh) * 60 + int(mm)
        for k in range(-1, 4):
            want = (start.date() + timedelta(days=k), tm)
            if not (wall[0] < want <= wall[-1]):
                continue
            i = next((x for x in range(1, len(bounds)) if wall[x] >= want), None)
            if i is None:
                continue
            want_soc = float(soc)
            if sun_only:
                # "Sun only" (#130): as far as that day's surplus sun can fill it from empty - never bought for
                want_soc = min(want_soc, sun_reach(i)) if sun_reach else 0.0
                if want_soc <= 0:
                    continue
            req[i] = max(req.get(i, 0.0), want_soc)
    return req


def sun_reach(hours: list[Hour], min_soc: float, capacity_kwh: float, eff: float):
    """For a "sun only" target at boundary i: the level the surplus sun of that day (from midnight, or from now) can
    fill the battery to, starting at the minimum."""
    def reach(i: int) -> float:
        if not capacity_kwh or i <= 0:
            return 0.0
        day = hours[i - 1].start.date()
        kwh = sum(max(0.0, h.sun - h.house) for h in hours[:i] if h.start.date() == day)
        return round(min(100.0, min_soc + kwh * eff / capacity_kwh * 100), 2) if kwh > 0 else 0.0
    return reach


def cheap_slots(hours: list[Hour], share: float = 0.25) -> frozenset:
    """The cheap slots: a buy price in the lowest quarter of the span between the cheapest and the dearest.
    On a night tariff (Intelligent Go, Economy 7) that is the night; with flat prices nothing is cheap."""
    prices = [h.price for h in hours]
    if not prices or max(prices) - min(prices) < 1e-6:
        return frozenset()
    cut = min(prices) + share * (max(prices) - min(prices))
    return frozenset(h.start for h in hours if h.price <= cut + 1e-9)


PEAK_STEPS_KW = (0.0, 1.0, 2.0)  # power tariff: the new peaks tried above the month's so far


SUN_FIRST = 0.04  # sun sold while the battery has room must beat storing it by about 4 % of the price (#85)


GRID_HURDLE = 0.07  # a grid charge must beat later use by about 7 % after the loss (10 % held back real savings)
# ... but only 3 % in the plan's cheapest quarter of slots, when it sees a whole night ahead (18 hours or more): there
# a charge is what the battery is for, and a thin but sure gain is a gain (replays on a month of real prices: about
# +1-3 % saved on spot and Agile, none less). The dear-hour buy of #100 still pays the full hurdle.
HURDLE_FREE_Q = 0.25
CHEAP_HURDLE = 0.03


AWAY_SHARE = 0.45  # a day using less than this share of a normal day's power: nobody was home
AWAY_RUN = 2  # ... two such days in a row or more (a holiday, not one quiet Sunday)


def without_away_days(rows: list[tuple[datetime, float]], tz: Any, marked: Any = None) -> list[tuple[datetime, float]]:
    """The house's hours without the days nobody was home (a holiday): they taught the forecast a house that uses
    almost nothing, and the first week back was planned too low. Found from the use itself - no trackers needed;
    the forecast for days away comes from away.py (the "Away" button). marked: the days the "Away" button was on
    (away.days) - left out however much was used (#438)."""
    days: dict[Any, float] = {}
    count: dict[Any, int] = {}
    for t, kw in rows:
        d = t.astimezone(tz).date() if t.tzinfo else t.date()
        days[d] = days.get(d, 0.0) + (kw or 0.0)
        count[d] = count.get(d, 0) + 1
    full = sorted(d for d, n in count.items() if n >= 20)  # whole days only
    away = {d for d in (marked or ()) if d in count}
    if len(full) >= 10:
        normal = median(days[d] for d in full)
        low = {d for d in full if days[d] < normal * AWAY_SHARE}
        for d in sorted(low):
            run = [d]
            while (n := run[-1] + timedelta(days=1)) in low:
                run.append(n)
            if len(run) >= AWAY_RUN:
                away.update(run)
    if not away or len([d for d in full if d not in away]) < 7:
        return rows  # (most days "away": that is how this house is - kept)
    return [(t, kw) for t, kw in rows if (t.astimezone(tz).date() if t.tzinfo else t.date()) not in away]


def peak_reserve(settings: dict[str, Any]) -> float | None:
    """The battery's level kept back for peak shaving (a power tariff), in % - None when not set or not sane."""
    try:
        v = float(settings.get("peak_reserve") or 0)
    except (TypeError, ValueError):
        return None
    return v if 0 < v <= 90 else None


def plan_battery(hours: list[Hour], soc_now: float, b: Battery, end_value: float | None = None, step_pct: float | None = None) -> Plan:
    """The cheapest way through the hours, starting at soc_now (%).

    A power tariff is paid once for the month's peak, not for every slot over it - so the plan can't simply add a cost
    per slot (three slots over the peak were paid three times, and one big peak looked cheaper than a few small ones).
    Instead the plan is made with the peak held at a few levels (the month's so far, a little above, no limit), each
    is priced with its own peak paid once, and the cheapest wins."""
    # Every slot with real numbers only: a "nan" or an infinite price, use or sun made the whole plan meaningless (a
    # slot without a finite way through took the first choice by default). Such a slot is left out - not followed.
    hours = [h for h in hours if h.length and h.length > 0 and all(
        isinstance(v, (int, float)) and math.isfinite(v) for v in (h.price, h.sell, h.house, h.sun))]
    if not hours or not b.capacity_kwh or b.capacity_kwh <= 0:
        return Plan()  # (no battery size: nothing to plan - and every step below divides by it)
    if b.peak_kw is None or not (b.peak_price or b.peak_tiers):
        return _plan_battery(hours, soc_now, b, end_value, step_pct, None)[0]
    free = _plan_battery(hours, soc_now, b, end_value, step_pct, None)
    top = max(_windows(hours, [s.grid_kwh for s in free[0].steps], b).values(), default=0.0)
    if top <= b.peak_kw + 1e-9:
        return free[0]  # no new peak even without holding it: nothing to weigh (most hours - one plan, as fast as before)
    tries = [free] + [_plan_battery(hours, soc_now, b, end_value, step_pct, b.peak_kw + up)
                      for up in PEAK_STEPS_KW if b.peak_kw + up < top - 1e-9]
    return min(tries, key=lambda t: t[1])[0]


def _pw(b: Battery, h: Hour) -> float:
    """The share of a slot's buying that counts toward the power tariff (Helen's nights: 0.8)."""
    return b.peak_share if h.start in b.peak_night else 1.0


def _windows(hours: list[Hour], grids: list[float], b: Battery) -> dict[datetime, float]:
    """The kW bought in each metering window (an hour in Norway and Sweden, a quarter in Belgium): quarter-hour slots
    in an hourly window are added up - 12 kW for one quarter and nothing the rest is a 3 kW hour, not 12."""
    win: dict[datetime, list[float]] = {}
    for h, g in zip(hours, grids):
        if h.start in b.peak_free or not h.length:
            continue
        mins = b.peak_window_min if h.length * 60 < b.peak_window_min else int(h.length * 60)
        start = h.start.replace(minute=h.start.minute // mins * mins if mins < 60 else 0, second=0, microsecond=0)
        w = win.setdefault(start, [0.0, 0.0])
        # sold power doesn't cancel what was bought in the window (the meter counts imports); a night slot counts at
        # its share (Helen: 80 %)
        w[0] += max(0.0, g) * (b.peak_share if h.start in b.peak_night else 1.0)
        w[1] = max(w[1], mins / 60)
    return {t: max(0.0, kwh) / hrs for t, (kwh, hrs) in win.items() if hrs}


def _peak_cost(hours: list[Hour], grids: list[float], b: Battery) -> float:
    """What the plan's peaks add to the bill - once. One peak a month: the kW over the month's so far. The average of
    the highest days (Norway, Sweden): how much the plan's days lift that average; Norway's steps: the step it lands in."""
    if b.peak_n > 1 and b.peak_month and b.peak_nth:
        from .powertariff import nth_level

        # Helen (#335): the month's n-th highest hour - every hour its own, the same day too
        by_h: dict[str, dict[str, float]] = {}
        for t, kw in _windows(hours, grids, b).items():
            by_h.setdefault(t.strftime("%Y-%m"), {})[t.strftime("%d-%H")] = kw
        known = dict(b.peak_days)
        total = 0.0
        for month, hrs in by_h.items():
            base = known if month == b.peak_month else {}
            both = dict(base)
            for k, kw in hrs.items():
                both[k] = max(both.get(k, 0.0), kw)
            old = nth_level(base.values(), b.peak_n, b.peak_guide, b.peak_floor)
            new = nth_level(both.values(), b.peak_n, b.peak_guide, b.peak_floor)
            total += max(0.0, new - old) * b.peak_price * b.peak_n
        return total
    if b.peak_n > 1 and b.peak_month:
        from .powertariff import tier_price, top_n_avgs

        by: dict[str, dict[str, float]] = {}
        for t, kw in _windows(hours, grids, b).items():
            day = by.setdefault(t.strftime("%Y-%m"), {})
            d = t.strftime("%d")
            day[d] = max(day.get(d, 0.0), kw)
        known = dict(b.peak_days)
        total = 0.0
        for month, days in by.items():
            old, new = top_n_avgs(known if month == b.peak_month else {}, days, b.peak_n, b.peak_guide, b.peak_floor)
            if b.peak_tiers:  # Norway: the price of the step the peak ends in, against the step it is in now
                total += max(0.0, tier_price(b.peak_tiers, new) - tier_price(b.peak_tiers, old))
            else:
                total += max(0.0, new - old) * b.peak_price * b.peak_n
        return total
    top = max(_windows(hours, grids, b).values(), default=0.0)
    return max(0.0, top - (b.peak_kw or 0.0)) * b.peak_price
    top = max((g / h.length for h, g in zip(hours, grids) if h.start not in b.peak_free and h.length), default=0.0)
    return max(0.0, top - (b.peak_kw or 0.0)) * b.peak_price


def _plan_battery(hours: list[Hour], soc_now: float, b: Battery, end_value: float | None, step_pct: float | None,
                  cap: float | None) -> tuple[Plan, float]:
    """One plan, and what it really costs in all (the end value and the power tariff's peak paid once included).
    cap: the power tariff's peak held here - buying above it in a slot is steered away from (not counted as the bill)."""
    if step_pct is None:
        # Small enough that one step is less than the house uses in a slot - else a quarter hour where the house
        # takes 0.2 kWh can't use the battery at all (one 2 % step of 13 kWh is 0.26 kWh). A big battery takes 1 %
        # in hours too: one 2 % step of 45 kWh is 0.9 kWh, and an hour where the house needs 0.5 kWh then throws the
        # rest of the step away in the plan - so it charged too little at night and ran empty in the dear evening.
        hourly = min(h.length for h in hours) >= 1
        step_pct = 2.0 if hourly and b.capacity_kwh * 0.02 <= STEP_KWH else 1.0
    eff = math.sqrt(b.efficiency)
    levels = [round(b.min_soc + i * step_pct, 4) for i in range(int((b.max_soc - b.min_soc) / step_pct) + 1)]
    if levels[-1] < b.max_soc:
        levels.append(b.max_soc)
    kwh = lambda pct: pct / 100 * b.capacity_kwh  # noqa: E731
    if end_value is None:
        end_value = median(h.price for h in hours) * eff  # what a kWh left over will be worth later
    req = target_levels(hours, b.targets, b.at, b.max_charge_kw * eff / b.capacity_kwh * 100 * 0.8 if b.capacity_kwh else None,
                        b.grid_max_soc, sun_reach(hours, b.min_soc, b.capacity_kwh, eff))
    # A target between two levels (95 % with 2 % steps from 10 %) is a level of its own - else only 94 % is reached
    extra = sorted({round(v, 4) for v in req.values() if b.min_soc < v < b.max_soc} - set(levels))
    if extra:
        levels = sorted(set(levels) | set(extra))
    if soc_now is not None and soc_now < b.min_soc - step_pct / 2 and soc_now >= 0:
        # Below its floor now (8 % with 20 % set, #346): the plan starts from the real level, not the floor - else it
        # bought 1 kWh too little for the night. Those levels can only be climbed out of, never discharged into.
        below = [round(soc_now + i * step_pct, 4) for i in range(int((b.min_soc - soc_now) / step_pct) + 1)]
        levels = sorted(set(levels) | {v for v in below if v < b.min_soc - 1e-9})
    n, m = len(hours), len(levels)
    INF = float("inf")
    pct_step = step_pct / 100 * b.capacity_kwh  # kWh between two levels
    # Selling from the battery must beat buying the kWh back: the cheapest price ahead after the loss, plus the wear
    # out and in again. Below that it would sell at a loss - also a small rest from rounding to whole steps.
    refill = (min(h.price for h in hours) / b.efficiency if b.grid_charge else 0.0) + 2 * b.wear / eff
    # the plan's cheapest quarter of slots (by rank, the earlier first on a tie), when it sees 18 hours or more
    _span = (hours[-1].start - hours[0].start).total_seconds() / 3600 + hours[-1].length
    cheap_set = ({i for i, _ in sorted(enumerate(hours), key=lambda x: (x[1].price, x[0]))[:max(1, int(len(hours) * HURDLE_FREE_Q))]}
                 if _span >= 18 else set())
    gentle = GENTLE * median(h.price for h in hours)  # in the prices' own money (kr, €, £)
    calm = CALM * abs(median(h.price for h in hours))
    sun_first = SUN_FIRST * abs(median(h.price for h in hours))
    # the user's own choice: for this half hour ("…T19:30", a half-hourly tariff), else for the whole hour ("…T19")
    forced = [b.force.get(h.start.strftime("%Y-%m-%dT%H:%M")) or b.force.get(h.start.strftime("%Y-%m-%dT%H")) for h in hours]
    push = 5 * max(1.0, max(abs(h.price) for h in hours))
    best = [[INF] * m for _ in range(n + 1)]
    choice: list[list[tuple[int, str, float, float, float]]] = [[(0, "hold", 0.0, 0.0, 0.0)] * m for _ in range(n)]
    pen = TARGET_PENALTY * max(1.0, max(h.price for h in hours))
    for j, lv in enumerate(levels):
        best[n][j] = -(kwh(lv) - kwh(b.min_soc)) * end_value + max(0.0, req.get(n, 0.0) - lv) * pen
    for i in range(n - 1, -1, -1):
        h = hours[i]
        # Only the levels the battery can reach in this slot (a quarter of an hour moves it a quarter as far).
        # By the level's value, not its place: a target's own level between two steps doesn't shorten the reach.
        up = (int(b.max_charge_kw * h.length * eff / pct_step) + 2) * step_pct
        down = (int(b.max_discharge_kw * h.length / pct_step) + 2) * step_pct
        for j, lv in enumerate(levels):
            for k in range(bisect.bisect_left(levels, lv - down - 1e-9), bisect.bisect_right(levels, lv + up + 1e-9)):
                nxt = levels[k]
                delta = kwh(nxt) - kwh(lv)  # + stored, - taken out (energy in the battery)
                if forced[i] == "hold" and k != j or forced[i] == "charge" and delta < 0 or forced[i] == "sell" and delta > 0:
                    continue  # the user's own hour: only what they chose
                if delta < 0 and nxt < b.min_soc - 1e-9:
                    continue  # never down below the floor (levels under it are only there to climb out of)
                topup = False
                if delta > 0:
                    share = next((sh for lvl, sh in sorted(b.taper, reverse=True) if lv >= lvl), 1.0)
                    if delta / eff > b.max_charge_kw * share * h.length + 1e-9:
                        continue  # more than it takes at this level (it slows down when nearly full)
                    into = delta / eff  # what has to go in
                    from_sun = min(into, max(0.0, h.sun - h.house))
                    if b.ac_kw is not None and into - from_sun > b.ac_kw * h.length + 1e-9:
                        continue  # from the grid only as fast as the inverter's AC side (the sun's DC goes in beside it)
                    grid = h.house - h.sun + into
                    if not b.grid_charge and grid > max(0.0, h.house - h.sun) + 1e-9:
                        continue
                    action = "charge_sun" if into - from_sun < 1e-6 else "charge_grid"
                    if h.start.hour in b.quiet and action == "charge_grid":
                        continue  # quiet hours: nothing bought for the battery - the sun's surplus still goes in
                    if action == "charge_grid" and h.start in b.cover and not forced[i]:
                        continue  # nor bought for it in the user's high-tariff hours
                    if action == "charge_grid" and nxt > b.grid_max_soc + 1e-9:
                        continue  # not above the grid limit with power bought - only the sun fills it beyond
                    if action == "charge_grid" and from_sun > 1e-6 and into - from_sun < pct_step / eff - 1e-9 and not forced[i]:
                        # Only the rest of one level step bought (#156): the sun's surplus is a little smaller than a
                        # step, so the plan "buys" the remainder - 0.1 kWh at noon showed as a grid charge. It is the sun
                        # charging: shown so, and run as normal (nothing bought; the battery ends a hair lower).
                        action, topup = "charge_sun", True
                elif delta < 0:
                    if h.start in b.no_discharge:
                        continue  # the car charges on cheap power now: it takes it from the grid, not the battery
                    out = -delta * eff  # what comes out to the house
                    if -delta > b.max_discharge_kw * h.length + 1e-9:
                        continue
                    sun_ac = max(0.0, h.sun) if b.ac_sun else 0.0  # a hybrid's sun shares the AC side with the battery
                    if b.ac_kw is not None and out + sun_ac > b.ac_kw * h.length + 1e-9:
                        continue  # never more out than the inverter can turn into AC
                    need = max(0.0, h.house - h.sun)
                    if not (out > need + 1e-9 and (forced[i] == "sell" or b.export and h.sell > 0 and h.start not in b.no_export
                                                   and h.sell >= refill - 1e-9)):
                        continue  # covering the house is weighed below, the way the inverter really does it
                    action = "export"  # sells what the house doesn't use
                    grid = h.house - h.sun - out
                    if action == "export" and b.export_limit_kw is not None and -grid > b.export_limit_kw * h.length + 1e-9:
                        continue  # more than may go out on the grid
                else:
                    if not b.sun_blockable and j + 1 < m and not forced[i]:
                        # This inverter's hold still stores the sun's surplus: a hold that "sells" a surplus big enough
                        # for the next step up can't happen - the battery would take it (it is a charge from the sun).
                        step_up = (kwh(levels[j + 1]) - kwh(lv)) / eff
                        share = next((sh for lvl, sh in sorted(b.taper, reverse=True) if lv >= lvl), 1.0)
                        if step_up <= max(0.0, h.sun - h.house) and step_up <= b.max_charge_kw * share * h.length + 1e-9:
                            continue
                    grid = h.house - h.sun
                    action = "hold"
                    grid_pen = 0.0
                    if h.start in b.cover and not forced[i] and grid > 0.01 and kwh(lv) > kwh(b.min_soc) + 1e-9:
                        # the user's high-tariff hours: waiting while the house buys is steered away from - not barred,
                        # so a slot where the battery can't cover (the inverter full of sun) still has a way through
                        grid_pen = push * min(grid, kwh(lv) - kwh(b.min_soc))
                if b.import_limit_kw is not None and grid > b.import_limit_kw * h.length + 1e-9 and delta > 0:
                    continue  # charging would trip the main fuse
                if grid < 0 and b.export_limit_kw is not None:
                    # Over the limit on selling the sun is lost (clipped): it earns nothing - so the plan keeps room in
                    # the battery for it, rather than filling it with power bought before a sunny day.
                    cost = max(grid, -b.export_limit_kw * h.length) * h.sell
                else:
                    cost = grid * h.price if grid > 0 else grid * h.sell
                cost += abs(delta) * b.wear  # every kWh in or out wears the battery: a move must pay for that too
                # The peak held (power tariff): buying above it is steered away from - priced as a kW over it in every
                # such slot. Only steering: the bill's peak is paid once, after (_peak_cost).
                soft = grid_pen if action == "hold" else 0.0  # (steering only, like the peak below - not the bill)
                if cap is not None and b.peak_price and h.start not in b.peak_free and grid / h.length * _pw(b, h) > cap:
                    soft += (grid / h.length * _pw(b, h) - cap) * b.peak_price
                # Sun sold while the battery still has room (#85): only for a clear gain - else it fills first and
                # sells after. Selling now to store a cent cheaper later swapped every half hour, and a cloud later
                # left the battery short. (Steering only, not the bill.)
                if grid < 0 and action in ("hold", "charge_sun") and nxt < b.max_soc - 1e-9 and not forced[i]:
                    sold_sun = min(-grid, max(0.0, h.sun - h.house))
                    soft += sun_first * min(sold_sun, (kwh(b.max_soc) - kwh(nxt)) / eff)
                # Equal prices (a night tariff): charge in the first slots, not the last - a battery that slows down
                # near full, or a slot the supplier moves, then still leaves it full. Far too small to change a choice
                # where prices differ (at most 0.0002 per kWh over two days of quarter hours).
                early = delta * i * 1e-6 if delta > 0 else 0.0
                # Gentle charging: hard charging from the grid costs a little extra (growing with the power), so slots
                # at nearly the same price share the charge at a calm power instead of all at once at full power -
                # less heat and wear. Where one slot is clearly cheaper it still wins (about 2 % of the price at 6 kW).
                if delta > 0 and (action == "charge_grid" or topup):
                    kw_grid = (into - from_sun) / h.length
                    early += gentle * kw_grid * kw_grid * h.length
                    if b.calm and b.max_charge_kw > 0:
                        early += calm * kw_grid * kw_grid / b.max_charge_kw * h.length
                    # Power bought for the battery must save a real share, not a few øre: 6.01 kr at noon kept for
                    # 7.28 kr in the evening "saves" 0.1 kr after the loss (#100) - it looked like charging at the dear
                    # price with the battery well filled. Each kWh bought pays GRID_HURDLE of its price on top (steering
                    # only - the cost shown is the real one); the user's own charge hours are kept.
                    if forced[i] != "charge":
                        hurdle = CHEAP_HURDLE if i in cheap_set else GRID_HURDLE
                        early += hurdle * max(0.0, h.price) * (into - from_sun)
                if forced[i] == "charge" and delta > 0 or forced[i] == "sell" and action == "export":
                    early -= abs(delta) * push  # as much as it can in the user's hour
                total = cost + soft + early + best[i + 1][k]
                if total < best[i][j] - 1e-12:
                    best[i][j] = total
                    choice[i][j] = (k, action, grid, cost, soft)
            # Covering the house from the battery, as the inverter really does it: once it discharges it covers ALL of
            # the house, until the battery is at its floor or at its full power - it can't give a little and buy the
            # rest. The plan took any step before: a step of 0.1 kWh in many day slots where the house took 0.25, so
            # the battery really ran empty before the dear evening it was meant for. The level after it lies between
            # two of the plan's levels: it is valued between them (in proportion), so rounding never makes energy for
            # nothing; the plan carries on from the nearest (it is made again with the real level soon anyway).
            if forced[i] not in ("hold", "charge") and h.start not in b.no_discharge and b.capacity_kwh > 0:
                need = max(0.0, h.house - h.sun)
                sun_ac = max(0.0, h.sun) if b.ac_sun else 0.0
                most = b.max_discharge_kw * h.length * eff
                if b.ac_kw is not None:
                    most = min(most, b.ac_kw * h.length - sun_ac)
                take = max(0.0, min(need, (kwh(lv) - kwh(b.min_soc)) * eff, most))
                if take > 1e-9:
                    after = kwh(lv) - take / eff
                    pa = after / b.capacity_kwh * 100
                    k = bisect.bisect_left(levels, pa)
                    if k >= m or k > 0 and abs(kwh(levels[k - 1]) - after) <= abs(kwh(levels[k]) - after):
                        k -= 1
                    grid = h.house - h.sun - take
                    cost = grid * h.price + take / eff * b.wear
                    soft = 0.0
                    if cap is not None and b.peak_price and h.start not in b.peak_free and grid / h.length * _pw(b, h) > cap:
                        soft = (grid / h.length * _pw(b, h) - cap) * b.peak_price
                    # what the rest is worth from there: between its two neighbouring levels, in proportion
                    lo = min(max(0, bisect.bisect_right(levels, pa) - 1), m - 2) if m > 1 else 0
                    w = 0.0 if m < 2 else min(1.0, max(0.0, (pa - levels[lo]) / (levels[lo + 1] - levels[lo])))
                    ahead = best[i + 1][lo] if w <= 0 else (1 - w) * best[i + 1][lo] + w * best[i + 1][lo + 1]
                    total = cost + soft + ahead
                    if total <= best[i][j] + 1e-9:  # a tie: use it now (the battery's worth later is a guess)
                        best[i][j] = total
                        choice[i][j] = (k, "discharge", grid, cost, soft)
        if i in req and i > 0:
            for j, lv in enumerate(levels):
                if lv < req[i]:
                    best[i][j] += (req[i] - lv) * pen  # short of what the user wants at this time
    j = min(range(m), key=lambda x: abs(levels[x] - soc_now))
    total = best[0][j]
    plan = Plan()
    grids, bases, steered = [], [], 0.0
    top_price = max((abs(h.price) for h in hours if h.price is not None), default=1.0)

    def worth(row: list[float], k: int) -> float | None:
        lo, hi = max(0, k - 1), min(m - 1, k + 1)
        if hi == lo or not (math.isfinite(row[lo]) and math.isfinite(row[hi])):
            return None
        w = (row[lo] - row[hi]) / (kwh(levels[hi]) - kwh(levels[lo]))
        # Next to the battery's floor the cost table holds the penalty for being short of the minimum - a "worth" of
        # 20 858 kr/kWh was shown for a kWh (#376). Not a real value: none, rather than that.
        return round(w, 4) if abs(w) <= max(5.0, 10 * top_price) else None

    for i, h in enumerate(hours):
        k, action, grid, cost, soft = choice[i][j]
        plan.steps.append(Step(h.start, action, levels[j], levels[k], round(grid, 3), round(cost, 3), worth(best[i + 1], k)))
        plan.cost += cost
        steered += soft
        grids.append(grid)
        base = h.house - h.sun
        if base < 0 and b.export_limit_kw is not None:
            base = max(base, -b.export_limit_kw * h.length)  # without a battery the sun over the limit is lost too
        plan.cost_without += base * h.price if base > 0 else base * h.sell
        bases.append(base)
        j = k
    peak = 0.0
    if b.peak_kw is not None and (b.peak_price or b.peak_tiers):
        peak = _peak_cost(hours, grids, b)
        plan.cost += peak
        plan.cost_without += _peak_cost(hours, bases, b)
    plan.cost, plan.cost_without = round(plan.cost, 2), round(plan.cost_without, 2)
    return plan, total - steered + peak


def inverter_limits(min_soc: float, grid_max: float, low: float | None, high: float | None) -> tuple[float, float, float]:
    """(min_soc, max_soc, grid_max_soc) kept inside the inverter's own SoC limits (Kostal's minimum and maximum SoC
    limit): it won't take the battery below or above them, so a plan outside them could never happen. A maximum at or
    below the minimum would leave no room at all - a slip, not a wish: ignored."""
    lo = max(min_soc, low) if low is not None else min_soc
    hi = 100.0
    if high is not None and lo + 1 <= high < 100:
        hi = high
    return lo, hi, min(grid_max, hi)


def extra_kw(engine: Any, c: dict[str, Any], part: str) -> float:
    """What the plan counts on another charger to give: as set (7.4 kW if not), never more than it was seen to."""
    if hasattr(engine, "extra_kw"):
        return engine.extra_kw(c, part)
    from .chargers import capped

    return capped(float(c.get("charger_kw") or 7.4), engine.ov.settings, part, c)


def _full_left(engine: Any, part: str, conf: dict[str, Any] | None, session_kwh: float | None) -> float | None:
    """"Full" on (carfull.py): what is left of a full charge - None when it is off (or on a bare engine in a test)."""
    if not hasattr(type(engine), "full_left"):
        return None
    return engine.full_left(part, conf, session_kwh)


def car_kw(engine: Any) -> float:
    """What the plan counts on the (first) car to take in an hour: the charger's power as set, capped at what the
    car was seen to take (evsoc.charger_kw)."""
    from .chargers import capped
    from .evsoc import charger_kw

    cs = getattr(engine, "car_size", None)
    kw = charger_kw(engine.ov.settings, cs.charge_kw() if cs is not None and hasattr(cs, "charge_kw") else None)
    return capped(kw, engine.ov.settings, "car")  # never more than the car can take (#248)


def carried_out(plan: Plan, hours: list[Hour], soc_now: float, b: Battery) -> list[tuple[float, float]]:
    """The plan's steps as the battery really carries them out: (level after, grid kWh) per slot.

    The plan moves in whole steps of the level (2 % of a big battery is about 1 kWh), so a slot where the house takes
    1.4 kWh "covers the house" with one step and buys the rest. But "covers the house" is the inverter's normal
    running: it covers all of it until the battery is at its floor. Charging goes to the planned level, holding and
    selling as planned - so what's shown is what will happen, not the rounding.
    """
    eff = math.sqrt(b.efficiency)
    cap = b.capacity_kwh
    kwh = lambda pct: pct / 100 * cap  # noqa: E731
    floor = kwh(b.min_soc)
    level = kwh(soc_now)
    out: list[tuple[float, float]] = []
    # Each step with its own slot, by its start: a slot the plan left out (a "nan" in it) must not shift the rest.
    by_start = {h.start: h for h in hours}
    pairs = [(st, by_start[st.start]) for st in plan.steps if st.start in by_start]
    for st, h in pairs:
        base = h.house - h.sun
        if st.action in ("charge_grid", "charge_sun"):
            stored = min(max(0.0, kwh(st.soc_end) - level), b.max_charge_kw * h.length * eff)
            level += stored
            grid = base + stored / eff
        elif st.action == "discharge":
            take = min(max(0.0, base), max(0.0, level - floor) * eff, b.max_discharge_kw * h.length * eff)  # as the plan (#97 review)
            level -= take / eff
            grid = base - take
        elif st.action == "export":
            take = min(max(0.0, kwh(st.soc_start) - kwh(st.soc_end)), max(0.0, level - floor)) * eff
            level -= take / eff
            grid = base - take
        else:
            grid = st.grid_kwh
        out.append((round(level / cap * 100, 1), round(grid, 3)))
    return out


def shown_action(step: dict[str, Any], sells_sun: bool = False) -> str | None:
    """What a planned step is shown as. A "hold" that buys nothing (the sun covers the house) runs the battery
    normally (control.py): it covers what the sun doesn't. Shown as "hold" it looked as if the battery was saved in a
    dear hour (#97). Only a hold that sells the sun's surplus instead of storing it stays a hold."""
    a, g = step.get("action"), float(step.get("grid") or 0.0)
    if a == "hold" and g <= 0.01 and not (sells_sun and g < -0.01):
        return "discharge"
    return a


def battery_targets(s: dict[str, Any]) -> tuple:
    """The user's "at least X % at HH:MM" from the settings, as (hour, minute, soc); bad rows are left out. A "sun
    only" one (#130) carries True as a fourth: filled from surplus sun alone, as far as it reaches."""
    out = []
    for t in s.get("battery_targets") or []:
        try:
            hh, mm = (int(x) for x in str(t.get("time")).split(":")[:2])
            soc = float(t.get("soc"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 0 <= hh < 24 and 0 <= mm < 60 and 0 < soc <= 100:
            out.append((hh, mm, soc, True) if t.get("sun") else (hh, mm, soc))
    return tuple(out)


def balance_target(eng: Any, kind: str, now: datetime, grid: bool) -> tuple | None:
    """(07:00 next, 100 %) when the cell balancing is due (FULL_EVERY_D days without a full battery, a grid limit set
    below 100 %) and the battery may charge from the grid - else None."""
    try:
        if not grid or eng.grid_max_soc_set(kind) >= 100 or eng.batt_learn.days_since_full() < FULL_EVERY_D:
            return None
    except Exception:  # noqa: BLE001 - no learning yet
        return None
    at = now.replace(hour=7, minute=0, second=0, microsecond=0)
    if at <= now:
        at += timedelta(days=1)
    return (at, 100.0)


def once_targets(s: dict[str, Any], now: datetime) -> tuple:
    """"Charge to X % by then" from an automation (the charge_to action): (datetime, soc) still to come."""
    out = []
    for t in s.get("battery_once") or []:
        try:
            at, soc = datetime.fromisoformat(str(t.get("at"))), float(t.get("soc"))
        except (TypeError, ValueError, AttributeError):
            continue
        if at.tzinfo and at > now and 0 < soc <= 100:
            out.append((at, soc))
    return tuple(out)


def add_once(items: list | None, soc: float, at: datetime, now: datetime) -> list:
    """The one-off targets with a new one: those passed are dropped, one at the same time replaced, five at most."""
    keep = [x for x in once_targets({"battery_once": items}, now) if x[0].timestamp() != at.timestamp()] + [(at, soc)]
    return [{"at": a.isoformat(), "soc": round(v, 1)} for a, v in sorted(keep)[:5]]


# ---------- car plan ----------

def sun_car_kw(h: Hour, kw: float) -> float:
    """What the car takes in a slot on "Sun only": the sun's surplus over the house, at most the charger's power."""
    return min(kw, max(0.0, (h.sun - h.house) / h.length)) if h.length else 0.0


def car_load(hours: list[Hour], planned: set | frozenset, kw: float, now_w: float, need_kwh: float,
             now: datetime) -> dict[datetime, float]:
    """kWh the car takes in each slot - for the battery plan, which then weighs slot by slot whether the battery helps
    the car or the car takes the grid. Not the house's own use: only while the car is plugged in and lacks power.

    The car charging now outside the plan (it started by itself, or "charge now"): from now until what it lacks is in,
    at the power it takes (12 hours at most). Otherwise its planned slots at the charger's power."""
    load: dict[datetime, float] = {}
    if not hours:
        return load
    if now_w > 1000 and hours[0].start not in planned:
        left, kw_now = max(0.0, need_kwh), now_w / 1000
        for h in hours:
            if left <= 0.05 or h.start >= now + timedelta(hours=12):
                break
            load[h.start] = min(left, kw_now * h.length)
            left -= load[h.start]
        return load
    return {h.start: kw * h.length for h in hours if h.start in planned}



DYN_EXPORT = re.compile(r"^sensor\..*(dynamic_export|site_export_limit|csip|export_limit_(active|current|now)|grid_export_limit)", re.I)


def dynamic_export_kw(states: dict[str, Any]) -> float | None:
    """A limit the grid company sets on what may go out right now (Australia's dynamic export limits, CSIP-AUS: 0-10 kW,
    changing through the day) when the inverter's integration shows it as a sensor - in kW. Only a reading sensor: a
    setting (number) is what Energy Pilot writes itself, never taken as the grid's limit."""
    low = None
    for e, s in states.items():
        if not e.startswith("sensor.") or not DYN_EXPORT.search(e):  # (entity ids are lower case: the rest skipped fast)
            continue
        a = s.get("attributes") or {}
        unit = str(a.get("unit_of_measurement") or "").lower()
        try:
            v = float(s.get("state"))
        except (TypeError, ValueError):
            continue
        if unit not in ("w", "kw") or v < 0:
            continue
        kw = v / 1000 if unit == "w" else v
        low = kw if low is None else min(low, kw)
    return low


def _lowest(*vals: float | None) -> float | None:
    got = [v for v in vals if v is not None]
    return min(got) if got else None


def supplier_windows(states: dict[str, Any]) -> list[tuple[datetime, datetime, float | None]]:
    """The charging the supplier has planned for the car (Octopus Intelligent's "planned_dispatches" on its dispatching
    sensor): (start, end, kWh or None). The supplier runs the charger then - Energy Pilot only has to know it is coming."""
    out = []
    for e, s in states.items():
        if not e.startswith("binary_sensor.") or "dispatch" not in e:
            continue
        for d in (s.get("attributes") or {}).get("planned_dispatches") or []:
            try:
                a, b = datetime.fromisoformat(str(d.get("start"))), datetime.fromisoformat(str(d.get("end")))
            except (TypeError, ValueError):
                continue
            if a.tzinfo is None or b.tzinfo is None:
                continue  # a time without its zone can't be placed against the plan's slots
            if b > a:
                kwh = d.get("charge_in_kwh")
                out.append((a, b, abs(float(kwh)) if isinstance(kwh, (int, float)) else None))
    return out


def supplier_car_w(states: dict[str, Any], flow: dict[str, Any], now: datetime) -> float:
    """What the car Octopus runs takes now (W): its own meter when Home Assistant has one. With no meter for it at all
    (#345: the car and its charger only in Octopus' app), Octopus' dispatching sensor on inside one of its planned
    slots is taken as the car charging - else the cheap slot was always priced as the peak and never used."""
    # (#383: the first charger only - an extra charger is never Octopus' own, its car charges at the price there is)
    ev = float(flow.get("ev_main", flow.get("ev")) or 0.0)
    if ev >= CAR_CHARGING_W or (flow.get("has") or {}).get("ev"):
        return ev
    for e, s in states.items():
        if e.startswith("binary_sensor.") and "dispatch" in e and str((s or {}).get("state") or "").lower() == "on" \
                and any(a <= now < b for a, b, _k in supplier_windows({e: s})):
            return float(CAR_CHARGING_W)
    return ev


def iog_cheap_now(states: dict[str, Any], now: datetime, ev_w: float, prices: dict | None = None,
                  settings: dict[str, Any] | None = None, grid_w: float | None = None) -> float | None:
    """Intelligent Octopus Go: the car charging in Octopus' own slot now - the whole house is on the cheap rate then,
    though the price sensor often still shows the peak (#204). The cheap rate, or None. Known by Octopus' dispatching
    sensor (on, or now inside a planned dispatch); without that sensor, by a car the supplier runs taking power."""
    if ev_w < CAR_CHARGING_W:
        return None
    if grid_w is not None and grid_w < 0.5 * ev_w:
        return None  # the car charges mostly on the sun (a zappi's Eco/Eco+ in summer): not an Octopus slot (report 383)
    from .control import other_car_in, supplier_runs_car

    if not supplier_runs_car(states) or (settings is not None and other_car_in(settings, states)):
        return None  # (another car than Octopus' charging: Energy Pilot's own charging, at the price there is - #252)
    # Octopus runs the charger on this tariff: a car taking power is its slot - even when its dispatching sensor in
    # Home Assistant hasn't heard of it yet (it often learns of a slot late, or not at all: #259, billed at the cheap
    # rate). Only a charge Octopus doesn't plan is at the peak: a bump charge, smart charging turned off, or the
    # charger's own full-power charge.
    if iog_peak_charge(states):
        return None
    low = []
    for e, s in states.items():
        if e.startswith("sensor.octopus_energy_electricity_") and e.endswith("_current_rate"):
            a = (s or {}).get("attributes") or {}
            if not a.get("is_export") and isinstance(a.get("current_day_min_rate"), (int, float)):
                low.append(float(a["current_day_min_rate"]))
    if not low and prices:
        near = [float(v) for k, v in prices.items() if isinstance(v, (int, float)) and abs((k - now).total_seconds()) < 86400]
        low = [min(near)] if near else []
    return min(low) if low else None


def iog_peak_charge(states: dict[str, Any]) -> bool:
    """A car charge on Intelligent Octopus Go that isn't Octopus' own slot (paid at the peak rate): Octopus' bump charge
    on, its smart charging off, or the charger set to charge at full power by itself (an Ohme's "Max charge")."""
    for e, s in states.items():
        st = str((s or {}).get("state") or "").lower()
        if st in ("", "unavailable", "unknown"):
            continue
        if e.startswith("switch.octopus_energy_") and e.endswith("_intelligent_bump_charge") and st == "on":
            return True
        if e.startswith("switch.octopus_energy_") and e.endswith("_intelligent_smart_charge") and st == "off":
            return True
        if e.startswith("select.ohme_") and e.endswith("_charge_mode") and st in ("max_charge", "max charge"):
            return True
        if e.startswith("switch.ohme_") and e.endswith("_max_charge") and st == "on":
            return True
    return False


IOG_NIGHT = ((23, 30), (5, 30))  # Intelligent Go's own cheap night: cheap whatever the car does
CAR_CHARGING_W = 1000


def half_hour(t: datetime) -> datetime:
    return t.replace(minute=0 if t.minute < 30 else 30, second=0, microsecond=0)


def dispatch_peak(hours: list[Hour], windows: list[tuple[datetime, datetime, float | None]], now: datetime,
                  car_w: float, tz: Any, charged: set | None = None) -> list[Hour]:
    """Octopus Intelligent: a daytime slot is cheap only because the supplier planned to charge the car in it - and it
    often changes its mind (a slot at 8:30 dropped, the battery charged at the peak price). For the battery such a slot
    is priced as the day's other slots, except the slot now while the car really takes power. Octopus prices the whole
    half hour cheap once the car has charged in it (9:05-9:10 gives cheap power to 9:30): charged keeps those half
    hours, so the rest of one stays cheap after the car has stopped."""
    def night(t: datetime) -> bool:
        m = t.astimezone(tz).hour * 60 + t.astimezone(tz).minute if tz else t.hour * 60 + t.minute
        a, b = IOG_NIGHT[0][0] * 60 + IOG_NIGHT[0][1], IOG_NIGHT[1][0] * 60 + IOG_NIGHT[1][1]
        return m >= a or m < b

    def inside(h: Hour) -> bool:
        s, e = h.start, h.start + timedelta(hours=h.length)
        return any(min(e, b) > max(s, a) for a, b, _k in windows)

    from dataclasses import replace as _rp

    day = [h.price for h in hours if not night(h.start) and not inside(h)]
    if not day:
        return hours
    peak = median(day)
    out = []
    for h in hours:
        live = h.start <= now < h.start + timedelta(hours=h.length)
        if inside(h) and not night(h.start) and h.price < peak and not (live and car_w >= CAR_CHARGING_W) \
                and half_hour(h.start) not in (charged or ()):
            h = _rp(h, price=peak)
        out.append(h)
    return out


def window_load(hours: list[Hour], windows: list[tuple[datetime, datetime, float | None]], kw: float) -> dict[datetime, float]:
    """kWh the car takes in each slot from the supplier's windows: their own kWh spread over the window, or the charger's
    power for the part of the slot inside it."""
    load: dict[datetime, float] = {}
    for a, b, kwh in windows:
        span = (b - a).total_seconds() / 3600
        for h in hours:
            s, e = h.start, h.start + timedelta(hours=h.length)
            part = max(0.0, (min(e, b) - max(s, a)).total_seconds() / 3600)
            if part > 0:
                load[h.start] = load.get(h.start, 0.0) + (kwh * part / span if kwh is not None and span > 0 else kw * part)
    return load


def plan_car(hours: list[Hour], need_kwh: float, charger_kw: float, ready: datetime | None, now: datetime,
             solar_only: bool = False, skip: set | None = None, pins: dict[str, str] | None = None,
             kw_of: Any = None, one_run: bool = False) -> list[datetime]:
    """The hours to charge in: sun surplus first, then the cheapest - all before 'ready' (or within 24 h).
    solar_only: only hours with a real surplus. skip: hours not to use (quiet hours, the battery's sun hours).
    pins: the user's own hours in the plan ("YYYY-MM-DDTHH" -> "charge" / "skip"): a "charge" hour is always used, a
    "skip" hour never - the rest is filled with the best hours as usual.
    kw_of: what the car takes in a slot when that isn't the charger's power (evcc on "smart" takes only its share of
    the sun there - evccsun.slot_kw); counting the full power left the car short."""
    if need_kwh <= 0 or charger_kw <= 0:
        return []
    pins = pins or {}
    pin = lambda h: pins.get(h.start.strftime("%Y-%m-%dT%H"))
    live = [h for h in hours if h.start > now - timedelta(hours=h.length)]
    until = ready or now + timedelta(hours=24)

    def fits(h: Hour, by: datetime | None = None) -> float:
        """What the charger can really put in during the slot: only the part after now and before the ready time (the
        slot begun at 06:00 gives 10 minutes at 06:50, not a whole hour - the car was left short)."""
        a = max(h.start, now)
        b = min(h.start + timedelta(hours=h.length), by or until)
        return (kw_of(h) if kw_of else charger_kw) * max(0.0, (b - a).total_seconds() / 3600)

    chosen = [h.start for h in live if pin(h) == "charge"]
    # (the user's own hours count whole, even after the ready time - their choice: pinning an hour after it says when
    # they want the car charged; a review took it for a bug, but filling hours before it too would charge twice)
    got = sum(fits(h, h.start + timedelta(hours=h.length)) for h in live if pin(h) == "charge")
    usable = [h for h in live if h.start < until and h.start not in (skip or set()) and not pin(h)
              and (not solar_only or h.sun - h.house >= charger_kw * h.length * 0.5)]
    # What a kWh in the slot really costs: the share the sun's surplus covers at what it would have sold for, the rest
    # bought at the price (a slot 70 % sun was counted as all sun - and chosen over a cheaper grid slot).
    def cost(h: Hour) -> float:
        rate = (kw_of(h) if kw_of else charger_kw) or charger_kw
        share = min(1.0, max(0.0, (h.sun - h.house) / (rate * h.length))) if h.length else 0.0
        return share * h.sell + (1 - share) * h.price

    if one_run:
        # A car charged by its own timer (cartimer.py): one unbroken window - the cheapest that fills it, else the one
        # that gets the most in. The user's own "charge" hours may be part of it.
        ok = {h.start for h in usable} | set(chosen)
        run_h = sorted((h for h in live if h.start in ok), key=lambda h: h.start)
        best = None
        for i, h0 in enumerate(run_h):
            got_r, cost_r, pick = 0.0, 0.0, []
            for j in range(i, len(run_h)):
                h = run_h[j]
                if j > i and h.start != run_h[j - 1].start + timedelta(hours=run_h[j - 1].length):
                    break  # a gap: the window would run through a slot it may not use
                e = fits(h, h.start + timedelta(hours=h.length) if h.start in set(chosen) else None)
                pick.append(h.start)
                got_r += e
                cost_r += e * cost(h)
                if got_r >= need_kwh - 1e-6:
                    break
            key = (got_r < need_kwh - 1e-6, -got_r if got_r < need_kwh - 1e-6 else 0.0, cost_r)
            if pick and (best is None or key < best[0]):
                best = (key, pick)
        return sorted(best[1]) if best else []
    ranked = sorted(usable, key=cost)
    for h in ranked:
        if got >= need_kwh - 1e-6:
            break
        if fits(h) <= 0:
            continue
        chosen.append(h.start)
        got += fits(h)
    return sorted(chosen)


def car_pins(settings: dict[str, Any], part: str) -> dict[str, str]:
    """The user's own hours for one charger's car (settings["car_manual"][part]): "charge" or "skip"."""
    own = ((settings.get("car_manual") or {}).get(part)) or {}
    return {k: v for k, v in own.items() if v in ("charge", "skip")} if isinstance(own, dict) else {}


# ---------- quarter-hour slots ----------

def resolution(prices: dict[datetime, float], now: datetime) -> int:
    """Minutes between prices from now on: 15 (Europe since October 2025), 30 (UK Agile) or 60."""
    coming = sorted(t for t in prices if t >= now - timedelta(hours=1))[:12]
    gaps = [round((b - a).total_seconds() / 60) for a, b in zip(coming, coming[1:])]
    gap = min((g for g in gaps if g > 0), default=60)
    return 15 if gap <= 15 else 30 if gap <= 30 else 60


def split_slots(hours: list[Hour], prices: dict[datetime, float], now: datetime,
                sells: dict[datetime, float] | None = None) -> list[Hour]:
    """Hours split into the market's price slots, each with its own price."""
    res = resolution(prices, now) if prices else 60
    k = 60 // res
    out = []
    for h in hours:
        for i in range(k):
            # counted on real time (UTC): in the autumn night's repeated hour wall-clock steps land in the wrong hour
            start = (h.start.astimezone(timezone.utc) + timedelta(minutes=i * res)).astimezone(h.start.tzinfo) \
                if h.start.tzinfo else h.start + timedelta(minutes=i * res)
            if start.timestamp() + res * 60 <= now.timestamp() if start.tzinfo and now.tzinfo else start + timedelta(minutes=res) <= now:
                continue  # already gone
            # looked up by the fixed offset the prices are kept under (pricefeed._key): in the repeated hour the zone's
            # own time hashes like the first 02:00, and its prices were missed
            fixed = start.replace(tzinfo=timezone(start.utcoffset())) if start.tzinfo else start
            price = prices.get(fixed, prices.get(start, h.price)) if k > 1 else h.price
            sell = sells.get(fixed, sells.get(start, h.sell)) if sells and k > 1 else h.sell
            out.append(Hour(start, price, sell, h.house / k, h.sun / k, res / 60))
    # The slot now is planned whole, not scaled to what's left of it: late in a quarter the house would use less than one
    # battery step, and the plan would hold the battery for the rest of it while the house bought from the grid.
    return out


# ---------- running it ----------

def _temp_of(states: dict[str, Any], e: str | None) -> float | None:
    """A temperature sensor's value in °C (a °F one turned), None when it has none."""
    if not e:
        return None
    st = states.get(e) or {}
    try:
        v = float(st.get("state"))
    except (TypeError, ValueError):
        return None
    if str((st.get("attributes") or {}).get("unit_of_measurement") or "").endswith("F"):
        v = (v - 32) * 5 / 9
    return v


ACTION_KIND = {"discharge": "discharge", "charge_sun": "charge", "charge_grid": "grid", "hold": "hold", "export": "export"}


def _no_connection(exc: BaseException) -> bool:
    """The connection itself failed (no network, no name lookup, no answer in time) - not a site answering badly."""
    import asyncio

    try:
        import aiohttp
    except ImportError:  # pragma: no cover
        aiohttp = None
    if aiohttp is not None:
        if isinstance(exc, aiohttp.ClientResponseError):
            return False  # it answered: the internet works
        if isinstance(exc, (aiohttp.ClientConnectionError, aiohttp.ServerTimeoutError)):
            return True
    return isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError))


class Engine:
    def __init__(self, ha: Any, overview: Any) -> None:
        from .sources import HouseModel

        from .learning import Learning

        self.ha, self.ov = ha, overview
        self.learning = Learning(overview.file.parent)
        from . import common as _common

        self.learning.shared_sun = lambda: _common.sun_bias(self.ov)
        self.learning.where = lambda: self.home()  # for the panels' direction (sunshape.py)
        self.learning.tune_on = lambda: self.ov.settings.get("self_tune", True) is not False  # tune.py, on unless switched off
        from .skynet import Sky

        self.sky = Sky()
        self.sun_now: tuple | None = None
        from .ledger import Ledger

        self.ledger = Ledger(overview.file.parent)
        from .rival import Rival

        self.rival = Rival(overview.file.parent)  # the owner's own plan against Energy Pilot's, in shadow (rival.py)
        from .forecastlog import ForecastLog

        self.forecast_log = ForecastLog(overview.file.parent)  # tomorrow's forecast once a day, to measure it later
        from .battstats import BattStats

        self.battstats = BattStats(overview.file.parent)
        from .blend import BatteryLearner, Habits, Mixer, PriceModel, SolarModel

        self.mixer = Mixer(self.learning.state)
        self.solar_model = SolarModel()
        self.price_model = PriceModel(overview.file.parent)
        self.price_days = 0
        self.habits = Habits(self.learning.state)
        from .ghost import Ghosts

        self.ghosts = Ghosts(self.learning.state)
        from .househist import HouseHistory

        self.house_hist = HouseHistory(self.learning.state)
        from .things import Things

        self.things = Things(self.learning.state)
        from .uselog import UseLog

        self.uselog = UseLog(overview.file.parent)  # what each car charge and machine run cost (uselog.py)
        self.things.uselog = self.uselog
        self.things.save = self.learning.save
        self.batt_learn = BatteryLearner(self.learning.state)
        from .acsteps import AcSteps

        self.ac_steps = AcSteps(self.learning.state)  # the real round trip, from the grid (shown, and leaned on)
        from .cycles import CycleMeter

        # ... and from whole charges and discharges, point by point (the zone read when used: HA may not be up yet)
        self.cycles = CycleMeter(self.learning.state, lambda: self.tz)
        self.cycles.other = lambda: self.ac_steps.round_trip(self.batt_learn._medians())  # checked against the jumps
        from .battcount import BatteryCounters

        self.batt_counters = BatteryCounters(self.learning.state)  # the battery's own kWh counters (battcount.py)
        from .checks import GridPeak

        self.grid_peak = GridPeak(self.learning.state)  # the most the house has really bought
        from .checks import ExportCap

        self.export_cap = ExportCap(self.learning.state)  # a limit on selling, found by itself
        from .sunpot import SunPotential

        self.sun_pot = SunPotential(self.learning.state)  # what the sun could give while it is held back (#221)
        from .powertariff import MonthPeak

        self.month_peak = MonthPeak(self.learning.state)  # the month's peaks, for a power tariff
        self.checks: list[dict[str, Any]] = []
        from .checks import FollowWatch

        self.follow = FollowWatch()  # does the battery do what the plan says (see checks.py)
        from .evsoc import CarSize

        self.car_size = CarSize(self.learning.state)  # the car's battery, learned from the charger (see evsoc.py)
        self.weather: Any = None
        self.house_model = HouseModel()
        self.house_stats_hours: int | None = None  # hours of house history Home Assistant's statistics gave (None: not looked yet)
        self.own_at_learn = False  # the own-history setting when the house model last learned
        self.roles_at_learn: tuple | None = None  # the meters the house and sun were learned from (learn_roles())
        self.house_source = "stats"  # where the house model learned from: "stats" or "own" (Energy Pilot's own history)
        self.solar_factors: dict[int, float] = {}
        self.own_prices: list[dict[str, Any]] = []
        self.service_prices: list[dict[str, Any]] = []  # from an integration's action (Nord Pool, Tibber …)
        self.agile_forecast: dict[datetime, float] = {}  # Agile Predict (UK Octopus Agile)
        self.own_solar: dict[datetime, float] = {}
        self.ha_solar: dict[datetime, float] = {}  # Home Assistant's Energy dashboard forecast (kWh per hour)
        self._prices_at = 0.0
        self.profile: dict[tuple[bool, int], float] = {}
        self.profile_at: datetime | None = None
        self.result: dict[str, Any] | None = None
        self.agree = {"checks": 0, "same": 0}
        self.house_so_far: float | None = None  # kWh the house has used today, from the statistics
        self.ev_detected: bool | None = None  # is the car in the house's use? (see evsplit.py)
        self._sign_prev: tuple[float, float] | None = None

    async def join_power_down(self) -> None:
        """Octopus Power Down sessions on offer: joined by itself (powerdown.py) - only while Energy Pilot controls the
        battery. In shadow it touches nothing, not even a free sign-up."""
        from . import powerdown

        ctl = getattr(self.ov, "controller", None)
        try:
            if ctl is None or ctl.mode("battery") != "control":
                return
        except Exception:  # noqa: BLE001
            return

        if not hasattr(self, "_pd_done"):
            self._pd_done = set(self.ov.settings.get("pd_joined") or [])
        if await powerdown.join(self.ha, self.ha.states, datetime.now(self.tz), self._pd_done):
            self.ov.save({"pd_joined": sorted(self._pd_done)[-50:]})

    async def refresh_tariffs(self) -> None:
        """Once a day, in the background: which electricity deal would have been cheapest (tariffs.py)."""
        tf, hourly = getattr(self.ov, "tariffs", None), getattr(self.ov, "hourly", None)
        today = datetime.now(self.tz).date().isoformat()
        st = self.ov.settings
        from .tariffs import own_fixed

        own = own_fixed(st)  # the user's own fixed price and fee (#236): a change is worked out again at once
        key = (today, st.get("tariff_current"), tuple(sorted(own.items())) if own else None)
        if not tf or not hourly or getattr(self, "_tariff_key", None) == key:
            return
        self._tariff_key = key
        from .sources import price_area

        country = self.ha.config.get("country")
        area = st.get("price_area") or price_area(float(self.ha.config.get("latitude") or 56), float(self.ha.config.get("longitude") or 10), country)
        try:
            lat, lon = self.ha.config.get("latitude"), self.ha.config.get("longitude")
            await tf.refresh(country, area, st.get("agile_region"), float(lat) if lat is not None else None,
                             float(lon) if lon is not None else None)
            b = self.settings(live=False) if (self.ov.flow() or {}).get("soc") is not None else None
            tf.result = await asyncio.to_thread(tf.compute, hourly.days(today)[-30:], b, self.tz, st.get("tariff_current"), own)
        except Exception:  # noqa: BLE001 - a comparison never stops the plan
            _LOGGER.debug("Tariff comparison failed", exc_info=True)

    async def refresh_gridco(self) -> None:
        """Denmark: the grid companies' price list once a day, and which one is the house's - looked at once a day
        (gridco.py). Never stops the plan."""
        g = getattr(self.ov, "gridco", None)
        if g is None or (getattr(self, "_grid_task", None) and not self._grid_task.done()):
            return
        self._grid_task = asyncio.create_task(self._gridco_once(g))

    async def refresh_autotariffs(self) -> None:
        """Flanders (monthly) and Sweden (daily): the official tariffs, fetched in the background; a house that picked
        one of them gets its new numbers by itself (autotariffs.py)."""
        at = getattr(self.ov, "autotariffs", None)
        if at is None or (getattr(self, "_at_task", None) and not self._at_task.done()):
            return

        async def run() -> None:
            await at.refresh(self.ha.config.get("country"))
            st, ch = self.ov.settings, {}
            ref = st.get("power_tariff_ref") or {}
            now = datetime.now(self.tz)
            # a Flanders area picked from the built-in list moves over to the official numbers once they are fetched
            if ref.get("src") in ("vnr", "list") and ref.get("area") and (be := at.flanders(now.year)) and (y := be["areas"].get(ref.get("area"))):
                new = round(y / 12, 2)
                if new != st.get("power_tariff_price"):
                    ch["power_tariff_price"] = new
                if st.get("power_tariff_checked") != str(be["year"]):
                    ch["power_tariff_checked"] = str(be["year"])
                if ref.get("src") != "vnr":
                    ch["power_tariff_ref"] = {**ref, "src": "vnr"}
            if ref.get("src") == "rise" and (se := at.sweden()) and time.time() - float(se.get("at") or 0) < 3 * 86400:  # fresh only
                p = next((x for x in se["plans"] if x["company"] == ref.get("company") and x["product"] == ref.get("product")), None)
                if p:
                    want = {"power_tariff_price": p["price"], "power_tariff_price_off": p.get("off"), "power_tariff_peaks": p["peaks"],
                            "power_tariff_hours": {"months": p["months"], "days": p["days"], "from": p["from"], "to": p["to"]}}
                    ch.update({k: v for k, v in want.items() if st.get(k) != v})
                    if st.get("power_tariff_checked") != now.strftime("%Y-%m"):
                        ch["power_tariff_checked"] = now.strftime("%Y-%m")
            if ch:
                self.ov.save(ch)

        self._at_task = asyncio.create_task(run())

    async def refresh_ptsource(self) -> None:
        """Norway: the grid company's capacity steps, once a week in the background (ptsource.py)."""
        src = getattr(self.ov, "ptsource", None)
        if src is None or (getattr(self, "_pt_task", None) and not self._pt_task.done()):
            return
        st = self.ov.settings
        try:
            asked = float(st.get("power_tariff_lookup") or 0)
            lat = float(self.ha.config["latitude"]) if self.ha.config.get("latitude") is not None else None
            lon = float(self.ha.config["longitude"]) if self.ha.config.get("longitude") is not None else None
        except (TypeError, ValueError):
            return

        async def run() -> None:
            await src.refresh(self.ha.config.get("country"), lat, lon, asked, bool(st.get("power_tariff_tiers")))
            o = src.offer()  # steps in use from the same company: kept current with its new prices
            if o and st.get("power_tariff_tiers") and st.get("power_tariff_source") == o["name"] and st["power_tariff_tiers"] != o["tiers"]:
                self.ov.save({"power_tariff_tiers": o["tiers"]})

        self._pt_task = asyncio.create_task(run())

    async def _gridco_once(self, g: Any) -> None:
        try:
            await g.refresh(self.ha.config.get("country"))
            today = datetime.now(self.tz).date().isoformat()
            if self.ha.config.get("country") == "DK":  # the own price's Danish parts, current
                from . import sources

                now = datetime.now(self.tz)
                found = g.c.get("found") or {}
                gln = self.ov.settings.get("grid_gln") or ((found.get("best") or {}).get("gln") if found.get("sure") else None)
                live = g.energinet(now)
                if (hours := g.dso_hours(gln, now)):
                    live["dso"] = hours
                sources.LIVE_DK.clear()
                sources.LIVE_DK.update(live)
            if g.c.get("d03") and g.c.get("found_day") != today and self.ov.role("price"):
                spot = (getattr(self.ov, "tariffs", None) and self.ov.tariffs.c.get("spot")) or {}
                g.c["found"] = await asyncio.to_thread(g.detect, dict(self.price_model.hist), spot, self.tz, datetime.now(self.tz))
                g.c["found_day"] = today
                g._save()
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Grid company failed", exc_info=True)

    def see_dispatch(self, now: datetime, ev_w: float) -> bool:
        """Every minute: the car charging inside the supplier's planned window (Octopus Intelligent) - that half hour
        is cheap all through, also after the car stops (dispatch_peak). True when a half hour is newly seen."""
        seen = self.__dict__.setdefault("_iog_charged", set())
        seen -= {t for t in seen if t < now - timedelta(hours=1)}
        if ev_w < CAR_CHARGING_W or half_hour(now) in seen:
            return False
        if not any(a <= now < b for a, b, _k in supplier_windows(self.ha.states)):
            return False
        seen.add(half_hour(now))
        return True

    async def refresh_whatif(self) -> None:
        """Once a day, in the background: the last 30 days with a bigger battery or more panels (whatif.py)."""
        from . import whatif

        hourly = getattr(self.ov, "hourly", None)
        today = datetime.now(self.tz).date().isoformat()
        if not hourly or getattr(self, "_whatif_day", None) == today:
            return
        self._whatif_day = today
        try:
            days = hourly.days(today)
            if (self.ov.flow() or {}).get("has", {}).get("battery"):
                self.whatif = await asyncio.to_thread(whatif.compute, days[-30:], self.settings(live=False), self.tz)
                # the whole year, once a week (a year's plan takes a while): kept beside the month's
                week = datetime.now(self.tz).isocalendar()[1]
                if getattr(self, "_whatif_year_week", None) != week and len(days) >= whatif.YEAR_MIN_DAYS:
                    self._whatif_year_week = week
                    self._whatif_year = await asyncio.to_thread(whatif.compute_year, days[-365:], self.settings(live=False), self.tz)
                if self.whatif is not None and getattr(self, "_whatif_year", None):
                    self.whatif["year"] = self._whatif_year
            else:  # no battery yet: would one pay? (on its own use and prices)
                self.whatif = {"buy": await asyncio.to_thread(whatif.compute_buy, days[-30:], self.settings(live=False), self.tz)}
        except Exception:  # noqa: BLE001 - a comparison never stops the plan
            _LOGGER.debug("What-if failed", exc_info=True)

    def battery_temp(self) -> float | None:
        """The battery's own temperature: the sensor the user chose for it (that one wins), else found by itself."""
        return _temp_of(self.ha.states, self.battery_temp_entity())

    def battery_temp_entity(self) -> str | None:
        """The chosen battery temperature ("What you have → Battery"), else found_battery_temp(). Switched off by the
        user ("None"): no temperature."""
        chosen = ((getattr(self.ov, "settings", None) or {}).get("roles") or {}).get("battery_temp")
        if isinstance(chosen, str):
            return chosen or None
        return self.found_battery_temp()

    def cabinet_temp(self) -> float | None:
        """Where the battery stands (a cabinet outside, a garage): only when the user chose a sensor for it."""
        role = getattr(self.ov, "role", None)
        return _temp_of(self.ha.states, role("battery_cabinet_temp") if role else None)

    def battery_temps(self) -> dict[str, float | None]:
        """Both, rounded - for the battery card, a battery heater and the diagnosis."""
        b, c = self.battery_temp(), self.cabinet_temp()
        return {"battery": round(b, 1) if b is not None else None, "cabinet": round(c, 1) if c is not None else None}

    def found_battery_temp(self) -> str | None:
        """The battery's own temperature, found by itself: a temperature sensor on the battery's device named for the
        battery (battery, BMS, cell) - not the inverter's. None when there is none."""
        ctl = getattr(self.ov, "controller", None)
        states = self.ha.states
        e = getattr(self, "_temp_e", None)
        if e is None and ctl is not None and ctl.registry:
            soc_e = self.ov.role("battery_soc")
            reg = {r["entity_id"]: r for r in ctl.registry}
            dev = getattr(ctl, "battery_device", None) or (reg.get(soc_e) or {}).get("device_id")
            for r in ctl.registry if dev else []:
                eid = r["entity_id"]
                a = (states.get(eid) or {}).get("attributes") or {}
                text = f"{eid} {a.get('friendly_name') or ''}".lower()
                if r.get("device_id") == dev and eid.startswith("sensor.") and a.get("device_class") == "temperature" \
                        and re.search(r"batt|bms|cell", text) and not re.search(r"inverter|radiator|heat.?sink|ambient|igbt|dc.?dc|board", text):
                    e = eid
                    break
            self._temp_e = e or ""
        return e or None

    def settings(self, live: bool = True) -> Battery:
        """The battery as set - a style changes the defaults: "solar" never buys for the battery, "safe" keeps 30 %.
        live=False for replays of past days (what-if, the tariff comparison, the nightly test): a limit the grid company
        sets just now (dynamic_export_kw) isn't laid over a whole past month or year."""
        s = self.ov.settings
        style = s.get("style") or "cheapest"
        kind = self.battery_type()["type"]
        from .batterytype import TYPES

        # Lead batteries like to stay above half - unless the user set the minimum.
        min_soc = float(s.get("battery_min_soc") if s.get("battery_min_soc") not in (None, "") else TYPES[kind]["min_soc"])
        if style == "safe":
            min_soc = max(min_soc, 30.0)
        grid = bool(s.get("grid_charge", True)) and style != "solar"
        ctl = getattr(self.ov, "controller", None)
        if ctl is not None:
            from .adapters import PROFILES

            if (ctl.no_grid_charge() if hasattr(ctl, "no_grid_charge") else (PROFILES.get(ctl.profile_key() or "") or {}).get("grid_charge") is False):
                grid = False  # this battery can't charge from the grid (EcoFlow PowerStream, an older GoodWe BP)
        # What the user set wins; then the capacity it has learned (the usable kWh); then a guess.
        cap = float(s.get("battery_kwh") or self.batt_learn.capacity() or self._guess_capacity() or 10)
        # Discharge as charge unless set on its own (extra chargers can make charging faster).
        from . import batteries

        # The inverter's own top power, where its profile tells (a Kostal's "Battery Max Control Power").
        try:
            top = ctl.max_power_kw() if ctl is not None else None
        except Exception:  # no controller yet, or nothing found
            top = None
        try:
            own = ctl.own_limits_kw() if ctl is not None else None
        except Exception:  # noqa: BLE001
            own = None
        charge, discharge = batteries.main_kw(s, top, own)
        # A cold battery charges slower (learned from its own temperature): the plan counts on what it really takes.
        # Only once it has seen the battery charge slower at full power asked (blend.full_ask): its own slow charging
        # isn't learned back as a cold battery (#452).
        full_charge = charge
        charge *= self.batt_learn.cold_share(self.battery_temp())

        if more := batteries.extras(s):
            # More than one battery: planned as one, everything added up.
            cap = self.ov.main_battery_kwh() + sum(float(b.get("kwh") or 10) for b in more)
            charge += sum(float(b.get("charge_kw") or 3) for b in more)
            full_charge += sum(float(b.get("charge_kw") or 3) for b in more)
            discharge += sum(float(b.get("discharge_kw") or b.get("charge_kw") or 3) for b in more)
        targets = battery_targets(s)
        from . import storm as _storm

        storm_at = _storm.targets(getattr(self, "storm", None), s) if s.get("storm") else ()
        now_tz = datetime.now(self.tz)
        once = once_targets(s, now_tz)  # "charge to X % by then" (the charge_to action, from an automation)
        if (bal := balance_target(self, kind, now_tz, grid)) is not None:
            # The balancing charge is due: the battery IS charged to 100 % once (in the cheap night hours before 7),
            # not just allowed to - it stopped at 91 % with "next charge 100 %" on the page (#324)
            once = tuple(once) + (bal,)
        grid_max = max([self.grid_max_soc(kind)] + [t[2] for t in targets if len(t) == 3] + [x[1] for x in storm_at]  # a target may go past the limit
                       + [x[1] for x in once if x[0] <= now_tz + timedelta(hours=36)])  # (one days off: not yet - else it fills up now)
        storm_at = tuple(storm_at) + once
        # The inverter's own SoC limits (a Kostal's minimum and maximum): the battery won't go past them, so neither does the plan.
        try:
            low, high = ctl.soc_limits()
        except Exception:  # no controller yet, or nothing found
            low, high = None, None
        min_soc, max_soc, grid_max = inverter_limits(min_soc, grid_max, low, high)
        return Battery(
            capacity_kwh=cap,
            max_charge_kw=charge,
            full_charge_kw=full_charge,
            max_discharge_kw=discharge,
            min_soc=min_soc, max_soc=max_soc, grid_charge=grid, import_limit_kw=float(s["import_limit_kw"]) if s.get("import_limit_kw") else None,
            quiet=frozenset(self.quiet_hours("battery")),
            # the type's (or what other batteries like it on this inverter give), until it has seen the real one
            # Then the round trip measured on the grid, leaning in as the jumps come (acsteps.py) - only with a real
            # grid meter: a grid worked out from the others jumps by exactly what the battery does
            efficiency=self._efficiency(kind),
            export=self.can_export(),
            wear=self.wear(cap),
            export_limit_kw=_lowest(float(s["export_limit_kw"]) if s.get("export_limit_kw") else self.export_cap.kw(),
                                    dynamic_export_kw(self.ha.states) if live else None),
            taper=self.batt_learn.taper() or self._shared_taper(),  # its own once seen, else what others' show
            grid_max_soc=grid_max,
            # (a replay of past days gets no times still to come: a storm, a "charge to X by", the balancing charge -
            # they belong to now, and the nightly test's days have no time zone to set them against, #326)
            targets=targets, at=storm_at if live else (),
            force={k: v for k, v in (s.get("manual") or {}).items() if v in ("charge", "sell", "hold")},
            peak_kw=(pt := self.power_tariff()) and pt["limit_kw"],
            peak_price=pt["price_per_kw"] if pt else 0.0,
            peak_days=tuple(sorted((pt or {}).get("days", {}).items())), peak_n=(pt or {}).get("count", 1),
            peak_month=(pt or {}).get("month") or (pt or {}).get("month_now", ""), peak_guide=(pt or {}).get("guide", 0.0),
            peak_tiers=tuple(tuple(t) for t in (pt or {}).get("tiers") or ()),
            peak_window_min=(pt or {}).get("window", 60), peak_floor=(pt or {}).get("billed_floor", 0.0),
            peak_nth=bool((pt or {}).get("nth")),
            ac_kw=None if more else self.inverter_ac_kw(ctl),  # one inverter: its own AC power
            ac_sun=not more and bool(ctl and hasattr(ctl, "sun_through_ac") and ctl.sun_through_ac()),
            sun_blockable=self._sun_blockable(ctl),
            calm=not more and bool(ctl and hasattr(ctl, "sets_charge_power") and ctl.sets_charge_power()),
        )

    def _sun_blockable(self, ctl: Any) -> bool:
        """Can a hold keep the sun out of the battery? As seen in this home (control.sun_hold): a hold that still
        took the sun while the plan sold it is planned as charging from the sun (#85). Not seen yet: as before."""
        try:
            seen = ctl.sun_hold() if ctl is not None and hasattr(ctl, "sun_hold") else None
            return True if seen is None else seen
        except Exception:  # noqa: BLE001
            return True

    def relearn_efficiency(self) -> None:
        """Forget the learned round trip (#207: a battery's power sign was wrong, the old points kept it too high) -
        it is measured again from now on; until then the datasheet's / the shared number is used."""
        st = self.learning.state
        for key in ("in_pp", "out_pp"):
            if isinstance(self.batt_learn.s.get(key), list):
                self.batt_learn.s[key] = []
        st["cycles"] = {"in": {}, "out": {}, "last": None}
        st["ac_steps"] = {"in": [], "out": []}
        self.cycles.s, self.ac_steps.s = st["cycles"], st["ac_steps"]
        self.cycles.reset()
        try:
            self.learning.save()
        except Exception:  # noqa: BLE001 - saved with the next round anyway
            pass

    def _learned_eff(self) -> float | None:
        try:
            return round(self._efficiency(self.battery_type()["type"], own_ok=False), 3)
        except Exception:  # noqa: BLE001 - only shown
            return None

    def _used_eff(self) -> float | None:
        try:
            return round(self._efficiency(self.battery_type()["type"]), 3)
        except Exception:  # noqa: BLE001 - only shown
            return None

    def _efficiency(self, kind: str, own_ok: bool = True) -> float:
        from .batterytype import TYPES

        own = self.ov.settings.get("battery_eff_pct")
        if own_ok and isinstance(own, (int, float)) and 50 <= own <= 100:
            return round(own / 100, 3)  # the owner's own round trip (measured on the AC side, #207) wins over the learned

        base = self.batt_learn.efficiency(self._shared_eff(kind) or TYPES[kind]["eff"])
        if not self.ov.role("grid_power") or not hasattr(self, "ac_steps"):
            return base
        # Whole charges and discharges matched point by point (cycles.py): the steadiest number there is - once it has
        # enough points and days, it is the one used (and the last good one is kept when no new points come).
        if (cyc := getattr(self, "cycles", None)) is not None and (rt := cyc.round_trip()) is not None:
            return rt
        try:
            return self.ac_steps.blended(base, self.batt_learn._medians())
        except Exception:  # noqa: BLE001 - never in the way of a plan
            return base

    def inverter_ac_kw(self, ctl: Any) -> float | None:
        """The inverter's AC power where it can be read (a rated-power sensor of its integration, or its model's
        name). Above the battery's own limits it changes nothing."""
        if ctl is None:
            return None
        from . import invpower

        try:
            plat = (getattr(ctl, "platforms", None) or {}).get("battery")
            reg = getattr(ctl, "_ent_reg", None) or {}
            allowed = {e for e, r in reg.items() if plat and (r or {}).get("platform") == plat}
            # two inverters on one integration (each with its own rated power): the one with the battery's controls
            ents = (getattr(ctl, "entities", None) or {}).get("battery") or []
            dev = (reg.get(ents[0]) or {}).get("device_id") if ents else None
            own = {e for e, r in reg.items() if dev and (r or {}).get("device_id") == dev}
            return invpower.ac_kw(getattr(ctl, "model", None), self.ov.ha.states, allowed, own)
        except Exception:  # noqa: BLE001 - never in the way of the plan
            return None

    def charger_kw(self) -> float:
        """What the plan counts on the (first) car to take in an hour: the charger's power, capped at what the car was
        seen to take (see evsoc.charger_kw). Steering the charger keeps the charger's own."""
        return car_kw(self)

    def charger_power(self, c: dict[str, Any], part: str) -> Any:
        from .evsoc import PowerSeen

        key = str(c.get("power") or c.get("plug") or c.get("switch") or part)  # the charger's own entity: stays put
        seen = self.__dict__.setdefault("_charger_power", {})
        if key not in seen:
            learning = getattr(self, "learning", None)
            state = learning.state if learning is not None else self.__dict__.setdefault("_kw_state", {})
            seen[key] = PowerSeen(state, key)
        return seen[key]

    def full_watch(self) -> Any:
        """Cars charged until full (carfull.py): what each usually takes, and whether it is full now."""
        from .carfull import FullWatch

        w = self.__dict__.get("car_full")
        if w is None:
            learning = getattr(self, "learning", None)
            state = learning.state if learning is not None else self.__dict__.setdefault("_kw_state", {})
            w = self.car_full = FullWatch(state)
        return w

    def full_left(self, part: str, conf: dict[str, Any] | None, session_kwh: float | None) -> float | None:
        """"Full" on for this charger: what is left of a full charge (0 once the car is seen full) - else None.
        Never more than the car's size when it is given (the extra charger's car_kwh, charger 1's battery setting)."""
        from . import carfull, chargers
        from .carlist import car_in

        st = self.ov.settings
        if not carfull.wanted(st, part, conf):
            return None
        car = car_in(st, part)
        if conf is not None:
            size = chargers.size_kwh(conf)
        elif car is not None:
            size = chargers.size_kwh(car)
        else:
            size = chargers.size_kwh({"car_kwh": st.get("ev_battery_kwh")})
        return self.full_watch().need(part, carfull.key(st, part, conf), session_kwh, size)

    def extra_kw(self, c: dict[str, Any], part: str) -> float:
        """What the plan counts on another charger to give: as set (7.4 kW if not), never more than it was seen to."""
        from .chargers import capped
        from .evsoc import charger_kw

        kw = charger_kw({"charger_kw": c.get("charger_kw")}, self.charger_power(c, part).kw())
        return capped(kw, self.ov.settings, part, c)  # never more than the car can take (#248)

    def grid_max_soc(self, kind: str) -> float:
        """How full the battery may be charged from the grid: as set, else 95 % (NMC 90 %). Every 14 days without a
        full battery (winter, little sun) it may go to 100 % once, so the battery balances its cells."""
        limit = self.grid_max_soc_set(kind)
        if limit < 100 and self.batt_learn.days_since_full() >= FULL_EVERY_D:
            return 100.0
        return limit

    def full_info(self) -> dict[str, Any]:
        """When the battery was last full, and in how many days it may be charged to 100 % once to balance its cells
        (#229). No due date when it is charged to 100 % anyway."""
        days = self.batt_learn.days_since_full()
        due = None
        try:
            if self.grid_max_soc_set(self.battery_type()["type"]) < 100:
                due = max(0.0, FULL_EVERY_D - days)
        except Exception:  # noqa: BLE001 - only for the page
            pass
        out = {"days": round(days, 1), "unseen": bool(self.batt_learn.s.get("full_unseen")), "due": None if due is None else round(due, 1)}
        try:
            from . import batteries

            n = 1 + len(batteries.extras(self.ov.settings))
            if n > 1 and hasattr(self.batt_learn, "pack_days"):
                out["packs"] = self.batt_learn.pack_days(n)  # each battery on its own (#192)
        except Exception:  # noqa: BLE001 - only for the page
            pass
        return out

    def grid_max_soc_set(self, kind: str) -> float:
        """The grid charge limit without the balancing charge: as set, else 95 % (NMC 90 %)."""
        s = self.ov.settings
        limit = 90.0 if kind == "nmc" else 95.0
        try:
            set_to = float(s.get("battery_grid_max"))
        except (TypeError, ValueError):
            set_to = None
        if set_to is not None and float(s.get("battery_min_soc") or 0) < set_to <= 100:
            limit = set_to
        return limit

    def power_tariff(self) -> dict[str, Any] | None:
        """A power tariff, when the user set its price: the peak to stay under, and what a kW above it costs."""
        from . import powertariff

        s = self.ov.settings
        try:
            price = float(s.get("power_tariff_price") or 0)
        except (TypeError, ValueError):
            price = 0.0
        raw = s.get("power_tariff_tiers")
        tiers = []
        for t in raw if isinstance(raw, list) else []:
            try:
                a, b2, p2 = (float(x) for x in t)
            except (TypeError, ValueError, OverflowError):
                continue
            if all(math.isfinite(x) for x in (a, b2, p2)) and 0 <= a < b2 and p2 >= 0:
                tiers.append([a, b2, p2])
        tiers.sort()
        if price <= 0 and not tiers:
            return None
        price = powertariff.price_now(s, price, datetime.now(self.tz))  # a summer price of its own
        window, count = powertariff.kind(s, self.ha.config.get("country"))
        if tiers:  # Norway's steps: a kW more is priced by the next step's extra, for steering; the bill by the step
            count = max(count, 3)
            level = self.month_peak.level(count) or self.month_peak.guide()
            price = powertariff.tier_slope(tiers, level) * count
        try:
            floor = max(powertariff.FLOOR_KW, float(s.get("power_tariff_floor") or 0))
        except (TypeError, ValueError):
            floor = powertariff.FLOOR_KW
        billed = floor if s.get("power_tariff_floor") else 0.0  # Flanders: under 2.5 kW is free, every month apart
        if tiers:  # Norway's lowest step ends at 2 kW: staying under it is worth planning for
            floor = 0.0
        limit = self.month_peak.threshold(count, floor) if count > 1 else self.month_peak.limit(count, floor, use_last=not billed)
        return {"limit_kw": limit, "price_per_kw": price / count, "window": window, "count": count, "billed_floor": billed,
                "nth": powertariff.nth(s) and count > 1,
                "tiers": tiers,
                "level_kw": self.month_peak.level(count), "days": self.month_peak.days(), "month": self.month_peak.month() or "",
                "guide": self.month_peak.guide(floor), "month_now": datetime.now(self.tz).strftime("%Y-%m")}

    def can_export(self) -> bool:
        """Selling from the battery: when the user turned it on - and the inverter profile can (if one is chosen)."""
        if not self.ov.settings.get("battery_export"):
            return False
        ctl = getattr(self.ov, "controller", None)
        steps = ctl.profile_steps() if ctl is not None else None
        if steps is None:
            return True  # no inverter chosen yet: the plan shows what selling would do
        if not steps.get("export"):
            return False
        if not getattr(ctl, "discovered", True):
            return True  # its controls not looked up yet (just started): not taken as missing
        try:
            return not ctl.check().get("export", {}).get("missing")  # its controls are there
        except Exception:  # noqa: BLE001
            return True

    def _shared_eff(self, kind: str) -> float | None:
        """The round trip other batteries of this kind on this inverter profile give (shared knowledge), or None."""
        from . import common

        c = getattr(self.ov, "controller", None)
        try:
            return common.efficiency(self.ov, c.profile_key("battery") if c else None, kind)
        except Exception:  # noqa: BLE001 - never in the way of a plan
            return None

    def _common_info(self, common: Any) -> dict[str, Any]:
        s, c = self.ov.settings, getattr(self.ov, "controller", None)
        try:
            cap = self.settings().capacity_kwh
        except Exception:  # noqa: BLE001
            cap = None
        has = ((self.ov.flow() or {}).get("has") or {}) if hasattr(self.ov, "flow") else {}
        return common.info(self.ov, len(self.learning.state.get("reports") or []), cap, bool(has.get("ev")),
                           getattr(c, "model", None) if c else None, self.batt_learn.capacity(),
                           float(s["battery_kwh"]) if s.get("battery_kwh") else None)

    def _common_house(self, times: list[datetime]) -> list[float | None]:
        """The shared house model's kWh per hour (sharedmodel.py) - only when the worker names one and it checks out;
        read from disk again only when the file changed."""
        from . import sharedmodel

        try:
            path = self.ov.file.parent / sharedmodel.FILE
            mt = path.stat().st_mtime if path.exists() else None
            if mt != getattr(self, "_common_mt", None):
                self._common_mt, self._common_m = mt, (sharedmodel.load(self.ov.file.parent) if mt else None)
            named = ((self.ov.settings.get("community") or {}).get("common") or {}).get("house_model")
            if not self._common_m or not named:
                return [None] * len(times)
            # "car" as the training saw it: what telemetry sends (flow's has.ev - a plug alone counts too)
            has = ((self.ov.flow() or {}).get("has") or {}) if hasattr(self.ov, "flow") else {}
            return sharedmodel.house(self._common_m, getattr(self, "house_rows", None) or {}, times,
                                     self.ha.config.get("country"), self.settings().capacity_kwh, bool(has.get("ev")))
        except Exception:  # noqa: BLE001 - the old two-way blend
            _LOGGER.debug("Shared house model not used", exc_info=True)
            return [None] * len(times)

    def home(self) -> tuple[float, float] | None:
        """The house's position - only used here; the sky network gets the ~10 km cell (skynet.cell)."""
        try:
            return float(self.ha.config["latitude"]), float(self.ha.config["longitude"])
        except (KeyError, TypeError, ValueError):
            return None

    def _shared_taper(self) -> tuple[tuple[float, float], ...]:
        """How batteries of this model on this inverter slow down near full (shared knowledge), until its own is seen."""
        from . import common

        c = getattr(self.ov, "controller", None)
        try:
            return common.taper(self.ov, c.profile_key("battery") if c else None, getattr(c, "model", None) if c else None)
        except Exception:  # noqa: BLE001
            return ()

    def battery_type(self) -> dict[str, Any]:
        """The battery's kind - chosen, or found (the inverter's setting, the model, the learned efficiency)."""
        from . import batterytype

        chosen = self.ov.settings.get("battery_type")
        now = time.time()
        if getattr(self, "_btype", None) is None or now - self._btype[0] > 600:
            ctl = getattr(self.ov, "controller", None)
            info = self.batt_learn.info(0.92)
            found = batterytype.detect(self.ha.states, getattr(ctl, "model", None), self.ov.role("battery_soc"),
                                       info.get("efficiency"), info.get("seen") or 0)
            self._btype = (now, found)
        found = self._btype[1]
        if chosen in batterytype.TYPES:
            return {**found, "type": chosen, "why": "chosen"}
        return found

    def wear(self, capacity_kwh: float | None = None, own: bool = True) -> float:
        """Money per kWh into or out of the battery. Set outright, or worked out from the type (and the price paid)."""
        from . import batterytype

        s = self.ov.settings
        if own and s.get("battery_wear") not in (None, ""):
            return float(s["battery_wear"])
        bt = self.battery_type()
        cap = capacity_kwh or float(s.get("battery_kwh") or self.batt_learn.capacity() or self._guess_capacity() or 10)
        price = float(s["battery_price"]) if s.get("battery_price") not in (None, "") else None
        base = batterytype.wear(bt["type"], str(self.ha.config.get("currency") or "EUR"), cap, price, bt.get("cycles"))
        # The user's choice between sparing the battery (all of its wear counted) and the most saved now (a small part:
        # the battery ages by time too, so not all of the wear is caused by using it). Only on the worked-out wear.
        return round(base * CARE.get(str(s.get("battery_care") or "spare"), 1.0), 3) if own else base

    def quiet_hours(self, what: str) -> list[int]:
        """The hours the battery or the car must not charge - each has its own (older settings: one shared period)."""
        s = self.ov.settings
        start, end = s.get(f"quiet_{what}_from"), s.get(f"quiet_{what}_to")
        if not (start and end) and s.get(f"quiet_{what}") is True:
            start, end = s.get("quiet_from"), s.get("quiet_to")
        try:
            a, b = int(str(start).split(":")[0]), int(str(end).split(":")[0])
        except ValueError:
            return []
        if a == b:
            return []
        return list(range(a, b)) if a < b else list(range(a, 24)) + list(range(0, b))

    def _guess_capacity(self) -> float | None:
        for e, st in self.ha.states.items():
            if e.startswith("sensor.") and "capacity" in e and "batter" in e:
                try:
                    v = float(st.get("state"))
                except (TypeError, ValueError):
                    continue
                if 2 <= v <= 100 and str((st.get("attributes") or {}).get("unit_of_measurement", "kWh")).lower() == "kwh":
                    return v
        return None

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.ha.config.get("time_zone") or "UTC")

    async def _hourly_kw(self, entity_id: str, days: int) -> list[tuple[datetime, float]]:
        """Hourly mean power (kW) from the recorder's statistics."""
        tz = self.tz
        now = datetime.now(tz)
        unit = str(((self.ha.states.get(entity_id) or {}).get("attributes") or {}).get("unit_of_measurement") or "W").lower()
        energy = unit in ("kwh", "wh")  # a kWh counter (Monta's charged total): what it rose in an hour is the hour's mean kW
        try:
            res = await self.ha.call_service("recorder", "get_statistics", {
                "statistic_ids": [entity_id], "period": "hour", "types": ["change" if energy else "mean"],
                "start_time": (now - timedelta(days=days)).isoformat(), "end_time": now.isoformat()}, response=True)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("No statistics for %s", entity_id, exc_info=True)
            return []
        from .overview import W_AS_KW as w_as_kw  # "kW" sensors seen sending watts (#144)

        rows = []
        for r in ((res or {}).get("response") or {}).get("statistics", {}).get(entity_id, []):
            start, mean = r.get("start"), r.get("change" if energy else "mean")
            if energy and mean is not None:
                mean = max(0.0, float(mean)) * (1000 if unit == "kwh" else 1)  # -> W, like a power sensor's mean
            if mean is None:
                continue
            when = datetime.fromtimestamp(start / 1000, tz) if isinstance(start, (int, float)) else datetime.fromisoformat(str(start)).astimezone(tz)
            rows.append((when, float(mean) / (1 if unit == "kw" and entity_id not in w_as_kw else 1000)))
        return rows

    async def _hourly_sum(self, entities: list[str], days: int) -> dict[datetime, float]:
        """Hourly kW of several sensors added up (two solar arrays)."""
        total: dict[datetime, float] = {}
        for e in entities:
            for w, kw in await self._hourly_kw(e, days):
                total[w] = total.get(w, 0.0) + kw
        return total

    async def _house_rows(self, days: int) -> list[tuple[datetime, float]]:
        """The house's use per hour, without the car: its own sensor, or worked out from the other meters."""
        if e := self.ov.role("house_power"):
            rows = await self._hourly_kw(e, days)
            if rows and self.ev_in_house() and (ev_e := self.ov.role("ev_power")):
                from . import evsplit

                rows = evsplit.subtract(rows, list((await self._all_cars(days)).items()))
            return await self._minus_extra(rows, days)
        if self.ov.role("grid_power") and self.ov.role_all("pv_power"):
            return await self._minus_extra(await self._computed_house(days), days)
        return []

    def _without_boosts(self, rows: list[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
        """The hours a heat pump was told to run more (heatpump.py) aren't the house's usual use: not learned from."""
        from . import heatpump

        hours: set[datetime] = set()
        for t in self.ov.settings.get("things") or []:
            if isinstance(t, dict) and t.get("kind") == "heatpump" and t.get("id"):
                for x in heatpump.boost_hours(self.things.st(t["id"])):
                    try:
                        hours.add(datetime.fromisoformat(x))
                    except ValueError:
                        pass
        from datetime import timezone

        utc = {h.astimezone(timezone.utc) for h in hours}
        return [(t, kw) for t, kw in rows if t.astimezone(timezone.utc) not in utc] if utc else rows

    def _extra_meter(self) -> list[str]:
        """The extra load's own meter - only while its forecast is chosen too. Without one it stays in the house's use
        and is learned with it (#119 reports: an all-electric home's heat pump, most of the night's use, was taken out
        and planned nowhere); its meter is then only shown in the flow."""
        from . import extraload

        if not any(extraload.usable(self.ha.states.get(e)) for e in self.ov.role_all("extra_load")):
            return []
        return self.ov.role_all("extra_load_power")

    def house_without_extra(self, house_w: float | None) -> float | None:
        """The house's use now (W) without the extra load's own meter - for the house's own history."""
        if house_w is None or not (ents := self._extra_meter()):
            return house_w
        from .overview import _watts

        extra = sum(w for e in ents if (w := _watts(self.ha.states.get(e))) is not None and w > 0)
        return max(0.0, house_w - extra)

    async def _extra_rows(self, days: int) -> dict[datetime, float]:
        """kW per hour of the extra load's own meter (nothing when none is chosen)."""
        ents = self._extra_meter()
        return await self._hourly_sum(ents, days) if ents else {}

    async def _minus_extra(self, rows: list[tuple[datetime, float]], days: int) -> list[tuple[datetime, float]]:
        """The house without the extra load's own meter (a heat pump with its own forecast - extraload.py): it is
        planned from that forecast, so it isn't learned into the house as well."""
        if not rows or not (extra := await self._extra_rows(days)):
            return rows
        from . import evsplit

        return evsplit.subtract(rows, list(extra.items()))

    async def _all_cars(self, days: int) -> dict[datetime, float]:
        """kW per hour of every charger: charger 1 and the extra ones (settings → chargers)."""
        from . import chargers

        ents = [e for e in [self.ov.role("ev_power")] + [c.get("power") for c in chargers.extras(self.ov.settings)] if e]
        return await self._hourly_sum(ents, days) if ents else {}

    async def _computed_house(self, days: int) -> list[tuple[datetime, float]]:
        """The house's use from the history of the other meters, the way the panel works it out for now: what comes
        from the grid and the sun, less what goes into the battery and the car. Only hours where grid and sun are known."""
        if (gpair := self.ov.grid_pair()) is not None:  # buying and selling as two sensors (Fox ESS Modbus)
            buy, sell = dict(await self._hourly_kw(gpair[0], days)), dict(await self._hourly_kw(gpair[1], days))
            grid = {t: buy[t] - sell.get(t, 0.0) for t in buy}
        else:
            grid = dict(await self._hourly_kw(self.ov.role("grid_power"), days))
        pv = await self._hourly_sum(self.ov.role_all("pv_power"), days)
        if (pair := self.ov.battery_pair()) is not None:  # charge and discharge as two sensors (Fox ESS Modbus)
            ch, dis = dict(await self._hourly_kw(pair[0], days)), dict(await self._hourly_kw(pair[1], days))
            batt = {t: ch.get(t, 0.0) - dis.get(t, 0.0) for t in set(ch) | set(dis)}
        else:
            batt = dict(await self._hourly_kw(b, days)) if (b := self.ov.role("battery_power")) else {}
        ev = await self._all_cars(days)
        return computed_house(grid, pv, batt, ev, self.ov.grid_sign(), self.ov.battery_sign())

    def learn_roles(self) -> tuple:
        """The meters the house and the sun are learned from: another one chosen (the house's own sensor in place of
        the grid's, wrongly found at first) is learned from at once - not after a day of a wrong forecast."""
        return tuple(tuple(self.ov.role_all(r)) for r in ("house_power", "grid_power", "pv_power", "battery_power", "ev_power", "extra_load_power"))

    async def learn(self) -> None:
        """Once a day: weather for the past weeks, the house model, and what the solar panels make of sunlight."""
        from .sources import Weather, learn_solar

        from . import sources

        sources.COUNTRY = (self.ha.config.get("country") or "DK").upper()
        now = datetime.now(self.tz)
        if self.weather is None and self.ha.session is not None and self.ha.config.get("latitude") is not None:
            self.weather = Weather(self.ha.session, float(self.ha.config["latitude"]), float(self.ha.config["longitude"]), self.tz)
        if self.weather is not None:
            try:
                await self.weather.refresh()
            except Exception:  # noqa: BLE001 - no internet: learn without weather
                _LOGGER.info("No weather from Open-Meteo - learning without it")
        rows = []
        if e := self.ov.role("house_power"):
            rows = await self._hourly_kw(e, 60)
        elif self.ov.role("grid_power") and self.ov.role_all("pv_power"):
            rows = await self._computed_house(60)  # no house sensor: grid + sun - battery - car, hour by hour
        self.house_stats_hours = len(rows)
        self.own_at_learn = bool(self.ov.settings.get("own_history"))
        self.roles_at_learn = self.learn_roles()
        own = self.house_hist.rows() if self.ov.settings.get("own_history") else []
        self.house_source = "own" if len(own) > len(rows) else "stats"
        if self.house_source == "own":
            rows = own  # already without the car
        elif rows:
            if self.ov.role("house_power") and (ev_e := self.ov.role("ev_power")):
                from . import evsplit

                ev_rows = await self._hourly_kw(ev_e, 60)
                self.ev_detected = evsplit.detect(rows, ev_rows)
                if int((self.learning.state.get("ev_house") or {}).get("n") or 0) >= evsplit.LIVE_CLEAR:
                    self.ev_detected = True  # seen live while it charged (#465)
                if self.ev_in_house():
                    rows = evsplit.subtract(rows, list((await self._all_cars(60)).items()))  # the cars are planned on their own
            rows = await self._minus_extra(rows, 60)  # the heat pump too, when it has its own meter
        rows = self._without_boosts(rows)
        from . import away as _away

        rows = without_away_days(rows, self.tz, _away.days(self.learning.state))
        if rows:
            self.house_rows = {t: kw for t, kw in rows}  # this home's own hours - the shared model's level (sharedmodel.py)
            self.profile = house_profile(rows, now)
            self.profile_at = now
            try:
                # (the models learn in a thread: on the loop, the price model's learning held the whole app up 7 s here and
                # longer on a slow machine - the companion gave up on it, #216)
                await asyncio.to_thread(self.house_model.train, rows, self.weather if self.weather and self.weather.hours else None, now)
            except Exception:  # noqa: BLE001 - the profile is used instead
                _LOGGER.warning("House model failed", exc_info=True)
        if self.ov.role_all("pv_power") and self.weather and self.weather.hours:
            pv = self.learning.unlimited(await self._hourly_sum(self.ov.role_all("pv_power"), 60))  # not the held-back hours
            self.solar_factors = learn_solar(pv, self.weather)
            try:
                await asyncio.to_thread(self.solar_model.train, pv, self.weather)
            except Exception:  # noqa: BLE001 - the simple solar forecast is used
                _LOGGER.warning("Solar model failed", exc_info=True)
        try:
            self.price_days = await asyncio.to_thread(self.price_model.train, self.weather, self.tz)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Price model failed", exc_info=True)

    def agile_region(self) -> str | None:
        """Octopus Agile (UK): the region letter (A-P) from the tariff code on the price entities - or as set."""
        if r := str(self.ov.settings.get("agile_region") or "").strip().upper():
            return r if re.fullmatch(r"[A-P]", r) else None
        from .pricefeed import companions

        e = self.ov.role("price")
        if not e:
            return None
        for ent in [e, *companions(self.ha.states, e)]:
            for v in ((self.ha.states.get(ent) or {}).get("attributes") or {}).values():
                if isinstance(v, str) and (m := re.search(r"AGILE[A-Z0-9-]*-([A-P])$", v.upper())):
                    return m[1]
        return None

    async def refresh_agile_predict(self) -> None:
        """Agile Predict (agilepredict.com): a forecast of Octopus Agile prices trained on the whole UK market - far
        better than one home's history. Used for Agile until the real prices are out; asked every hour."""
        region = self.agile_region()
        if not region:
            self.agile_forecast = {}
            return
        if time.time() - getattr(self, "_agile_at", 0.0) < 3600 or self.ha.session is None:
            return
        self._agile_at = time.time()
        try:
            async with self.ha.session.get(f"https://agilepredict.com/api/{region}", params={"days": 3},
                                           timeout=aiohttp.ClientTimeout(total=30)) as r:
                data = await r.json(content_type=None)
            rows = (data[0] if isinstance(data, list) and data else {}).get("prices") or []
            out = {}
            for p in rows:
                t = datetime.fromisoformat(str(p["date_time"]).replace("Z", "+00:00")).astimezone(self.tz)
                out[t] = float(p["agile_pred"]) / 100  # pence -> pounds, like the Octopus integration
            if out:
                self.agile_forecast = out
        except Exception as err:  # noqa: BLE001 - the own estimate takes over
            _LOGGER.info("Agile Predict not reachable: %s", err)

    async def refresh_service_prices(self) -> None:
        """Integrations that give the coming prices only through an action (Nord Pool and Tibber built into Home
        Assistant, EnergyZero, easyEnergy, ecosmart in New Zealand): asked every half hour for today and tomorrow."""
        e = self.ov.role("price")
        if not e or time.time() - getattr(self, "_svc_at", 0.0) < 1800 or self.ha.session is None:
            return
        try:
            reg = await self.ha.command({"type": "config/entity_registry/get", "entity_id": e})
        except Exception:  # noqa: BLE001
            return
        platform, entry = reg.get("platform"), reg.get("config_entry_id")
        if platform not in ("nordpool", "tibber", "energyzero", "easyenergy", "ecosmart"):
            self.service_prices, self.service_failed = [], None
            return
        self._svc_at = time.time()
        now = datetime.now(self.tz)
        day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
        rows: list[dict[str, Any]] = []

        async def ask(domain: str, service: str, data: dict[str, Any]) -> Any:
            try:
                res = await self.ha.call_service(domain, service, data, response=True)
            except Exception:  # noqa: BLE001 - tomorrow not out yet, or the action failed
                _LOGGER.debug("%s.%s failed", domain, service, exc_info=True)
                return None
            return (res or {}).get("response", res)

        if platform == "nordpool":
            for d in (day0, day0 + timedelta(days=1)):
                r = await ask("nordpool", "get_prices_for_date", {"config_entry": entry, "date": d.date().isoformat()}) or {}
                area = next((v for v in r.values() if isinstance(v, list)), [])
                rows += [{"start": x.get("start"), "price": x.get("price")} for x in area]
            vals = sorted(x["price"] for x in rows if isinstance(x.get("price"), (int, float)))
            if vals and vals[len(vals) // 2] > 20:  # per MWh, as the exchange gives it
                rows = [{**x, "price": x["price"] / 1000} for x in rows if isinstance(x.get("price"), (int, float))]
        elif platform == "ecosmart":
            # New Zealand: a week of half-hour spot price forecasts for the house's connection point, in c/kWh incl.
            # GST like its sensor (the sensor's cents are found and scaled for both)
            r = await ask("ecosmart", "get_forecasts", {"device_id": reg.get("device_id")}) if reg.get("device_id") else None
            rows = [{"start": x.get("start_time"), "price": x.get("price")} for x in ((r or {}).get("forecasts") or [])]
        elif platform == "tibber":
            r = await ask("tibber", "get_prices", {"start": day0.isoformat(), "end": (day0 + timedelta(days=2)).isoformat()}) or {}
            homes = (r.get("prices") or {}) if isinstance(r, dict) else {}
            home = tibber_home(homes, e, (self.ha.states.get(e) or {}).get("attributes", {}).get("friendly_name"))
            rows = [{"start": x.get("start_time"), "price": x.get("price")} for x in home]
        else:
            service = "get_energy_prices" if platform == "energyzero" else "get_energy_usage_prices"
            r = await ask(platform, service, {"config_entry": entry, "incl_vat": True, "start": day0.isoformat(),
                                               "end": (day0 + timedelta(days=2)).isoformat()}) or {}
            rows = [{"start": x.get("start") or x.get("timestamp"), "price": x.get("price")} for x in (r.get("prices") or [])]
        self.service_prices = [x for x in rows if x.get("start") and isinstance(x.get("price"), (int, float))]
        # The integration gave nothing: Energy Pilot's own spot prices (with the user's own surcharge) fill in - said so,
        # in the log and in the app, not only at debug level (#119: a constant offset nobody could explain)
        was = getattr(self, "service_failed", None)
        self.service_failed = platform if not self.service_prices else None
        if self.service_failed and not was:
            _LOGGER.warning("%s gave no prices through its action - Energy Pilot's own spot prices are used meanwhile", platform)

    async def _zone_weather(self) -> None:
        """The wind and sun where the bidding zone makes its power (zonewx.py), for tomorrow's price guess - every 6 hours.
        A zone without places in the list, or no internet: the guess as before."""
        from . import zonewx
        from .sources import price_area

        if self.ha.session is None:
            return
        st = self.ov.settings
        area = zonewx.zone_for(st.get("price_area") or price_area(float(self.ha.config.get("latitude") or 56),
                                                                  float(self.ha.config.get("longitude") or 10), self.ha.config.get("country")))
        zw = getattr(self, "zone_wx", None)
        if area is None:
            self.zone_wx = self.price_model.zone_wx = None
            return
        if zw is None or zw.area != area:
            zw = self.zone_wx = zonewx.ZoneWeather(self.ha.session, area, self.tz, self.ov.file.parent)
            self.price_model.zone_wx = zw
        try:
            await zw.refresh()
        except Exception:  # noqa: BLE001 - tried again in 6 hours
            zw._at = time.time()
            _LOGGER.debug("No zone weather from Open-Meteo", exc_info=True)

    async def refresh_sources(self) -> None:
        """Every few minutes: weather (hourly), and own prices/solar forecast where the home has none."""
        from .sources import fetch_prices, price_area, solar_forecast

        if self.weather is not None:
            before = getattr(self.weather, "_at", None)
            try:
                await self.weather.refresh()
                if getattr(self.weather, "_at", None) != before:
                    self.net_ok()  # really fetched (it's kept an hour) - not just the kept copy
            except Exception as exc:  # noqa: BLE001
                self.net_failed("weather", exc)
        await self._zone_weather()
        st = self.ov.settings
        country = (self.ha.config.get("country") or "").upper()
        from .sources import ZONES, tou_prices

        use_tou = st.get("price_source") == "tou" or (st.get("price_source") in (None, "auto") and country not in ZONES and st.get("tou"))
        if country == "DK" and self.ha.session is not None:
            await self.refresh_stromligning(st)
        if self.ha.session is not None and time.time() - getattr(self, "_norm_at", 0.0) > 30 * 86400:
            # The weather's normals at the home (each calendar day, 2015 to last year) - only for the month's bill
            # expected (billfc.py). Once a month; a failed fetch is tried again in a day.
            self._norm_at = time.time() - 29 * 86400
            try:
                from . import billfc

                y = datetime.now(self.tz).year - 1
                params = {"latitude": f"{float(self.ha.config.get('latitude') or 56):.2f}", "longitude": f"{float(self.ha.config.get('longitude') or 10):.2f}",
                          "start_date": "2015-01-01", "end_date": f"{y}-12-31", "daily": "temperature_2m_mean,shortwave_radiation_sum",
                          "timezone": str(self.tz)}
                async with self.ha.session.get("https://archive-api.open-meteo.com/v1/archive", params=params, timeout=60) as resp:
                    resp.raise_for_status()
                    self.bill_normals = billfc.parse_normals(await resp.json())
                self._norm_at = time.time()
            except Exception:  # noqa: BLE001 - the bill is expected without the season then
                _LOGGER.debug("No weather normals right now", exc_info=True)
        if country == "BE" and self.ha.session is not None and time.time() - getattr(self, "_be_at", 0.0) > 86400:
            from . import vreg

            self._be_at = time.time()  # the Flemish regulator's list of feed-in and supply deals, once a day (vreg.py)
            try:
                self.be_deals, self.be_buy_deals = await vreg.fetch_both(self.ha.session)
            except Exception:  # noqa: BLE001 - the last list stands
                _LOGGER.info("No deals from the Flemish energy platform right now")
        if country == "BE":
            from . import vreg

            # The supply deal picked: its factor and fixed part on the market price, used where the price is made
            # (sources.consumer_price, a bare spot sensor) - kept with the deal's id, so a pick shows at once
            want = st.get("be_buy")
            terms = vreg.buy_terms((getattr(self, "be_buy_deals", None) or {}).get(str(want or ""))) if want else None
            if want and terms is None and (st.get("be_buy_terms") or {}).get("id") == want:
                terms = {k: v for k, v in st["be_buy_terms"].items() if k != "id"}  # the list not fetched yet: the last terms
            new_terms = {**terms, "id": want} if terms else None
            if new_terms != st.get("be_buy_terms"):
                st["be_buy_terms"] = new_terms
                self._prices_at = 0.0
        if not self.ov.role("price") and use_tou and st.get("tou"):
            self.own_prices = tou_prices(st["tou"], self.tz)  # the user's own tariff plan
        elif st.get("sl_buy") and country == "DK" and getattr(self, "sl_buy_ok", False):
            pass  # the user's own Danish deal from Strømligning (refresh_stromligning) - with its surcharge and the grid's tariffs
        elif time.time() - self._prices_at > 1800 and self.ha.session is not None and (country in ZONES or st.get("price_area")):
            # Also with a price integration: its missing hours (tomorrow not out there yet) are filled from these.
            area = st.get("price_area") or price_area(float(self.ha.config.get("latitude") or 56), float(self.ha.config.get("longitude") or 10),
                                                      self.ha.config.get("country"))
            try:
                from . import common as _common

                # No grid tariff typed in: the one neighbours in the same ~10 km cell typed (shared knowledge).
                shared_tariff = None if st.get("tariff") else _common.tariff(self.ov, self.home())
                self.own_prices = await fetch_prices(self.ha.session, area, self.tz, {**st, "tariff": shared_tariff} if shared_tariff else st,
                                                     self.ha.config.get("currency") or "EUR")
                self._prices_at = time.time()
                self.net_ok()
            except Exception as exc:  # noqa: BLE001
                _LOGGER.info("No spot prices from %s right now", "Energi Data Service" if str(area).startswith("DK") else "energy-charts.info")
                self.net_failed("spot", exc)
        # Its own (learned) forecast is always made: it's used when no forecast in the home gives the sun hour by hour.
        if self.solar_factors and self.weather:
            start = datetime.now(self.tz).replace(minute=0, second=0, microsecond=0)
            self.own_solar = solar_forecast(self.solar_factors, self.weather, [start + timedelta(hours=i) for i in range(48)])
        await self.refresh_ha_solar()

    async def refresh_stromligning(self, st: dict[str, Any]) -> None:
        """Denmark (stromligning.py): the list of deals once a day, and - when the user picked theirs - the buying and
        selling prices of that deal every half hour. A failed fetch keeps the last prices; buying falls back to Energy
        Pilot's own sum (spot, tariffs, taxes) when there is nothing from it."""
        from . import stromligning as sl

        now = time.time()
        try:
            if now - getattr(self, "_sl_cat_at", 0.0) > 86400:
                self._sl_cat_at = now
                self.sl_catalog = await sl.catalog(self.ha.session)
            if not (st.get("sl_buy") or st.get("sl_sell")):
                self.sl_buy_ok, self.sl_sell = False, {}
                return
            key = (st.get("sl_buy"), st.get("sl_sell"))
            if key == getattr(self, "_sl_key", None) and now - getattr(self, "_sl_at", 0.0) < 1800:
                return
            grid = st.get("sl_grid") or getattr(self, "_sl_grid", None)
            if not grid:
                grid = self._sl_grid = await sl.grid_company(self.ha.session, float(self.ha.config.get("latitude") or 56),
                                                             float(self.ha.config.get("longitude") or 10))
            if not grid:
                return
            if st.get("sl_buy"):
                rows = await sl.buy_prices(self.ha.session, st["sl_buy"], grid, self.tz)
                if rows:
                    self.own_prices, self.sl_buy_ok = rows, True
            else:
                self.sl_buy_ok = False
            self.sl_sell = await sl.sell_prices(self.ha.session, st["sl_sell"], grid, self.tz) if st.get("sl_sell") else {}
            self._sl_key, self._sl_at = key, now  # only after it worked: a failed fetch is tried again next round
            self.net_ok()
        except Exception as exc:  # noqa: BLE001 - the last prices stand; buying falls back to the own sum if there are none
            _LOGGER.info("No prices from Strømligning right now")
            self.net_failed("stromligning", exc)
            if not getattr(self, "own_prices", None):
                self.sl_buy_ok = False

    def net_ok(self) -> None:
        self.net_down_since = None
        self.net_fail_srcs = set()

    def net_failed(self, source: str = "net", exc: BaseException | None = None) -> None:
        """A fetch from the internet failed (weather, prices): the first time is remembered - the plan then runs on
        the last known prices, its own price guesses and the house's own history, and the user is told.
        Only when the connection itself failed (a site that answers with an error, or with something odd, means the
        internet works), and only once two different sources failed with nothing fetched in between: one site down
        or busy isn't "no internet" (#242)."""
        if exc is not None and not _no_connection(exc):
            return
        if getattr(self, "net_down_since", None) is None:
            self.net_down_since = time.time()
        srcs = getattr(self, "net_fail_srcs", None)
        if not isinstance(srcs, set):
            srcs = self.net_fail_srcs = set()
        srcs.add(source)

    def offline_for(self) -> float | None:
        """Seconds without internet (the weather and prices couldn't be fetched), or None."""
        t = getattr(self, "net_down_since", None)
        if not t or len(getattr(self, "net_fail_srcs", None) or ()) < 2:
            return None
        return time.time() - t

    async def refresh_counters(self) -> None:
        """Which kWh counters the battery has: the Energy dashboard's battery first, then its inverter's own."""
        from .battcount import candidates

        try:
            prefs = await self.ha.command({"type": "energy/get_prefs"})
        except Exception:  # noqa: BLE001
            prefs = {}
        bats = [x for x in (prefs or {}).get("energy_sources") or [] if x.get("type") == "battery"]
        ctl = getattr(self.ov, "controller", None)
        reg = list((getattr(ctl, "_ent_reg", None) or {}).values())
        try:
            found = candidates(reg, self.ha.states, self.ov.role("battery_soc"), bats[0] if len(bats) == 1 else None)
        except Exception:  # noqa: BLE001
            return
        self.batt_counters.use(found)

    async def refresh_ha_solar(self) -> None:
        """The solar forecasts set up in Home Assistant's Energy dashboard (Forecast.Solar, Open-Meteo, Solcast …),
        hour by hour - the same numbers the Energy dashboard shows. Their sensors alone don't carry the hours."""
        try:
            prefs = await self.ha.command({"type": "energy/get_prefs"})
            ids = [i for src in (prefs or {}).get("energy_sources") or [] if src.get("type") == "solar"
                   for i in src.get("config_entry_solar_forecast") or []]
            if not ids:
                self.ha_solar = {}
                return
            fc = await self.ha.command({"type": "energy/solar_forecast"})
        except Exception:  # noqa: BLE001
            return
        self.ha_solar = solar_hours(fc, ids)

    def retro_shown(self) -> dict[str, Any] | None:
        """"What you would have saved last month" while the own measuring is young (see retro.py)."""
        from .retro import SHOW_DAYS

        r = self.learning.state.get("retro")
        first = str(self.ov.settings.get("first_seen") or "")
        try:
            young = (datetime.now(self.tz).date() - date.fromisoformat(first)).days < SHOW_DAYS
        except ValueError:
            young = False
        return r if r and r.get("per_month") and young else None

    async def refresh_retro(self) -> None:
        """Worked out once (and again after 3 days) while the install is young: house, sun and prices of the past
        30 days, run with the battery on its own and with the plan."""
        from . import retro
        from .retro import SHOW_DAYS

        r = self.learning.state.get("retro") or {}
        first = str(self.ov.settings.get("first_seen") or "")
        try:
            if (datetime.now(self.tz).date() - date.fromisoformat(first)).days >= SHOW_DAYS:
                return
        except ValueError:
            return
        if time.time() - float(r.get("t") or 0) < 3 * 86400 or self.ha.session is None:
            return
        self.learning.state["retro"] = {**r, "t": time.time()}  # tried now - not again for 3 days, whatever happens
        try:
            b = self.settings()
            if not b.capacity_kwh:
                return
            house = await self._house_rows(30)
            if extra := await self._extra_rows(30):  # what the battery would have served, the heat pump too
                house = [(t, kw + extra.get(t, 0.0)) for t, kw in house]
            sun = await self._hourly_sum(self.ov.role_all("pv_power"), 30) if self.ov.role_all("pv_power") else {}
            prices: dict[datetime, float] = {}
            if e := self.ov.role("price"):
                prices = {t.replace(minute=0, second=0, microsecond=0): v * self.ov.price_scale() for t, v in await self._hourly_kw(e, 30)}
                prices = {t: v * 1000 for t, v in prices.items()}  # _hourly_kw gives a price as if W -> kW: undone
            if len(prices) < 24 * retro.MIN_DAYS:
                from .sources import ZONES, fetch_history, price_area

                st, country = self.ov.settings, (self.ha.config.get("country") or "").upper()
                if country not in ZONES and not st.get("price_area"):
                    return  # no prices to look back on
                area = st.get("price_area") or price_area(float(self.ha.config.get("latitude") or 56),
                                                          float(self.ha.config.get("longitude") or 10), country)
                prices = await fetch_history(self.ha.session, area, self.tz, st, self.ha.config.get("currency") or "EUR", 30)
            st = self.ov.settings
            sell = float(st.get("sell_price") or 0) if st.get("sell") else 0.0
            res = retro.estimate(retro.build(house, sun, prices, sell), b)
            if res:
                self.learning.state["retro"] = {**res, "t": time.time()}
                self.learning.save()
        except Exception:  # noqa: BLE001 - only a hint for a new user
            _LOGGER.debug("Retro estimate failed", exc_info=True)

    async def refresh_house_today(self) -> None:
        """What the house has used so far today (whole hours from the statistics, plus this hour's share)."""
        now = datetime.now(self.tz)
        day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
        rows = await self._house_rows(1)
        if not rows:
            return
        done = sum(kw for w, kw in rows if day0 <= w < now.replace(minute=0, second=0, microsecond=0))
        house_w = (self.ov.flow() or {}).get("house") or 0.0
        self.house_so_far = round(done + house_w / 1000 * now.minute / 60, 2)
        self.house_so_far_day = now.date()  # yesterday's total must never count after midnight

    def watch_sign(self, raw_w: float | None, soc: float | None) -> None:
        """Is positive battery power charging or discharging here? Seen from the level going up or down."""
        if raw_w is None or soc is None:
            return
        votes = self.learning.state.setdefault("battery_sign", {"same": 0, "opposite": 0})
        ov = getattr(self, "ov", None)
        e = ov.role("battery_power") if ov is not None else None
        if "entity" not in votes:
            votes["entity"] = e  # (kept before the sensor was written down: taken as this one)
        elif votes["entity"] != e:
            # another battery power sensor: its sign is found afresh - the old one's votes would hold it for weeks
            votes.clear()
            votes.update(same=0, opposite=0, entity=e)
            self._sign_prev = None
        if abs(raw_w) < 200:
            self._sign_prev = None  # idle: start over
            return
        if self._sign_prev is None or (self._sign_prev[0] > 0) != (raw_w > 0):
            self._sign_prev = (raw_w, soc)  # a new run in one direction: remember where the level started
            return
        d = soc - self._sign_prev[1]
        if abs(d) >= 1:  # the level moved a whole percent during the run
            votes["same" if (d > 0) == (raw_w > 0) else "opposite"] += 1
            self._sign_prev = (raw_w, soc)

    def sign_found(self) -> int | None:
        v = self.learning.state.get("battery_sign") or {}
        ov = getattr(self, "ov", None)
        if ov is not None and v.get("entity") and v["entity"] != ov.role("battery_power"):
            return None  # the votes were for another sensor
        same, opp = v.get("same", 0), v.get("opposite", 0)
        if opp >= 3 and opp > 3 * same:
            return -1
        if same >= 3 and same > 3 * opp:
            return 1
        return None

    def tou_plan(self) -> dict[str, Any] | None:
        """The own tariff plan, when it's the one in use."""
        from .sources import ZONES

        st = self.ov.settings
        country = (self.ha.config.get("country") or "").upper()
        use = st.get("price_source") == "tou" or (st.get("price_source") in (None, "auto") and country not in ZONES and st.get("tou"))
        return st.get("tou") if use and st.get("tou") else None

    def sell_prices(self) -> dict[datetime, float]:
        """A changing feed-in price (a chosen sensor, or the own tariff plan's feed-in times), with its forecast;
        empty when the price is fixed."""
        e = self.ov.role("sell_price")
        if not e and self.ov.settings.get("sl_sell") and (slp := getattr(self, "sl_sell", None)):
            return dict(slp)  # the user's Danish sale deal (Strømligning): the fee and the grid's charges taken off
        if not e and (deal := (getattr(self, "be_deals", None) or {}).get(str(self.ov.settings.get("be_sell") or ""))):
            from . import vreg

            if (bp := vreg.sell_prices(deal, self.market_spot())):
                vat = self.sell_vat()
                return {k: round(v * (1 + vat), 5) for k, v in bp.items()} if vat else bp  # its formula on the market price (vreg.py)
        if not e and self.ov.settings.get("sell") and self.ov.settings.get("sell_market") and (mk := self.market_sell()):
            return mk  # paid the raw market price for each hour or quarter (the Netherlands, dynamic deals)
        if not e and (plan := self.tou_plan()) and plan.get("sell_periods"):
            from .sources import tou_price

            st = self.ov.settings
            base = plan.get("sell_default")
            if base is None:
                base = float(st.get("sell_price") or 0) if st.get("sell") else 0.0
            sp = {"default": base, "periods": plan["sell_periods"]}
            day0 = datetime.now(self.tz).replace(hour=0, minute=0, second=0, microsecond=0)
            fee = self.sell_fee()
            return {t: tou_price(sp, t) - fee for t in (day0 + timedelta(minutes=15 * i) for i in range(2 * 96))}
        if not e or not (s := self.ha.states.get(e)):
            return {}
        from .pricefeed import companions, parse

        now = datetime.now(self.tz)
        out: dict[datetime, float] = {}
        for c in companions(self.ha.states, e):  # Octopus: today's and tomorrow's export rates
            out.update(parse((self.ha.states.get(c) or {}).get("attributes") or {}, self.tz,
                             now.replace(hour=0, minute=0, second=0, microsecond=0)))
        from .pricefeed import state_price

        # (a template sensor's "6.72 p" is read too - it was taken as no price, so selling never paid, #358)
        cur = state_price(s.get("state"))
        if cur is not None:
            out.setdefault(now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0), cur)
        if len(out) <= 1 and cur is not None:
            from .pricefeed import feed_in_beside

            # Zonneplan: the feed-in sensor has only the price now - each quarter's is in the buying price's list (#457)
            out.update(feed_in_beside(self.ha.states, self.ov.role("price"), cur, self.tz, now))
        # A sensor with only the price now (no coming hours): its own value at each hour is remembered, and the coming
        # hours take what it was at the same hour (the last day it was seen) - not the price now all day (#85: a
        # price that swings from 0.20 to 0.40 read as 0.29 all day). The self-check says so (sell_now_only).
        self.sell_now_only = len(out) <= 1 and cur is not None
        if cur is not None and getattr(self, "learning", None) is not None:
            mem = self.learning.state.setdefault("sell_hour", {})
            if mem.get("entity") != e:
                mem.clear()
                mem["entity"] = e
            mem[f"{now.hour:02d}"] = round(cur, 5)
            known = {k: v for k, v in mem.items() if k != "entity"}
            if self.sell_now_only and len(known) >= 12:
                start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
                for i in range(1, 4 * 36):
                    t = start + timedelta(minutes=15 * i)
                    if (v := known.get(f"{t.hour:02d}")) is not None:
                        out.setdefault(t, float(v))
        # Written as negative when it's paid to you (Amber): earnings are positive here. Only when nearly every rate is
        # negative - a sensor that already counts earnings as positive keeps its real negative hours (a feed-in
        # penalty at night), which turned into a reward for selling when half the day's rates were below zero.
        if len(out) >= 8 and sum(v <= 0 for v in out.values()) >= 0.9 * len(out) and min(out.values()) < -0.001:
            out = {k: -v for k, v in out.items()}
        fee = self.sell_fee()
        return {k: round(v - fee, 5) for k, v in out.items()} if fee else out

    def sell_source(self) -> str:
        """Where the feed-in price comes from, in sell_prices' order - said under "Automatic" in the settings (#444):
        sensor, stromligning, deal (Belgium), market, tou, fixed (the typed price) or none (selling is off)."""
        st = self.ov.settings
        if self.ov.role("sell_price"):
            return "sensor"
        if not st.get("sell"):
            return "none"
        if st.get("sl_sell") and getattr(self, "sl_sell", None):
            return "stromligning"
        if (getattr(self, "be_deals", None) or {}).get(str(st.get("be_sell") or "")):
            return "deal"
        if st.get("sell_market") and self.market_spot():
            return "market"
        if (plan := self.tou_plan()) and plan.get("sell_periods"):
            return "tou"
        return "fixed"

    def market_spot(self) -> dict[datetime, float]:
        """The raw market price per kWh (no tax, no VAT) of Energy Pilot's own prices, by slot - empty without them."""
        out: dict[datetime, float] = {}
        for p in getattr(self, "own_prices", None) or []:
            try:
                if p.get("spot") is not None:
                    out[datetime.fromisoformat(p["start"])] = float(p["spot"])
            except (TypeError, ValueError, KeyError):
                continue
        return out

    def market_sell(self) -> dict[datetime, float]:
        """Feed-in at the market price: each slot's raw price, plus the supplier's own extra (may be below 0), less the
        sell fee. Empty when the market prices aren't there - the fixed price is used then, as before."""
        spot = self.market_spot()
        if not spot:
            return {}
        try:
            extra = float(self.ov.settings.get("sell_extra") or 0)
        except (TypeError, ValueError):
            extra = 0.0
        if self.ov.settings.get("price_hourly"):
            from .overview import hourly_avg

            spot = hourly_avg(spot)  # paid per hour too, at its quarters' average
        cfg = getattr(getattr(self, "ha", None), "config", None) or {}
        bonus = sell_bonus(self.ov.settings, cfg.get("latitude"), cfg.get("longitude"))
        # Belgium: a factor on the market price and VAT on what is sold ("(EPEX x 0.8 - 0.05) x 1.06", #172 on GitHub)
        from .sources import _factor

        f, vat = _factor(self.ov.settings.get("sell_mult")), self.sell_vat()
        return {k: round(((v * f + extra) * (1 + vat)) + bonus(k, v) - self.sell_fee(), 5) for k, v in spot.items()}

    def sell_vat(self) -> float:
        """VAT added to what is sold (Belgium's dynamic deals), set in %; 0 when not set."""
        try:
            v = float(self.ov.settings.get("sell_vat") or 0) / 100
        except (TypeError, ValueError):
            return 0.0
        return v if 0 <= v <= 0.5 else 0.0

    def sell_fee(self) -> float:
        """What selling one kWh costs (the supplier's fee, the grid's feed-in tariff) - taken off every sell price."""
        try:
            return float(self.ov.settings.get("sell_fee") or 0)
        except (TypeError, ValueError):
            return 0.0

    def sell_fixed(self) -> float:
        """The fixed sell price, less the sell fee; 0 when nothing is sold."""
        st = self.ov.settings
        return float(st.get("sell_price") or 0) - self.sell_fee() if st.get("sell") else 0.0

    def sell_at(self, prices: dict[datetime, float], when: datetime, fixed: float) -> float:
        if not prices:
            return fixed
        past = [k for k in prices if k <= when]
        return prices[max(past)] if past else prices[min(prices)]

    def _evcc(self) -> dict[str, Any] | None:
        """evcc's own settings for following the sun on "smart" (evccsun.py) - None for any other charger."""
        from . import evccsun

        ctl = getattr(self.ov, "controller", None)
        if ctl is None or not self.ov.settings.get("evcc_smart"):
            return None  # only when the user turned it on: "Let evcc follow the sun itself" (off by default)
        return evccsun.settings(self.ha.states, (getattr(ctl, "entities", None) or {}).get("car", []),
                                (getattr(ctl, "platforms", None) or {}).get("car"), car_kw(self),
                                getattr(self, "evcc_state", None))

    async def refresh_evcc(self) -> None:
        """evcc's own state from its API (Settings → Car → evcc address), at most once a minute: the connected car's
        limits and phases. Without an address, or when evcc doesn't answer, None - the
        integration's entities are used then."""
        import time as _time

        from . import evccsun

        url = str(self.ov.settings.get("evcc_url") or "").strip()
        ctl = getattr(self.ov, "controller", None)
        if not url or not self.ov.settings.get("evcc_smart") or (getattr(ctl, "platforms", None) or {}).get("car") != "evcc_intg" or getattr(self.ha, "session", None) is None:
            self.evcc_state = None
            return
        if _time.time() - getattr(self, "_evcc_at", 0.0) < 55:
            return
        self._evcc_at = _time.time()
        if "://" not in url:
            url = "http://" + url
        self.evcc_state = await evccsun.fetch(self.ha.session, url)

    def _evcc_car_load(self, hours: list[Hour], plan: dict[str, Any] | None, need: float, f: dict[str, Any],
                       now: datetime, evcc: dict[str, Any]) -> dict[datetime, float]:
        """The car's kWh per slot for the battery plan with evcc in control: on "smart" its share of the sun by its
        own settings, "now" in the planned grid slots (evccsun.load) - and what it draws now on top."""
        from . import evccsun

        b0 = self.settings()
        chosen = (plan or {}).get("set") or set()
        # the main charger's own draw: flow's ev has all the chargers in it
        now_w = max(0.0, float(f.get("ev") or 0.0) - sum(max(0.0, x.get("power") or 0.0) for x in (f.get("cars") or [])))
        if (self.ov.ev() or {}).get("manual"):
            # "Charge now": full power from now until it's in, whatever the sun does - at least the charger's power,
            # also before the car has started drawing (car_load's own way)
            return car_load(hours, set(), car_kw(self), max(now_w, car_kw(self) * 1000), need, now)
        got = evccsun.load(hours, chosen, evcc, need, car_kw(self), f.get("soc"), b0.capacity_kwh,
                           b0.max_charge_kw, (plan or {}).get("until"))
        if now_w > 1000 and hours:
            # Charging now beyond what was expected (evcc's own plan, its cheap-hour charging): the slot now counts
            # what it draws, so the battery isn't planned to empty itself into the car
            h0 = hours[0]
            got[h0.start] = max(got.get(h0.start, 0.0), min(need, now_w / 1000 * h0.length))
        return got

    def _evcc_ours(self) -> dict[str, Any] | None:
        """evcc's settings when Energy Pilot controls the car - in shadow evcc runs as it will, not as planned here."""
        ctl = getattr(self.ov, "controller", None)
        return self._evcc() if ctl is not None and ctl.mode("car") == "control" else None

    @staticmethod
    def _evcc_now(hours: list[Hour], car_plan: dict[str, Any], evcc: dict[str, Any] | None, soc: float | None,
                  now: datetime) -> dict[str, bool]:
        """For the control, about the slot now with evcc on "smart": "sun_off" - sell the sun, keep it from the car;
        "smart_now" - a planned slot evcc covers on the sun by itself (no "now")."""
        from . import evccsun

        cur = next((h for h in hours if h.start <= now < h.start + timedelta(hours=h.length)), None)
        if not evcc or cur is None:
            return {"sun_off": False, "smart_now": False}
        chosen = car_plan.get("set") or set()
        return {"sun_off": evccsun.held(hours, chosen, cur, evcc), "smart_now": evccsun.smart_now(cur, evcc, soc)}

    def ev_in_house(self) -> bool:
        """The user's choice wins; otherwise what was found."""
        chosen = self.ov.settings.get("ev_in_house")
        return bool(chosen) if chosen is not None else bool(self.ev_detected)

    def house_today(self) -> float | None:
        """Today in all: used so far plus the engine's own forecast for the rest of the day - the plan's numbers."""
        rows = (self.result or {}).get("house") or []
        if self.house_so_far is None and not rows:
            return None
        now = datetime.now(self.tz)
        if getattr(self, "house_so_far_day", None) != now.date():
            # Just after midnight, before the next refresh: only this hour's share so far.
            house_w = (self.ov.flow() or {}).get("house") or 0.0
            self.house_so_far, self.house_so_far_day = round(house_w / 1000 * now.minute / 60, 2), now.date()
        rest = sum(r["kwh"] for r in rows if datetime.fromisoformat(r["t"]).date() == now.date())
        rest -= (rows[0]["kwh"] * now.minute / 60) if rows else 0.0  # this hour's gone part is in "so far"
        return round((self.house_so_far or 0.0) + max(0.0, rest), 1)

    async def review(self) -> None:
        """After midnight: yesterday with the real numbers - the engine learns from it (see learning.py)."""
        now = datetime.now(self.tz)
        if now.hour == 0 and now.minute < 10:
            return  # let the statistics for the last hour be written first
        day = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        if self.learning.state.get("reviewed") == day.strftime("%Y-%m-%d"):
            return
        def by_hour(rows: list[tuple[datetime, float]]) -> dict[str, float]:
            return {w.strftime("%Y-%m-%dT%H"): kw for w, kw in rows if w.date() == day.date()}
        house_rows = await self._house_rows(2)  # as the forecast was made (the car taken out)
        house = by_hour(house_rows)
        pv = by_hour(list((await self._hourly_sum(self.ov.role_all("pv_power"), 2)).items())) if self.ov.role_all("pv_power") else {}
        prices = {k: v["price"] for k, v in self.learning._expected(day.strftime("%Y-%m-%d")).items() if v.get("price") is not None}
        soc_start = None
        socs_end: dict[str, float] = {}
        if self.ov.role("battery_soc"):
            socs_all = await self._hourly_kw(self.ov.role("battery_soc"), 2)
            socs = by_hour(socs_all)
            first = socs.get(day.strftime("%Y-%m-%dT00"))
            # The level at the end of each hour = the mean of the next hour (the end of the day: the first of the next).
            scale = (lambda v: self.ov.scaled("battery_soc", v)) if hasattr(self.ov, "scaled") else (lambda v: v)
            socs_end = {(w - timedelta(hours=1)).strftime("%Y-%m-%dT%H"): scale(kw * 1000) for w, kw in socs_all
                        if (w - timedelta(hours=1)).date() == day.date()}
            soc_start = first * 1000 if first is not None else None  # _hourly_kw divides by 1000 for non-kW units
            soc_start = self.ov.scaled("battery_soc", soc_start) if hasattr(self.ov, "scaled") else soc_start
        if not house:
            return
        extra = by_hour(list((await self._extra_rows(2)).items()))
        report = self.learning.review(day, house, pv, self.settings(live=False), prices, soc_start,
                                      socs_end if self.ov.role("battery_soc") else None, extra)
        if report is not None:
            # How well each way hit yesterday - the ML share moves towards what it earned.
            for kind in ("house", "sun"):
                days = (self.house_model.samples // 24) if kind == "house" else self.solar_model.days
                self.mixer.update(kind, report.get(f"{kind}_err_simple"), report.get(f"{kind}_err_ml"), days)
            from . import sharedmodel as _sm

            self.mixer.update_common("house", report.get("house_err_own"), report.get("house_err_moved"), _sm.ALPHA)
            es, em = self.price_model.score(now)
            if es is not None or em is not None:
                self.mixer.update("price", es, em, self.price_days)
            eb, ez = getattr(self.price_model, "zone_score", (None, None))
            self.mixer.update_zone("price", eb, ez, getattr(self.price_model, "zone_days", 0))
            await self._tune(report["day"])
            self.learning.save()
        if report:
            _LOGGER.info("Learned from %s: %s", report["day"], report)

    async def _tune(self, day: str) -> None:
        """Its own settings tested on the last two weeks (tune.py) - in a thread, it takes a while; never stops the night."""
        if not self.learning.tuned() or self.ov.settings.get("offgrid") or not self.ov.role("battery_soc"):
            return
        from . import tune

        sell = self.sell_fixed()
        L = self.learning
        try:
            work = {"recent": L.state.get("recent") or {}, "tune": copy.deepcopy(L.state.get("tune") or {"f": 1.0, "m": 0.0, "log": []})}
            tune.seed(work["tune"], self._tune_start())
            t = await asyncio.get_running_loop().run_in_executor(
                None, tune.nightly, work, self.settings(live=False), sell, L.end_factor, 0.0, day)  # margin from nothing (learning.plan_settings)
            L.state["tune"] = t  # handed back in the loop: the panel never reads it half-written
            if (t.get("log") or [{}])[-1].get("d") == day:
                _LOGGER.info("Own settings moved after testing %s days: %s", t.get("days"), t["log"][-1])
        except Exception:  # noqa: BLE001 - an extra on top of what was learned: the plan goes on without it
            _LOGGER.warning("The nightly test of the settings was skipped", exc_info=True)

    def _tune_start(self) -> dict[str, Any] | None:
        """Start values from houses like this one with the same inverter profile (common.tune_start), or None."""
        from . import common

        try:
            c = getattr(self.ov, "controller", None)
            has = ((self.ov.flow() or {}).get("has") or {}) if hasattr(self.ov, "flow") else {}
            return common.tune_start(self.ov, c.profile_key("battery") if c else None, self.settings().capacity_kwh, bool(has.get("ev")))
        except Exception:  # noqa: BLE001 - a start only: without it, the standard
            return None

    def _generator(self, now: datetime, f: dict[str, Any], hours: list[tuple[datetime, float, float]]) -> dict[str, Any]:
        """Off-grid: should the generator run now? (see generator.py)"""
        from .generator import GenSettings, decide

        st, b = self.ov.settings, self.settings()
        gs = GenSettings(capacity_kwh=b.capacity_kwh, efficiency=b.efficiency,
                         reserve_soc=float(st.get("reserve_soc") or 30), emergency_soc=float(st.get("emergency_soc") or 20),
                         stop_soc=float(st.get("gen_stop_soc") or 90), charge_kw=float(st.get("gen_charge_kw") or 5),
                         min_run_h=float(st.get("gen_min_run_h") or 2), quiet=frozenset(self.quiet_hours("gen")))
        e = self.ov.role("generator_running") or self.ov.role("generator_switch")
        running = str((self.ha.states.get(e) or {}).get("state")) == "on" if e else False
        if running and not getattr(self, "_gen_since", None):
            self._gen_since = now
        if not running:
            self._gen_since = None
        return decide(now, f.get("soc"), running, self._gen_since, hours, gs)

    def _curve_info(self) -> dict[str, Any]:
        """What it has learned about the battery's charging: slower near full (the taper) and when cold."""
        own = self.batt_learn.taper()
        try:
            shared = () if own else self._shared_taper()
        except Exception:  # noqa: BLE001
            shared = ()
        return {"taper": [list(x) for x in (own or shared)], "shared": bool(shared and not own),
                "cold": self.batt_learn.cold_share(2.0), "cool": self.batt_learn.cold_share(10.0), "temp": self.battery_temp(),
                "bands": self.batt_learn.temp_info()}  # full-power charges seen per band, and why the share is 1

    def blend_info(self) -> dict[str, Any]:
        """Who decides now, and how well each one hits."""
        from . import common

        return {"house": self.mixer.info("house"), "sun": self.mixer.info("sun"), "price": self.mixer.info("price"),
                "battery": self.batt_learn.info(0.92), "car": self.habits.info(),
                "used_eff": self._used_eff(),  # what the plan really uses (the measured one leaned in)
                "learned_eff": self._learned_eff(),  # what it has learned, also while the owner's own number is used
                "ac": self.ac_steps.info(self.batt_learn._medians()),
                "cycles": self.cycles.estimate() if hasattr(self, "cycles") else None,
                "counters": self.batt_counters.info(),  # the battery's own kWh counters and whether they're trusted
                "curve": self._curve_info(),
                "full": self.full_info(),
                "common": self._common_info(common),
                "sky": self.sky.info(self.home()),
                # days of data so far: counted from the first day, not only once a model is trained (#279: 0/21 for a week)
                "trained": {"house": max(self.house_model.samples // 24, (self.house_stats_hours or 0) // 24),
                            "sun": max(self.solar_model.days, getattr(self.solar_model, "seen", 0)), "price": self.price_days}}

    def sources_used(self) -> dict[str, Any]:
        from . import mlcheck

        return {"weather": bool(self.weather and self.weather.hours), "own_prices": bool(self.own_prices and not self.ov.role("price")),
                "own_solar": getattr(self.ov, "sun_source", None) == "own", "sun_source": getattr(self.ov, "sun_source", None), "house_model": self.house_model.model is not None,
                "house_error": self.house_model.error, "house_samples": self.house_model.samples, "ml": mlcheck.info()}

    async def run_async(self) -> dict[str, Any] | None:
        """run() in a thread (#216): the plan takes seconds on a small machine, and the app answers the panel, the
        companion and the controls meanwhile. One at a time; a Home Assistant entity added while it read is tried again."""
        lock = self.__dict__.setdefault("_run_lock", asyncio.Lock())
        async with lock:
            for n in range(2):
                try:
                    return await asyncio.to_thread(self.run)
                except RuntimeError as err:  # "dictionary changed size during iteration": read while it changed
                    if n or "changed size" not in str(err):
                        raise
        return None

    def run_soon(self) -> None:
        """A new plan in the background (a setting just changed): the answer isn't held up by it. Several at once: the
        one waiting covers them all."""
        if self.__dict__.get("_run_waiting"):
            return
        self._run_waiting = True

        async def go() -> None:
            lock = self.__dict__.setdefault("_run_lock", asyncio.Lock())
            async with lock:
                self._run_waiting = False
            try:
                await self.run_async()
            except Exception:  # noqa: BLE001 - the last plan stays; the next minute plans again
                _LOGGER.warning("Planning after a change failed", exc_info=True)
        self.__dict__.setdefault("_bg", set()).add(t := asyncio.get_running_loop().create_task(go()))
        t.add_done_callback(self._bg.discard)

    def run(self) -> dict[str, Any] | None:
        """Plan from now over the hours with prices."""
        from .timing import measure

        with measure("engine_run"):
            return self._run()

    def _run(self) -> dict[str, Any] | None:
        plan = self.ov.plan()
        tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
        now = datetime.now(tz)
        from . import storm as _storm

        self.storm = _storm.find(self.weather, now, self.ov.settings, self.ha.states, getattr(getattr(self.ov, "controller", None), "_ent_reg", None)) if self.ov.settings.get("storm") else None
        from . import skynet as _sky

        if self.ov.settings.get("storm") and not self.storm:  # grid failing at houses nearby: kept full as for a storm
            self.storm = _sky.storm(self.sky.outage(self.home()), now)
        start = now.replace(minute=0, second=0, microsecond=0)
        self.notes = []  # short lines under "Right now" when something automatic changes the plan
        offgrid = bool(self.ov.settings.get("offgrid"))
        if offgrid:
            for h in plan["hours"]:
                h.setdefault("price", 0.0)  # no grid, no prices: the battery and the generator are all there is
        rows = [h for h in plan["hours"] if "price" in h and datetime.fromisoformat(h["t"]) >= start]
        if not rows:
            self.result = None  # no prices: the last plan isn't kept - the battery isn't left in its old orders
            self.now_slot = {}  # nor its prices in the hours' history
            return None
        times = [datetime.fromisoformat(h["t"]) for h in rows]
        from .blend import Mixer

        w = self.weather if self.weather and self.weather.hours else None
        simple = house_forecast(self.profile, times) if self.profile else [h.get("house", 0.6) - h.get("extra", 0.0) for h in rows]
        ml = self.house_model.predict(times, w) or [None] * len(times)
        hw = self.mixer.share("house")
        own = [Mixer.mix(s, m, hw) for s, m in zip(simple, ml)]  # the home's own forecast
        common = self._common_house(times)
        from . import sharedmodel as _sm

        wc = min(self.mixer.common_share("house"), _sm.ALPHA)  # the shared model: a small move, earned here
        house = [Mixer.toward(o, c, wc) for o, c in zip(own, common)]
        st = self.ov.settings
        sell = self.sell_fixed()  # what exported power earns, less the sell fee
        sells = self.sell_prices()  # a changing feed-in price, when one is chosen
        # What it has learned: the sun forecast's usual error (cloudy/clear) and a margin on the house in the dear hours.
        L = self.learning
        clouds = [((self.weather.at(t) or {}).get("cloud") if self.weather else None) for t in times]
        dear = sorted(r["price"] for r in rows)[int(len(rows) * 0.75)] if len(rows) > 3 else None
        # The panels' own shape over the day (sunshape.py) - not on top of the own forecast, which learns it per hour itself.
        bend = getattr(self.ov, "sun_source", None) != "own"
        sun_simple = [L.sun(r.get("sun", 0.0), clouds[i], times[i].hour if bend else None) for i, r in enumerate(rows)]
        sun_ml = self.solar_model.predict(times, w) if w else {}
        sw = self.mixer.share("sun")
        sun = [Mixer.mix(s, sun_ml.get(t), sw) for s, t in zip(sun_simple, times)]
        # The sky network (skynet.py): this hour's own forecast is what the house compares its sun with; the next
        # hours are pulled towards what the houses upwind see now.
        self.sun_now = (times[0], sun[0]) if times else None
        sun = _sky.adjust(self.sky.fresh(), self.home(), times, sun, now, self.weather)
        end_f, margin = L.plan_settings()
        # Guessed prices (tomorrow's, before the market publishes them) only look ahead: never dearer than the dearest
        # known one - so a guess alone never keeps the battery from covering this evening.
        plan_prices = known_first(rows)
        hours = [Hour(t, plan_prices[i], self.sell_at(sells, t, sell), house[i] + (margin if dear is not None and r["price"] >= dear else 0.0), sun[i])
                 for i, (t, r) in enumerate(zip(times, rows))]
        # A deal that pays for no import in some hours, and more for export then (GloBird's ZEROHERO, #208)
        from . import zerohero as _zh

        _zh.apply(hours, _zh.deal(self), self.tz)
        # how far the real prices go (not the guessed ones): a car to be ready on a later day waits for them (#152)
        self.known_until = max((h.start + timedelta(hours=h.length) for h, r in zip(hours, rows) if not r.get("est")), default=None)
        L.expect([{"t": times[0].isoformat(), "house": house[0], "sun": hours[0].sun, "price": rows[0]["price"], "sell": hours[0].sell, "cloud": clouds[0],
                   "house_s": simple[0], "house_m": ml[0], "house_c": common[0], "house_l": own[0],
                   "house_cb": Mixer.toward(own[0], common[0], _sm.ALPHA) if common[0] is not None else None,
                   "sun_s": sun_simple[0], "sun_m": sun_ml.get(times[0]),
                   "sun_raw": rows[0].get("sun")}])
        # An unsure forecast (Solcast's poor day far below the expected): the plan counts on a little less sun, so a
        # cloudier day than foreseen doesn't leave the battery short. A sure one (a clear sky) changes nothing.
        # After the learning above, which keeps comparing with the forecast itself.
        # Without Solcast's poor day: the forecast's own poor days, learned (learning.sun_low).
        own_low = L.sun_low() if hasattr(L, "sun_low") else None
        for i, h in enumerate(hours):
            raw, low = rows[i].get("sun"), rows[i].get("sun10")
            if low is None and own_low is not None and raw:
                low = raw * own_low
            h.sun = doubt_sun(h.sun, raw, low)
        # Away (away.py - the "Away" button): the house only uses what runs by itself in those hours.
        from . import away as _away

        try:
            if _away.remember(L.state, self.ov.settings, now):
                L.save()  # (a day away isn't learned from - kept even if Home Assistant restarts before the review, #438)
        except Exception:  # noqa: BLE001 - never stops the plan
            _LOGGER.debug("away day not remembered", exc_info=True)
        if (spans := _away.spans(self.ov.settings, now)) and (base := _away.standby(house)) is not None:
            hit = False
            for i, h in enumerate(hours):
                end = hours[i + 1].start if i + 1 < len(hours) else h.start + timedelta(hours=h.length)
                if _away.in_spans(spans, h.start, end):
                    h.house = min(h.house, base)
                    hit = True
            if hit:
                self.notes.append("away")
        # Extra use the house meter leaves out (a heat pump on its own meter): its own forecast on top - after
        # "away", since a heat pump runs with nobody home. Not in what the house forecast is learned against.
        from . import extraload as _extra

        extra = _extra.total(self.ha.states, self.ov.role_all("extra_load"), times, now)
        for h in hours:
            h.house += extra.get(h.start, 0.0)
        # A run Home Assistant starts by itself (energy_pilot.planned_run, #228): its power on top, so the battery and
        # the car plan around it (and the main fuse) - Energy Pilot starts nothing.
        from . import plannedrun as _pr

        runs = _pr.per_slot(self.ov.settings.get("planned_runs"), [(h.start, h.length) for h in hours], now)
        for h in hours:
            h.house += runs.get(h.start, 0.0)
        if self.batt_learn.cold_share(self.battery_temp()) < 0.95:
            self.notes.append("cold")
        # Prices per quarter (or half) hour where the market has them: plan in those slots, so the battery and
        # the car use the cheapest quarters inside an hour too. House and sun are spread evenly over the hour.
        hours = split_slots(hours, getattr(self.ov, "fine_prices", None) or {}, now, sells)
        # Octopus Power Down sessions (UK): the reward per kWh saved on top of the slots they cover (powerdown.py).
        from . import powerdown as _pd

        # The real prices of the slot now, before a session's reward or free power is added for the plan: what is
        # kept in the hours' history ("what if", the deal comparison) is what power cost, not the plan's bonus
        base_now = (hours[0].price, hours[0].sell) if hours else (None, None)
        if _pd.apply(hours, now, self.ha.states):
            self.notes.append("power_down")
        if (fr := _pd.apply_free(hours, now, self.ha.states, getattr(self.ov, "settings", None))):
            own = _pd.own_free(getattr(self.ov, "settings", None), now.tzinfo, now)
            self.notes.append("free_own" if any(o in fr for o in own) else "power_up")
        # Axle Energy grid events (UK): paid export - the battery is full for it; Axle runs it meanwhile (axle.py).
        from . import axle as _axle

        if (ev := _axle.apply(hours, now, self.ha.states)):
            self.notes.append("axle_import" if ev["kind"] == "import" else "axle")
        try:  # the day-ahead forecast as the plan uses it, once a day (forecastlog.py)
            if (fl := getattr(self, "forecast_log", None)) is not None:
                fl.see(now, hours, {t.replace(minute=0, second=0, microsecond=0): r for t, r in zip(times, rows)}, self.known_until)
        except Exception:  # noqa: BLE001 - only a log
            _LOGGER.debug("Forecast log failed", exc_info=True)
        slot_min = round(hours[0].length * 60) if hours else 60
        self.now_slot = {"price": hours[0].price, "sell": hours[0].sell, "sun_f": hours[0].sun, "house_f": hours[0].house,
                         "base_price": base_now[0], "base_sell": base_now[1]} if hours else {}
        f = self.ov.flow()
        result: dict[str, Any] = {"at": now.isoformat(), "house": [{"t": t.isoformat(), "kwh": k} for t, k in zip(times, house)],
                                  "extra": [{"t": t.isoformat(), "kwh": extra[t]} for t in times if t in extra],
                                  "style": st.get("style") or "cheapest"}
        car_plan = self._car(hours, now, f, skip=set()) if (st.get("style") == "car_first") else None
        car_hours = hours
        evcc = self._evcc()
        _ctl = getattr(self.ov, "controller", None)
        evcc_ours = bool(evcc and _ctl and _ctl.mode("car") == "control")

        def _evcc_load(plan: dict[str, Any] | None, need: float) -> dict[datetime, float]:
            return self._evcc_car_load(hours, plan, need, f, now, evcc)

        if car_plan:
            from dataclasses import replace as _rep

            charger = car_kw(self)
            # the car gets the sun first: what's left goes to the battery - in the battery's own copy of the hours, so
            # the other chargers and the appliances (which add the car themselves) don't count it twice
            if evcc_ours:
                got = _evcc_load(car_plan, car_plan["need"])
                car_hours = [_rep(h, house=h.house + got.get(h.start, 0.0)) for h in hours]
            else:
                car_hours = [_rep(h, house=h.house + charger * h.length) if h.start in car_plan["set"] else h for h in hours]
        if offgrid:
            result["generator"] = self._generator(now, f, [(t, house[i] + extra.get(t, 0.0), sun[i]) for i, t in enumerate(times)])
        if f["soc"] is not None and not offgrid:
            from dataclasses import replace

            b = self.settings()
            # The car's charging counts in the battery plan (planned, or charging by itself now): the plan weighs
            # whether the battery helps the car - only what the house won't need before the sun or cheap power fills
            # it again, and only when it beats the wear - or the car takes the grid. ("Car first" has it in already.)
            bh = car_hours
            if not car_plan:
                pre = self._car(hours, now, f, set()) if f.get("plug") else None
                need = pre["need"] if pre else self.habits.need(float(st.get("ev_need_kwh") or 20))
                # A car in shadow is charged by something else (Monta, the car's own app): the slots Energy Pilot
                # would pick won't happen, so only what it draws now counts - the live guard handles the rest.
                ctl = getattr(self.ov, "controller", None)
                # (a car left to Intelligent Octopus Go isn't ours either: only what it draws now, and Octopus' slots)
                ours = bool(ctl and ctl.mode("car") == "control") and not self.supplier_car()
                if ours and evcc and pre:
                    load = _evcc_load(pre, need)  # evcc follows the sun itself: its share of the surplus, by its settings
                else:
                    load = car_load(hours, ((pre or {}).get("set") or set()) if ours else set(), car_kw(self),
                                    float(f.get("ev") or 0.0), need, now)
                if ours and st.get("ev_mode") == "solar" and not (self.ov.ev() or {}).get("manual"):
                    # "Sun only": the car takes the surplus and nothing more - the battery plan never sees it buy (#268)
                    by = {h.start: h for h in hours}
                    load = {t: min(v, max(0.0, by[t].sun - by[t].house)) for t, v in load.items() if t in by}
                if not ours and (win := supplier_windows(self.ha.states)):
                    # The supplier's own planned charging (Octopus Intelligent): in the plan before it starts, so the
                    # battery isn't planned to cover the house - and then the car - through it.
                    for k, v in window_load(hours, win, car_kw(self)).items():
                        load[k] = max(load.get(k, 0.0), v)
                if load:
                    bh = [replace(h, house=h.house + load.get(h.start, 0.0)) for h in hours]
            ctl_ = getattr(self.ov, "controller", None)
            if st.get("car_not_battery") and bh is not hours and ctl_ is not None and getattr(ctl_, "can_cap_house", lambda: False)():
                # The owner's choice (#145), on a battery that can be limited to the house (#259): it doesn't feed the
                # car, but still covers the house - the car's charging is bought apart, outside the battery's plan
                bh = [replace(c, house=h.house) for h, c in zip(hours, bh)]
            elif st.get("car_not_battery") and bh is not hours:
                # The owner's choice (#145): the battery doesn't discharge while the car charges - it takes the grid
                b = replace(b, no_discharge=frozenset(h.start for h, c in zip(hours, bh) if c.house > h.house + 0.05))
            if st.get("battery_no_export_cheap"):
                b = replace(b, no_export=cheap_slots(hours))  # no selling while power is cheap - only charging
            if (b.peak_price or b.peak_tiers) and st.get("power_tariff_night"):
                from .powertariff import share as _pt_share

                night = {h.start: _pt_share(st, h.start) for h in hours}
                if (lows := {t for t, v in night.items() if v < 1}):
                    b = replace(b, peak_night=frozenset(lows), peak_share=min(night[t] for t in lows))
            if (b.peak_price or b.peak_tiers) and st.get("power_tariff_hours"):
                from .powertariff import counts

                b = replace(b, peak_free=frozenset(h.start for h in hours if not counts(st, h.start)))
                if st.get("power_tariff_cover"):  # the user's choice: the battery covers the house in the high-tariff hours
                    b = replace(b, cover=frozenset(h.start for h in hours if counts(st, h.start)))
            # Octopus Intelligent's cheap daytime slots for the car (a UK user, Intelligent Go): only cheap if the car really charges then -
            # the supplier often drops the slot. For the battery they count at the day's own price, unless the car is
            # taking power in the slot now.
            car_w = supplier_car_w(self.ha.states, f, now)  # (no meter for the car: Octopus' own sensor, #345)
            if win_all := supplier_windows(self.ha.states):
                self.see_dispatch(now, car_w)
                seen = self.__dict__.setdefault("_iog_charged", set())
                bh = dispatch_peak(bh, win_all, now, car_w, self.tz, seen)
            if (iog := iog_cheap_now(self.ha.states, now, car_w, settings=self.ov.settings, grid_w=f.get("grid"))) is not None:
                # the car charging in Octopus' slot now: the slot now is cheap for the whole house, the sensor's peak
                # price or not (#204)
                bh = [replace(h, price=min(h.price, iog)) if h.start <= now < h.start + timedelta(hours=h.length) else h for h in bh]
            # The learned factor may lower the end value, never lift it above filling it again: then buying only
            # to keep the kWh until the plan's end looked worth it (#223 reports: 6 kWh bought at 0.29, held all day)
            ep = end_price(bh, b)
            # ... and a kWh kept for after the plan is a "maybe": worth a little less than one used now - on flat
            # prices (Italy, 0.18-0.24) a full battery was held all evening, the house buying at the day's top price,
            # because keeping it came out the same as using it (#319)
            end_value = min(ep * end_f, ep if b.grid_charge else ep * end_f, use_value(bh, b)) * END_KEEP
            try:  # a small reserve at the end of each dear period, for a surprise late in it (#260)
                err = (self.mixer.info("house") or {}).get("simple")
                if (m := peak_margin(bh, b, f.get("soc"), err, now)):
                    b = replace(b, at=tuple(b.at) + m)
            except Exception:  # noqa: BLE001 - only a reserve: the plan as before
                pass
            if b.peak_kw is not None and (pr := peak_reserve(self.ov.settings)) and pr > b.min_soc:
                # A reserve kept for the peaks (#275): the plan never uses the battery below it - only the live peak
                # guard does (control._peak_guard runs the battery as normal, down to its own minimum)
                b = replace(b, min_soc=pr)
            p = plan_battery(bh, f["soc"], b, end_value=end_value)
            # A daily cap on paid feed-in (15 kWh a day, say): what is sold past it earns nothing - the best-paid
            # slots keep the pay, the plan is made again without pay in the rest.
            cap = (self.tou_plan() or {}).get("sell_cap_kwh")
            for _ in range(3):
                over = over_cap(bh, p, float(cap)) if cap else []
                if not over:
                    break
                gone = {h.start for h in over}
                for h in {id(x): x for x in bh + hours}.values():
                    if h.start in gone:
                        h.sell = 0.0
                p = plan_battery(bh, f["soc"], b, end_value=end_value)
            # The target: where the current action leads (not just the end of this quarter).
            run = 0
            while run + 1 < len(p.steps) and p.steps[run + 1].action == p.steps[0].action:
                run += 1
            by_start = {h.start: h for h in bh}
            result["battery"] = {
                # (with the sun and the house the plan counts on in that slot - the forecasts after its own corrections,
                # which the detailed plan shows beside the grid, so its columns add up)
                "steps": [{"t": s.start.isoformat(), "action": s.action, "soc": lv, "grid": g, "worth": s.worth,
                           "price": round(by_start[s.start].price, 4) if s.start in by_start else None,
                           **({"sun": round(sh.sun, 3), "house": round(sh.house, 3)} if (sh := by_start.get(s.start)) is not None else {})}
                          for s, (lv, g) in zip(p.steps, carried_out(p, bh, f["soc"], b))],
                "slot_min": slot_min,
                "now": ACTION_KIND[p.steps[0].action] if p.steps else "hold", "target": p.steps[run].soc_end if p.steps else None,
                "cost": p.cost, "cost_without": p.cost_without, "capacity": b.capacity_kwh, "wear": b.wear, "eff": b.efficiency,
                # What the battery holds more (or less) at the end counts at what it is worth then: a full battery
                # emptied over flat prices isn't a saving, power bought cheap for tomorrow isn't a loss (as the day's
                # review already counts it, learning.py)
                "saving": round(p.saving + ((p.steps[-1].soc_end if p.steps else f["soc"]) - f["soc"]) / 100 * b.capacity_kwh
                                * (end_value or 0.0), 2),
            }
            if result["battery"]["steps"]:  # what it does now, as shown: a hold that buys nothing runs normally (#97)
                result["battery"]["now"] = ACTION_KIND[shown_action(result["battery"]["steps"][0], getattr(self.ov, "sell_sun", lambda: False)()) or "hold"]
            # The planned battery level at the end of this hour - set beside what really happened the next morning.
            end_h = times[0] + timedelta(hours=1)
            if inside := [st for st in p.steps if st.start < end_h]:
                L.expect([{"t": times[0].isoformat(), "soc_plan": inside[-1].soc_end}])
        try:
            from . import checks

            self.checks = checks.run(self, bh if f["soc"] is not None and not offgrid else hours, self.settings(), p if f["soc"] is not None and not offgrid else None,
                                     end_value if f["soc"] is not None and not offgrid else 0.0)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Self-check failed", exc_info=True)
        if car_plan is None:
            skip = set()
            if st.get("style") == "battery_first" and result.get("battery"):
                skip = {datetime.fromisoformat(x["t"]) for x in result["battery"]["steps"] if x["action"] == "charge_sun"}
            car_plan = self._car(hours, now, f, skip)
        if car_plan:
            result["car"] = {"hours": car_plan["hours"], "need_kwh": car_plan["need"], "slot_min": slot_min,
                             **self._evcc_now(hours, car_plan, evcc, f.get("soc"), now),
                             **{k: car_plan[k] for k in ("short_kwh", "ready", "waits") if k in car_plan}}
        result["cars"] = self._more_cars(hours, now, f, car_plan, slot_min)
        try:
            result["things"] = self._things(hours, now, result, car_plan)
        except Exception:  # noqa: BLE001 - the small things must never stop the plan
            _LOGGER.debug("Things plan failed", exc_info=True)
        try:
            self._ghost_plans(hours, now, f, slot_min)
        except Exception:  # noqa: BLE001 - a comparison must never stop the plan
            _LOGGER.debug("Shadow car plan failed", exc_info=True)
        self.result = result
        self._compare()
        return result

    def _things(self, hours: list[Hour], now: datetime, result: dict[str, Any], car_plan: dict[str, Any] | None) -> list[dict[str, Any]]:
        """The small things, after the battery and the cars: only the sun the plan would sell, and the fuse with the cars."""
        st = self.ov.settings
        if not st.get("things"):
            return []
        steps = {datetime.fromisoformat(x["t"]): x for x in ((result.get("battery") or {}).get("steps") or [])}
        load: dict[datetime, float] = {}
        first: dict[datetime, float] = {}  # the first car: already in the battery plan's grid (car_load, car first)
        ctl = getattr(self.ov, "controller", None)
        in_plan = st.get("style") == "car_first" or bool(ctl and ctl.mode("car") == "control")
        if car_plan:
            for t in car_plan.get("set") or []:
                load[t] = load.get(t, 0.0) + car_kw(self)
                if in_plan:
                    first[t] = first.get(t, 0.0) + car_kw(self)
        from . import chargers

        for i, (c, p) in enumerate(zip(chargers.extras(st), result.get("cars") or [])):
            for x in p.get("hours") or []:
                t = datetime.fromisoformat(x)
                load[t] = load.get(t, 0.0) + extra_kw(self, c, f"car{i + 2}")
        left = {}
        for h in hours:
            s = steps.get(h.start)
            if s and s.get("grid") is not None:
                spare = -float(s["grid"]) - (load.get(h.start, 0.0) - first.get(h.start, 0.0)) * h.length  # what the plan would sell
            else:
                spare = h.sun - h.house - load.get(h.start, 0.0) * h.length
            left[h.start] = max(0.0, spare)
        limit = float(st["import_limit_kw"]) if st.get("import_limit_kw") else None
        self.things.aw = self.things.from_appliance_watch(self.ha.states)  # a machine Appliance Watch knows: its real programme
        # a battery heater warms the battery before it charges: the slots it is planned to charge in, and how cold it is
        charges = {datetime.fromisoformat(x["t"]) for x in ((result.get("battery") or {}).get("steps") or [])
                   if x.get("action") in ("charge_grid", "charge_sun")}
        self.things.batt_temp = self.battery_temps()
        return self.things.plan(st, hours, now, left, load, limit, charges)

    def supplier_car(self) -> bool:
        """The car is its supplier's (Intelligent Octopus Go, not taken back on purpose - control.blocked): Octopus and
        the charger pick its slots, so Energy Pilot makes no car plan of its own - one would hold the battery through
        hours the car never charges in (#200: held all evening at the peak price after the car had finished)."""
        ctl = getattr(self.ov, "controller", None)
        try:
            return bool(ctl is not None and ctl.blocked("car") == "supplier_car")
        except Exception:  # noqa: BLE001 - unknown: as before
            return False

    def _car(self, hours: list[Hour], now: datetime, f: dict[str, Any], skip: set) -> dict[str, Any] | None:
        ev, st = self.ov.ev(), self.ov.settings
        if ev is None or not f.get("plug") or self.supplier_car():
            return None
        if ev.get("paused") and not ev.get("manual"):
            return None  # stopped by hand until it is unplugged (#241)
        # What the user set wins; otherwise the car's learned habits (when it leaves, how much it takes).
        cap = float(ev.get("cap")) if (self.ov.role("ev_cap") or ev.get("car")) and ev.get("cap") else self.habits.need(float(ev.get("cap") or st.get("ev_need_kwh") or 20))
        need = cap - float(ev.get("session_kwh") or 0)
        if (left := _full_left(self, "car", None, ev.get("session_kwh"))) is not None:
            need = left  # "Full" (carfull.py): what this car usually takes to get full, nothing once it is
        if ev.get("soc") is not None:
            # The car says how full it is: what's missing up to the target (100 % before a long trip).
            from . import evsoc

            need = evsoc.need_kwh(ev["soc"], ev["target"], ev["car_kwh"], car_kw(self))
        ready = None
        if (hm := ready_time(ev.get("ready"), now)) is not None:
            ready = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
            if ready <= now:
                ready += timedelta(days=1)
        learned = False
        if ready is None:
            for ahead in (0, 1):
                day = now + timedelta(days=ahead)
                if (lv := self.habits.leave(day.weekday())) is not None:
                    cand = day.replace(hour=lv[0], minute=lv[1], second=0, microsecond=0)
                    if cand > now:
                        ready, learned = cand, True
                        break
        wait = False
        if day := ready_day(ev.get("ready_day"), now):
            # Ready on a later day (#152 - the car isn't used every day): at its time that day (07:00 when none is
            # set). Until that day's prices are out, only the sun charges it - then the cheapest hours up to it. No
            # guessed prices: a guess four days ahead could be worse than charging tonight.
            hm = ready_time(ev.get("ready"), now) or (7, 0)
            ready = datetime.combine(day, datetime.min.time(), now.tzinfo).replace(hour=hm[0], minute=hm[1])
            known = getattr(self, "known_until", None) or max((h.start + timedelta(hours=h.length) for h in hours), default=None)
            wait = known is None or known < ready
            if ev.get("soc") is not None and float(ev["soc"]) < CAR_WAIT_MIN:
                wait = False  # nearly empty: it doesn't wait - charged in the cheapest known hours as on any day
        if quiet := self.quiet_hours("car"):
            skip = skip | {h.start for h in hours if h.start.hour in quiet}
        kw = car_kw(self)
        # A margin before a ready time (#395: planned to the minute, the car started a little late and was short at
        # 08:00): about an hour more planned - the cheapest one there is. The charge still stops when the car is full.
        need_p = need + min(CAR_MARGIN_H * kw, max(CAR_MARGIN_SHARE * need, 0.5 * kw)) if ready is not None and need > 0 and not ev.get("manual") else need
        pins = car_pins(st, "car")
        kw_of = None
        if (evcc := self._evcc_ours()) is not None:
            from . import evccsun

            kw_of = lambda h: evccsun.slot_kw(h, evcc, kw)  # noqa: E731 - evcc on "smart" takes its share of the sun
        elif st.get("ev_mode") == "solar" and not ev.get("manual"):
            kw_of = lambda h: sun_car_kw(h, kw)  # noqa: E731 - "Sun only": the surplus, never bought (#268)
        # A car charged by its own timer (cartimer.py): one unbroken window, the only kind its timer can take
        one_run = bool(getattr(getattr(self.ov, "controller", None), "car_timer", None))
        chosen = None
        if pt := self.power_tariff():
            # Power tariff: charge beside the peaks when that still gets the car full - else as usual.
            from .powertariff import counts

            over = {h.start for h in hours if h.house / h.length + kw > pt["limit_kw"] and counts(st, h.start)}
            chosen = plan_car(hours, max(0.0, need_p), kw, ready, now, solar_only=st.get("ev_mode") == "solar", skip=skip | over, pins=pins,
                              kw_of=kw_of, one_run=one_run)
            until = ready or now + timedelta(hours=24)
            fits = sum((kw_of(h) if kw_of else kw) * max(0.0, (min(h.start + timedelta(hours=h.length), until) - max(h.start, now)).total_seconds() / 3600)
                       for h in hours if h.start in set(chosen))  # what really fits (a slot half gone gives half)
            if fits < max(0.0, need) - 0.5:
                chosen = None
        if chosen is None:
            chosen = plan_car(hours, max(0.0, need_p), kw, ready, now, solar_only=wait or st.get("ev_mode") == "solar", skip=skip,
                              pins=pins, kw_of=kw_of, one_run=one_run)
            if learned and not wait and not ev.get("ready_day"):
                # A leaving time Energy Pilot only learned (#186: "Saturdays about 16:20") is a guess, not a promise: it
                # may pick hours before it, but never dearer ones than the car would get without it. Only a time the
                # user sets can make it charge in peak hours.
                free = plan_car(hours, max(0.0, need_p), kw, None, now, solar_only=st.get("ev_mode") == "solar", skip=skip,
                                pins=pins, kw_of=kw_of, one_run=one_run)
                price = {h.start: h.price for h in hours}
                top = max((price[t] for t in free), default=None)
                if top is not None and any(price[t] > top + 1e-6 for t in set(chosen) - set(free)):
                    chosen, ready = free, None
        if wait:
            return {"hours": [t.isoformat() for t in chosen], "set": set(chosen), "need": round(max(0.0, need), 1),
                    "until": ready, "ready": ready.isoformat(), "waits": True}
        return {"hours": [t.isoformat() for t in chosen], "set": set(chosen), "need": round(max(0.0, need), 1),
                "until": ready or now + timedelta(hours=24),
                **shortfall(hours, chosen, kw, need, None if ev.get("manual") else ready, now, kw_of=kw_of)}

    def _ghost_plans(self, hours: list[Hour], now: datetime, f: dict[str, Any], slot_min: int) -> None:
        """A charger in shadow, just plugged in: the charge Energy Pilot would make, kept for comparison."""
        from . import chargers

        ctl = getattr(self.ov, "controller", None)
        st = self.ov.settings
        quiet = self.quiet_hours("car")
        prices = {h.start: h.price for h in hours}
        parts = [("car", None)] + [(f"car{i + 2}", c) for i, c in enumerate(chargers.live(st))]
        extra_now = (f.get("cars") or [])
        for part, c in parts:
            if ctl and ctl.mode(part) == "control":
                continue
            # The comparison is made once, when the car is plugged in - but made again when the charger's power
            # changes meanwhile (set to 3.7 kW after plugging in, it kept the 7.4 kW one: #274)
            g = self.ghosts.part(part)
            kw_now = car_kw(self) if c is None else extra_kw(self, c, part)
            if g.get("plug") and (g.get("plan") or {}).get("kw") not in (None, kw_now):
                g["plan"] = None
            if not self.ghosts.wants_plan(part):
                continue
            if c is None:
                ev = self.ov.ev() or {}
                kw = car_kw(self)
                need = self.ghosts.need(part, self.habits.need(float(st.get("ev_need_kwh") or 20)))
                if (left := _full_left(self, "car", None, 0.0)) is not None:
                    need = left  # the comparison is made once, at plug-in: a whole full charge
                if ev.get("soc") is not None and ev.get("car_kwh"):
                    from . import evsoc

                    need = evsoc.need_kwh(ev["soc"], ev["target"], ev["car_kwh"], car_kw(self))
                ready = None
                if (hm := ready_time(ev.get("ready"), now)) is not None:
                    ready = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
                    ready += timedelta(days=1) if ready <= now else timedelta(0)
                mode = st.get("ev_mode")
            else:
                kw = extra_kw(self, c, part)
                need = self.ghosts.need(part, chargers.at_most(c))
                if (left := _full_left(self, part, c, 0.0)) is not None:
                    need = left  # "Full": a whole full charge, as at plug-in
                now_c = extra_now[int(part[3:]) - 2] if len(extra_now) > int(part[3:]) - 2 else {}
                if now_c.get("soc") is not None:
                    need = chargers.need(c, now_c, kw=kw)
                ready, mode = chargers.ready_at(c, now), c.get("mode")
            skip = {h.start for h in hours if h.start.hour in quiet}
            if st.get("chargers_one"):  # one charger at a time (#150): not the slots another charger's comparison has
                # - only a faster charger's: the cheapest quarters go where they move the most kWh, the slower car
                # around it, whichever was plugged in first (#274: the 3.7 kW Leaf sat in the middle of the 11 kW car)
                skip |= {datetime.fromisoformat(t) for p, g in self.ghosts.s.items() if p != part
                         and float((g.get("plan") or {}).get("kw") or 0) >= kw
                         for t in ((g.get("plan") or {}).get("hours") or [])}
            chosen = plan_car(hours, max(0.0, need), kw, ready, now, solar_only=mode == "solar", skip=skip)
            self.ghosts.set_plan(part, chosen, max(0.0, need), prices, kw, slot_min / 60)
            if st.get("chargers_one") and chosen:
                # A slower car planned before this one, in the same quarters: planned again around it next round
                mine = {t.isoformat() for t in chosen}
                for p2, g in self.ghosts.s.items():
                    pl = g.get("plan") or {}
                    if p2 != part and g.get("plug") and float(pl.get("kw") or 0) < kw and mine & set(pl.get("hours") or []):
                        g["plan"] = None

    def _more_cars(self, hours: list[Hour], now: datetime, f: dict[str, Any], car_plan: dict[str, Any] | None,
                   slot_min: int) -> list[dict[str, Any]] | None:
        """The other chargers: each car planned on its own - the cars before it and the main fuse taken into account."""
        from . import chargers

        more = chargers.live(self.ov.settings)
        if not more:
            return None
        st = self.ov.settings
        limit = float(st["import_limit_kw"]) if st.get("import_limit_kw") else None
        load = {h.start: 0.0 for h in hours}  # what the cars already planned draw in each slot (kW)
        if car_plan:
            for t in car_plan["set"]:
                load[t] = load.get(t, 0.0) + car_kw(self)
        quiet = self.quiet_hours("car")
        cars = list(zip(more, f.get("cars") or [{}] * len(more)))
        out: list[dict[str, Any] | None] = [None] * len(cars)

        def wants(c: dict[str, Any], now_c: dict[str, Any]) -> tuple[float, float, datetime | None]:
            part = f"car{more.index(c) + 2}"
            kw = extra_kw(self, c, part)
            left = _full_left(self, part, c, now_c.get("session_kwh"))
            need = chargers.need(c, now_c, left, kw)
            if c.get("now"):
                return kw, need, now + timedelta(hours=need / kw + 0.25)  # charge now: straight away, whatever the price
            return kw, need, chargers.ready_at(c, now)

        def order(i: int) -> tuple:
            """Who gets the fuse's headroom first: a car with hours the user pinned to charge (those are used
            whatever comes), then cars that must be ready by a time - the one with least time to spare first - then
            the rest as listed."""
            c, now_c = cars[i]
            if not now_c.get("plug"):
                return (3, 0.0, i)
            pinned = any(v == "charge" for v in car_pins(st, f"car{i + 2}").values())
            kw, need, ready = wants(c, now_c)
            if pinned:
                return (0, 0.0, i)
            if not ready:
                return (2, 0.0, i)
            return (1, (ready - now).total_seconds() / 3600 - need / kw, i)

        for i in sorted(range(len(cars)), key=order):
            c, now_c = cars[i]
            kw = extra_kw(self, c, f"car{i + 2}")
            entry = {"name": c.get("name") or "", "plug": bool(now_c.get("plug")), "hours": [], "need_kwh": 0.0, "slot_min": slot_min}
            out[i] = entry
            if now_c.get("plug"):
                kw, need, ready = wants(c, now_c)
                skip = {h.start for h in hours if h.start.hour in quiet}
                if st.get("chargers_one"):  # one charger at a time (#150): never a slot a charger before it has
                    skip |= {t for t, kw_ in load.items() if kw_ > 0}
                if limit is not None:  # never more than the main fuse: house + the other cars + this one
                    skip |= {h.start for h in hours if h.house / h.length + load.get(h.start, 0.0) + kw > limit + 1e-9}
                chosen = plan_car(hours, need, kw, ready, now, solar_only=c.get("mode") == "solar", skip=skip,
                                  pins=car_pins(st, f"car{i + 2}"))
                for t in chosen:
                    load[t] = load.get(t, 0.0) + kw
                entry.update(hours=[t.isoformat() for t in chosen], need_kwh=round(need, 1), **shortfall(hours, chosen, kw, need, None if c.get("now") else ready, now))
        return [e for e in out if e is not None]

    def _compare(self) -> None:
        """How often the engine agrees with the system that controls today (when there is one)."""
        mine = ((self.result or {}).get("battery") or {}).get("now")
        theirs = self.ov.other_decision("en")
        if mine and theirs and self.ov.role("battery_plan"):
            self.agree["checks"] += 1
            self.agree["same"] += int(mine == theirs["kind"])
