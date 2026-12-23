"""Power tariffs that keep themselves current - fetched from the official sources, never typed in by the developer.

- Flanders: the regulator (Vlaamse Nutsregulator) puts each year's distribution tariffs in one workbook on its tariff
  page ("Distributienettarieven elektriciteit 2027.xlsx"). Its overview sheet has the capacity tariff per Fluvius area
  for a digital meter, incl. 6 % VAT, per kW a year. The page is read once a month; a new year's workbook is found
  by its name. The workbook is read with the standard library (an .xlsx is a zip of XML).
- Sweden: the grid companies that publish their tariffs in the national standard (RISE Eltariff-API) are listed in
  one catalogue (eltariff.deplide.org). Each one's /tariffs gives its household plans: the demand charge's price,
  how many peaks are averaged, the hours and the seasons. Read once a day; a company that joins comes along by itself.

What can't be read (a changed layout, a company that isn't in the catalogue, a plan EP can't represent) is left out:
the last known values stay, and the settings say how old a price is.
"""

from __future__ import annotations

import io
import json
import logging
import re
import time
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from typing import Any

import aiohttp

from . import safefile

_LOGGER = logging.getLogger(__name__)
VNR_PAGE = "https://www.vlaamsenutsregulator.be/elektriciteit-en-aardgas/nettarieven/hoeveel-bedragen-de-distributienettarieven"
RISE_CATALOGUE = "https://eltariff.deplide.org/tariffcatalogue/all"
MONTH = 30 * 86400
DAY = 86400
UA = {"User-Agent": "Mozilla/5.0 (compatible; EnergyPilot)"}
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


# ---------- Flanders ----------

def _sheet_rows(data: bytes, want: str) -> list[dict[str, str]]:
    """The rows of the first sheet whose name contains `want`, as {column letter: text}."""
    z = zipfile.ZipFile(io.BytesIO(data))
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    for s in wb.find("m:sheets", _NS):
        if want.lower() not in (s.get("name") or "").lower():
            continue
        target = rels[s.get(f"{{{_NS['r']}}}id")].lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        rows = []
        for row in ET.fromstring(z.read(target)).iter(f"{{{_NS['m']}}}row"):
            cells = {}
            for c in row.findall("m:c", _NS):
                col = re.match(r"[A-Z]+", c.get("r") or "")
                v = c.find("m:v", _NS)
                if not col:
                    continue
                if v is not None:
                    cells[col.group()] = shared[int(v.text)] if c.get("t") == "s" else (v.text or "")
                elif (inl := c.find("m:is", _NS)) is not None:
                    cells[col.group()] = "".join(x.text or "" for x in inl.iter(f"{{{_NS['m']}}}t"))
            rows.append(cells)
        return rows
    return []


def flanders_from_workbook(data: bytes) -> dict[str, float]:
    """{area: € per kW a year incl. VAT} for a digital meter - or {} when the layout isn't the one known."""
    rows = _sheet_rows(data, "Overzicht laagspanning")
    areas: dict[str, str] = {}
    for r in rows:
        named = {col: v for col, v in r.items() if isinstance(v, str) and v.strip().lower().startswith("fluvius")}
        if len(named) >= 4:
            areas = {col: re.sub(r"\s+", " ", v.strip())[len("fluvius"):].strip() for col, v in named.items()}
            break
    if not areas:
        return {}
    incl = False
    for r in rows:
        text = " ".join(str(v) for v in r.values() if v).lower()
        if "inclusief" in text and "digitale meter" in text:
            incl = True
            continue
        if incl and "capaciteitstarief" in text and "kw" in text:
            out = {}
            for col, name in areas.items():
                try:
                    out[name] = round(float(r.get(col) or ""), 2)
                except ValueError:
                    continue
            return out if len(out) >= 4 and all(10 < v < 200 for v in out.values()) else {}
    return {}


def flanders_kwh_from_workbook(data: bytes) -> dict[str, float]:
    """{area: the network's "Totaal kWh-tarief" in c€/kWh excl. VAT} for a digital meter - {} when the layout isn't the
    one known. The same overview sheet as the capacity tariff, so a new year's kWh price comes by itself too (#306)."""
    rows = _sheet_rows(data, "Overzicht laagspanning")
    areas: dict[str, str] = {}
    for r in rows:
        named = {col: v for col, v in r.items() if isinstance(v, str) and v.strip().lower().startswith("fluvius")}
        if len(named) >= 4:
            areas = {col: re.sub(r"\s+", " ", v.strip())[len("fluvius"):].strip() for col, v in named.items()}
            break
    if not areas:
        return {}
    excl = False
    for r in rows:
        text = " ".join(str(v) for v in r.values() if v).lower()
        if "btw" in text and "meter" in text:
            excl = "exclusief" in text and "digitale" in text
            continue
        label = str(r.get("B") or "").strip().lower()
        if excl and label == "totaal kwh-tarief" and "mwh" in text:
            out = {}
            for col, name in areas.items():
                try:
                    out[name] = round(float(r.get(col) or "") / 10, 5)  # €/MWh -> c€/kWh
                except ValueError:
                    continue
            return out if len(out) >= 4 and all(1 < v < 20 for v in out.values()) else {}
    return {}


# ---------- Sweden ----------

_HOUSEHOLD = re.compile(r"(?<!\d)(16|20|25|35|50|63)\s*a\b|småhus|villa|lägenhet|hushåll|standard", re.I)
_NOT = re.compile(r"över 63|kv\b|högspänning|hogspanning|företag över|(?<!\d)(80|100|125|160|200)\s*a\b", re.I)


def _months(frm: str, to: str) -> set[int]:
    """The calendar months a period covers (fromIncluding .. toExcluding, dates)."""
    try:
        a, b = date.fromisoformat(frm[:10]), date.fromisoformat((to or "9999-12-31")[:10])
    except ValueError:
        return set()
    out, y, m = set(), a.year, a.month
    for _ in range(24):
        if date(y, m, 1) >= b:
            break
        out.add(m)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def plan_from_rise(t: dict[str, Any], today: date) -> dict[str, Any] | None:
    """One RISE tariff as EP's model: {price, off, peaks, months, days, from, to} - None when EP can't represent it
    (no demand charge, two charges at once, two daily windows, a 15-minute peak with several peaks …)."""
    vp = t.get("validPeriod") or {}
    if t.get("direction") not in (None, "consumption"):
        return None
    if not (str(vp.get("fromIncluding") or "") <= today.isoformat() < str(vp.get("toExcluding") or "9999")):
        return None
    comps = [c for c in ((t.get("powerPrice") or {}).get("components") or []) if c.get("type") == "peak"]
    if not comps:
        return None
    priced: list[tuple[float, set[int], dict[str, Any]]] = []
    spans: list[tuple[str, str]] = []
    for c in comps:
        p = (c.get("price") or {}).get("priceIncVat")
        cv = c.get("validPeriod") or vp
        if not isinstance(p, (int, float)) or p <= 0:
            return None
        a, b = str(cv.get("fromIncluding") or "")[:10], str(cv.get("toExcluding") or "9999-12-31")[:10]
        priced.append((float(p), _months(a, b), c))
        spans.append((a, b))
    # two components valid on the same day are two charges added up (a base and a winter charge): not representable.
    # (The same winter charge repeated year after year is one charge.)
    for i, (a1, b1) in enumerate(spans):
        for a2, b2 in spans[i + 1:]:
            if a1 < b2 and a2 < b1:
                return None
    rules = {json.dumps([c.get("peakIdentificationSettings"), c.get("recurringPeriods")], sort_keys=True) for _, _, c in priced}
    if len(rules) != 1:
        return None
    c0 = priced[0][2]
    pis = c0.get("peakIdentificationSettings") or {}
    if pis.get("peakDuration") != "PT1H":
        return None
    peaks = int(pis.get("numberOfPeaksForAverageCalculation") or 1)
    rp = c0.get("recurringPeriods") or []
    if len(rp) != 1 or len(rp[0].get("activePeriods") or []) != 1:
        return None
    ap = rp[0]["activePeriods"][0]
    inc = set((ap.get("calendarPatternReferences") or {}).get("include") or [])
    days = "weekdays" if inc == {"weekdays"} else "all" if inc & {"all", "weekends"} or inc == {"weekdays", "weekends"} or not inc else None
    if days is None:
        return None
    prices = sorted({p for p, _, _ in priced}, reverse=True)
    if len(prices) > 2:
        return None
    main = set().union(*(m for p, m, _ in priced if p == prices[0]))
    covered = set().union(*(m for _, m, _ in priced))
    months = [] if len(prices) == 1 and len(covered) >= 12 else sorted(main)
    return {"price": prices[0], "off": prices[1] if len(prices) == 2 else None, "peaks": peaks, "months": months,
            "days": days, "from": str(ap.get("fromIncluding") or "00:00")[:5], "to": str(ap.get("toExcluding") or "00:00")[:5]}


def sweden_from_rise(company: str, tariffs: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """The household plans EP can represent, one per plan (the latest valid one of each)."""
    out: dict[str, dict[str, Any]] = {}
    for t in tariffs:
        if (t.get("companyName") or company) != company:
            continue
        name = str(t.get("name") or "")
        if not _HOUSEHOLD.search(name) or _NOT.search(name):
            continue
        try:
            plan = plan_from_rise(t, today)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue  # one odd plan: the others still come
        if plan:
            out[str(t.get("product") or name)] = {"name": f"{company} – {name}", "company": company,
                                                 "product": str(t.get("product") or name), **plan}
    return list(out.values())


class AutoTariffs:
    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "energy_pilot_autotariffs.json"
        try:
            self.c: dict[str, Any] = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.c = {}
        if not isinstance(self.c, dict):
            self.c = {}
        self._publish()

    def _publish(self) -> None:
        """Flanders' kWh network prices per year, for sources.be_auto (no workbook yet: its built-in ones stay)."""
        from . import sources

        sources.BE_NET_LIVE.clear()
        for y, v in (self.c.get("be") or {}).items():
            if str(y).isdigit() and isinstance(v, dict) and v.get("kwh"):
                sources.BE_NET_LIVE[int(y)] = dict(v["kwh"])

    def _save(self) -> None:
        try:
            safefile.write_json(self.path, self.c)
        except OSError:
            pass

    async def refresh(self, country: str | None) -> None:
        no_kwh = any(isinstance(v, dict) and "kwh" not in v for v in (self.c.get("be") or {}).values())
        if country == "BE" and (time.time() - self.c.get("be_at", 0) > MONTH or no_kwh):  # an older cache: read again
            self.c["be_at"] = time.time()
            await self._flanders()
            self._save()
            self._publish()
        if country == "SE" and time.time() - self.c.get("se_at", 0) > DAY:
            self.c["se_at"] = time.time()
            await self._sweden()
            self._save()

    async def _flanders(self) -> None:
        try:
            async with aiohttp.ClientSession(headers=UA, timeout=aiohttp.ClientTimeout(total=60)) as s:
                async with s.get(VNR_PAGE) as r:
                    html = await r.text() if r.status == 200 else ""
                links = re.findall(r'href="([^"]*Distributienettarieven%20elektriciteit%20(\d{4})\.xlsx[^"]*)"', html)
                years = self.c.setdefault("be", {})
                for url, year in sorted(set(links), key=lambda x: x[1], reverse=True)[:2]:  # this year's and next year's
                    if year in years and years[year].get("url") == url and "kwh" in years[year]:
                        continue
                    async with s.get(url.replace("&amp;", "&")) as r:
                        data = await r.read() if r.status == 200 else b""
                    areas = flanders_from_workbook(data) if data else {}
                    if areas:
                        years[year] = {"areas": areas, "kwh": flanders_kwh_from_workbook(data), "url": url, "at": time.time()}
                    else:
                        _LOGGER.warning("Flanders tariffs %s: the workbook's layout has changed - keeping the last ones", year)
        except Exception:  # noqa: BLE001 - tried again next month
            _LOGGER.debug("Flanders tariffs failed", exc_info=True)

    async def _sweden(self) -> None:
        today = datetime.now().date()
        try:
            async with aiohttp.ClientSession(headers=UA, timeout=aiohttp.ClientTimeout(total=60)) as s:
                async with s.get(RISE_CATALOGUE) as r:
                    cat = await r.json(content_type=None) if r.status == 200 else []
                by_url: dict[str, set[str]] = {}
                for e in cat if isinstance(cat, list) else []:
                    if e.get("apiUrl") and e.get("companyName"):
                        by_url.setdefault(str(e["apiUrl"]).rstrip("/"), set()).add(str(e["companyName"]))
                plans: list[dict[str, Any]] = []
                for url, companies in by_url.items():
                    try:
                        async with s.get(url + "/tariffs") as r:
                            data = await r.json(content_type=None) if r.status == 200 else {}
                    except Exception:  # noqa: BLE001 - one company down: the others still come
                        continue
                    tariffs = data.get("tariffs") if isinstance(data, dict) else None
                    for company in sorted(companies):
                        plans += sweden_from_rise(company, tariffs or [], today)
                if plans:  # nothing at all (the catalogue down): the last ones stay
                    self.c["se"] = {"plans": sorted(plans, key=lambda p: p["name"].lower()), "at": time.time()}
        except Exception:  # noqa: BLE001 - tried again tomorrow
            _LOGGER.debug("Sweden's tariffs failed", exc_info=True)

    def flanders(self, year: int) -> dict[str, Any] | None:
        """This year's areas (or the newest before it), with the year they are for."""
        known = {int(y): v for y, v in (self.c.get("be") or {}).items() if str(y).isdigit()}
        ys = sorted(y for y in known if y <= year)
        return {"year": ys[-1], "areas": known[ys[-1]]["areas"]} if ys else None

    def sweden(self) -> dict[str, Any] | None:
        se = self.c.get("se")
        return se if se and se.get("plans") else None
