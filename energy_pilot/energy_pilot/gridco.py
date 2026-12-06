"""Denmark: which grid company (netselskab) the house is under - found from the price, not asked.

The price the house pays has the grid company's own tariff in it: dear 17-21, cheaper by day, cheapest at night, and
every company has its own levels. Energinet's open price list (Energi Data Service, DatahubPricelist - free, no key)
has every company's tariff (D03) and subscription (D01). The price less the spot price, hour by hour over the last
weeks, is matched against each company's tariff: the one that fits best, by a clear margin, is the house's. When two
fit about as well, the user is asked once with one tap. When the price has no grid tariff in it, nothing is guessed.

The subscription is then read from the same list: "Net abo C forbrug", or "C egenproducent" for a house with panels.
Energinet's own system subscription is a fixed yearly sum per meter.
"""

from __future__ import annotations

import json
import logging
import re
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import aiohttp

from . import safefile

_LOGGER = logging.getLogger(__name__)
URL = "https://api.energidataservice.dk/dataset/DatahubPricelist"
DAY = 86400
TRY_S = 900  # between fetches (the list has a rate limit per dataset)
MIN_DAYS = 14
LEAD_KR = 0.01  # the best must beat the next company by this much (kr/kWh, mean miss)
VAT = 1.25
# Energinet's system subscription, kr a year per consumption meter, excl. VAT (tariff catalogue)
TSO_YEAR = {2026: 187.0, 2027: 190.0}
D03_NOTES = ["Nettarif C", "Nettarif C time"]
TSO_GLN = "5790000432752"  # Energinet (also files the electricity duty)
TSO_CODES = {"EA-001": "elafgift", "41000": "system", "40000": "transmission", "41004": "subscription"}
D01_NOTES = ["Net abo C forbrug", "Net abo C egenproducent", "Net abo C forbrug time", "Net abo C egenprod time"]


def tso_month(year: int, live: dict[str, float] | None = None) -> float:
    """Energinet's system subscription a month, incl. VAT - the price list's own (dated) when fetched, else the
    catalogue's yearly sum."""
    if live and live.get("subscription"):
        return round(live["subscription"] * VAT, 2)
    known = sorted(TSO_YEAR)
    y = TSO_YEAR[max([k for k in known if k <= year] or [known[0]])]
    return round(y / 12 * VAT, 2)


def _rec(x: dict[str, Any]) -> dict[str, Any]:
    return {"gln": x.get("GLN_Number"), "name": x.get("ChargeOwner"), "code": x.get("ChargeTypeCode"), "note": x.get("Note") or "",
            "from": x.get("ValidFrom"), "to": x.get("ValidTo"), "p": [x.get(f"Price{i}") for i in range(1, 25)]}


class GridCompany:
    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "energy_pilot_grid.json"
        try:
            self.c: dict[str, Any] = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.c = {}

    def _save(self) -> None:
        try:
            safefile.write_json(self.path, self.c, separators=(",", ":"))
        except OSError:
            pass

    async def refresh(self, country: str | None) -> None:
        """At most one fetch a round, at most every 15 minutes: the tariffs, then the subscriptions - each once a day."""
        if country != "DK" or time.time() < self.c.get("next", 0):
            return
        self.c["next"] = time.time() + TRY_S
        order = ["D03", "D01", "TSO"]
        due = [k for k in order if time.time() - self.c.get(k.lower() + "_at", 0) > DAY]
        # taking turns: one failing never keeps the others from being fetched
        last = self.c.get("last")
        kind = next((k for k in due if order.index(k) > order.index(last)), due[0]) if due and last in order else (due[0] if due else None)
        self.c["last"] = kind
        if not kind:
            return
        if kind == "TSO":  # Energinet's own: the electricity duty, its two tariffs, its subscription (dated, so they change by themselves)
            params = {"filter": json.dumps({"GLN_Number": [TSO_GLN], "ChargeTypeCode": list(TSO_CODES)}), "sort": "ValidFrom DESC", "limit": "200"}
        else:
            # only the households' (C) charges, asked for by name: a small answer instead of the whole list
            notes = D03_NOTES if kind == "D03" else D01_NOTES
            params = {"filter": json.dumps({"ChargeType": [kind], "Note": notes}), "sort": "ValidFrom DESC", "limit": "5000"}
        try:
            async with aiohttp.ClientSession() as s, s.get(URL, params=params, timeout=aiohttp.ClientTimeout(total=90)) as r:
                if r.status != 200:
                    _LOGGER.debug("Grid price list: HTTP %s", r.status)
                    if r.status == 429:  # the list's own wait, or an hour
                        m = re.search(r"(\d+) second", await r.text())
                        self.c["next"] = time.time() + max(TRY_S, int(m.group(1)) + 5 if m else 3600)
                    self._save()
                    return
                recs = (await r.json(content_type=None)).get("records") or []
        except Exception:  # noqa: BLE001 - tried again later
            _LOGGER.debug("Grid price list failed", exc_info=True)
            self._save()
            return
        old = (datetime.now(timezone.utc) - timedelta(days=45)).strftime("%Y-%m-%dT%H:%M:%S")
        live = [x for x in recs if not x.get("ValidTo") or x["ValidTo"] > old]
        if kind == "TSO":
            keep = [{**_rec(x), "p": x.get("Price1")} for x in live if x.get("ChargeTypeCode") in TSO_CODES]
        elif kind == "D03":  # the households' (C) tariffs by the hour
            keep = [_rec(x) for x in live if x.get("Note") in D03_NOTES and x.get("Price2") is not None]
        else:  # the households' (C) subscriptions
            keep = [{**_rec(x), "p": x.get("Price1")} for x in live if x.get("Note") in D01_NOTES]
        if keep:
            self.c[kind.lower()] = keep
            self.c[kind.lower() + "_at"] = time.time()
        self._save()

    @staticmethod
    def _valid(recs: list[dict[str, Any]], at: str) -> list[dict[str, Any]]:
        return [r for r in recs if (r["from"] or "") <= at and (not r["to"] or r["to"] > at)]

    def detect(self, hist: dict[str, float], spot: dict[str, float], tz: Any, now: datetime) -> dict[str, Any] | None:
        """{best: {gln, name}, sure, others: [...], days} - or None: no list yet, too few days, or no tariff in the price."""
        d03 = self.c.get("d03") or []
        if not d03 or not hist or not spot:
            return None
        start = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H")
        rows = []
        for k, v in hist.items():
            if not (start <= k < now.strftime("%Y-%m-%dT%H")):
                continue
            t = datetime.strptime(k, "%Y-%m-%dT%H").replace(tzinfo=tz)
            s = spot.get(t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H"))
            if s is not None:
                rows.append((t, v - VAT * s))
        days = len({t.date() for t, _ in rows})
        if days < MIN_DAYS:
            return {"days": days, "need": MIN_DAYS}
        # One typical day: per hour of the day, the median over the weeks - noise from single hours (a spot spike, a
        # quarter-hour price) averages out, and every hour of the day counts the same, the dear evening ones too.
        def day_of(miss: list[tuple[int, float]]) -> list[float]:
            by: dict[int, list[float]] = {}
            for h, m in miss:
                by.setdefault(h, []).append(m)
            return [statistics.median(v) for _, v in sorted(by.items())] if len(by) == 24 else []

        def spread(prof: list[float]) -> float:
            off = statistics.median(prof)
            return statistics.fmean(abs(x - off) for x in prof)

        base = spread(day_of([(t.hour, r) for t, r in rows]) or [0.0])
        score: dict[str, tuple[float, str, tuple]] = {}
        for gln in {r["gln"] for r in d03}:
            mine = [r for r in d03 if r["gln"] == gln]
            for code in {r["code"] for r in mine}:
                recs = [r for r in mine if r["code"] == code]
                miss: list[tuple[int, float]] = []
                shape = None
                for t, r in rows:
                    v = self._valid(recs, t.replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%S"))
                    if not v:
                        continue
                    shape = shape or tuple(v[0]["p"])
                    miss.append((t.hour, r - VAT * float(v[0]["p"][t.hour] or 0)))
                prof = day_of(miss) if len(miss) >= len(rows) * 0.9 else []
                if not prof:
                    continue
                err = spread(prof)
                if gln not in score or err < score[gln][0]:
                    score[gln] = (err, recs[0]["name"], shape)
        if not score:
            return None
        ranked = sorted(score.items(), key=lambda kv: kv[1][0])
        best_gln, (best, name, shape) = ranked[0]
        # companies with the very same tariff can't be told apart by the price - they are the others
        others = [(g, e, n) for g, (e, n, sh) in ranked[1:]]
        same = [n for g, e, n in others if score[g][2] == shape]
        rival = next(((g, e, n) for g, e, n in others if score[g][2] != shape), None)
        if best > base * 0.6:  # hardly better than no tariff at all: the price has none (or a flat one) in it
            return {"days": days, "none": True}
        sure = not same and (rival is None or rival[1] - best >= LEAD_KR)
        return {"days": days, "best": {"gln": best_gln, "name": name}, "sure": sure,
                "others": [{"gln": g, "name": n} for g, e, n in others[:3]], "err": round(best, 4), "base": round(base, 4)}

    def subscription(self, gln: str | None, panels: bool, at: datetime) -> dict[str, Any] | None:
        """The grid company's subscription a month, incl. VAT: {name, kr} - C household, or C self-producer with panels."""
        if not gln:
            return None
        now = at.strftime("%Y-%m-%dT%H:%M:%S")
        recs = self._valid([r for r in self.c.get("d01") or [] if r["gln"] == gln], now)
        want = r"egenprod" if panels else r"forbrug"
        pick = next((r for r in recs if re.search(want, r["note"], re.I)), None) or next((r for r in recs if re.search(r"forbrug", r["note"], re.I)), None)
        if not pick or pick["p"] is None:
            return None
        return {"note": pick["note"], "kr": round(float(pick["p"]) * VAT, 2)}

    def energinet(self, at: datetime) -> dict[str, float]:
        """Energinet's charges in force now, excl. VAT: elafgift, system and transmission tariff (kr/kWh), subscription
        (kr a month). Only what the price list has."""
        now = at.strftime("%Y-%m-%dT%H:%M:%S")
        out: dict[str, float] = {}
        for code, key in TSO_CODES.items():
            r = next((x for x in self._valid([x for x in self.c.get("tso") or [] if x.get("code") == code], now)), None)
            if r and isinstance(r.get("p"), (int, float)):
                out[key] = float(r["p"])
        return out

    def dso_hours(self, gln: str | None, at: datetime) -> list[float] | None:
        """The grid company's tariff for each hour of the day now (kr/kWh excl. VAT), or None."""
        if not gln:
            return None
        recs = self._valid([r for r in self.c.get("d03") or [] if r["gln"] == gln], at.strftime("%Y-%m-%dT%H:%M:%S"))
        r = next((x for x in recs if x["note"] == "Nettarif C time"), None) or (recs[0] if recs else None)
        if not r or any(v is None for v in r["p"]):
            return None
        return [float(v) for v in r["p"]]

    def names(self) -> list[dict[str, str]]:
        """Every company in the list, for the one-tap choice."""
        seen: dict[str, str] = {}
        for r in self.c.get("d03") or []:
            seen.setdefault(r["gln"], r["name"])
        return sorted(({"gln": g, "name": n} for g, n in seen.items()), key=lambda x: x["name"].lower())
