"""A heat pump told when power is cheap: SG Ready's "run more now" (or a hot-water boost) - the sun it would otherwise
sell, and later cheap hours once it has shown that it pays.

The heat pump keeps its own temperatures, schedule and safety: Energy Pilot only closes the one contact that says
"recommended to run more" (SG Ready 0/1 - the pump itself decides how much extra it heats). The other contact is never
touched for that; it is only used for a pause, and only when the owner says yes to it.

  * The sun first: selling at least START_W for START_S, the battery not emptying itself into it, not cold outside.
    On at least MIN_ON_S, never more than MAX_ON_S, then REST_S in Normal. Ends on buying or a battery that empties.
  * A Shelly is told to switch itself off again when it is switched on (shelly.command: "Switch.Set" with toggle_after,
    Gen1 "relay/N" with timer) - it ends by itself even if Home Assistant or Energy Pilot is down. Another switch is
    only used for real once the owner has said it switches itself off (its own auto-off).
  * Measured honestly: one in four times it could start, it doesn't (a "holdback") - the same hour, the same weather
    and sun, but no boost. The house's (or the pump's own meter's) use in the hour after the start and the three after
    that are compared between the two: what the boost added, and what it saved afterwards. Only that difference counts -
    a sunny afternoon or a cold evening is in both.
  * Cheap hours from the grid: only after NEED boosts and NEED holdbacks on NEED_DAYS days, when what it saves
    afterwards is clearly above zero (the lower 95 % bound), and then only where the later hours are dearer by more
    than what is lost on the way (worked out from the measured added vs saved - the pump's real losses).
  * A pause (SG Ready 1/0, the other contact): offered only when the measurements show the house keeps heat, and used
    only after the owner said yes - in the day's dearest hours, never below LOCK_COLD_C, at most LOCK_MAX_S and
    LOCK_PER_DAY times a day, and only with a contact that switches itself off. It stops by itself again when its own
    measurements show it doesn't pay.
  * Normal on any doubt: no data, the switch gone, a restart while on, shadow, Stop - switched off at once.
"""

from __future__ import annotations

import logging
import math
import random
import re
from datetime import datetime, timedelta
from statistics import mean, median, pvariance
from typing import Any

_LOGGER = logging.getLogger("energy_pilot.heatpump")

MIN_ON_S = 15 * 60
MAX_ON_S = 60 * 60
REST_S = 30 * 60
START_W = 1000  # selling at least this much ...
START_S = 5 * 60  # ... for this long starts it
STOP_W = 300  # buying this much ...
STOP_S = 5 * 60  # ... for this long (after MIN_ON_S) ends it
DRAIN_W = 300  # the battery giving this much: the boost would run on the battery
COLD_C = 3.0  # colder than this outside: the pump's heating rod may join in - no boost
HOLD_SHARE = 0.25
DURING_H = 1.0
AFTER_H = 3.0
NEED = 20
NEED_DAYS = 10
MARGIN = 0.9  # cheap hours: the later hours must be dearer than what is lost on the way, with this to spare
LOCK_COLD_C = 5.0
LOCK_MAX_S = 60 * 60
LOCK_PER_DAY = 2
LOCK_REST_S = 3 * 3600
LOCK_DEAR = 1.5  # a pause only at 1.5 x the day's usual price or more ...
LOCK_IMPORT_W = 500  # ... while the house buys this much (the battery doesn't cover it)
LOCK_NEED = 10  # pauses measured before deciding they don't pay
LOCK_MIN_S = 10 * 60  # a pause is held at least this long before it is let go as usual (SG Ready's rule) - faults at once
REVERSE_N = 3  # the house using clearly less on this many boosts in a row: probably the pause contact
TIMER_PAD_S = 120
KEEP = 150
RISE_W = 300  # the house using this much more within MIN_ON_S of a boost: it answered

SG_WORDS = re.compile(r"sg[\s_-]?ready|smart[\s_-]?grid|(?:^|[._\s-])sgr?[\s_-]?[12ab](?:$|[._\s-])|"
                      r"(?:heat[\s_-]?pump|varmepumpe|w[aä]rmepumpe|warmtepomp|v[aä]rmepump|pompe[\s_-]?a[\s_-]?chaleur|pompa[\s_-]?di[\s_-]?calore)"
                      r"[\s_-]*(?:boost|pv|sg|ready)", re.I)
NOT_SG = re.compile(r"sg_ready_active|_active$|enable|aktiv|freigabe|status|state", re.I)
LOCK_WORDS = re.compile(r"(?:input|eingang|kontakt|contact|relay|rel[æa]|sg)[\s_-]?(?:1|a)(?:$|[^0-9a-z])|lock|sperr|sp[æa]r|evu|block", re.I)
BOOST_WORDS = re.compile(r"(?:input|eingang|kontakt|contact|relay|rel[æa]|sg)[\s_-]?(?:2|b)(?:$|[^0-9a-z])|boost|_pv|recommend|anbefal|empfehl", re.I)
DHW = re.compile(r"^(?:button\..*(?:activate_onetimecharge|one_?time_?(?:charge|dhw|hot_?water)|dhw_?boost|hot_?water_?boost)"
                 r"|switch\..*(?:temporary_lux|force_dhw(?:_mode)?|dhw_?boost|hot_?water_?boost|one_?time_?(?:charge|dhw)))$", re.I)
READBACK = re.compile(r"^sensor\..*(?:state_sg_ready|operating_mode_sg_ready|smart_grid_status|sg_ready_state|sg_ready_control)", re.I)


# ---------- finding it ----------

def find(registry: list[dict[str, Any]], devices: dict[str, dict[str, Any]], states: dict[str, Any],
         taken: set[str], dismissed: list[str]) -> list[dict[str, Any]]:
    """SG Ready contacts (a relay named for it, or a heat pump integration's own) and hot-water boosts in Home
    Assistant - one offer per device. The owner still says which contact it is before anything is switched."""
    by_dev: dict[str, list[str]] = {}
    for e in registry:
        eid = e.get("entity_id") or ""
        if e.get("disabled_by") or eid not in states or eid in taken or e.get("platform") == "mobile_app":
            continue
        name = str((states[eid].get("attributes") or {}).get("friendly_name") or "")
        text = (eid + " " + name).lower().replace(" ", "_")
        dom = eid.split(".")[0]
        if dom in ("switch", "input_boolean") and SG_WORDS.search(text) and not NOT_SG.search(eid) or DHW.search(eid):
            by_dev.setdefault(e.get("device_id") or eid, []).append(eid)
    rbs = [e for e in sorted(states) if READBACK.search(e)]
    readback = rbs[0] if len(rbs) == 1 else None  # more than one heat pump's: can't tell which is which
    out = []
    for dev, ids in by_dev.items():
        if dev in dismissed:
            continue
        d = devices.get(dev) or {}
        dname = str(d.get("name_by_user") or d.get("name") or "") or ids[0]
        sg = [i for i in ids if not DHW.search(i)]
        if sg:
            boost = next((i for i in sg if BOOST_WORDS.search(i) and not LOCK_WORDS.search(i)), None) or (sg[0] if len(sg) == 1 else None)
            lock = next((i for i in sg if i != boost and LOCK_WORDS.search(i)), None)
            if boost is None:  # a pair it can't tell apart: the owner picks
                boost = sorted(sg)[-1]
                lock = sorted(sg)[0] if len(sg) > 1 else None
            out.append({"device": dev, "kind": "heatpump", "name": dname, "icon": "heatpump", "lever": "sg",
                        "switch": boost, "lock": lock, "readback": readback})
        else:
            out.append({"device": dev, "kind": "heatpump", "name": dname, "icon": "heatpump", "lever": "dhw",
                        "switch": sorted(ids, key=lambda i: not i.startswith("button."))[0]})
    return sorted(out, key=lambda c: c["lever"] != "sg")


# ---------- what it learned ----------

def _ci(a: list[float], b: list[float]) -> tuple[float, float]:
    """mean(a) - mean(b) and its standard error."""
    va = pvariance(a) * len(a) / (len(a) - 1) if len(a) > 1 else 0.0
    vb = pvariance(b) * len(b) / (len(b) - 1) if len(b) > 1 else 0.0
    return mean(a) - mean(b), math.sqrt(va / len(a) + vb / len(b))


def learned(s: dict[str, Any]) -> dict[str, Any]:
    """What the boosts did, against the holdbacks: kWh added in the first hour, kWh saved in the three after - with
    the lower and upper 95 % bound of the saving. ok: enough of both, on enough days."""
    ev = [e for e in s.get("events") or [] if e.get("kind") in ("boost", "hold") and e.get("during") is not None]
    t = [e for e in ev if e["kind"] == "boost"]
    c = [e for e in ev if e["kind"] == "hold"]
    days = len({e["t0"][:10] for e in ev})
    out: dict[str, Any] = {"boosts": len(t), "holds": len(c), "days": days, "need": NEED, "ok": False}
    if len(t) < 2 or len(c) < 2:
        return out
    added, _ = _ci([e["during"] for e in t], [e["during"] for e in c])
    saved, se = _ci([e["after"] for e in c], [e["after"] for e in t])
    out.update({"added": round(added, 2), "saved": round(saved, 2), "saved_lo": round(saved - 1.96 * se, 2),
                "saved_hi": round(saved + 1.96 * se, 2)})
    out["ok"] = len(t) >= NEED and len(c) >= NEED and days >= NEED_DAYS
    return out


def cheap_ok(lr: dict[str, Any]) -> bool:
    """Cheap hours may be used: enough measured, a saving clearly above zero, and a boost that adds something."""
    return bool(lr.get("ok")) and lr.get("saved_lo", 0) > 0.05 and lr.get("added", 0) > 0.05


def keeps(lr: dict[str, Any]) -> float:
    """Of each kWh a boost adds, how much it saves afterwards - the lower bound (the pump's real losses)."""
    return max(0.0, min(1.2, lr["saved_lo"] / lr["added"])) if cheap_ok(lr) else 0.0


def savings(s: dict[str, Any], lr: dict[str, Any]) -> dict[str, float] | None:
    """Money saved by the boosts so far - only once it is measured well enough to say (low, middle, high)."""
    if not lr.get("ok"):
        return None
    t = [e for e in s.get("events") or [] if e.get("kind") == "boost" and e.get("pd") is not None and e.get("pa") is not None]
    if not t:
        return None

    def total(saved: float) -> float:
        return round(sum(saved * e["pa"] - lr["added"] * e["pd"] for e in t), 2)

    return {"lo": total(lr["saved_lo"]), "mid": total(lr["saved"]), "hi": total(lr["saved_hi"]), "n": len(t)}


def lock_learned(s: dict[str, Any]) -> dict[str, Any]:
    """The pauses: kWh not used during them and the extra after (against the house forecast), and money net."""
    ev = [e for e in s.get("events") or [] if e.get("kind") == "lock" and e.get("during") is not None]
    if not ev:
        return {"n": 0}
    net = sum(-e["during"] * (e.get("pd") or 0) - e["after"] * (e.get("pa") or 0) for e in ev)
    return {"n": len(ev), "net": round(net, 2), "pays": len(ev) < LOCK_NEED or net > 0}


def boost_hours(s: dict[str, Any]) -> set[str]:
    """The hours a boost ran (ISO hour starts) - kept out of what the house model learns."""
    return set(s.get("hours") or [])


# ---------- running it ----------

class HeatPump:
    def __init__(self) -> None:
        self._seen: set[str] = set()  # things already ticked since the start (a restart while on: off at once)
        self._recent: dict[str, list[tuple[datetime, float]]] = {}
        self.rand = random.random
        import asyncio

        self.lock = asyncio.Lock()  # one relay command at a time: Stop never races a start

    # --- helpers ---

    @staticmethod
    def _on(ha: Any, e: str | None) -> bool | None:
        st = (ha.states.get(e or "") or {}).get("state")
        return None if st in (None, "unavailable", "unknown") else st == "on"

    @staticmethod
    def _shelly(registry: list[dict[str, Any]], e: str) -> tuple[str, str, dict[str, Any]] | None:
        """(device_id, command, params-without-timer) to switch a Shelly channel on with a timer of its own."""
        r = next((x for x in registry if x.get("entity_id") == e), None) or {}
        if r.get("platform") != "shelly" or not r.get("device_id"):
            return None
        uid = str(r.get("unique_id") or "")
        if m := re.search(r"-switch:(\d+)$", uid):
            return r["device_id"], "Switch.Set", {"id": int(m.group(1)), "on": True}
        if m := re.search(r"-relay_(\d+)$", uid):
            return r["device_id"], f"relay/{m.group(1)}", {"turn": "on"}
        return None

    def can_expire(self, t: dict[str, Any], e: str | None, registry: list[dict[str, Any]], s: dict[str, Any] | None = None) -> bool:
        """The contact switches itself off again without Energy Pilot: a Shelly told so each time (Home Assistant
        2026.12's shelly.command - not when that failed here), or the owner said its own auto-off is set."""
        if not e:
            return False
        if t.get("auto_off_ok"):
            return True
        return self._shelly(registry, e) is not None and not (s or {}).get("shelly_fail")

    async def _turn_on(self, ha: Any, s: dict[str, Any], e: str, secs: int, registry: list[dict[str, Any]], timer_needed: bool) -> bool:
        sh = self._shelly(registry, e)
        if sh and not s.get("shelly_fail"):
            dev, cmd, params = sh
            params = {**params, ("toggle_after" if cmd == "Switch.Set" else "timer"): int(secs)}
            try:
                await ha.call_service("shelly", "command", {"device_id": dev, "command": cmd, "params": params})
                return True
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Heat pump: %s could not be switched on with a timer of its own (%s)", e, err)
                if re.search(r"not found|unknown|not exist|no such|unauthori|admin", str(err), re.I):
                    s["shelly_fail"] = True  # no shelly.command here (Home Assistant before 2026.12) or not allowed
                if timer_needed:
                    return False
        if e.startswith("button."):
            await ha.call_service("button", "press", {"entity_id": e})
            return True
        await ha.call_service("homeassistant", "turn_on", {"entity_id": e})
        return True

    @staticmethod
    def _avg(ctx: dict[str, Any], a: datetime, b: datetime, key: str) -> float | None:
        """The price (key) over a..b, each slot weighted by how much of it falls inside - None unless 90 % is covered."""
        tot = w = 0.0
        for h in ctx.get("hours") or []:
            x0, x1 = max(a, h["start"]), min(b, h["start"] + timedelta(hours=h["length"]))
            sec = (x1 - x0).total_seconds()
            if sec > 0 and h.get(key) is not None:
                tot += float(h[key]) * sec
                w += sec
        return tot / w if w >= 0.9 * (b - a).total_seconds() else None

    @staticmethod
    def _slot(ctx: dict[str, Any], when: datetime) -> dict[str, Any] | None:
        for h in ctx.get("hours") or []:
            if h["start"] <= when < h["start"] + timedelta(hours=h["length"]):
                return h
        return None

    def _cheap_now(self, ctx: dict[str, Any], now: datetime, k: float) -> bool:
        """A cheap hour worth storing heat in: among the day's cheapest quarter, and the hours after dearer by more
        than what the pump loses (k: kWh saved per kWh added)."""
        h = self._slot(ctx, now)
        day = [x for x in ctx.get("hours") or [] if now - timedelta(hours=1) < x["start"] < now + timedelta(hours=24)]
        pa = self._avg(ctx, now + timedelta(hours=DURING_H), now + timedelta(hours=DURING_H + AFTER_H), "price")
        pd = self._avg(ctx, now, now + timedelta(hours=DURING_H), "price")
        if not h or len(day) < 8 or pa is None or pd is None or k <= 0:
            return False
        q = sorted(x["price"] for x in day)[max(0, len(day) // 4 - 1)]
        return h["price"] <= q and pd < MARGIN * k * pa

    def _dear_now(self, ctx: dict[str, Any], now: datetime) -> bool:
        """Among the day's two dearest hours (hour averages - quarter-hour prices count by the hour) and well above usual."""
        by_h: dict[datetime, list[float]] = {}
        for x in ctx.get("hours") or []:
            if now - timedelta(hours=1) < x["start"] < now + timedelta(hours=24):
                by_h.setdefault(x["start"].replace(minute=0, second=0, microsecond=0), []).append(float(x["price"]))
        cur = by_h.get(now.replace(minute=0, second=0, microsecond=0))
        if not cur or len(by_h) < 8:
            return False
        avg = {k: mean(v) for k, v in by_h.items()}
        top = sorted(avg.values(), reverse=True)[:2]
        return mean(cur) >= LOCK_DEAR * median(avg.values()) and mean(cur) >= top[-1]

    @staticmethod
    def _own(t: dict[str, Any], ha: Any) -> float | None:
        if not t.get("power"):
            return None
        try:
            st = ha.states.get(t["power"]) or {}
            return float(st.get("state")) * (1000 if str((st.get("attributes") or {}).get("unit_of_measurement") or "").lower() == "kw" else 1)
        except (TypeError, ValueError):
            return None

    def _measure(self, t: dict[str, Any], s: dict[str, Any], ha: Any, ctx: dict[str, Any], now: datetime, step_s: float) -> None:
        """Each open event, from one source chosen when it opened (the pump's own meter, else the house against its
        forecast): kWh in its first hour and in the three after. Every second it covers is counted; an event with less
        than 80 % of its time covered is dropped - by that rule alone, decided before."""
        h = self._slot(ctx, now)
        house = (ctx["house"] / 1000 - h["house"]) if ctx.get("house") is not None and h is not None and h.get("house") is not None else None
        own = self._own(t, ha)
        total = (DURING_H + AFTER_H) * 3600
        keep = []
        for e in s.get("open") or []:
            t0 = datetime.fromisoformat(e["t0"])
            age = (now - t0).total_seconds()
            if age >= total:
                if e.get("cd", 0) >= 0.8 * DURING_H * 3600 and e.get("ca", 0) >= 0.8 * AFTER_H * 3600 and not e.get("spoilt"):
                    e["during"], e["after"] = round(e.pop("d", 0.0), 3), round(e.pop("a", 0.0), 3)
                    for k in ("cd", "ca"):
                        e.pop(k, None)
                    s["events"] = (s.get("events") or [])[-(KEEP - 1):] + [e]
                continue
            val = own / 1000 if e.get("src") == "own" and own is not None else house if e.get("src") == "house" else None
            if val is not None and step_s > 0:
                # split at the hour's boundary: the part before it is "during", after it "after"
                a0 = max(0.0, age - step_s)
                cut = DURING_H * 3600
                dur = max(0.0, min(age, cut) - a0)
                aft = step_s - dur
                aft = max(0.0, min(aft, total - max(a0, cut)))
                e["d"] = e.get("d", 0.0) + val * dur / 3600
                e["a"] = e.get("a", 0.0) + val * aft / 3600
                e["cd"] = e.get("cd", 0.0) + dur
                e["ca"] = e.get("ca", 0.0) + aft
            keep.append(e)
        s["open"] = keep

    def _open(self, t: dict[str, Any], s: dict[str, Any], ha: Any, kind: str, why: str, now: datetime, ctx: dict[str, Any]) -> bool:
        """A measured event - only when no other is being measured (they would blur each other) and its prices are known."""
        if s.get("open"):
            return False
        pkey = "sell" if why == "sun" else "price"
        pd = self._avg(ctx, now, now + timedelta(hours=DURING_H), pkey)
        pa = self._avg(ctx, now + timedelta(hours=DURING_H), now + timedelta(hours=DURING_H + AFTER_H), "price")
        if pd is None or pa is None:
            return False
        src = "own" if kind != "lock" and self._own(t, ha) is not None else "house"
        s["open"] = [{"t0": now.isoformat(), "kind": kind, "why": why, "temp": ctx.get("temp"), "src": src,
                      "pd": round(pd, 4), "pa": round(pa, 4)}]
        return True

    def _mark_hour(self, s: dict[str, Any], now: datetime) -> None:
        from datetime import timezone

        hour = now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat()
        hrs = list(s.get("hours") or [])
        if hour not in hrs:
            s["hours"] = (hrs + [hour])[-24 * 60:]

    async def release(self, ha: Any, s: dict[str, Any], save: Any = None, why: str = "stop", now: datetime | None = None,
                      fallback: str | None = None) -> bool:
        """The contact Energy Pilot switched on - whichever it was, even if the settings changed since - off now."""
        e = s.get("on_entity") or fallback
        if e and not e.startswith("button."):
            try:
                await ha.call_service("homeassistant", "turn_off", {"entity_id": e})
            except Exception:  # noqa: BLE001 - tried again next round (ownership kept)
                _LOGGER.warning("Heat pump: could not switch %s off", e, exc_info=True)
                return False
        now = now or datetime.now().astimezone()
        if s.get("mode") == "lock":
            s["lock_end"] = now.isoformat()
        s.update({"end_mode": s.get("mode"), "mode": None, "since": None, "by_us": False, "on_entity": None,
                  "end": now.isoformat(), "why": why, "imp_since": None, "restart_off": False})
        if save:
            save()
        return True

    # --- the round ---

    async def tick(self, ha: Any, t: dict[str, Any], s: dict[str, Any], now: datetime, ctx: dict[str, Any],
                   act: bool, registry: list[dict[str, Any]], dt_s: float = 30) -> None:
        async with self.lock:
            await self._tick(ha, t, s, now, ctx, act, registry, dt_s)

    async def _tick(self, ha: Any, t: dict[str, Any], s: dict[str, Any], now: datetime, ctx: dict[str, Any],
                    act: bool, registry: list[dict[str, Any]], dt_s: float = 30) -> None:
        tid, sw, lock = t["id"], t.get("switch"), t.get("lock") or None
        if lock == sw:
            lock = None  # one contact can't be both
        save = ctx.get("save")
        if tid not in self._seen:
            self._seen.add(tid)
            if s.get("by_us"):
                s["restart_off"] = True  # (kept until the contact is really off)
        last = s.get("last_tick")
        since_last = (now - datetime.fromisoformat(last)).total_seconds() if last else None
        gap = since_last is None or since_last > 3 * dt_s
        step = 0.0 if gap else min(since_last, 2 * dt_s)  # nothing counted over a gap
        s["last_tick"] = now.isoformat()
        if s.get("by_us") and (s.get("restart_off") or (s.get("on_entity") or sw) != (lock if s.get("mode") == "lock" else sw)):
            await self.release(ha, s, save, "restart" if s.get("restart_off") else "changed", now,
                               fallback=lock if s.get("mode") == "lock" else sw)
            return
        if s.get("for") != [sw, lock, t.get("power")]:  # other contacts or meter: what it learned was about others
            if s.get("for") is not None:
                for k in ("events", "open", "verify", "blocked", "quiet", "shelly_fail"):
                    s.pop(k, None)
            s["for"] = [sw, lock, t.get("power")]
        if not sw:
            return
        self._measure(t, s, ha, ctx, now, step)
        house = ctx.get("house")
        rec = [(a, w) for a, w in self._recent.get(tid, []) if (now - a).total_seconds() <= 600]
        if house is not None:
            rec.append((now, float(house)))
        self._recent[tid] = rec
        grid, temp = ctx.get("grid"), ctx.get("temp")
        bat = ctx.get("bat")
        bat_ok = bat is not None or not ctx.get("has_bat")
        bat = float(bat or 0.0)
        cold = temp is not None and temp < COLD_C
        button = sw.startswith("button.")
        on = None if button else self._on(ha, sw)
        lock_on = self._on(ha, lock) if lock else False
        mode, since = s.get("mode"), s.get("since")
        el = (now - datetime.fromisoformat(since)).total_seconds() if since else 0.0

        # Its own timer (or the owner) switched it off.
        if s.get("by_us") and mode == "boost" and on is False:
            s.update({"mode": None, "since": None, "by_us": False, "on_entity": None, "end": now.isoformat(), "why": "expired", "end_mode": "boost"})
            mode = None
        if s.get("by_us") and mode == "lock" and lock_on is False:
            s.update({"mode": None, "since": None, "by_us": False, "on_entity": None, "end": now.isoformat(), "why": "expired",
                      "end_mode": "lock", "lock_end": now.isoformat()})
            mode = None
        live = bool(act and t.get("confirmed") and not s.get("blocked"))
        stop = bool(s.get("stop_until") and now < datetime.fromisoformat(s["stop_until"]))
        if s.get("by_us"):
            other = lock_on if mode == "boost" else on
            if not live or stop or grid is None or not bat_ok or (not button and on is None) or (lock and lock_on is None) or other:
                await self.release(ha, s, save, "stop" if stop else "shadow" if not live else "both" if other else "no_data", now)
                return
        exp = -grid if grid is not None and grid < 0 else 0.0
        imp = grid if grid is not None and grid > 0 else 0.0

        # --- running: when to end ---
        if mode in ("boost", "hold"):
            if mode == "boost" and s.get("by_us"):
                self._mark_hour(s, now)
                if s.get("verify") != "ok" and el >= MIN_ON_S and s.get("checked") != since:  # once a boost
                    s["checked"] = since
                    self._verify(t, s, ha, now)
                    if s.get("blocked"):
                        await self.release(ha, s, save, "reverse", now)
                        return
            if s.get("why_on") == "sun":
                bad = imp >= STOP_W or bat < -DRAIN_W
            else:
                bad = bat < -DRAIN_W or not self._cheap_now(ctx, now, keeps(learned(s)))
            s["imp_since"] = (s.get("imp_since") or now.isoformat()) if bad else None
            long_bad = s.get("imp_since") and (now - datetime.fromisoformat(s["imp_since"])).total_seconds() >= STOP_S
            if el >= MAX_ON_S or cold or temp is None or (el >= MIN_ON_S and long_bad) or (mode == "boost" and not s.get("by_us") and (live or stop)):
                why = "max" if el >= MAX_ON_S else "cold" if cold else "sun_gone"
                if s.get("by_us"):
                    await self.release(ha, s, save, why, now)
                else:
                    s.update({"end_mode": mode, "mode": None, "since": None, "end": now.isoformat(), "why": why})
            return
        if mode == "lock":
            if el >= LOCK_MAX_S or temp is None or temp < LOCK_COLD_C or (el >= LOCK_MIN_S and not self._dear_now(ctx, now)):
                await self.release(ha, s, save, "lock_done", now)
            return

        # --- resting: when to start ---
        manual = on is True or bool(lock_on)
        unknown = grid is None or temp is None or not bat_ok or (not button and on is None) or (lock and lock_on is None)
        if unknown or manual or stop or gap:
            s["exp_since"] = None
            s["why"] = "manual" if manual else "stop" if stop else "no_data" if unknown else s.get("why")
            return
        sun = exp >= START_W and bat >= -DRAIN_W
        s["exp_since"] = (s.get("exp_since") or now.isoformat()) if sun else None
        rested = not s.get("end") or (now - datetime.fromisoformat(s["end"])).total_seconds() >= REST_S
        lr = learned(s)
        why = None
        if s.get("exp_since") and (now - datetime.fromisoformat(s["exp_since"])).total_seconds() >= START_S:
            why = "sun"
        elif cheap_ok(lr) and not button and bat >= -DRAIN_W and self._cheap_now(ctx, now, keeps(lr)):
            limit = ctx.get("limit_kw")
            if not limit or imp + 3000 <= limit * 1000:
                why = "cheap"
        if why and cold:
            s["why"] = "cold"
            return
        if why and rested:
            if button:
                if s.get("pressed") == now.date().isoformat():
                    return
                if live:
                    await self._turn_on(ha, s, sw, 0, registry, False)
                    s["pressed"] = now.date().isoformat()
                s["why"], s["would"] = why, now.isoformat()
                return
            if live and not self.can_expire(t, sw, registry, s):
                s["why"] = "need_timer"
                return
            if not live:  # shadow: shown, nothing switched - and nothing measured (no boost to compare)
                s.update({"mode": "boost", "since": now.isoformat(), "why_on": why, "why": why, "imp_since": None,
                          "by_us": False, "would": now.isoformat()})
                return
            if s.get("open"):
                if not lr.get("ok"):
                    s["why"] = "measuring"  # still learning: the measurement under way is kept clean
                    return
                s["open"][0]["spoilt"] = True  # learned: boost on, the one being measured isn't counted
            hold = self.rand() < HOLD_SHARE
            if hold:
                self._open(t, s, ha, "hold", why, now, ctx)
                s.update({"mode": "hold", "since": now.isoformat(), "why_on": why, "why": why, "imp_since": None, "by_us": False})
                return
            # Owned before it is switched on (saved at once): a crash in between still ends in Normal.
            s.update({"mode": "boost", "since": now.isoformat(), "why_on": why, "why": why, "imp_since": None,
                      "by_us": True, "on_entity": sw, "base_w": median([w for _, w in rec]) if rec else None,
                      "rb_before": (ha.states.get(t.get("readback") or "") or {}).get("state")})
            if save:
                save()
            try:
                ok = await self._turn_on(ha, s, sw, MAX_ON_S, registry, not t.get("auto_off_ok"))
            except Exception:  # noqa: BLE001 - maybe on, maybe not: switched off to be sure
                ok = False
            if not ok:
                await self.release(ha, s, save, "need_timer" if s.get("shelly_fail") else "no_data", now)
                return
            self._open(t, s, ha, "boost", why, now, ctx)
            self._mark_hour(s, now)
            return

        # --- a pause (asked for by the owner, measured to pay) ---
        if lock and t.get("lockout") and live and lock_ok(s) and temp >= LOCK_COLD_C and rested and on is False and lock_on is False \
                and self.can_expire({}, lock, registry, s) and imp >= LOCK_IMPORT_W and self._dear_now(ctx, now):
            today = now.date().isoformat()
            n = int(s.get("locks_n") or 0) if s.get("locks_day") == today else 0
            last_lock = s.get("lock_end")
            if n < LOCK_PER_DAY and not s.get("open") and (not last_lock or (now - datetime.fromisoformat(last_lock)).total_seconds() >= LOCK_REST_S):
                s.update({"mode": "lock", "since": now.isoformat(), "by_us": True, "on_entity": lock, "why": "dear", "lock_end": None})
                if save:
                    save()
                try:
                    ok = await self._turn_on(ha, s, lock, LOCK_MAX_S, registry, True)
                except Exception:  # noqa: BLE001
                    ok = False
                if not ok:
                    await self.release(ha, s, save, "need_timer", now)
                    return
                s["locks_day"], s["locks_n"] = today, n + 1
                self._open(t, s, ha, "lock", "dear", now, ctx)
            return
        if not why:
            s["why"] = "waiting"

    def _verify(self, t: dict[str, Any], s: dict[str, Any], ha: Any, now: datetime) -> None:
        """After a boost's MIN_ON_S, until it is known: did the pump answer? Its own SG state shows more, or the house
        uses more. Less: probably the pause contact - stopped, and the owner is asked."""
        rb = t.get("readback")
        v = str((ha.states.get(rb or "") or {}).get("state") or "").strip()
        if rb and v != s.get("rb_before"):
            if re.search(r"forc|zwang|tvung|^4$", v, re.I):
                s["verify"], s["blocked"] = "forced", "forced"  # the pump says forced run (both contacts?): stopped, asked
                return
            if re.search(r"boost|increas|recommend|plus|empfohl|anbefal|verst|^3$", v, re.I):
                s["verify"], s["drops"] = "ok", 0
                return
        rec = [w for a, w in self._recent.get(t["id"], []) if (now - a).total_seconds() <= 300]
        base = s.get("base_w")
        if base is None or not rec:
            return
        d = median(rec) - base
        if d >= RISE_W:
            s["verify"], s["drops"] = "ok", 0
        elif d <= -RISE_W:
            # less: a dryer finishing looks the same once - only several boosts in a row say it's the wrong contact
            s["drops"] = int(s.get("drops") or 0) + 1
            if s["drops"] >= REVERSE_N:
                s["verify"], s["blocked"] = "reverse", "reverse"
        else:
            s["quiet"] = int(s.get("quiet") or 0) + 1  # no answer yet (the tank already hot): not a fault

    def stop(self, s: dict[str, Any], now: datetime) -> None:
        """Stop pressed: Normal now and for REST_S."""
        s["stop_until"] = (now + timedelta(seconds=REST_S)).isoformat()

    def view(self, t: dict[str, Any], s: dict[str, Any], now: datetime, registry: list[dict[str, Any]]) -> dict[str, Any]:
        lr = learned(s)
        ll = lock_learned(s)
        mode = s.get("mode")
        status = "boost" if mode == "boost" and s.get("by_us") else "would" if mode == "boost" else "lock" if mode == "lock" else \
            "hold" if mode == "hold" else "normal"
        sw = t.get("switch") or ""
        return {"lever": t.get("lever") or "sg", "status": status, "why": s.get("why_on") if mode else s.get("why"),
                "since": s.get("since"), "confirmed": bool(t.get("confirmed")), "live": bool(t.get("live")),
                "verify": s.get("verify"), "blocked": s.get("blocked"), "learn": lr, "cheap": cheap_ok(lr),
                "saved": savings(s, lr), "timer": sw.startswith("button.") or self.can_expire(t, sw, registry, s),
                "lock_offer": bool(t.get("lock")) and lock_ok(s) and self.can_expire({}, t.get("lock"), registry, s),
                "lockout": bool(t.get("lockout")), "lock": ll,
                "boosts_today": sum(1 for e in (s.get("events") or []) + (s.get("open") or []) if e.get("kind") == "boost" and e["t0"][:10] == now.date().isoformat())}


def lock_ok(s: dict[str, Any]) -> bool:
    """A pause may be offered (and kept): the boosts show the house keeps heat, and the pauses so far pay."""
    lr = learned(s)
    return cheap_ok(lr) and lock_learned(s).get("pays", True)
