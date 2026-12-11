"""The plan's forecast for tomorrow, kept once a day - so how good the day-ahead forecasts of the house and the sun
are can be measured later against what really came (the learning log only keeps the forecast for the hour now).

One snapshot a day, the first plan after tomorrow's prices are out (or after 14:00 without them); 30 days kept,
about 3 KB a day. Nothing else reads it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)
KEEP_DAYS = 30
LATEST_HOUR = 14


class ForecastLog:
    def __init__(self, data_dir: Path) -> None:
        self.file = data_dir / "energy_pilot_forecasts.json"
        try:
            self.days: dict[str, Any] = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.days = {}
        if not isinstance(self.days, dict):
            self.days = {}

    def see(self, now: datetime, hours: list[Any], rows: dict[datetime, dict], known_until: datetime | None) -> bool:
        """hours: the plan's own slots (Hour, maybe quarter hours), rows: its hourly price rows by the hour's start
        (with "est" and "sun"). Kept per hour. True when a snapshot was kept."""
        day = now.date().isoformat()
        if day in self.days or not hours:
            return False
        tomorrow_end = (now + timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
        if not (known_until and known_until >= tomorrow_end) and now.hour < LATEST_HOUR:
            return False  # tomorrow's prices not out yet: wait for them (at the latest till 14:00)
        by: dict[datetime, dict[str, Any]] = {}
        for h in hours:
            k = h.start.replace(minute=0, second=0, microsecond=0)
            x = by.setdefault(k, {"house": 0.0, "sun": 0.0, "p": [], "len": 0.0})
            x["house"] += h.house
            x["sun"] += h.sun
            x["p"].append(h.price)
            x["len"] += h.length
        out = []
        for k, x in sorted(by.items()):
            r = rows.get(k) or {}
            out.append({"t": k.isoformat(), "len": round(x["len"], 2), "house": round(x["house"], 3), "sun": round(x["sun"], 3),
                        "sun_raw": r.get("sun"), "price": round(sum(x["p"]) / len(x["p"]), 4), "est": bool(r.get("est"))})
        days = {**self.days, day: {"issued": now.isoformat(), "hours": out}}
        for d in sorted(days)[:-KEEP_DAYS]:
            days.pop(d, None)
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(days, separators=(",", ":")))
            tmp.replace(self.file)
        except OSError:
            _LOGGER.debug("Forecast snapshot not saved", exc_info=True)
            return False  # tried again next round
        self.days = days
        return True
