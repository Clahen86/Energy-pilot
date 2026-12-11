"""The last two days, every 5 minutes: what Energy Pilot saw, planned and did - sent with a report, so a problem can
be replayed afterwards (the car charging at the dear hour, say). Small (about 100 KB) and kept on disk over restarts.
Only numbers and modes - no names."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from collections import deque
from pathlib import Path
import time
from typing import Any

KEEP = 48 * 12  # two days of 5-minute rounds
SAVE_EVERY = 1800


def _r(v: Any) -> Any:
    return round(v, 2) if isinstance(v, float) else v


def snapshot(ov: Any, eng: Any, ctl: Any) -> dict[str, Any]:
    """One round: the flows, this slot's price and forecast, the plan's choice and what each part was told."""
    f = ov.flow() or {}
    res = (eng.result if eng else None) or {}
    b, car = res.get("battery") or {}, res.get("car") or {}
    row: dict[str, Any] = {"t": int(time.time())}
    row.update({k: _r(f.get(k)) for k in ("pv", "house", "battery", "soc", "grid", "ev", "plug") if f.get(k) is not None})
    row.update({k: _r(v) for k, v in (getattr(eng, "now_slot", None) or {}).items()})
    if b:
        row["plan"] = b.get("now")
        row["target"] = _r(b.get("target"))
    if car:
        try:
            row["car_plan"] = bool(car.get("hours")) and datetime.fromisoformat(car["hours"][0]) <= datetime.now(timezone.utc)
        except (TypeError, ValueError):
            pass
    if ctl:
        try:
            wants = ctl.intents()
        except Exception:  # noqa: BLE001 - the timeline never stops a round
            wants = {}
        row["do"] = {p: [ctl.mode(p), (w or {}).get("intent")] for p, w in wants.items() if w}
        # What became of the battery's last order: sent and taken ("ok"), refused, or not seen to take - and how many
        # of its values the inverter shows back (planned -> sent -> confirmed, for the day's strip)
        prev = (getattr(ctl, "last", None) or {}).get("battery") or {}
        res = prev.get("result")
        now_want = (wants.get("battery") or {}).get("intent") if isinstance(wants, dict) else None
        if isinstance(res, str) and prev.get("intent") == now_want:  # only the result of this very order
            conf = prev.get("confirm") or {}
            row["sent"] = ["ok" if res == "ok" else "nc" if res == "not_confirmed" else "fail",
                           int(conf.get("confirmed") or 0), int(conf.get("unseen") or 0)]
        if getattr(ctl, "car_why", ""):
            row["car_why"] = ctl.car_why
    return row


class Timeline:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.rows: deque = deque(maxlen=KEEP)
        self._saved = time.time()
        try:
            for line in path.read_text(errors="replace").splitlines()[-KEEP:]:
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    continue  # a broken line (the power went mid-write): skipped, the rest kept
        except OSError:
            pass

    def add(self, row: dict[str, Any]) -> None:
        self.rows.append(row)
        if time.time() - self._saved > SAVE_EVERY:
            self.save()

    def save(self) -> None:
        self._saved = time.time()
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in self.rows))
            tmp.replace(self.path)
        except OSError:
            pass

    def last(self, hours: float = 48) -> list[dict[str, Any]]:
        since = time.time() - hours * 3600
        return [r for r in self.rows if r.get("t", 0) >= since]


def today(rows: Any, tz: Any, now: datetime | None = None, keep: int = 5) -> list[dict[str, Any]]:
    """What Energy Pilot did with the battery today, in plain runs: charged from the grid, held the power, sold - from
    when to when, the level before and after, the price, and whether the battery really did it (measured). Only runs of
    at least 10 minutes; "normal" (the battery's own way) isn't listed. The newest `keep`."""
    now = now or datetime.now(tz)
    day0 = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    runs: list[dict[str, Any]] = []
    for r in rows:
        t = r.get("t") or 0
        if t < day0:
            continue
        mode, want = ((r.get("do") or {}).get("battery") or [None, None])[:2]
        if want not in ("charge", "hold", "export"):
            want = None
        last = runs[-1] if runs else None
        if last and last["do"] == want and last["mode"] == mode and t - last["_t1"] <= 600:
            last["_t1"], last["_rows"] = t, last["_rows"] + [r]
            continue
        runs.append({"do": want, "mode": mode, "_t0": t, "_t1": t, "_rows": [r]})
    # The same order again after a short break (a few minutes of "normal" while the plan's slot changed): one run - five
    # "kept the power" lines in a morning read as noise
    merged: list[dict[str, Any]] = []
    short = lambda r: r["_t1"] - r["_t0"] < (1200 if r["do"] == "hold" else 300)  # a hold of a few minutes: only the slot changing
    for run in (r for r in runs if r["do"] is not None and not short(r)):
        last = merged[-1] if merged else None
        if last and last["do"] == run["do"] and last["mode"] == run["mode"] and run["_t0"] - last["_t1"] <= 2700:
            last["_t1"], last["_rows"] = run["_t1"], last["_rows"] + run["_rows"]
        else:
            merged.append(dict(run))
    out = []
    for run in merged:
        if run["_t1"] - run["_t0"] < (1200 if run["do"] == "hold" else 600):  # a short hold is only the slot changing
            continue
        rs = run["_rows"]
        bat = [x.get("battery") for x in rs if isinstance(x.get("battery"), (int, float))]
        if run["do"] == "charge":
            hit = [b > 200 for b in bat]
        elif run["do"] == "export":
            hit = [b < -200 for b in bat]
        else:
            hit = [b > -300 for b in bat]  # held: not running down
        prices = [x.get("base_price", x.get("price")) for x in rs if isinstance(x.get("base_price", x.get("price")), (int, float))]
        sent = [x["sent"] for x in rs if isinstance(x.get("sent"), list) and x["sent"]]
        kinds = [x[0] for x in sent]
        # sent: taken at the end of the run; "fixed" when it failed on the way and was taken again (recovered)
        sent_end = kinds[-1] if kinds else None
        fixed = bool(kinds) and sent_end == "ok" and any(k != "ok" for k in kinds)
        seen = (sent[-1][1] > 0) if sent and sent_end == "ok" else None
        out.append({
            "from": datetime.fromtimestamp(run["_t0"] // 300 * 300, tz).strftime("%H:%M"),  # on the 5 minutes
            "to": datetime.fromtimestamp((run["_t1"] + 300) // 300 * 300, tz).strftime("%H:%M"),
            "do": run["do"], "mode": run["mode"],
            "soc_from": _r(rs[0].get("soc")), "soc_to": _r(rs[-1].get("soc")),
            "price": round(sum(prices) / len(prices), 3) if prices else None,
            "ok": (sum(hit) >= 0.6 * len(hit)) if (hit and run["mode"] == "control") else None,
            "kw": round(sum(bat) / len(bat) / 1000, 2) if bat else None,  # what the battery really did (+ in, - out)
            **({"sent": sent_end, "fixed": fixed, "seen": seen} if run["mode"] == "control" and sent_end else {}),
        })
    return out[-keep:]


def next_step(result: dict[str, Any] | None, sells_sun: bool = False) -> dict[str, Any] | None:
    """The plan's next change for the battery: what it will do, from when to when (charge, hold, sell or normal)."""
    from .engine import shown_action

    b = (result or {}).get("battery") or {}
    steps = [{**x, "action": shown_action(x, sells_sun)} for x in b.get("steps") or []]
    kind = {"charge_grid": "charge", "export": "export", "hold": "hold"}
    if not steps:
        return None
    first = kind.get(steps[0].get("action"), "normal")
    for i, s in enumerate(steps[1:], 1):
        k = kind.get(s.get("action"), "normal")
        if k != first:
            j = i
            while j + 1 < len(steps) and kind.get(steps[j + 1].get("action"), "normal") == k:
                j += 1
            try:
                end = datetime.fromisoformat(steps[j]["t"]).timestamp() + (b.get("slot_min") or 60) * 60
            except (KeyError, TypeError, ValueError):
                return None
            return {"t": s["t"], "do": k, "until": datetime.fromtimestamp(end, timezone.utc).isoformat()}
    return None
