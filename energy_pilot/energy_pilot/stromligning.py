"""Denmark: the price of the user's own electricity deal - buying and selling - from Strømligning's open API (free,
no key, for non-commercial use: https://stromligning.dk/api/docs/).

The user picks their deal from a list (Vindstød's "Elforbundet.dk 2026", Andel's "Produktion" …). The grid company
is found from the home's location. Buying: the price per quarter hour with the deal's own surcharge, grid tariffs,
taxes and VAT - what the bill says. Selling: the spot price less the deal's fee and the grid's feed-in charges.
A deal that isn't on the list: the market price and a fee typed in, as before. Nothing picked: nothing changes.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)
API = "https://stromligning.dk/api"


async def _get(session: Any, path: str, params: dict[str, Any]) -> Any:
    async with session.get(f"{API}{path}", params=params, timeout=30) as resp:
        resp.raise_for_status()
        return await resp.json()


async def grid_company(session: Any, lat: float, lon: float) -> str | None:
    """The grid company's id at the home ("radius_c"). The place rounded to 2 decimals (about 1 km), like every other
    service gets it - the grid company is found as well from that (checked in Copenhagen, Aarhus and Odense)."""
    rows = await _get(session, "/suppliers/find", {"lat": round(float(lat), 2), "long": round(float(lon), 2)})
    return (rows[0] or {}).get("id") if isinstance(rows, list) and rows else None


async def catalog(session: Any) -> dict[str, list[dict[str, str]]]:
    """Every deal: {"buy": [...], "sell": [...]}, each {id, name, company} - by company, then name."""
    rows = await _get(session, "/companies", {"includeProduction": "true", "lean": "true"})
    out: dict[str, list[dict[str, str]]] = {"buy": [], "sell": []}
    for c in rows if isinstance(rows, list) else []:
        for p in c.get("products") or []:
            if not p.get("id"):
                continue
            kind = "sell" if p.get("productType") == "production" else "buy"
            out[kind].append({"id": str(p["id"]), "name": str(p.get("name") or p["id"]), "company": str(c.get("name") or "")})
    for v in out.values():
        v.sort(key=lambda x: (x["company"].lower(), x["name"].lower()))
    return out


def _rows(data: Any, tz: Any) -> list[tuple[datetime, datetime, float, float | None]]:
    """(start, end, total kr/kWh, spot kr/kWh) from a prices answer."""
    out = []
    for r in (data or {}).get("prices") or []:
        try:
            t = datetime.fromisoformat(str(r["date"]).replace("Z", "+00:00")).astimezone(tz)
            total = float((r.get("price") or {})["total"])
        except (KeyError, TypeError, ValueError):
            continue
        step = 15 if str(r.get("resolution") or "15m").startswith("15") else 60
        spot = ((r.get("details") or {}).get("electricity") or {}).get("value")
        out.append((t, t + timedelta(minutes=step), total, float(spot) if isinstance(spot, (int, float)) else None))
    return out


async def buy_prices(session: Any, product: str, grid: str, tz: Any) -> list[dict[str, Any]]:
    """[{start, end, price, spot}] for today and tomorrow (as far as known) - like Energy Pilot's own prices."""
    day0 = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    data = await _get(session, "/prices", {"productId": product, "supplierId": grid,
                                           "from": day0.isoformat(), "to": (day0 + timedelta(days=2)).isoformat()})
    return [{"start": a.isoformat(), "end": b.isoformat(), "price": round(p, 5), **({"spot": round(s, 5)} if s is not None else {})}
            for a, b, p, s in _rows(data, tz)]


async def sell_prices(session: Any, product: str, grid: str, tz: Any) -> dict[datetime, float]:
    """{start: kr/kWh paid} for what is sent out, today and tomorrow."""
    day0 = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    data = await _get(session, "/prices/production", {"productId": product, "supplierId": grid,
                                                      "from": day0.isoformat(), "to": (day0 + timedelta(days=2)).isoformat()})
    return {a: round(p, 5) for a, _b, p, _s in _rows(data, tz)}
