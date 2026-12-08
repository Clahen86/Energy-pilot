"""Belgium: what the user's own deal pays for solar power sent out, from the Flemish regulator's open data (VREG's
energieplatform, free, no key: https://energieplatform-vlaanderen.be/data/open/).

Each deal's feed-in is a formula on the market price: a x Belpex (EUR/MWh) + z (c€/kWh). A deal on the price of each
quarter or hour follows the market slot by slot; one on a month's (or quarter's) average - the solar-weighted SPP
too - pays the same for every slot, so the plan gets one price for all of them (the average of the known prices).
The user picks their deal from the list; nothing picked, or a deal not on it: the market price and a fee, as before.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from statistics import mean
from typing import Any

FORMULAS = "https://energieplatform-vlaanderen.be/data/open/laatste/formules.csv"
PREFER = ("enkelvoudig", "dynamisch", "dag")  # the single meter first: what most homes with solar have


def parse(text: str) -> dict[str, dict[str, Any]]:
    """vreg_id -> {id, name, company, a, z, dynamic} for households' feed-in, from the newest card of each deal."""
    best: dict[str, tuple[tuple, dict[str, str]]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("richting") != "injectie" or r.get("segment") != "Woning" or r.get("energie") != "Elektriciteit":
            continue
        part = r.get("onderdeel") or ""
        if part not in PREFER:
            continue
        rank = (r.get("kaartmaand") or "", -PREFER.index(part))
        if r.get("vreg_id") and (r["vreg_id"] not in best or rank > best[r["vreg_id"]][0]):
            best[r["vreg_id"]] = (rank, r)
    out = {}
    for k, (_rank, r) in best.items():
        try:
            a, z = float(r.get("a") or 0), float(r.get("z") or 0)
        except ValueError:
            continue
        index = r.get("index_naam") or ""
        # "EPEX SPOT Belgium/Belpex (kwartier)" is the slot's own price; "M …" / "Q …" a month's or quarter's average
        dynamic = not index[:2] in ("M ", "Q ") and "belpex" in index.lower()
        if "belpex" not in index.lower():
            continue  # another index (Endex …): not one the plan can follow
        out[k] = {"id": k, "name": r.get("product") or k, "company": r.get("leverancier") or "", "a": a, "z": z, "dynamic": dynamic}
    return out


def catalog(deals: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    return sorted(({"id": d["id"], "name": d["name"], "company": d["company"]} for d in deals.values()),
                  key=lambda x: (x["company"].lower(), x["name"].lower()))


def sell_prices(deal: dict[str, Any], spot: dict[datetime, float]) -> dict[datetime, float]:
    """{slot: EUR/kWh paid} from the market's spot (EUR/kWh) by slot: a x spot (EUR/MWh) + z (c€/kWh)."""
    if not spot:
        return {}
    pay = lambda s: round(10 * deal["a"] * s + deal["z"] / 100, 5)  # noqa: E731 - a x (s x 1000) / 100 + z / 100
    if deal.get("dynamic"):
        return {t: pay(s) for t, s in spot.items()}
    flat = pay(mean(spot.values()))
    return {t: flat for t in spot}


async def fetch(session: Any) -> dict[str, dict[str, Any]]:
    async with session.get(FORMULAS, timeout=60) as resp:
        resp.raise_for_status()
        return parse(await resp.text())
