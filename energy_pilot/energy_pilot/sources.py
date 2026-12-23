"""What the engine can find out by itself, so a home needs nothing but its inverter or battery in Home Assistant:

- holidays (Danish, computed - Easter and all that follows from it)
- weather and sunlight for the home's location (Open-Meteo, free, no key) - also the past weeks, to learn from
- spot prices (Energi Data Service, free) with tax, grid tariff and VAT on top - the user picks the area and can
  adjust the tariff
- its own solar forecast: sunlight from the weather service times what this system makes of it (learned per hour
  of the day from its own production, so the roof's direction and shade are in it)
- a learned forecast of the house's use (gradient boosting on hour, weekday, holiday and temperature; recent weeks
  weigh most) - falls back to a simple hourly profile when there's little history

A source the home already has (Strømligning, Solcast …) is used instead: it is usually better.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
import math
import time
from typing import Any
from zoneinfo import ZoneInfo

_LOGGER = logging.getLogger(__name__)
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
EDS = "https://api.energidataservice.dk/dataset/DayAheadPrices"


# ---------- holidays ----------

def easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def holidays_dk(year: int) -> set[date]:
    e = easter(year)
    return {date(year, 1, 1), e - timedelta(days=3), e - timedelta(days=2), e, e + timedelta(days=1),
            e + timedelta(days=39), e + timedelta(days=49), e + timedelta(days=50), date(year, 6, 5),
            date(year, 12, 24), date(year, 12, 25), date(year, 12, 26), date(year, 12, 31)}


COUNTRY = "DK"  # set from Home Assistant's country at start


def is_day_off(d: date) -> bool:
    if d.weekday() >= 5:
        return True
    if COUNTRY == "DK":
        return d in holidays_dk(d.year)
    try:
        import holidays

        return d in holidays.country_holidays(COUNTRY, years=d.year)
    except Exception:  # noqa: BLE001 - unknown country: weekends only
        return False


# ---------- weather ----------

class Weather:
    """Hourly temperature, cloud cover and sunlight (W/m²): the past weeks and the next two days."""

    def __init__(self, session: Any, lat: float, lon: float, tz: ZoneInfo) -> None:
        self.session, self.lat, self.lon, self.tz = session, lat, lon, tz
        self.hours: dict[datetime, dict[str, float]] = {}
        self._at = 0.0

    async def refresh(self, past_days: int = 60) -> None:
        if time.time() - self._at < 3600 and self.hours:
            return
        params = {"latitude": f"{self.lat:.3f}", "longitude": f"{self.lon:.3f}", "timezone": str(self.tz),
                  "hourly": "temperature_2m,cloud_cover,shortwave_radiation,wind_speed_100m,wind_direction_100m,wind_gusts_10m,weather_code", "past_days": str(past_days), "forecast_days": "2"}
        async with self.session.get(OPEN_METEO, params=params, timeout=30) as resp:
            resp.raise_for_status()
            data = await resp.json()
        h = data.get("hourly") or {}
        out = {}
        for i, t in enumerate(h.get("time") or []):
            when = datetime.fromisoformat(t).replace(tzinfo=self.tz)
            out[when] = {"temp": h["temperature_2m"][i], "cloud": h["cloud_cover"][i], "sun": h["shortwave_radiation"][i],
                         "wind": (h.get("wind_speed_100m") or [None] * (i + 1))[i],  # much wind: cheap power
                         "gust": (h.get("wind_gusts_10m") or [None] * (i + 1))[i],  # km/h - a storm (storm.py)
                         "wind_dir": (h.get("wind_direction_100m") or [None] * (i + 1))[i],  # where clouds come from (skynet.py)
                         "code": (h.get("weather_code") or [None] * (i + 1))[i]}  # 95-99: thunderstorm
        self.hours, self._at = out, time.time()

    def at(self, when: datetime) -> dict[str, float] | None:
        return self.hours.get(when.astimezone(self.tz).replace(minute=0, second=0, microsecond=0))


# ---------- prices ----------

# Typical Danish grid tariff (kr/kWh excl. VAT) by hour - low at night, peak 17-21. Adjustable in the settings.
DEFAULT_TARIFF = {"low": 0.115, "high": 0.346, "peak": 1.038}  # Radius 2026, roughly - the user can adjust
TARIFF_HOURS = {h: ("low" if h < 6 else "peak" if 17 <= h < 21 else "high") for h in range(24)}

# Outside Denmark: the grid's transfer price by day and by night (Finland, Sweden, Norway …), on top of spot. The night
# hours are the country's usual ones unless the user sets their own.
NIGHT_HOURS = {"FI": (22, 7), "SE": (22, 6), "NO": (22, 6)}


# Flanders: the network's kWh price per Fluvius area (2026, c€/kWh excl. VAT, digital meter, low voltage - the "Totaal
# kWh-tarief": use, public service duties and surcharges, Elia folded in) from the regulator's own sheet
# (vlaamsenutsregulator.be, "Distributienettarieven elektriciteit 2026"), and the federal excise for households
# (c€/kWh excl. VAT; the energy contribution was merged into it from August 2026) - so a Flemish home only types its
# supplier's formula (#306). The built-in ones are only the start: the regulator's workbook is read by itself
# (autotariffs.py) and each year's own prices are used from 1 January (BE_NET_LIVE: year -> area -> c€/kWh).
BE_NET_LIVE: dict[int, dict[str, float]] = {}
BE_NET_KWH = {"Antwerpen": 5.05027, "Halle-Vilvoorde": 5.31770, "Imewo": 5.22864, "Kempen": 5.97838, "Limburg": 5.42695,
              "Midden-Vlaanderen": 4.98061, "West": 6.31937, "Zenne-Dijle": 5.53921}
BE_EXCISE = [("2026-01-01", 4.941), ("2026-08-01", 4.600), ("2026-11-01", 4.220), ("2027-01-01", 3.920)]


def be_auto(s: dict[str, Any], day: date | None = None) -> dict[str, float] | None:
    """{net, excise} in €/kWh excl. VAT for a Flemish home whose Fluvius area is known - None when it isn't, or when the
    owner turned it off. Not set: on only while the surcharge and the transport are empty (who typed them keeps theirs)."""
    area = s.get("power_tariff_area")
    day_ = day or date.today()
    ys = sorted(y for y, v in BE_NET_LIVE.items() if y <= day_.year and area in v)
    net = BE_NET_LIVE[ys[-1]][area] if ys else BE_NET_KWH.get(area)
    if net is None:
        return None
    on = s.get("be_auto")
    if on is None:
        t = s.get("transfer") or {}
        on = not s.get("markup") and not t.get("day") and not t.get("night")
    if not on:
        return None
    d = day_.isoformat()
    excise = next((v for f, v in reversed(BE_EXCISE) if d >= f), BE_EXCISE[0][1])
    return {"net": net / 100, "excise": excise / 100}


def transfer_at(s: dict[str, Any], hour: int, country: str | None = None) -> float | None:
    """The transfer price this hour (per kWh, before VAT) - None when no day or night price is set."""
    t = s.get("transfer") or {}
    try:
        day, night = float(t.get("day") or 0), float(t.get("night") or 0)
    except (TypeError, ValueError):
        return None
    if not day and not night:
        return None
    f, to = NIGHT_HOURS.get((country or COUNTRY or "").upper(), (22, 7))
    try:
        f, to = int(t.get("from", f)), int(t.get("to", to))
    except (TypeError, ValueError):
        pass
    is_night = (hour >= f or hour < to) if f > to else (f <= hour < to)
    return night if is_night else day


# Bidding zones per country (day-ahead prices), and VAT on electricity.
ZONES = {
    "DK": ["DK1", "DK2"], "SE": ["SE1", "SE2", "SE3", "SE4"], "NO": ["NO1", "NO2", "NO3", "NO4", "NO5"], "FI": ["FI"],
    "DE": ["DE-LU"], "LU": ["DE-LU"], "NL": ["NL"], "BE": ["BE"], "AT": ["AT"], "FR": ["FR"], "PL": ["PL"], "CH": ["CH"],
    "CZ": ["CZ"], "SK": ["SK"], "SI": ["SI"], "HU": ["HU"], "HR": ["HR"], "RO": ["RO"], "BG": ["BG"], "GR": ["GR"],
    "ES": ["ES"], "PT": ["PT"], "EE": ["EE"], "LV": ["LV"], "LT": ["LT"],
    "IT": ["IT-North", "IT-Centre-North", "IT-Centre-South", "IT-South", "IT-Sicily", "IT-Sardinia"],
}
VAT = {"DK": 0.25, "SE": 0.25, "NO": 0.25, "FI": 0.255, "DE": 0.19, "LU": 0.08, "NL": 0.21, "BE": 0.06, "AT": 0.20,
       "FR": 0.20, "PL": 0.23, "CH": 0.081, "CZ": 0.21, "SK": 0.23, "SI": 0.22, "HU": 0.27, "HR": 0.13, "RO": 0.21,
       "BG": 0.20, "GR": 0.06, "ES": 0.21, "PT": 0.06, "EE": 0.24, "LV": 0.21, "LT": 0.21, "IT": 0.10}
ENERGY_CHARTS = "https://api.energy-charts.info/price"
FX = "https://api.frankfurter.dev/v1/latest"
_fx: dict[str, Any] = {"at": 0.0, "rates": {}}


def price_area(lat: float, lon: float, country: str | None = None) -> str:
    """The home's bidding zone - a guess the user can change."""
    country = (country or COUNTRY or "DK").upper()
    if country == "DK":
        return "DK2" if lon >= 11.0 else "DK1"
    if country == "SE":
        return "SE1" if lat >= 66 else "SE2" if lat >= 61.5 else "SE3" if lat >= 57.2 else "SE4"
    if country == "NO":
        return "NO4" if lat >= 65 else "NO3" if lat >= 62.5 else "NO5" if lon <= 7.5 and lat >= 59.8 else "NO2" if lon <= 9 else "NO1"
    return (ZONES.get(country) or ["DE-LU"])[0]


# Fetched once a day from Energinet's price list (gridco.py), when the house is in Denmark: the duty and Energinet's two
# tariffs in force now, and the grid company's hourly tariff once it is known - so the own price follows new rates by
# itself. Empty: the numbers below.
LIVE_DK: dict[str, Any] = {}


def consumer_price(spot_mwh: float, hour: int, s: dict[str, Any], country: str | None = None) -> float:
    """What a kWh costs at home: spot + grid tariff + taxes + markup, with VAT. Spot in the local currency per MWh.
    Denmark has its tariff model built in; elsewhere the user says what is added (default: VAT only)."""
    country = (country or COUNTRY or "DK").upper()
    vat = float(s.get("vat", VAT.get(country, 0.2)))
    if country == "DK":
        tariff = {**DEFAULT_TARIFF, **(s.get("tariff") or {})}
        dso = LIVE_DK.get("dso") if not s.get("tariff") else None  # the user's own tariff wins
        grid = dso[hour] if dso and len(dso) == 24 else tariff[TARIFF_HOURS[hour]]
        # Energinet: the system tariff and the transmission tariff (both - the second was missing before 0.150)
        tso = LIVE_DK["system"] + LIVE_DK["transmission"] if "system" in LIVE_DK and "transmission" in LIVE_DK else 0.115
        extra = grid + float(s.get("system_tariff", tso)) + float(s.get("elafgift", LIVE_DK.get("elafgift", 0.008))) + float(s.get("markup", 0.012))
    else:
        tariff = {"low": 0.0, "high": 0.0, "peak": 0.0, **(s.get("tariff") or {})}
        tr = transfer_at(s, hour, country)  # day/night transfer - else the old three fields (kept for who has them)
        typed = float(s.get("markup", 0.0)) + (tr or 0.0)
        if s.get("price_fields_vat"):
            typed /= 1 + vat  # typed as on the bill, VAT included: the VAT comes on once, below (#306)
        extra = typed + (0.0 if tr is not None else tariff[TARIFF_HOURS[hour]])
        if country == "BE" and (auto := be_auto(s)):
            extra += auto["net"] + auto["excise"]  # Fluvius' kWh price and the federal excise, filled in (#306)
        # Belgian dynamic deals pay a factor on the market price ("EPEX x 1.12 + taxes", #172 on GitHub) - the picked
        # supply deal's own formula when there is one (VREG, vreg.buy_terms)
        terms = s.get("be_buy_terms") if country == "BE" else None
        if terms:
            spot_mwh *= _factor(terms.get("mult"))
            extra += float(terms.get("add") or 0.0)
        else:
            spot_mwh *= _factor(s.get("price_mult"))
    return round((spot_mwh / 1000 + extra) * (1 + vat), 4)


def _factor(v: Any) -> float:
    """A factor on the market price as set (1 when not set or not a sane number)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 1.0
    return f if 0 < f <= 5 else 1.0


def country_of(area: str) -> str:
    """The country a bidding zone belongs to ("SE3" -> "SE", "DE-LU" -> "DE", "IT-North" -> "IT")."""
    return area[:2].upper()


async def _rate(session: Any, currency: str) -> float:
    """EUR -> the home's currency (ECB rates, once a day)."""
    if currency == "EUR":
        return 1.0
    if time.time() - _fx["at"] > 86400 or currency not in _fx["rates"]:
        async with session.get(FX, params={"base": "EUR"}, timeout=20) as resp:
            resp.raise_for_status()
            _fx["rates"], _fx["at"] = (await resp.json()).get("rates") or {}, time.time()
    return float(_fx["rates"][currency])


# Nord Pool's open day-ahead data (the zones it runs) - the second source when energy-charts.info doesn't answer.
NORDPOOL = "https://dataportal-api.nordpoolgroup.com/api/DayAheadPrices"
NORDPOOL_AREAS = {"SE1": "SE1", "SE2": "SE2", "SE3": "SE3", "SE4": "SE4", "NO1": "NO1", "NO2": "NO2", "NO3": "NO3",
                  "NO4": "NO4", "NO5": "NO5", "FI": "FI", "EE": "EE", "LV": "LV", "LT": "LT", "DE-LU": "GER", "NL": "NL",
                  "BE": "BE", "AT": "AT", "FR": "FR", "PL": "PL"}


async def _nordpool(session: Any, area: str, day0: Any, days: tuple[int, ...] = (0, 1)) -> tuple[list[int], list[float]]:
    """(unix seconds, EUR/MWh) for today and tomorrow (once out) from Nord Pool - the shape energy-charts gives."""
    code = NORDPOOL_AREAS[area]
    rows: list[tuple[int, float]] = []
    for day in (day0 + timedelta(days=d) for d in days):
        params = {"date": day.isoformat(), "market": "DayAhead", "deliveryArea": code, "currency": "EUR"}
        async with session.get(NORDPOOL, params=params, timeout=30) as resp:
            if resp.status == 204:
                continue  # not out yet
            resp.raise_for_status()
            data = await resp.json()
        for e in (data or {}).get("multiAreaEntries") or []:
            v = (e.get("entryPerArea") or {}).get(code)
            if v is None:
                continue
            t = datetime.fromisoformat(str(e["deliveryStart"]).replace("Z", "+00:00"))
            rows.append((int(t.timestamp()), float(v)))
    if not rows:
        raise ValueError("no prices from Nord Pool")
    rows.sort()
    return [r[0] for r in rows], [r[1] for r in rows]


async def fetch_prices(session: Any, area: str, tz: ZoneInfo, s: dict[str, Any], currency: str = "DKK") -> list[dict[str, Any]]:
    """[{start, end, price}] for today and tomorrow (as far as known), like Strømligning's "prices".
    Danish zones from Energi Data Service (in DKK), all others from energy-charts.info (EUR, converted)."""
    if not area.startswith("DK"):
        rate = await _rate(session, currency)
        day0 = datetime.now(tz).date()  # without dates it gives today only - tomorrow (out ~13:00) must be asked for
        params = {"bzn": area, "start": day0.isoformat(), "end": (day0 + timedelta(days=1)).isoformat()}
        try:
            async with session.get(ENERGY_CHARTS, params=params, timeout=30) as resp:
                resp.raise_for_status()
                data = await resp.json()
            times, prices = data.get("unix_seconds") or [], data.get("price") or []
        except Exception:  # noqa: BLE001 - energy-charts down (#251: 503): Nord Pool's own open data, where it has the zone
            if area not in NORDPOOL_AREAS:
                raise
            times, prices = await _nordpool(session, area, day0)
        # energy-charts answered, but without tomorrow long after the auction (#196: NL on 18-12, Nord Pool had it):
        # tomorrow from Nord Pool, where it has the zone.
        tomorrow0 = int(datetime.combine(day0 + timedelta(days=1), datetime.min.time(), tz).timestamp())
        if datetime.now(tz).hour >= 13 and area in NORDPOOL_AREAS and not any(t >= tomorrow0 for t in times):
            try:
                t2, p2 = await _nordpool(session, area, day0, (1,))
                keep = [(t, p) for t, p in zip(times, prices) if t < tomorrow0]
                times, prices = [t for t, _ in keep] + t2, [p for _, p in keep] + p2
            except Exception:  # noqa: BLE001 - not out there either: tomorrow stays estimated
                pass
        out = []
        step = (times[1] - times[0]) if len(times) > 1 else 3600
        for i, (ts, eur) in enumerate(zip(times, prices)):
            if eur is None:
                continue
            if i + 1 < len(times) and 0 < times[i + 1] - ts <= 3600:
                step = times[i + 1] - ts  # each its own length: today hourly and tomorrow (from Nord Pool) by quarter
            t = datetime.fromtimestamp(ts, tz)
            out.append({"start": t.isoformat(), "end": (t + timedelta(seconds=step)).isoformat(),
                        "price": consumer_price(eur * rate, t.hour, s, country_of(area)),
                        "spot": round(eur * rate / 1000, 5)})  # the raw market price per kWh (a feed-in that follows it)
        return out
    start = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    params = {"start": start.strftime("%Y-%m-%dT%H:%M"), "end": (start + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
              "filter": f'{{"PriceArea":["{area}"]}}', "sort": "TimeDK asc", "limit": "400"}
    async with session.get(EDS, params=params, timeout=30) as resp:
        resp.raise_for_status()
        data = await resp.json()
    out = []
    for r in data.get("records") or []:
        t = datetime.fromisoformat(r["TimeDK"]).replace(tzinfo=ZoneInfo("Europe/Copenhagen")).astimezone(tz)
        spot = r.get("DayAheadPriceDKK")
        if spot is None:
            continue
        out.append({"start": t.isoformat(), "end": (t + timedelta(minutes=15)).isoformat(), "price": consumer_price(spot, t.hour, s, "DK"),
                    "spot": round(spot / 1000, 5)})
    return out


# ---------- own solar forecast ----------

def learn_solar(pv_kw_by_hour: dict[datetime, float], weather: Weather) -> dict[int, float]:
    """kWh per (kWh/m² of sunlight) for each hour of the day - the system's size, direction and shade in one."""
    num: dict[int, float] = {}
    den: dict[int, float] = {}
    for when, kw in pv_kw_by_hour.items():
        w = weather.at(when)
        if not w or w["sun"] is None or w["sun"] < 20 or kw is None:
            continue
        sun_kwh = w["sun"] / 1000
        num[when.hour] = num.get(when.hour, 0.0) + kw * sun_kwh
        den[when.hour] = den.get(when.hour, 0.0) + sun_kwh * sun_kwh
    return {h: num[h] / den[h] for h in num if den[h] > 0.01}


def solar_forecast(factors: dict[int, float], weather: Weather, hours: list[datetime]) -> dict[datetime, float]:
    out = {}
    overall = sorted(factors.values())[len(factors) // 2] if factors else None
    for h in hours:
        w = weather.at(h)
        if not w or w["sun"] is None:
            continue
        f = factors.get(h.hour, overall)
        if f is not None:
            out[h] = round(max(0.0, f * w["sun"] / 1000), 3)
    return out


# ---------- learned house forecast ----------

class HouseModel:
    """kWh per hour from hour, weekday, day off and temperature - recent weeks weigh most."""

    def __init__(self) -> None:
        self.model: Any = None
        self.samples = 0
        self.error: float | None = None  # mean absolute error on the last week, kWh

    @staticmethod
    def features(when: datetime, temp: float | None) -> list[float]:
        return [when.hour, math.sin(when.hour / 24 * 2 * math.pi), math.cos(when.hour / 24 * 2 * math.pi),
                when.weekday(), float(is_day_off(when.date())), temp if temp is not None else 10.0]

    def train(self, rows: list[tuple[datetime, float]], weather: Weather | None, now: datetime) -> bool:
        if len(rows) < 24 * 7:
            return False
        from . import mlcheck

        if not mlcheck.ok():
            return False
        from sklearn.ensemble import GradientBoostingRegressor
        X, y, w = [], [], []
        for when, kw in rows:
            if kw is None or kw < 0 or kw > 50:
                continue
            t = (weather.at(when) or {}).get("temp") if weather else None
            X.append(self.features(when, t))
            y.append(kw)
            w.append(0.5 ** (max(0.0, (now - when).total_seconds() / 86400) / 14))
        if len(X) < 24 * 7:
            return False
        cut = max(1, len(X) - 24 * 7)
        model = GradientBoostingRegressor(n_estimators=150, max_depth=3, learning_rate=0.08, subsample=0.9)
        if cut >= 48:  # the last week held back to measure the error - only with enough before it (1 hour crashed, #59)
            model.fit(X[:cut], y[:cut], sample_weight=w[:cut])
        if 48 <= cut < len(X):
            pred = model.predict(X[cut:])
            self.error = round(sum(abs(p - a) for p, a in zip(pred, y[cut:])) / len(pred), 3)
        model.fit(X, y, sample_weight=w)  # then on everything
        self.model, self.samples = model, len(X)
        return True

    def predict(self, hours: list[datetime], weather: Weather | None) -> list[float] | None:
        if self.model is None:
            return None
        X = [self.features(h, (weather.at(h) or {}).get("temp") if weather else None) for h in hours]
        return [round(max(0.0, float(v)), 3) for v in self.model.predict(X)]


# ---------- own tariff plan (time of use) ----------

# Examples to start from - the user checks them against the bill (prices change).
TOU_PRESETS = {
    "day_night": {"name": "Dag/nat", "default": 0.30, "periods": [{"name": "Nat", "price": 0.20, "from": "23:00", "to": "07:00", "days": "all"}]},
    "peak_17_21": {"name": "Spidslast 17-21", "default": 0.30, "periods": [{"name": "Spids", "price": 0.55, "from": "17:00", "to": "21:00", "days": "all"}]},
    "pge_etou_c": {"name": "PG&E E-TOU-C (US)", "default": 0.42, "currency": "USD",
                   "periods": [{"name": "Peak", "price": 0.52, "from": "16:00", "to": "21:00", "days": "all"}]},
    "sce_tou_d_4_9": {"name": "SCE TOU-D-4-9PM (US)", "default": 0.33, "currency": "USD",
                      "periods": [{"name": "On-peak", "price": 0.55, "from": "16:00", "to": "21:00", "days": "weekdays"},
                                  {"name": "Mid-peak", "price": 0.43, "from": "16:00", "to": "21:00", "days": "weekends"}]},
    # EDF Tarif Bleu Heures Pleines / Heures Creuses: the 8 off-peak hours are set per meter (on the bill) - most often
    # 22:00-06:00. Regulated prices from 1 Aug 2025, VAT included.
    "fr_hphc": {"name": "EDF HP/HC (FR)", "default": 0.2700, "currency": "EUR",
                "periods": [{"name": "Heures creuses", "price": 0.2068, "from": "22:00", "to": "06:00", "days": "all"}]},
    "economy7": {"name": "Economy 7 (UK)", "default": 0.29, "currency": "GBP",
                 "periods": [{"name": "Night", "price": 0.14, "from": "00:30", "to": "07:30", "days": "all"}]},
}


def _minutes(text: str) -> int:
    h, m = (int(x) for x in str(text).split(":")[:2])
    return h * 60 + m


WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def tou_price(plan: dict[str, Any], when: datetime) -> float:
    """The price at a moment from a plan: the first period that covers it, else the default."""
    m = when.hour * 60 + when.minute
    weekend = is_day_off(when.date())
    for p in plan.get("periods") or []:
        days = p.get("days", "all")
        if (days == "weekdays" and weekend) or (days == "weekends" and not weekend):
            continue
        if days in WEEKDAYS and WEEKDAYS.index(days) != when.weekday():
            continue  # one day of the week only ("sun": a free Sunday afternoon)
        months = p.get("months")
        if months and when.month not in months:
            continue
        a, b = _minutes(p.get("from", "00:00")), _minutes(p.get("to", "00:00"))
        if (a <= m < b) if a < b else (m >= a or m < b):
            if (v := _price(p.get("price"))) is not None:
                return v
    return _price(plan.get("default", 0)) or 0.0


def _price(v: Any) -> float | None:
    """A price as typed: "0,15" (a decimal comma, saved as text by an older page) is 0.15; empty or unreadable: None."""
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else None
    except ValueError:
        return None


def tou_prices(plan: dict[str, Any], tz: ZoneInfo) -> list[dict[str, Any]]:
    """Today and tomorrow in 15-minute steps, like a price sensor's "prices"."""
    start = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for i in range(2 * 96):
        t = start + timedelta(minutes=15 * i)
        out.append({"start": t.isoformat(), "end": (t + timedelta(minutes=15)).isoformat(), "price": round(tou_price(plan, t), 4)})
    return out


async def fetch_history(session: Any, area: str, tz: ZoneInfo, s: dict[str, Any], currency: str, days: int) -> dict[datetime, float]:
    """The consumer price per hour for the past days (spot with tax, tariff and VAT on top, as fetch_prices does) -
    for "what you would have saved" on the first day, before any prices of its own were kept."""
    end = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    out: dict[datetime, list[float]] = {}
    if not area.startswith("DK"):
        rate = await _rate(session, currency)
        params = {"bzn": area, "start": start.date().isoformat(), "end": end.date().isoformat()}
        async with session.get(ENERGY_CHARTS, params=params, timeout=60) as resp:
            resp.raise_for_status()
            data = await resp.json()
        for ts, eur in zip(data.get("unix_seconds") or [], data.get("price") or []):
            if eur is not None:
                t = datetime.fromtimestamp(ts, tz)
                out.setdefault(t.replace(minute=0, second=0, microsecond=0), []).append(consumer_price(eur * rate, t.hour, s, country_of(area)))
    else:
        params = {"start": start.strftime("%Y-%m-%dT%H:%M"), "end": end.strftime("%Y-%m-%dT%H:%M"),
                  "filter": f'{{"PriceArea":["{area}"]}}', "sort": "TimeDK asc", "limit": str(days * 24 * 4 + 200)}
        async with session.get(EDS, params=params, timeout=60) as resp:
            resp.raise_for_status()
            data = await resp.json()
        for r in data.get("records") or []:
            t = datetime.fromisoformat(r["TimeDK"]).replace(tzinfo=ZoneInfo("Europe/Copenhagen")).astimezone(tz)
            if (spot := r.get("DayAheadPriceDKK")) is not None:
                out.setdefault(t.replace(minute=0, second=0, microsecond=0), []).append(consumer_price(spot, t.hour, s, "DK"))
    return {t: sum(v) / len(v) for t, v in out.items()}
