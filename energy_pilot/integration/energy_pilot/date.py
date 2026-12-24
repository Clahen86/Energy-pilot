"""Away: the day you're home again (that day is planned as normal)."""

from __future__ import annotations

from datetime import date

from homeassistant.components.date import DateEntity

from .entity import PilotEntity


async def async_setup_entry(hass, entry, add):
    if "away" in (entry.runtime_data.data or {}):  # (an Energy Pilot that knows it)
        add([AwayUntil(entry.runtime_data)])


class AwayUntil(PilotEntity, DateEntity):
    """Set it and "Away" turns on until then; empty while away with no end, or while home."""

    _attr_icon = "mdi:home-import-outline"

    def __init__(self, p):
        super().__init__(p, "away_until")

    @property
    def native_value(self):
        v = (self.d.get("away") or {}).get("until")
        try:
            return date.fromisoformat(str(v)[:10]) if v else None
        except ValueError:
            return None

    async def async_set_value(self, value: date) -> None:
        await self.coordinator.post("/api/away", {"until": value.isoformat()})
