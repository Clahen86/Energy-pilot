"""Deals that pay for (almost) no import in some hours - Australia's GloBird ZEROHERO: "$1/Day when imports are
0.03 kWh/hour or less, between 6pm-9pm" - and a bonus on what is sold in those hours ("Super Export Credit: 10
cents/kWh applies to the first 15 kWh of exports between 6pm-9pm"). #208 on GitHub.

The rules come with the plan in the AER's product data (au_plans.py: its "incentives", plain text in a set form).
Only for the deal the owner picked as their own (Settings → electricity price → "Your deal"). Then, by itself:
- the plan counts the credit as worth keeping the battery for (each kWh it would buy in the hours costs its share),
  and the export bonus on top of the sell price in its hours;
- while the battery covers the house in those hours, it gives a little more than the house uses, so the meter
  never turns to buying when the kettle starts - the margin learned: up after an hour that came close, down slowly
  after calm days.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any

BIAS_START, BIAS_MIN, BIAS_MAX, BIAS_UP, BIAS_DOWN = 100, 50, 400, 50, 10

_T = r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?"


def _mins(h: str, m: str | None, ap: str | None) -> int:
    v = int(h) % 12 + (12 if (ap or "").lower() == "pm" else 0) if ap else int(h)
    return min(1440, v * 60 + int(m or 0))


def _window(text: str) -> tuple[int, int] | None:
    m = re.search(_T + r"\s*(?:-|–|to)\s*" + _T, text, re.I)
    if not m:
        return None
    f, t = _mins(m.group(1), m.group(2), m.group(3) or m.group(6)), _mins(m.group(4), m.group(5), m.group(6))
    return (f, t or 1440) if f != t else None


def parse(incentives: list[dict[str, Any]] | None) -> dict[str, Any]:
    """{"zero": {from, to, kwh_h, credit}, "xbonus": {from, to, rate, cap_kwh}} - only what could be read."""
    out: dict[str, Any] = {}
    for inc in incentives or []:
        text = " ".join(str(inc.get(k) or "") for k in ("displayName", "description", "eligibility"))
        low = text.lower()
        win = _window(text)
        if not win:
            continue
        if "import" in low and (lim := re.search(r"(\d+(?:\.\d+)?)\s*kwh\s*/\s*(?:hour|hr|h)\b", low)) and \
                (cr := re.search(r"\$\s*(\d+(?:\.\d+)?)\s*/\s*day", low)) and "critical" not in low:
            out["zero"] = {"from": win[0], "to": win[1], "kwh_h": float(lim.group(1)), "credit": float(cr.group(1))}
        elif "export" in low and "critical" not in low and (r := re.search(r"(\d+(?:\.\d+)?)\s*(cents?|c)\s*/\s*kwh", low)):
            cap = re.search(r"first\s+(\d+(?:\.\d+)?)\s*kwh", low)
            out["xbonus"] = {"from": win[0], "to": win[1], "rate": float(r.group(1)) / 100,
                             "cap_kwh": float(cap.group(1)) if cap else None}
    return out


def deal(eng: Any) -> dict[str, Any] | None:
    """The owner's own deal, when it is one of these (an Australian plan they picked)."""
    tf = getattr(eng.ov, "tariffs", None)
    cur = eng.ov.settings.get("tariff_current")
    if tf is None or not cur:
        return None
    d = next((x for x in (tf.c.get("sched") or []) if x.get("id") == cur), None)
    return d if d and (d.get("zero") or d.get("xbonus")) else None


def _in(rule: dict[str, Any], t: datetime) -> bool:
    m = t.hour * 60 + t.minute
    a, b = rule["from"], rule["to"]
    return a <= m < b if a < b else (m >= a or m < b)


def apply(hours: list[Any], d: dict[str, Any] | None, tz: Any) -> None:
    """The plan's hours: the credit spread over what the house would buy in its hours (so the battery is kept for
    them), and the export bonus on the sell price in its hours."""
    if not d:
        return
    z, x = d.get("zero"), d.get("xbonus")
    if z:
        days: dict[Any, list[Any]] = {}
        for h in hours:
            lt = h.start.astimezone(tz)
            if _in(z, lt):
                days.setdefault(lt.date(), []).append(h)
        for hs in days.values():
            need = sum(max(0.0, h.house - h.sun) for h in hs)
            if need > 0.05:
                for h in hs:
                    h.price = round(h.price + z["credit"] / max(need, 0.5), 5)
    if x:
        for h in hours:
            if _in(x, h.start.astimezone(tz)):
                h.sell = round(h.sell + x["rate"], 5)


class Margin:
    """The little extra the battery gives in the zero-import hours, learned from what was bought there."""

    def __init__(self, ov: Any) -> None:
        self.ov = ov
        self.hour: str | None = None
        self.kwh = 0.0
        self.t: float | None = None
        self.calm = 0

    @property
    def w(self) -> int:
        try:
            return int(min(BIAS_MAX, max(BIAS_MIN, float(self.ov.settings.get("zero_margin_w") or BIAS_START))))
        except (TypeError, ValueError):
            return BIAS_START

    def see(self, rule: dict[str, Any], now: datetime, grid_w: float | None) -> None:
        """Each round in the hours: what was bought is added up per hour; an hour that came within a third of the
        limit raises the margin, an hour well under it (a few in a row) lowers it a little."""
        key = now.strftime("%Y-%m-%d %H")
        t = time.time()
        if key != self.hour:
            if self.hour is not None:
                self._judge(rule)
            self.hour, self.kwh, self.t = key, 0.0, t
            return
        if grid_w is not None and self.t is not None:
            self.kwh += max(0.0, grid_w) / 1000 * min(300.0, t - self.t) / 3600
        self.t = t

    def _judge(self, rule: dict[str, Any]) -> None:
        lim = rule.get("kwh_h") or 0.03
        w = self.w
        if self.kwh > lim * 0.66:
            self.ov.save({"zero_margin_w": min(BIAS_MAX, w + BIAS_UP)})
            self.calm = 0
        elif self.kwh < lim * 0.2:
            self.calm += 1
            if self.calm >= 3:
                self.ov.save({"zero_margin_w": max(BIAS_MIN, w - BIAS_DOWN)})
                self.calm = 0


def now_rule(eng: Any, now: datetime) -> dict[str, Any] | None:
    """The zero-import rule when its hours are now."""
    d = deal(eng) if eng is not None else None
    z = (d or {}).get("zero")
    return z if z and _in(z, now) else None
