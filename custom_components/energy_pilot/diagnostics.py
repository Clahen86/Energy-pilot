"""Diagnostics download (Settings → Devices & services → Energy Pilot → ⋮ → Download diagnostics): what the companion
sees from the app, with addresses, ids and places taken out - to attach to a question without sharing them."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

REDACT = {"url", "install_id", "token", "link", "links", "email", "latitude", "longitude", "lat", "lon", "address",
          "outside", "report_url", "app_links", "settings_full", "home", "name_by_user"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    pilot = getattr(entry, "runtime_data", None)
    data = dict(getattr(pilot, "data", None) or {})
    # numbers and modes only: no entity ids, no service calls, no free text
    keep = {k: data.get(k) for k in ("version", "problem", "flow", "price_info", "today_log", "next_step", "battery_eff",
                                       "battery_health", "setup_done") if k in data}
    dec = data.get("decision") or {}
    keep["decision"] = {k: dec.get(k) for k in ("key", "kind", "target", "blocked") if k in dec}
    keep["control"] = {part: (st.get("mode") if isinstance(st, dict) else None) for part, st in (data.get("control") or {}).items()}
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "last_update_success": bool(getattr(pilot, "last_update_success", False)),
        "app": async_redact_data(keep, REDACT),
    }
