"""Norway: the house's grid company and its capacity steps (kapasitetsledd), found from where the house is.

NVE (the regulator) publishes every grid company's household tariffs openly (nettleietariffer.dataplattform.nve.no,
no key), and its map service tells which company's area a point is in. The house's position (Home Assistant's own,
rounded to about a kilometre) gives the company; the company gives its steps - "0–2 kW: 137.50 kr a month, 2–5 kW:
220 kr …". They are offered with one tap in the power tariff settings, never put in by themselves.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import aiohttp

from . import safefile

_LOGGER = logging.getLogger(__name__)
MAP = "https://kart.nve.no/enterprise/rest/services/Nettomraader/MapServer/identify"
TARIFF = "https://nettleietariffer.dataplattform.nve.no/v1/NettleiePerOmradePrTimeHusholdningFritidEffekttariffer"
# Norway's counties (2024): a company's prices are asked for county by county until one answers (a company's household
# prices are the same in every county it serves)
COUNTIES = ["03", "11", "15", "18", "31", "32", "33", "34", "39", "40", "42", "46", "50", "55", "56"]
WEEK = 7 * 86400


def tiers_from(rows: list[dict[str, Any]]) -> list[list[float]]:
    """NVE's rows (one per step and hour) to [[from kW, to kW, price a month incl. VAT], …], lowest first."""
    steps: dict[tuple[float, float], float] = {}
    for r in rows or []:
        try:
            a, b, p = float(r["effekttrinnFraKw"]), float(r["effekttrinnTilKw"]), float(r["fastleddInk"])
        except (KeyError, TypeError, ValueError):
            continue
        steps.setdefault((a, b), p)
    return [[a, b, round(p, 2)] for (a, b), p in sorted(steps.items())]


class PowerTariffSource:
    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "energy_pilot_ptsource.json"
        try:
            self.c: dict[str, Any] = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.c = {}
        if not isinstance(self.c, dict):
            self.c = {}

    def _save(self) -> None:
        try:
            safefile.write_json(self.path, self.c)
        except OSError:
            pass

    async def refresh(self, country: str | None, lat: float | None, lon: float | None, asked: float = 0.0,
                      using: bool = False) -> None:
        """Norway only, and only once the user asked (the house's rough position goes to NVE): the company for that
        position, and its steps - again once a week while the user uses them, so the prices stay current."""
        if country != "NO" or lat is None or lon is None:
            return
        due = asked > self.c.get("at", 0) or (using and time.time() - self.c.get("at", 0) >= WEEK)
        if not due:
            return
        self.c["at"] = time.time()
        lat, lon = round(lat, 2), round(lon, 2)  # about a kilometre: enough for the area, not the house
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
                params = {"geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "sr": "4326", "layers": "all:3",
                          "tolerance": "1", "mapExtent": f"{lon - 0.5},{lat - 0.5},{lon + 0.5},{lat + 0.5}",
                          "imageDisplay": "400,400,96", "returnGeometry": "false", "f": "json"}
                async with s.get(MAP, params=params) as r:
                    found = (await r.json(content_type=None)).get("results") or []
                attrs = next((x.get("attributes") or {} for x in found if (x.get("attributes") or {}).get("EIER_ID")), {})
                org, name = str(attrs.get("EIER_ID") or ""), str(attrs.get("NAVN") or "")
                if not org:
                    self._save()
                    return
                day = datetime.now().strftime("%Y-%m-01")
                tiers: list[list[float]] = []
                for county in ([self.c["county"]] if self.c.get("org") == org and self.c.get("county") else []) + COUNTIES:
                    q = {"ValgtDato": day, "Tariffgruppe": "Husholdning", "FylkeNr": county, "OrganisasjonsNr": org}
                    async with s.get(TARIFF, params=q) as r:
                        rows = await r.json(content_type=None) if r.status == 200 else []
                    if isinstance(rows, list) and (tiers := tiers_from(rows)):
                        self.c["county"] = county
                        break
                self.c.update(org=org, name=name, tiers=tiers, date=day)
        except Exception:  # noqa: BLE001 - tried again next week
            _LOGGER.debug("Norway's grid tariffs failed", exc_info=True)
        self._save()

    def offer(self) -> dict[str, Any] | None:
        """What can be offered: the company and its steps (none found: nothing)."""
        if self.c.get("tiers"):
            return {"name": self.c.get("name"), "tiers": self.c["tiers"], "date": self.c.get("date")}
        return None
