"""Power tariffs (Belgium's capacity tariff, Norway's and Sweden's "effektavgift"): part of the bill is the month's peak.

The peak is measured over a window (15 minutes in Belgium, an hour elsewhere) and is either the month's highest, or the
average of the highest on three different days (Norway, Sweden). Energy Pilot keeps the month's peaks itself; the plan
then pays a price for every kW above the peak so far, so the battery shaves the peaks and the car charges beside them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

# By country: window in minutes, peaks counted (on different days). The price per kW is the user's own.
PRESETS = {"BE": (15, 1), "NO": (60, 3), "SE": (60, 3)}
FLOOR_KW = 2.0  # early in the month the peak is low - never plan as if 1 kW were the limit
# Flanders' capacity tariff by Fluvius area (2026, per kW a year incl. 6 % VAT, digital meter, low voltage) - picked by
# the user with one tap; the minimum billed peak is 2.5 kW. Filled in from the areas' official tariff sheets.
# Sweden: grid companies with a demand charge for houses (2026, SEK per kW a month incl. VAT), checked against each
# company's own price page. Companies with a two-part demand charge (Karlstad, Borås, Falbygden, BTEA) are left out:
# their users type it in. Ellevio, Vattenfall and E.ON have none for households. "off": the price outside "months".
SE_UPDATED = "2026-12"
SE_COMPANIES: list[dict[str, Any]] = [
    {"name": "Göteborg Energi Nät", "price": 49, "peaks": 3, "months": [], "days": "all", "from": "00:00", "to": "00:00"},
    {"name": "Tekniska verken Linköping Nät", "price": 45, "off": 23, "peaks": 5, "months": [11, 12, 1, 2, 3], "days": "all", "from": "00:00", "to": "00:00"},
    {"name": "Tekniska verken Katrineholm Nät", "price": 66, "off": 34, "peaks": 5, "months": [11, 12, 1, 2, 3], "days": "all", "from": "00:00", "to": "00:00"},
    {"name": "Växjö Energi Elnät", "price": 90, "peaks": 3, "months": [11, 12, 1, 2, 3], "days": "weekdays", "from": "07:00", "to": "20:00"},
    {"name": "Dala Energi Elnät", "price": 105, "off": 35, "peaks": 3, "months": [11, 12, 1, 2, 3], "days": "weekdays", "from": "07:00", "to": "19:00"},
    {"name": "Falu Elnät", "price": 75, "peaks": 3, "months": [11, 12, 1, 2, 3], "days": "weekdays", "from": "07:00", "to": "19:00"},
    {"name": "Sollentuna Energi & Miljö", "price": 145, "off": 72.5, "peaks": 3, "months": [11, 12, 1, 2, 3], "days": "weekdays", "from": "07:00", "to": "19:00"},
    {"name": "Nacka Energi", "price": 56.52, "peaks": 3, "months": [], "days": "all", "from": "00:00", "to": "00:00"},
    {"name": "Skövde Energi Elnät", "price": 82.5, "peaks": 1, "months": [11, 12, 1, 2, 3], "days": "weekdays", "from": "06:00", "to": "22:00"},
    {"name": "Partille Energi Nät", "price": 33.5, "peaks": 3, "months": [], "days": "all", "from": "07:00", "to": "21:00"},
    {"name": "Sala-Heby Energi Elnät", "price": 135, "off": 56, "peaks": 3, "months": [11, 12, 1, 2, 3], "days": "weekdays", "from": "07:00", "to": "19:00"},
    {"name": "Malung-Sälens Elnät", "price": 130.63, "off": 38.5, "peaks": 5, "months": [11, 12, 1, 2, 3], "days": "all", "from": "07:00", "to": "19:00"},
]
AREAS: dict[str, dict[str, Any]] = {"BE": {"min_kw": 2.5, "year": 2026, "areas": {
    "Antwerpen": 52.37, "Halle-Vilvoorde": 59.41, "Imewo": 57.45, "Kempen": 59.58, "Limburg": 51.99,
    "Midden-Vlaanderen": 53.13, "West": 60.53, "Zenne-Dijle": 59.49}}}


def _eves(country: str, year: int) -> set:
    """Holiday eves that grid companies treat like a Sunday (#307): in Sweden julafton, nyårsafton and midsommarafton
    (the Friday between 19 and 25 June); Denmark's 24 and 31 December are among its holidays already."""
    from datetime import date

    if country in ("SE", "FI"):
        mid = next(date(year, 6, d) for d in range(19, 26) if date(year, 6, d).weekday() == 4)
        return {date(year, 12, 24), date(year, 12, 31), mid}
    return set()


def _holiday(d) -> bool:
    """A public holiday or a holiday eve in Home Assistant's country (computed offline: the holidays package, Denmark's
    own list). Unknown country: none."""
    from . import sources

    try:
        return (d.weekday() < 5 and sources.is_day_off(d)) or d in _eves(sources.COUNTRY, d.year)
    except Exception:  # noqa: BLE001
        return False


def counts(settings: dict[str, Any], when: datetime) -> bool:
    """Does this moment count toward the peak? Many Swedish grid companies count only high-tariff hours (weekdays
    07-20 in winter, say): nights, weekends and summer are free. Nothing set: every hour counts. With a summer price
    of its own (power_tariff_price_off), the months only choose the price - summer counts too, at that price."""
    w = settings.get("power_tariff_hours") or {}
    if not isinstance(w, dict) or not w:
        return True
    months = w.get("months") or []
    if months and when.month not in months and not settings.get("power_tariff_price_off"):
        return False
    if w.get("days") == "weekdays" and (when.weekday() >= 5 or _holiday(when.date())):
        return False  # weekdays are working days: public holidays and holiday eves are free too (#307)
    try:
        a = [int(x) for x in str(w.get("from") or "00:00").split(":")[:2]]
        b = [int(x) for x in str(w.get("to") or "00:00").split(":")[:2]]
    except ValueError:
        return True
    start, end, m = a[0] * 60 + a[1], b[0] * 60 + b[1], when.hour * 60 + when.minute
    if start == end:
        return True  # the whole day
    return start <= m < end if start < end else (m >= start or m < end)


# Finland, Helen Sähköverkko (#335): the bill is the month's third highest hour - any hours, the same day too - and a
# night hour (22-07) counts at 80 % of what was bought.
FI_HELEN = {"power_tariff_kind": "nth", "power_tariff_peaks": 3,
            "power_tariff_night": {"from": "22:00", "to": "07:00", "share": 0.8}}


def nth(settings: dict[str, Any]) -> bool:
    """The bill is the n-th highest hour of the month (Helen), not the average of the highest days."""
    return settings.get("power_tariff_kind") == "nth"


def share(settings: dict[str, Any], when: datetime) -> float:
    """How much of what is bought now counts toward the peak: 1, or the night's share (Helen: 80 % from 22 to 07)."""
    n = settings.get("power_tariff_night") or {}
    if not isinstance(n, dict) or not n:
        return 1.0
    try:
        s = float(n.get("share"))
        a = [int(x) for x in str(n.get("from") or "22:00").split(":")[:2]]
        b = [int(x) for x in str(n.get("to") or "07:00").split(":")[:2]]
    except (TypeError, ValueError):
        return 1.0
    if not 0 < s < 1:
        return 1.0
    start, end, m = a[0] * 60 + a[1], b[0] * 60 + b[1], when.hour * 60 + when.minute
    inside = start <= m < end if start < end else (m >= start or m < end)
    return s if inside and start != end else 1.0


def nth_level(vals: Any, n: int, guide: float = 0.0, floor: float = 0.0) -> float:
    """The n-th highest (Helen bills the third highest hour); hours not seen yet count at the guide."""
    v = sorted((max(float(x), floor) for x in vals), reverse=True)[:n]
    v += [max(guide, floor)] * (n - len(v))
    return v[n - 1] if n >= 1 else 0.0


def price_now(settings: dict[str, Any], price: float, when: datetime) -> float:
    """The price per kW this month: the summer price outside the months the main price is for (if there is one)."""
    w = settings.get("power_tariff_hours") or {}
    months = (w.get("months") or []) if isinstance(w, dict) else []
    try:
        off = float(settings.get("power_tariff_price_off") or 0)
    except (TypeError, ValueError):
        off = 0.0
    return off if months and off > 0 and when.month not in months else price


def kind(settings: dict[str, Any], country: str | None) -> tuple[int, int]:
    try:
        n = int(settings.get("power_tariff_peaks") or 0)
    except (TypeError, ValueError):
        n = 0
    if 1 < n <= 10:  # an own count (5 highest hours in Linköping, say)
        return 60, n
    k = settings.get("power_tariff_kind")
    if k == "15min":
        return 15, 1
    if k == "top3":
        return 60, 3
    if k == "hour":
        return 60, 1
    return PRESETS.get(str(country or "").upper(), (60, 1))


class MonthPeak:
    """The month's peaks (kW over the window), kept in the learning state so a restart keeps them."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self._slot: tuple[datetime, float, int] | None = None  # window start, sum of kW, samples

    def see(self, now: datetime, grid_w: float | None, window_min: int, counted: bool = True, weight: float = 1.0,
            by_hour: bool = False) -> None:
        """weight: the share of the power that counts now (Helen's nights: 0.8). by_hour: every hour kept, not only
        each day's highest (a bill on the month's n-th highest hour)."""
        if grid_w is None:
            return
        self.state.setdefault("month_peak", {})["by_hour"] = by_hour
        start = now.replace(minute=now.minute // window_min * window_min if window_min < 60 else 0, second=0, microsecond=0)
        kw = max(0.0, grid_w) / 1000 * weight
        if self._slot and self._slot[0] != start:
            s0, total, n = self._slot
            if n >= 3:
                self._record(s0, total / n)
            self._slot = None
        if not counted:
            return  # a free hour (night, weekend): what is bought now is no peak
        if self._slot is None:
            self._slot = (start, 0.0, 0)
        s0, total, n = self._slot
        self._slot = (s0, total + kw, n + 1)

    def _record(self, start: datetime, kw: float) -> None:
        m = self.state.setdefault("month_peak", {})
        month = start.strftime("%Y-%m")
        if m.get("month") != month:
            if m.get("month"):
                m["last_level"] = self.level()  # last month's, a guide for the first days of the new one
            m["month"], m["peaks"] = month, {}
        day = start.strftime("%d-%H" if m.get("by_hour") else "%d")
        peaks = m.setdefault("peaks", {})
        if kw > peaks.get(day, 0.0):
            peaks[day] = round(kw, 2)

    def level(self, count: int | None = None) -> float | None:
        """What the bill is based on so far: the highest, or the average of the highest days."""
        m = self.state.get("month_peak") or {}
        vals = sorted((m.get("peaks") or {}).values(), reverse=True)
        if not vals:
            return None
        n = count or m.get("count") or 1
        top = vals[:n]
        if m.get("by_hour"):
            return round(top[-1] if len(top) == n else 0.0, 2)  # the n-th highest hour - none yet while fewer are known
        return round(sum(top) / len(top), 2)

    def days(self) -> dict[str, float]:
        """This month's peak per day so far ({"05": 3.4, …})."""
        return dict((self.state.get("month_peak") or {}).get("peaks") or {})

    def month(self) -> str | None:
        return (self.state.get("month_peak") or {}).get("month")

    def guide(self, floor: float = FLOOR_KW) -> float:
        """What a day's peak is taken to be until enough days are known: a share of last month's, at least 2 kW -
        early in the month the first days aren't the ones the bill ends up on."""
        return round(max(float((self.state.get("month_peak") or {}).get("last_level") or 0.0) * 0.8, floor), 2)

    def threshold(self, count: int, floor: float = FLOOR_KW) -> float:
        """Above this a day starts costing: the lowest of the days the bill is based on (the third highest of three),
        days not known yet counted at the guide. One peak counted: the same as limit()."""
        if count <= 1:
            return self.limit(count, floor)
        self.state.setdefault("month_peak", {})["count"] = count
        vals = sorted(self.days().values(), reverse=True)[:count]
        vals += [self.guide(floor)] * (count - len(vals))  # (the guide only while fewer days are known)
        return round(vals[count - 1], 2)

    def limit(self, count: int, floor: float = FLOOR_KW, use_last: bool = True) -> float:
        """The peak the plan tries to stay under: this month's so far, at least a share of last month's and 2 kW."""
        m = self.state.setdefault("month_peak", {})
        m["count"] = count
        now = self.level(count) or 0.0
        # Last month's as a guide - not where each month is billed on its own floor (Flanders: every month's peak
        # goes into a year's average, so 5 kW after a 10 kW month still costs)
        last = float(m.get("last_level") or 0.0) * 0.8 if use_last else 0.0
        return round(max(now, last, floor), 2)  # (Flanders bills at least 2.5 kW: under it is free)


def top_n_avgs(known: dict[str, float], new: dict[str, float], n: int, guide: float, floor: float = 0.0) -> tuple[float, float]:
    """The bill's peak (the average of the n highest days) before and after the plan's days come on top of the ones
    known: each day counts once, at its highest, and at least the billed floor (Flanders: 2.5 kW). Days not known yet
    (early in the month) count at the guide - only while fewer than n are known."""
    def avg(days: dict[str, float]) -> float:
        vals = sorted((max(v, floor) for v in days.values()), reverse=True)[:n]
        vals += [max(guide, floor)] * (n - len(vals))
        return sum(vals) / n

    both = dict(known)
    for d, kw in new.items():
        both[d] = max(both.get(d, 0.0), kw)
    return avg(known), avg(both)


def top_n_rise(known: dict[str, float], new: dict[str, float], n: int, guide: float) -> float:
    old, now = top_n_avgs(known, new, n, guide)
    return max(0.0, now - old)


def tier_price(tiers: list | tuple, kw: float) -> float:
    """Norway's capacity steps: the month's fixed price for the step the peak falls in ([[from kW, to kW, price], …])."""
    for a, b, price in tiers:
        if a - 1e-9 <= kw < b:
            return float(price)
    return float(tiers[-1][2]) if tiers else 0.0


def tier_slope(tiers: list | tuple, kw: float) -> float:
    """What a kW more costs around this peak, for steering the plan: the next step's extra price over the way there."""
    for i, (a, b, price) in enumerate(tiers):
        if a - 1e-9 <= kw < b and i + 1 < len(tiers):
            return max(0.0, (float(tiers[i + 1][2]) - float(price)) / max(0.5, b - kw))
    return 0.0


def flanders(country: str | None, lat: Any, lon: Any) -> dict[str, Any] | None:
    """Flanders' areas, only for a house in Flanders: north of the language border, not in Brussels (Wallonia and
    Brussels have no capacity tariff for households)."""
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if str(country or "").upper() != "BE" or la < 50.68 or (50.76 < la < 50.92 and 4.24 < lo < 4.49):
        return None
    return AREAS["BE"]
