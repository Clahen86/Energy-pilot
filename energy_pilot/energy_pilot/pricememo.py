"""The last week's prices, kept on disk - for when the price sensor is gone (#344: a power cut, Home Assistant up
before the router, and Octopus Energy's integration never came back: no prices, no plan, for hours). Until the sensor
is back, today and tomorrow are taken from the newest day remembered, at the same clock times - close to exact on a
fixed time-of-use tariff (Octopus Go, Flux, Economy 7), a fair guess on a changing one. Marked as remembered.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)

KEEP_DAYS = 7
SAVE_S = 1800  # written at most every half hour (the prices change twice a day)
MIN_SLOTS = 20  # a day needs this many slots to stand in for another


class PriceMemory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.prices: dict[str, float] = {}
        self.entity: str | None = None  # the price sensor the prices came from - named when it goes away
        self._saved = 0.0
        self._dirty = False
        try:
            # (until 1.48.3 kept in the price history's file, which wiped it: taken from there the first time)
            old = path.parent / "energy_pilot_prices.json"
            raw = json.loads((path if path.exists() or not old.exists() else old).read_text())
            self.prices = {str(k): float(v) for k, v in (raw.get("prices") or {}).items() if isinstance(v, (int, float))}
            self.entity = raw.get("entity") or None
        except (OSError, ValueError, AttributeError):
            pass

    def keep(self, prices: dict[datetime, float], entity: str | None, now: datetime) -> None:
        """Real prices seen now: remembered (the oldest past a week let go)."""
        for t, v in prices.items():
            if isinstance(v, (int, float)):
                k = t.isoformat()
                if self.prices.get(k) != float(v):
                    self.prices[k] = float(v)
                    self._dirty = True
        if entity and entity != self.entity:
            self.entity, self._dirty = entity, True
        cut = now - timedelta(days=KEEP_DAYS + 1)
        old = [k for k in self.prices if _when(k) is None or _when(k) < cut]
        for k in old:
            del self.prices[k]
            self._dirty = True
        if self._dirty and time.time() - self._saved > SAVE_S:
            self.save()

    def save(self) -> None:
        try:
            from .safefile import write_json

            write_json(self.path, {"prices": self.prices, "entity": self.entity})
        except Exception:  # noqa: BLE001 - a memory only: the plan goes on without it
            try:
                self.path.write_text(json.dumps({"prices": self.prices, "entity": self.entity}))
            except OSError:
                _LOGGER.debug("Could not save the price memory", exc_info=True)
                return
        self._saved, self._dirty = time.time(), False

    def fill(self, now: datetime, tz: Any) -> dict[datetime, float]:
        """Today and tomorrow from the newest whole day remembered (not today itself), at the same clock times."""
        days: dict[Any, list[tuple[int, int, float]]] = {}
        for k, v in self.prices.items():
            t = _when(k)
            if t is None:
                continue
            t = t.astimezone(tz)
            days.setdefault(t.date(), []).append((t.hour, t.minute, v))
        today = now.astimezone(tz).date()
        whole = sorted((d for d, xs in days.items() if d < today and len(xs) >= MIN_SLOTS), reverse=True)
        if not whole or (today - whole[0]).days > KEEP_DAYS:
            return {}
        day = days[whole[0]]
        out: dict[datetime, float] = {}
        for target in (today, today + timedelta(days=1)):
            for h, m, v in day:
                out[datetime(target.year, target.month, target.day, h, m, tzinfo=tz)] = v
        return out


def _when(k: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(k)
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def integration_name(platform: str | None) -> str | None:
    """"octopus_energy" -> "Octopus Energy"."""
    if not platform:
        return None
    return " ".join(w.upper() if len(w) <= 2 else w.capitalize() for w in str(platform).replace("-", "_").split("_") if w)
