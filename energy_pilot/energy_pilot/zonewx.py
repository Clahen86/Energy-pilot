"""The weather where the bidding zone makes its power - for tomorrow's price guess. A zone's price follows the wind at its
wind farms and the sun over its solar parks, not the weather by the house: tested on 120 days, the guess missed 14 %
less in DK1, 17 % less in Germany, 5 % less in DK2 than with the house's weather alone.

A few fixed places per zone (none of them the home's), fetched from Open-Meteo: the past 120 days once (archived
forecasts, what was foreseen then), then the next two days every 6 hours. Kept on disk. A zone not in the list: no
zone weather, the guess as before.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)

FORECAST = "https://api.open-meteo.com/v1/forecast"
ARCHIVE = "https://historical-forecast-api.open-meteo.com/v1/forecast"
KEEP_DAYS = 130
EVERY_S = 6 * 3600
VARS = "wind_speed_100m,shortwave_radiation,temperature_2m"

# (lat, lon): wind farms first (offshore and the windy coasts), then solar parks - and for a zone that trades much with a
# neighbour, a place or two there
POINTS: dict[str, list[tuple[float, float]]] = {
    "DK1": [(55.53, 7.91), (56.09, 8.24), (57.0, 8.7), (56.4, 10.7), (55.6, 9.1), (54.4, 7.0)],
    "DK2": [(55.05, 12.9), (56.6, 11.2), (54.75, 11.4), (55.55, 11.8), (55.8, 13.6), (54.6, 13.5), (56.7, 16.3), (57.6, 14.7)],
    "DE-LU": [(54.4, 7.0), (54.6, 13.5), (54.5, 9.3), (53.0, 8.5), (52.4, 13.5), (48.5, 11.5), (48.5, 9.0)],
    "NL": [(52.6, 4.2), (53.5, 6.0), (51.7, 3.6), (52.4, 5.6), (51.5, 5.4), (53.2, 6.6)],
    "BE": [(51.6, 2.9), (51.3, 3.2), (50.8, 4.4), (50.6, 5.6), (51.1, 5.2), (50.4, 4.4)],
    "FR": [(47.2, -2.6), (49.9, 1.3), (48.5, -3.5), (50.3, 3.0), (43.6, 3.9), (44.0, 0.5), (45.8, 4.8), (48.6, 6.2)],
    "AT": [(48.0, 16.8), (47.8, 16.4), (48.3, 14.3), (47.1, 15.4), (48.2, 16.4)],
    "CH": [(46.9, 7.4), (47.4, 8.5), (46.2, 6.1), (46.5, 9.0)],
    "PL": [(54.5, 16.5), (54.2, 18.6), (53.2, 15.5), (51.8, 19.5), (50.3, 18.9), (52.2, 21.0)],
    "CZ": [(50.6, 13.6), (49.6, 15.6), (49.2, 16.6), (50.1, 14.4)],
    "SE3": [(59.3, 18.1), (58.4, 15.6), (57.7, 12.0), (60.7, 17.1), (59.6, 13.5)],
    "SE4": [(55.8, 13.6), (56.7, 16.3), (55.4, 12.9), (57.6, 14.7), (56.2, 15.6)],
    "NO2": [(58.8, 5.7), (58.1, 7.9), (59.3, 6.3), (58.5, 6.8), (57.0, 8.7)],
    "NO1": [(59.9, 10.8), (60.8, 11.1), (59.3, 10.4), (59.6, 11.4)],
    "FI": [(64.7, 24.4), (65.8, 24.6), (61.5, 21.6), (60.2, 24.9), (63.1, 21.6)],
    "EE": [(58.4, 23.8), (59.4, 24.7), (58.4, 26.7), (57.8, 23.3)],
    "LV": [(56.9, 24.1), (56.5, 21.0), (57.4, 21.6), (56.0, 26.5)],
    "LT": [(55.7, 21.1), (54.7, 25.3), (55.9, 23.3), (56.3, 22.3)],
    "ES": [(43.3, -8.4), (42.0, -2.5), (39.5, -2.0), (37.4, -5.9), (41.6, 0.6), (38.9, -6.9)],
    "PT": [(41.2, -8.6), (40.2, -7.9), (38.7, -9.1), (37.2, -8.0)],
    "IT-North": [(45.5, 9.2), (45.1, 7.7), (44.5, 11.3), (45.4, 12.3)],
}


def zone_for(area: str | None) -> str | None:
    return area if area in POINTS else None


class ZoneWeather:
    """{hour key "YYYY-MM-DDTHH" (local): [wind at each place …, mean wind, mean wind power, mean sun, mean temperature]}."""

    def __init__(self, session: Any, area: str, tz: Any, data_dir: Path) -> None:
        self.session, self.area, self.tz = session, area, tz
        self.file = data_dir / "energy_pilot_zone_weather.json"
        self.rows: dict[str, list[float]] = {}
        self._at = 0.0
        self._archived = False
        try:
            d = json.loads(self.file.read_text())
            if d.get("area") == area:
                self.rows = {k: [float(x) for x in v] for k, v in (d.get("rows") or {}).items()}
                self._archived = bool(d.get("archived"))
                self._at = float(d.get("at") or 0.0)
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    @property
    def width(self) -> int:
        return len(POINTS[self.area]) + 4

    def at(self, key: str) -> list[float] | None:
        return self.rows.get(key)

    async def refresh(self) -> bool:
        """At most every 6 hours (the past 120 days only the first time). True when something new came."""
        if time.time() - self._at < EVERY_S and self.rows:
            return False
        pts = POINTS[self.area]
        loc = {"latitude": ",".join(f"{a:.2f}" for a, _ in pts), "longitude": ",".join(f"{b:.2f}" for _, b in pts),
               "hourly": VARS, "timezone": str(self.tz)}
        today = datetime.now(self.tz).date()
        got = 0
        if not self._archived:
            start = (today - timedelta(days=KEEP_DAYS - 10)).isoformat()
            got += self._take(await self._get(ARCHIVE, {**loc, "start_date": start, "end_date": (today - timedelta(days=1)).isoformat()}))
            self._archived = got > 0
        got += self._take(await self._get(FORECAST, {**loc, "past_days": "2", "forecast_days": "2"}))
        cut = (today - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H")
        self.rows = {k: v for k, v in self.rows.items() if k >= cut}
        self._at = time.time()
        self._save()
        return got > 0

    async def _get(self, url: str, params: dict[str, str]) -> list[dict[str, Any]]:
        async with self.session.get(url, params=params, timeout=60) as resp:
            resp.raise_for_status()
            data = await resp.json()
        return data if isinstance(data, list) else [data]

    def _take(self, places: list[dict[str, Any]]) -> int:
        """One row per hour from the places' series (an hour where any place has no wind left out)."""
        if not places or len(places) != len(POINTS[self.area]):
            return 0
        times = (places[0].get("hourly") or {}).get("time") or []
        n = 0
        for i, t in enumerate(times):
            try:
                ws = [float(p["hourly"]["wind_speed_100m"][i]) for p in places]
                ss = [float(p["hourly"]["shortwave_radiation"][i]) for p in places]
                ts = [float(p["hourly"]["temperature_2m"][i]) for p in places]
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            self.rows[t[:13]] = features(ws, ss, ts)
            n += 1
        return n

    def _save(self) -> None:
        try:
            from .safefile import write_json

            write_json(self.file, {"area": self.area, "archived": self._archived, "at": self._at, "rows": self.rows})
        except Exception:  # noqa: BLE001 - kept in memory: fetched again after a restart
            _LOGGER.debug("Could not save the zone weather", exc_info=True)


def features(ws: list[float], ss: list[float], ts: list[float]) -> list[float]:
    """Each place's wind, then the means: wind, wind power (a turbine's output rises with the cube and is flat from about
    45 km/h), sun and temperature."""
    cube = [min(w, 45.0) ** 3 / 45.0 ** 3 for w in ws]
    m = lambda xs: sum(xs) / len(xs)  # noqa: E731
    return [round(w, 1) for w in ws] + [round(m(ws), 2), round(m(cube), 4), round(m(ss), 1), round(m(ts), 2)]
