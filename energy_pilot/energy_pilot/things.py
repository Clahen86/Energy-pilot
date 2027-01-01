"""Things that run cheaply: small batteries (a robot mower, an e-bike, tool batteries) and machines (washing machine,
dryer, dishwasher) - run on the sun or in the cheapest hours.

They come after what matters most: the house battery and the car are planned first, and a thing only gets the sun
that is left over (what the plan would sell) or cheap hours that keep within the main fuse with the cars charging.

A battery sits on a switch (a Shelly, a smart plug): Energy Pilot switches it on in its hours and off again; when the
charger stops drawing power the battery is full - done for the day. A machine is never switched off: once the user has
said it is ready, Energy Pilot only starts it (a remote start button or switch), or tells the user when to press start.
The one exception, chosen by the user for a machine that resumes by itself after a power cut ("resume"): when it
starts on its plug, Energy Pilot switches the plug off at once and on again at the cheapest time - no Ready needed.
A pool pump on a switch runs a set number of hours every day (the filter needs it, sun or not): in the sun first, the
rest in the cheapest hours before midnight. Turned on by hand it is left on; the hours it ran count.
A water heater on a switch is the other way round: it stays on (its own thermostat keeps the water hot) and is only
switched off in the dearest hours - at most 4 a day, never in sun - so it heats on cheap power and sun instead.
With a temperature of its own in Home Assistant (a water_heater, or a target-temperature number on its device), a
water heater also heats extra on the sun: while the house sells sun for little (half the price of buying or less) its
target goes up 10 °C - the tank stores the sun as heat - and back to the owner's own when the sun is gone.
With the tank's own temperature measured as well, it knows instead of guessing: it learns how fast the tank cools while
it rests, rests longer in the dear hours when the tank holds its heat (up to 8 h) or shorter when it doesn't, never
lets the water fall below 45 °C (switched on again at once), and - where its target can be set - heats 8 °C extra in
the cheap hours just before a rest, so the tank carries the heat through. Its own legionella programme is never touched.
A battery heater (a battery outside, in a cabinet with a heater on a switch or a thermostat) is switched on in the
cheapest slots just before the battery's next planned charge (from the grid or the sun) when the battery - or, without
its own temperature, the cabinet - is colder than its limit (5 °C: LFP charges poorly, or not at all, below about
0 °C), so the battery is warm when the charge starts. Off again once the charge has begun or it is 5 °C above the
limit. How long it takes is learned from how fast it warms (60 min until then). A heater the owner's own thermostat or
automation turned on is never switched off: their frost protection always wins.
How much each thing takes and how long is learned from the runs seen (the median of the last ten, from three runs).
While the car charges (#453): a thing set to wait for the car ("while_car": "wait") waits and goes on with its plan when
the car is done; by itself ("auto"), any of them waits while the busiest phase is near the main fuse - before the car is
turned down - and goes on when there is room again or the car is done. Never one set to keep going ("run"), one turned on
by hand, "Start now", a machine's run under way, one that must go now to be done by its time - nor a water heater whose
water is at its lowest, or that has been off as long as a tank may be without its temperature measured.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from statistics import median
from typing import Any

MODES = ("sun_cheap", "sun", "cheap")
PUMP_H = 6.0  # a pool pump's hours a day when the user didn't say
PUMP_KW = 0.75  # its power when there is no sensor to learn it from
HEATER_OFF_H = 4  # a water heater is off at most this many hours a day - a tank keeps hot far longer
BOOST_C = 10  # the tank is heated this much above the owner's own target on the sun's surplus
BOOST_MAX_C = 75  # never above this (or the control's own maximum)
BOOST_W = 800  # selling at least this much ...
BOOST_S = 5 * 60  # ... for this long starts it; buying (or no surplus) this long ends it
# With the tank's own temperature measured (a water_heater's current temperature, or a temperature sensor on its device):
MIN_C = 45.0  # never let the water get colder than this while it rests (or 5 °C under a lower own target)
OFF_MAX_H = 8  # a well insulated tank may rest this long in the dear hours - learned from how fast it cools
PRE_C = 8  # heated this much above the owner's target in the cheap hours just before a rest (when its target can be set)
PRE_H = 2  # ... in these hours before the rest
PRE_MAX_C = 65
TANK_WORDS = re.compile(r"water|tank|top|vand|vann|vatten|wasser|boiler|beholder|bereder|speicher", re.I)
NOT_TANK = re.compile(r"ambient|room|rum|inlet|indlob|outlet|udlob|outdoor|ude|cpu|board|chip|internal", re.I)
STALE_S = 3 * 3600  # a temperature not updated for this long isn't trusted
# A battery heater:
BH_BELOW_C = 5.0  # heated before a charge when the battery is colder than this (LFP charges poorly below ~0 °C)
BH_WARM_C = 5.0  # ... and switched off once it is this much warmer than that
BH_MIN = 60.0  # minutes of heating until it is learned how fast the battery warms
BH_SLACK_H = 1.0  # the heating hours are picked within this much more time before the charge


def _fresh(st: dict[str, Any]) -> bool:
    """Updated within STALE_S (a state without a time - as in the tests - counts as fresh)."""
    when = st.get("last_updated") or st.get("last_reported")
    if not when:
        return True
    try:
        t = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
        from datetime import timezone

        return (datetime.now(timezone.utc) - t.astimezone(timezone.utc)).total_seconds() < STALE_S
    except ValueError:
        return True


# While the car charges (#453): a thing set to wait ("while_car": "wait") - or, by itself, any of them when a phase
# comes near the main fuse - waits, and goes on with its plan when the car is done. Never one that must run now.
CAR_ON_W = 1400  # the cars together draw more than this: charging
CAR_OFF_W = 500  # ... and under this for CAR_DONE_S: done (a car that pauses a minute isn't done)
CAR_DONE_S = 10 * 60
PHASE_TIGHT_A = 2.0  # the busiest phase this close to the main fuse while the car charges: the things wait first
PHASE_FREE_A = 2.0  # ... and go on when there is room for them and this much more, for PHASE_FREE_S
PHASE_FREE_S = 10 * 60
CAR_WAIT_MAX_H = 6.0  # a machine waits for the car at most this long, then starts anyway
CAR_PHASE_V = 230  # a thing's current on one phase (the careful guess: all of it on the busiest phase)


TEMP_WORDS = re.compile(r"(target|set_?point|setpoint|soll|onsket|ønsket|desired|set)_?(water_?)?temp", re.I)
RUN_W = 15  # a machine above this draws power: it runs
IDLE_W = 5  # below this it rests
MACHINE_END_S = 15 * 60  # a machine resting this long has finished (a dishwasher drying can rest a few minutes)
FULL_S = 10 * 60  # a battery charger resting this long while on: the battery is full
REARM_S = 30 * 60  # after a run, power this soon is still the old run (a fan, the door opened), not a new start
NO_PLAN_S = 15 * 60  # paused this long without a start time: switched on again, never left off


def _hhmm(text: str | None, now: datetime) -> datetime | None:
    """The next time it is HH:MM (today or tomorrow)."""
    if not text:
        return None
    try:
        hh, mm = (int(x) for x in str(text).split(":")[:2])
    except ValueError:
        return None
    t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


def _num(state: dict[str, Any] | None) -> float | None:
    """A power sensor's value in W."""
    if not state:
        return None
    try:
        v = float(state.get("state"))
    except (TypeError, ValueError):
        return None
    return v * 1000 if str((state.get("attributes") or {}).get("unit_of_measurement") or "").lower() == "kw" else v


class Things:
    def __init__(self, state: dict[str, Any]) -> None:
        self.s = state.setdefault("things", {})
        self.plans: dict[str, dict[str, Any]] = {}
        self._sent: dict[str, datetime] = {}
        self.aw: dict[str, dict[str, Any]] = {}  # Appliance Watch: what a usual run takes, by the machine's power sensor
        self.replan = False  # a machine was just paused: plan its start now, not at the next round
        from .heatpump import HeatPump

        self.hp = HeatPump()  # a heat pump told when power is cheap (heatpump.py)
        self.save: Any = None  # saves the state at once (a heat pump's contact owned before it is switched on)
        self.hours_now: list[dict[str, Any]] = []  # the plan's hours, for the heat pump's cheap hours and measuring
        self.sun_held_w = 0.0  # the sun held back now, from the light sensor (sunpot.py, #221) - for the sun boost
        self.batt_temp: dict[str, float | None] = {}  # the house battery's own and its cabinet's temperature (engine)
        self.car_on = False  # the cars are charging now (see_car)
        self.room_a: float | None = None  # amps left on the busiest phase before the main fuse (phases.py), or None
        self._car_quiet: datetime | None = None

    def st(self, tid: str) -> dict[str, Any]:
        return self.s.setdefault(tid, {"runs": []})

    @staticmethod
    def items(settings: dict[str, Any]) -> list[dict[str, Any]]:
        return [t for t in (settings.get("things") or []) if isinstance(t, dict) and t.get("id")]

    # ---------- what a thing takes ----------

    @staticmethod
    def from_appliance_watch(states: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Appliance Watch knows each programme from clean cycles: the usual one's minutes and kWh, by power sensor."""
        out = {}
        for s in states.values():
            a = (s or {}).get("attributes") or {}
            typ, power = a.get("typical"), a.get("power_sensor")
            if power and isinstance(typ, dict) and typ.get("minutes") and typ.get("kwh"):
                out[power] = {"kwh": float(typ["kwh"]), "min": float(typ["minutes"]), "n": int(typ.get("n") or 0),
                              "program": typ.get("program"), "source": "appliance_watch"}
        return out

    def learned(self, tid: str) -> dict[str, Any] | None:
        runs = (self.st(tid).get("runs") or [])[-10:]
        if len(runs) < 3:
            return None
        return {"kwh": round(median(r["kwh"] for r in runs), 2), "min": round(median(r["min"] for r in runs)), "n": len(self.st(tid)["runs"])}

    def need(self, t: dict[str, Any]) -> tuple[float, float, float]:
        """(kWh, minutes, kW) one run takes: Appliance Watch's usual programme, else learned here, else the settings,
        else a fair guess."""
        if t.get("kind") == "pump":
            kw = float(t.get("kw") or self.st(t["id"]).get("avg_kw") or PUMP_KW)
            hours = self.pump_hours(t)
            return round(kw * hours, 2), hours * 60, kw
        lr = self.aw.get(t.get("power") or "") or self.learned(t["id"])
        battery = t.get("kind") != "machine"
        kwh = lr["kwh"] if lr else float(t.get("kwh") or (0.5 if battery else 1.0))
        if lr and lr["min"] > 0:
            minutes = float(lr["min"])
        elif t.get("kw"):
            minutes = kwh / float(t["kw"]) * 60
        else:
            minutes = 240.0 if battery else 120.0
        minutes = max(10.0, minutes)
        return kwh, minutes, max(0.02, kwh / (minutes / 60))

    @staticmethod
    def pump_hours(t: dict[str, Any]) -> float:
        try:
            return max(0.5, min(24.0, float(t.get("hours_day") or PUMP_H)))
        except (TypeError, ValueError):
            return PUMP_H

    def ran_today(self, tid: str, now: datetime) -> float:
        """A pool pump's minutes on today."""
        s = self.st(tid)
        return float(s.get("run_min") or 0) if s.get("run_day") == now.date().isoformat() else 0.0

    # ---------- the plan ----------

    def plan(self, settings: dict[str, Any], hours: list[Any], now: datetime, left: dict[datetime, float],
             load: dict[datetime, float], limit: float | None, charges: set[datetime] | None = None) -> list[dict[str, Any]]:
        """Each thing's hours (a battery) or start (a machine). left: the sun left over per slot (kWh) after the house,
        the battery and the cars; load: what the cars draw per slot (kW), for the main fuse; charges: the slots the
        house battery is planned to charge in (from the grid or the sun) - for a battery heater."""
        out = []
        self.plans = {}
        self.hours_now = [{"start": h.start, "length": h.length, "price": h.price, "sell": h.sell,
                           "house": h.house / h.length if h.length else None} for h in hours]
        # Each thing planned takes its share before the next is planned: two of them never count on the same sun or
        # the same room under the main fuse.
        left, load = dict(left), dict(load)

        def take(starts: list[datetime], kw: float) -> None:
            for h in hours:
                if h.start in starts:
                    left[h.start] = max(0.0, left.get(h.start, 0.0) - kw * h.length)
                    load[h.start] = load.get(h.start, 0.0) + kw

        for t in self.items(settings):
            tid, s = t["id"], self.st(t["id"])
            kwh, minutes, kw = self.need(t)
            mode = t.get("mode") if t.get("mode") in MODES else "sun_cheap"
            until = _hhmm(t.get("ready"), now) or now + timedelta(hours=24)
            ok = [h for h in hours if h.start + timedelta(hours=h.length) > now and h.start < until
                  and (limit is None or h.house / h.length + load.get(h.start, 0.0) + kw <= limit + 1e-9)]

            def sunny(h: Any) -> bool:
                return left.get(h.start, 0.0) >= kw * h.length * 0.7

            def cost(h: Any) -> float:
                return h.sell if mode != "cheap" and sunny(h) else h.price

            p: dict[str, Any] = {"id": tid, "hours": [], "start": None, "sun": False}
            if t.get("kind") == "pump":
                midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                rest_h = max(0.0, self.pump_hours(t) - self.ran_today(tid, now) / 60)
                today = [h for h in ok if h.start < midnight]
                use = [h for h in today if mode != "sun" or sunny(h)]
                chosen, got = [], 0.0
                for h in sorted(use, key=lambda h: (cost(h), h.start)):
                    if got >= rest_h - 1e-9:
                        break
                    chosen.append(h)
                    got += h.length
                p["hours"] = sorted(h.start.isoformat() for h in chosen)
                p["sun"] = bool(chosen) and all(sunny(h) for h in chosen)
                p["slot_h"] = chosen[0].length if chosen else None
                take([h.start for h in chosen], kw)
            elif t.get("kind") == "heatpump":
                pass  # decided as it goes, from the sun now (heatpump.py)
            elif t.get("kind") == "heater":
                p.update(self._heater_off(hours, now, left, self.off_budget(tid)))
            elif t.get("kind") == "battery_heater":
                p.update(self._batt_heat(t, hours, now, charges or set()))
            elif t.get("kind") == "machine":
                if s.get("armed") and not s.get("running") and not s.get("start_sent"):
                    # "Start now" (#226): now, whatever the price - its power still counted in the plan from now
                    p.update({"start": now.isoformat(), "sun": False} if s.get("go_now")
                             else self._machine_start(ok, now, until, minutes, kw, mode, sunny, cost))
                    if p.get("start"):
                        a = datetime.fromisoformat(p["start"])
                        b = a + timedelta(minutes=minutes or 60)
                        take([h.start for h in hours if h.start < b and h.start + timedelta(hours=h.length) > a], kw)
            elif not self.full_today(tid, now):
                rest = max(0.0, kwh - float(s.get("kwh_now") or 0))
                use = [h for h in ok if mode != "sun" or sunny(h)]
                chosen, got = [], 0.0
                for h in sorted(use, key=lambda h: (cost(h), h.start)):
                    if got >= rest:
                        break
                    chosen.append(h)
                    got += kw * h.length
                p["hours"] = sorted(h.start.isoformat() for h in chosen)
                p["sun"] = bool(chosen) and all(sunny(h) for h in chosen)
                p["slot_h"] = chosen[0].length if chosen else None
                take([h.start for h in chosen], kw)
            self.plans[tid] = p
            out.append(p)
        return out

    @staticmethod
    def _heater_off(hours: list[Any], now: datetime, left: dict[datetime, float], budget: float = HEATER_OFF_H) -> dict[str, Any]:
        """The dearest hours of the coming day for a water heater to rest in - only where clearly dearer than usual and
        without sun to spare; at most `budget` hours (HEATER_OFF_H, or what the tank holds - off_budget)."""
        day = [h for h in hours if h.start + timedelta(hours=h.length) > now and h.start < now + timedelta(hours=24)]
        if len(day) < 4:
            return {"off": [], "slot_h": None}
        usual = median(h.price for h in day)
        dear = [h for h in sorted(day, key=lambda h: -h.price) if h.price >= usual * 1.2 and left.get(h.start, 0.0) < 0.1]
        off, got = [], 0.0
        for h in dear:
            if got + h.length > budget + 1e-9:
                break
            off.append(h)
            got += h.length
        return {"off": sorted(h.start.isoformat() for h in off), "slot_h": off[0].length if off else None, "usual": usual}

    @staticmethod
    def _machine_start(ok: list[Any], now: datetime, until: datetime, minutes: float, kw: float, mode: str,
                       sunny: Any, cost: Any) -> dict[str, Any]:
        """The start that costs least for the whole run, finished by the time it must be ready."""
        run = timedelta(minutes=minutes)
        starts = sorted({max(now, h.start) for h in ok if max(now, h.start) + run <= until + timedelta(minutes=1)})
        best = None
        for s0 in starts:
            end, total, sun_all = s0 + run, 0.0, True
            for h in ok:
                a, b = max(s0, h.start), min(end, h.start + timedelta(hours=h.length))
                if b > a:
                    total += kw * (b - a).total_seconds() / 3600 * cost(h)
                    sun_all = sun_all and sunny(h)
            covered = sum(max(0.0, (min(end, h.start + timedelta(hours=h.length)) - max(s0, h.start)).total_seconds()) for h in ok)
            if covered < run.total_seconds() * 0.95 or (mode == "sun" and not sun_all):
                continue
            if best is None or total < best[0] - 1e-6:
                best = (total, s0, sun_all)
        if best is None:
            return {}
        return {"start": best[1].isoformat(), "sun": best[2], "cost": round(best[0], 2)}

    # ---------- a battery heater ----------

    @staticmethod
    def heat_below(t: dict[str, Any]) -> float:
        try:
            return max(-20.0, min(25.0, float(t.get("below") if t.get("below") is not None else BH_BELOW_C)))
        except (TypeError, ValueError):
            return BH_BELOW_C

    def heat_temp(self) -> float | None:
        """The temperature that decides: the battery's own, else where it stands (its cabinet)."""
        bt = self.batt_temp or {}
        return bt.get("battery") if bt.get("battery") is not None else bt.get("cabinet")

    def heat_minutes(self, t: dict[str, Any], temp: float | None) -> float:
        """How long it takes to warm the battery to its limit (and a little over): from how fast it was seen to warm,
        else BH_MIN."""
        rate = self.st(t["id"]).get("heat_rate")
        if not rate or temp is None:
            return BH_MIN
        return max(15.0, min(240.0, (self.heat_below(t) + 2 - temp) / float(rate) * 60))

    def _batt_heat(self, t: dict[str, Any], hours: list[Any], now: datetime, charges: set[datetime]) -> dict[str, Any]:
        """The cheapest slots just before the battery's next planned charge, while it is too cold to charge well. A
        charge already under way is passed over: the heater is off once the charge has begun."""
        s, below, temp = self.st(t["id"]), self.heat_below(t), self.heat_temp()
        out: dict[str, Any] = {"hours": [], "slot_h": None, "charge_at": None}
        cold = temp is not None and (temp < below or (bool(s.get("bh_by_us")) and temp < below + BH_WARM_C))
        if not cold or not charges:
            return out
        at, prev = None, False
        for h in hours:
            inside = h.start in charges
            if inside and not prev and h.start > now:
                at = h.start  # the first charge that starts after now
                break
            prev = inside
        if at is None:
            return out
        need_h = self.heat_minutes(t, temp) / 60
        before = [h for h in hours if h.start + timedelta(hours=h.length) <= at and h.start + timedelta(hours=h.length) > now
                  and h.start >= at - timedelta(hours=need_h + BH_SLACK_H)]
        chosen, got = [], 0.0
        for h in sorted(before, key=lambda h: (h.price, -h.start.timestamp())):  # cheapest, then nearest the charge
            if got >= need_h - 1e-9:
                break
            chosen.append(h)
            got += h.length
        out.update({"hours": sorted(h.start.isoformat() for h in chosen), "slot_h": chosen[0].length if chosen else None,
                    "charge_at": at.isoformat()})
        return out

    async def _tick_batt_heater(self, ha: Any, t: dict[str, Any], now: datetime, act: bool) -> None:
        """On in its slots before a charge while the battery is cold; off when they are over (the charge has begun) or
        it is warm. Only what Energy Pilot switched on is ever switched off: the owner's own frost guard wins."""
        tid, s, sw = t["id"], self.st(t["id"]), t.get("switch")
        if not sw:
            return
        state = (ha.states.get(sw) or {}).get("state")
        on = state not in (None, "off", "unavailable", "unknown", "")
        temp = self.heat_temp()
        s["temp"] = round(temp, 1) if temp is not None else None
        s["on"], s["shadow"], s["bh_switch"] = on, not act, sw
        if not on and s.get("bh_by_us"):
            self._learn_heat(s, temp, now)  # switched off (by someone else, or it is gone): not ours any more
            s["bh_by_us"] = False
        below = self.heat_below(t)
        warm = temp is None or temp >= below + BH_WARM_C
        want = self._in_hours(tid, now) and not warm and (temp < below or bool(s.get("bh_by_us")))
        s["would"] = want
        if not act:
            # Energy Pilot let go (shadow): a heater it switched on is switched off again - one the owner turned on stays
            if s.get("bh_by_us") and on and await self._switch(ha, sw, False, now):
                self._learn_heat(s, temp, now)
                s["bh_by_us"] = s["on"] = False
            return
        if want and not on:
            if await self._switch(ha, sw, True, now):
                s["bh_by_us"], s["on"], s["heat_t0"], s["heat_c0"] = True, True, now.isoformat(), temp
        elif not want and on and s.get("bh_by_us"):
            if await self._switch(ha, sw, False, now):
                self._learn_heat(s, temp, now)
                s["bh_by_us"] = s["on"] = False

    @staticmethod
    def _learn_heat(s: dict[str, Any], temp: float | None, now: datetime) -> None:
        """How fast the battery warms with its heater on (°C an hour), smoothed over the runs."""
        t0, c0 = s.pop("heat_t0", None), s.pop("heat_c0", None)
        if t0 is None or c0 is None or temp is None:
            return
        hours = (now - datetime.fromisoformat(t0)).total_seconds() / 3600
        rise = temp - float(c0)
        if hours >= 0.25 and rise >= 0.5:
            rate = max(0.5, min(30.0, rise / hours))
            s["heat_rate"] = round(rate if not s.get("heat_rate") else 0.7 * float(s["heat_rate"]) + 0.3 * rate, 2)

    def full_today(self, tid: str, now: datetime) -> bool:
        done = self.st(tid).get("done")
        return bool(done) and datetime.fromisoformat(done).date() == now.date()

    # ---------- running them ----------

    async def tick(self, ha: Any, settings: dict[str, Any], now: datetime, price: float | None, sell: float,
                   grid_w: float | None, dt_s: float = 30, act: bool = True, flow: dict[str, Any] | None = None,
                   temp: float | None = None, has_bat: bool | None = None, car_w: float | None = None,
                   room_a: float | None = None) -> None:
        """Every half minute: switch the batteries, start the machines, measure what they use. act=False (shadow):
        only plan, measure and learn - nothing is switched or started. A heat pump has its own shadow/control.
        car_w: what the cars draw now (W); room_a: amps left on the busiest phase before the main fuse (or None)."""
        self._flow, self._buy, self._sell = flow, price or 0.0, sell or 0.0
        self.see_car(car_w, room_a, now)
        for t in self.items(settings):
            if isinstance(self.s.get(t.get("id")), dict):
                self.s[t["id"]]["_name"] = t.get("name") or t.get("kind") or ""
            try:
                if t.get("kind") == "heatpump":
                    f = flow or {}
                    ctx = {"grid": grid_w, "bat": f.get("battery"), "house": f.get("house"), "price": price, "sell": sell,
                           "temp": temp, "hours": self.hours_now, "save": self.save,
                           "has_bat": bool((f.get("has") or {}).get("battery")) if has_bat is None else has_bat,
                           "limit_kw": float(settings["import_limit_kw"]) if settings.get("import_limit_kw") else None}
                    await self.hp.tick(ha, t, self.st(t["id"]), now, ctx, bool(t.get("live")),
                                       getattr(self, "registry", None) or [], dt_s)
                elif t.get("kind") == "pump":
                    await self._tick_pump(ha, t, now, price, sell, grid_w, dt_s, act)
                elif t.get("kind") == "heater":
                    await self._pre_heat(ha, t, now, price, act)  # (first: its target back before the switch goes off)
                    await self._tick_heater(ha, t, now, act)
                    await self._sun_boost(ha, t, now, price, sell, grid_w, act)
                elif t.get("kind") == "machine":
                    await self._tick_machine(ha, t, now, price, sell, grid_w, dt_s, act)
                elif t.get("kind") == "battery_heater":
                    await self._tick_batt_heater(ha, t, now, act)
                else:
                    await self._tick_battery(ha, t, now, price, sell, grid_w, dt_s, act)
            except Exception:  # noqa: BLE001 - one thing must never stop the others
                import logging

                logging.getLogger("energy_pilot.things").debug("Thing %s failed", t.get("id"), exc_info=True)
        # A heat pump contact Energy Pilot switched on whose heat pump is gone from the settings (removed, made another
        # kind): off now - its state is kept until then.
        hps = {t["id"] for t in self.items(settings) if t.get("kind") == "heatpump"}
        for tid, s in list(self.s.items()):
            if isinstance(s, dict) and s.get("by_us") and s.get("on_entity") and tid not in hps:
                async with self.hp.lock:
                    await self.hp.release(ha, s, self.save, "removed", now)
        # A battery heater Energy Pilot switched on that is gone from the settings: off, as it would have been
        bhs = {t["id"] for t in self.items(settings) if t.get("kind") == "battery_heater"}
        for tid, s in list(self.s.items()):
            if isinstance(s, dict) and s.get("bh_by_us") and s.get("bh_switch") and tid not in bhs:
                if await self._switch(ha, s["bh_switch"], False, now):
                    s["bh_by_us"] = False

    # ---------- while the car charges (#453) ----------

    def see_car(self, car_w: float | None, room_a: float | None, now: datetime) -> None:
        """Is a car charging now? At once when it draws CAR_ON_W; done once it has drawn less than CAR_OFF_W for
        CAR_DONE_S (a car that pauses a minute, or turns down, isn't done)."""
        self.room_a = room_a
        if car_w is not None and car_w >= CAR_ON_W:
            self.car_on, self._car_quiet = True, None
        elif self.car_on:
            if car_w is None or car_w < CAR_OFF_W:
                self._car_quiet = self._car_quiet or now
                if (now - self._car_quiet).total_seconds() >= CAR_DONE_S:
                    self.car_on, self._car_quiet = False, None
            else:
                self._car_quiet = None

    def _own_a(self, t: dict[str, Any], s: dict[str, Any]) -> float:
        """A thing's current (A) when it runs - as if all of it were on the busiest phase."""
        kw = float(s.get("kw_seen") or 0) or self.need(t)[2]
        return kw * 1000 / CAR_PHASE_V

    def _seen_kw(self, s: dict[str, Any], w: float | None) -> None:
        if w is not None and w > RUN_W:
            s["kw_seen"] = round(w / 1000, 3)

    def car_wait(self, t: dict[str, Any], s: dict[str, Any], now: datetime, must: bool = False) -> str | None:
        """Why the thing waits for the car now: "car" (set to wait while the car charges), "phase" (by itself: the
        busiest phase is near the main fuse - the thing gives way before the car is turned down), or None. A thing
        set to keep going ("while_car": "run") or one that must run now is never held."""
        if not getattr(self, "car_on", False):
            for k in ("car_wait", "phase_wait", "phase_free", "car_since", "car_hand", "car_cold", "car_go"):
                s.pop(k, None)
            return None
        way = t.get("while_car") or "auto"
        if must or way == "run":
            s["car_wait"] = None
            s.pop("phase_wait", None)
            s.pop("phase_free", None)
            return None
        why = None
        if way == "wait":
            why = "car"
        elif self.room_a is not None:
            if s.get("phase_wait"):
                if self.room_a >= self._own_a(t, s) + PHASE_FREE_A:
                    free = s.get("phase_free") or now.isoformat()
                    s["phase_free"] = free
                    if (now - datetime.fromisoformat(free)).total_seconds() >= PHASE_FREE_S:
                        s.pop("phase_wait", None)
                        s.pop("phase_free", None)
                else:
                    s.pop("phase_free", None)
            elif self.room_a < PHASE_TIGHT_A:
                s["phase_wait"] = now.isoformat()
            why = "phase" if s.get("phase_wait") else None
        s["car_wait"] = why
        if why:
            s.setdefault("car_since", now.isoformat())
        else:
            s.pop("car_since", None)
        return why

    def _late(self, t: dict[str, Any], now: datetime, minutes_left: float) -> bool:
        """It must start now to be done by its "done by" time."""
        until = _hhmm(t.get("ready"), now)
        return until is not None and now + timedelta(minutes=max(0.0, minutes_left) + 5) >= until

    @staticmethod
    def _price_now(price: float | None, sell: float, grid_w: float | None) -> float:
        return sell if grid_w is not None and grid_w < 0 else (price or 0.0)  # selling now: the sun pays for it

    def _measure(self, s: dict[str, Any], w: float, now: datetime, price: float, dt_s: float) -> None:
        kwh = w / 1000 * dt_s / 3600
        s["kwh_now"] = round(float(s.get("kwh_now") or 0) + kwh, 5)
        s["cost_now"] = round(float(s.get("cost_now") or 0) + kwh * price, 5)
        # how much of it the sun and the battery gave (uselog.py) - for the run's line in "What it cost"
        from .uselog import shares

        from .uselog import cost_of

        sun, batt = shares(getattr(self, "_flow", None))
        s["rcost_now"] = round(float(s.get("rcost_now") or 0) + cost_of(kwh, sun, getattr(self, "_buy", price), getattr(self, "_sell", 0.0)), 5)
        s["sun_now"] = round(float(s.get("sun_now") or 0) + kwh * sun, 5)
        s["batt_now"] = round(float(s.get("batt_now") or 0) + kwh * batt, 5)
        s.setdefault("start_now", now.isoformat())
        s["min_now"] = round(float(s.get("min_now") or 0) + dt_s / 60, 2)

    def _finish(self, s: dict[str, Any], now: datetime) -> None:
        if float(s.get("kwh_now") or 0) >= 0.01 and float(s.get("min_now") or 0) >= 5:
            s["runs"] = (s.get("runs") or [])[-19:] + [{"kwh": round(s["kwh_now"], 3), "min": round(s["min_now"])}]
        s["last"] = {"end": now.isoformat(), "kwh": round(float(s.get("kwh_now") or 0), 2), "cost": round(float(s.get("cost_now") or 0), 2)}
        if (log := getattr(self, "uselog", None)) is not None and float(s.get("min_now") or 0) >= 5:
            try:
                log.add("thing", str(s.get("_name") or ""), s.get("start_now"), now, float(s.get("kwh_now") or 0),
                        float(s.get("rcost_now") or 0), float(s.get("sun_now") or 0), float(s.get("batt_now") or 0))
            except Exception:  # noqa: BLE001 - only the list
                pass
        s["kwh_now"], s["cost_now"], s["min_now"], s["quiet_since"] = 0.0, 0.0, 0.0, None
        s["sun_now"], s["batt_now"], s["rcost_now"] = 0.0, 0.0, 0.0
        s.pop("start_now", None)

    def _in_hours(self, tid: str, now: datetime) -> bool:
        p = self.plans.get(tid) or {}
        length = timedelta(hours=p.get("slot_h") or 1)
        return any(datetime.fromisoformat(x) <= now < datetime.fromisoformat(x) + length for x in p.get("hours") or [])

    async def _switch(self, ha: Any, entity: str, on: bool, now: datetime) -> bool:
        state = (ha.states.get(entity) or {}).get("state")
        if state == ("on" if on else "off"):
            return False
        last = self._sent.get(entity)
        if last and (now - last).total_seconds() < 120:
            return False  # it was just told: give it time
        self._sent[entity] = now
        await ha.call_service("homeassistant", "turn_on" if on else "turn_off", {"entity_id": entity})
        return True

    async def _tick_battery(self, ha: Any, t: dict[str, Any], now: datetime, price: float | None, sell: float,
                            grid_w: float | None, dt_s: float, act: bool = True) -> None:
        tid, s, sw = t["id"], self.st(t["id"]), t.get("switch")
        if not sw:
            return
        if s.get("done") and not self.full_today(tid, now):
            s["done"] = None  # a new day: charge again
        on = (ha.states.get(sw) or {}).get("state") == "on"
        if not on:
            s["on_by_us"] = False
        # Turned on by the user (not by Energy Pilot): left on until the battery is full - never cut off mid-charge.
        by_hand = on and not s.get("on_by_us")
        w = _num(ha.states.get(t["power"])) if t.get("power") else None
        _, minutes, kw = self.need(t)
        if on:
            self._seen_kw(s, w)
            self._measure(s, w if w is not None else kw * 1000, now, self._price_now(price, sell, grid_w), dt_s)
        want = (self._in_hours(tid, now) or by_hand) and not self.full_today(tid, now)
        if on and w is not None and float(s.get("min_now") or 0) >= 5:
            if w < IDLE_W:  # on, but the charger takes nothing: full (or the battery is not on it)
                s["quiet_since"] = s.get("quiet_since") or now.isoformat()
                if (now - datetime.fromisoformat(s["quiet_since"])).total_seconds() >= FULL_S:
                    s["done"] = now.isoformat()
                    self._finish(s, now)
                    want = False
            else:
                s["quiet_since"] = None
        elif on and w is None and float(s.get("min_now") or 0) >= minutes:
            s["done"] = now.isoformat()  # no power sensor: charged for as long as it takes
            self._finish(s, now)
            want = False
        # While the car charges (#453): it waits - unless turned on by hand, or it must go on to be full by its time
        kwh = self.need(t)[0]
        rest_min = max(0.0, kwh - float(s.get("kwh_now") or 0)) / max(kw, 0.02) * 60
        cw = self.car_wait(t, s, now, by_hand or self._late(t, now, rest_min))
        s["held"] = cw if want else None
        if cw:
            want = False
        if not act:
            return  # shadow: the plan is shown, nothing is switched
        if await self._switch(ha, sw, want, now) and want:
            s["on_by_us"] = True

    async def _tick_pump(self, ha: Any, t: dict[str, Any], now: datetime, price: float | None, sell: float,
                         grid_w: float | None, dt_s: float, act: bool = True) -> None:
        """On in its hours until today's hours are run. Turned on by hand: left on (and counted)."""
        tid, s, sw = t["id"], self.st(t["id"]), t.get("switch")
        if not sw:
            return
        day = now.date().isoformat()
        if s.get("run_day") != day:
            if float(s.get("kwh_now") or 0) > 0:
                self._finish(s, now)  # yesterday's run: kept as the last one
            s["run_day"], s["run_min"] = day, 0.0
        on = (ha.states.get(sw) or {}).get("state") == "on"
        if not on:
            s["on_by_us"] = False
        by_hand = on and not s.get("on_by_us")
        w = _num(ha.states.get(t["power"])) if t.get("power") else None
        if on:
            s["run_min"] = round(float(s.get("run_min") or 0) + dt_s / 60, 2)
            if w is not None and w > IDLE_W:
                s["avg_kw"] = round(0.95 * float(s.get("avg_kw") or w / 1000) + 0.05 * w / 1000, 3)  # learns its power
            self._measure(s, w if w is not None else self.need(t)[2] * 1000, now, self._price_now(price, sell, grid_w), dt_s)
        done = self.ran_today(tid, now) >= self.pump_hours(t) * 60
        if done and not (s.get("done") or "").startswith(day):
            s["done"] = now.isoformat()
        want = by_hand or (self._in_hours(tid, now) and not done)
        # While the car charges (#453): it waits - unless turned on by hand, or today's hours no longer fit otherwise
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        short = self.pump_hours(t) * 60 - self.ran_today(tid, now) >= (midnight - now).total_seconds() / 60 - 5
        cw = self.car_wait(t, s, now, by_hand or short)
        s["held"] = cw if want else None
        if cw:
            want = False
        if not act:
            return  # shadow: the plan is shown, nothing is switched
        if await self._switch(ha, sw, want, now) and want:
            s["on_by_us"] = True

    def _in_off(self, tid: str, now: datetime) -> bool:
        p = self.plans.get(tid) or {}
        length = timedelta(hours=p.get("slot_h") or 1)
        return any(datetime.fromisoformat(x) <= now < datetime.fromisoformat(x) + length for x in p.get("off") or [])

    async def _tick_heater(self, ha: Any, t: dict[str, Any], now: datetime, act: bool = True) -> None:
        """On, except in its dear hours. Turned on by hand in one of them: left on until the next."""
        tid, s, sw = t["id"], self.st(t["id"]), t.get("switch")
        if not sw:
            return
        rest = self._in_off(tid, now)
        on = (ha.states.get(sw) or {}).get("state") == "on"
        temp = self.water_temp(t, ha.states)
        s["temp"] = round(temp, 1) if temp is not None else None
        if on and t.get("power"):
            self._seen_kw(s, _num(ha.states.get(t["power"])))  # its current, for the room on the phase
        if temp is not None:
            self._learn_cooling(s, temp, now, resting=bool(s.get("off_by_us")) and not on)
        if not rest:
            s["by_hand"] = s["cold"] = False
        elif on and s.get("off_by_us"):
            s["by_hand"] = True  # someone wanted hot water now
        if rest and temp is not None and temp <= float(s.get("min_c") or MIN_C):
            s["cold"] = True  # the water got too cold: heated again at once, until the rest is over
        if rest and temp is None and s.get("cool") and self._rested_h(tid, now) > HEATER_OFF_H:
            s["cold"] = True  # a long rest counted on the temperature, and it can't be read now: no longer than before
        # While the car charges (#453): it waits, unless it must heat now - turned on by hand meanwhile, the water at
        # its lowest, off as long as a tank may be without its temperature, or it must heat to be hot by its time
        if s.get("car_off") and on:
            s["car_hand"] = True  # switched on while it waited for the car: someone wants hot water now
        if temp is not None and temp <= float(s.get("min_c") or MIN_C):
            s["car_cold"] = True  # (heats until the car is done - not on and off around the limit)
        off_h = (now - datetime.fromisoformat(s["off_t0"])).total_seconds() / 3600 if s.get("off_t0") else 0.0
        if temp is None and off_h >= HEATER_OFF_H:
            s["car_cold"] = True  # not measured: never off longer in a row than a dear-hours rest may be
        car_on = bool(getattr(self, "car_on", False))
        must = bool(s.get("car_hand") or s.get("car_cold")) or (car_on and self._late(t, now, self.need(t)[1]))
        cw = self.car_wait(t, s, now, must)
        if not car_on:
            s.pop("car_off", None)
        if not act:
            # Energy Pilot let go (shadow) while the tank rested by its order: switched on again, not left off
            if s.get("off_by_us") and not on and await self._switch(ha, sw, True, now):
                s["off_by_us"] = False
            s.pop("car_off", None)
            s.pop("off_t0", None)
            s["held"] = None
            return
        want = not rest or bool(s.get("by_hand")) or bool(s.get("cold"))
        s["held"] = cw if want else None
        held = bool(want and cw)
        if held:
            want = False
        else:
            s.pop("car_off", None)
        sent = await self._switch(ha, sw, want, now)
        if sent:
            s["off_by_us"] = not want
        elif want:
            s["off_by_us"] = False
        if held and (sent or not on):
            s["car_off"] = True  # off for the car: switched on again meanwhile is someone's wish (not a send held back)
        if not want and (s.get("off_by_us") or not on):
            s.setdefault("off_t0", now.isoformat())  # off by its order since: how long the tank has been without heat
        elif on or want:
            s.pop("off_t0", None)

    def off_budget(self, tid: str) -> float:
        """How long the tank may rest: from the last measured temperature and how fast it was seen to cool (°C an
        hour) - down to the lowest it may get. HEATER_OFF_H until both are known."""
        s = self.st(tid)
        temp, cool, low = s.get("temp"), s.get("cool"), s.get("min_c") or MIN_C
        if temp is None or not cool or cool <= 0:
            return HEATER_OFF_H
        return max(1.0, min(OFF_MAX_H, (float(temp) - float(low)) / float(cool)))

    def water_temp(self, t: dict[str, Any], states: dict[str, Any]) -> float | None:
        """The tank's measured temperature: a sensor chosen for it, the water_heater's current temperature, or a
        temperature sensor on its device. None when none of them tells (then it runs as before)."""
        cands: list[str] = []
        dev = t.get("device")
        if dev:
            ids = [r["entity_id"] for r in (getattr(self, "registry", None) or []) if r.get("device_id") == dev
                   and not r.get("disabled_by") and str(r.get("entity_id", "")).startswith("sensor.")
                   and not NOT_TANK.search(str(r.get("entity_id")))]
            cands = sorted(ids, key=lambda e: not TANK_WORDS.search(e))  # the tank's own first
        if t.get("temp_sensor"):
            cands = [t["temp_sensor"]]  # chosen by the user: that one only
        elif (e := self.temp_control(t, states)) and e.startswith("water_heater."):
            st = states.get(e) or {}
            v = (st.get("attributes") or {}).get("current_temperature")
            if isinstance(v, (int, float)) and 5 <= v <= 95 and _fresh(st):
                return float(v)
        for e in cands:
            st = states.get(e) or {}
            if ((st.get("attributes") or {}).get("device_class") != "temperature" and e != t.get("temp_sensor")) or not _fresh(st):
                continue
            try:
                v = float(st.get("state"))
            except (TypeError, ValueError):
                continue
            if str((st.get("attributes") or {}).get("unit_of_measurement") or "°C").endswith("F"):
                v = (v - 32) * 5 / 9
            if 5 <= v <= 95:
                return v
        return None

    def _rested_h(self, tid: str, now: datetime) -> float:
        """How long the current run of rest hours has lasted."""
        p = self.plans.get(tid) or {}
        length = timedelta(hours=p.get("slot_h") or 1)
        starts = sorted(datetime.fromisoformat(x) for x in p.get("off") or [])
        begin = None
        for x in starts:
            if x <= now:
                begin = x if begin is None or x - prev_end > timedelta(0) else begin
                prev_end = x + length
        return (now - begin).total_seconds() / 3600 if begin else 0.0

    @staticmethod
    def _learn_cooling(s: dict[str, Any], temp: float, now: datetime, resting: bool) -> None:
        """How fast the tank cools while it rests (°C an hour): each rest of 45 min or more, from where it started to
        where it ended, smoothed over the rests (hot water drawn meanwhile makes a rest look colder: the smoothing and
        the 1-8 h bounds keep one shower from deciding)."""
        if resting:
            if s.get("rest_c0") is None:
                s["rest_c0"], s["rest_t0"] = temp, now.isoformat()
            return
        if s.get("rest_c0") is None:
            return
        hours = (now - datetime.fromisoformat(s["rest_t0"])).total_seconds() / 3600
        drop = float(s["rest_c0"]) - temp
        s["rest_c0"] = s["rest_t0"] = None
        if hours >= 0.75 and drop > 0:
            rate = min(10.0, drop / hours)
            s["cool"] = round(rate if not s.get("cool") else 0.7 * float(s["cool"]) + 0.3 * rate, 2)

    def temp_control(self, t: dict[str, Any], states: dict[str, Any]) -> str | None:
        """The water heater's own temperature: a water_heater entity, or a target-temperature number, on its device
        (the registry is handed over by the controller each round)."""
        if t.get("temp") and t["temp"] in states:
            return t["temp"]
        dev = t.get("device")
        if not dev:
            return None
        ids = [e["entity_id"] for e in (getattr(self, "registry", None) or []) if e.get("device_id") == dev and not e.get("disabled_by")]
        return next((i for i in ids if i.startswith("water_heater.")), None) or \
            next((i for i in ids if i.startswith("number.") and TEMP_WORDS.search(i)), None)

    async def _pre_heat(self, ha: Any, t: dict[str, Any], now: datetime, price: float | None, act: bool) -> None:
        """Heat ahead of a rest: in the cheap hours just before it, the target PRE_C above the owner's own, so the tank
        carries the heat through the dear hours - and the owner's own target back when the rest begins (the switch
        is off then; after it, the tank heats to the owner's own as always). Only with the tank's temperature measured
        and a target that can be set; never while the sun boost has it, never above PRE_MAX_C."""
        s, e = self.st(t["id"]), self.temp_control(t, ha.states)
        if not e or not t.get("switch"):
            return
        st = ha.states.get(e) or {}
        a = st.get("attributes") or {}
        heater = e.startswith("water_heater.")
        try:
            cur = float(a.get("temperature") if heater else st.get("state"))
        except (TypeError, ValueError):
            return
        pre = s.get("pre_from") is not None
        if pre and abs(cur - float(s.get("pre_to") or cur)) > 1.5:
            s["pre_from"] = s["pre_to"] = None  # the owner changed it meanwhile: theirs now, nothing to put back
            return
        if not pre and s.get("boost_from") is None:
            s["min_c"] = MIN_C if cur >= MIN_C + 5 else max(30.0, cur - 5)  # a lower own target: a lower floor
        p = self.plans.get(t["id"]) or {}
        starts = [datetime.fromisoformat(x) for x in p.get("off") or []]
        soon = any(now < x <= now + timedelta(hours=PRE_H) for x in starts)
        usual = p.get("usual")
        want = (act and not self._in_off(t["id"], now) and soon and self.water_temp(t, ha.states) is not None
                and s.get("boost_from") is None and price is not None and usual is not None and price <= usual)
        if want == pre:
            return
        # (giving the owner's target back is done in shadow too: it undoes Energy Pilot's own change)
        if want:
            top = min(PRE_MAX_C, float(a.get("max_temp") or a.get("max") or PRE_MAX_C))
            to = min(top, cur + PRE_C)
            if to <= cur + 0.5:
                return
        else:
            to = float(s["pre_from"])
        if heater:
            await ha.call_service("water_heater", "set_temperature", {"entity_id": e, "temperature": to})
        else:
            await ha.call_service("number", "set_value", {"entity_id": e, "value": to})
        # Kept only once it was sent: a write that failed (raised) is tried again next round
        s["pre_from"], s["pre_to"] = (cur, to) if want else (None, None)

    async def _sun_boost(self, ha: Any, t: dict[str, Any], now: datetime, price: float | None, sell: float,
                         grid_w: float | None, act: bool) -> None:
        """Heat extra on the sun the house would sell for little: the target 10 °C up, back when the sun is gone."""
        s, e = self.st(t["id"]), self.temp_control(t, ha.states)
        if not e or (grid_w is None and act) or s.get("pre_from") is not None:
            return  # (heating ahead of a rest: that has the target now)
        st = ha.states.get(e) or {}
        a = st.get("attributes") or {}
        heater = e.startswith("water_heater.")
        try:
            cur = float(a.get("temperature") if heater else st.get("state"))
        except (TypeError, ValueError):
            return
        cheap = price is not None and sell <= max(0.0, price) * 0.5
        # (the sun held back - selling stopped, the export at its limit: what the panels could give counts as sold)
        surplus = grid_w is not None and grid_w - float(self.sun_held_w or 0.0) <= -BOOST_W and cheap
        boosted = s.get("boost_from") is not None
        if boosted and abs(cur - float(s.get("boost_to") or cur)) > 0.6:
            s["boost_from"] = s["boost_to"] = None  # the owner changed it meanwhile: theirs now, nothing to put back
            return
        if boosted and not act:
            # Energy Pilot let go (shadow): the owner's own target back at once, not left raised
            back = float(s["boost_from"])
            if heater:
                await ha.call_service("water_heater", "set_temperature", {"entity_id": e, "temperature": back})
            else:
                await ha.call_service("number", "set_value", {"entity_id": e, "value": back})
            s["boost_from"] = s["boost_to"] = s["boost_since"] = None
            return
        key = "boost_since" if (surplus and not boosted) or (not surplus and boosted) else None
        if key is None:
            s["boost_since"] = None
            return
        since = s.get("boost_since") or now.isoformat()
        s["boost_since"] = since
        if (now - datetime.fromisoformat(since)).total_seconds() < BOOST_S or not act:
            return
        top = min(BOOST_MAX_C, float(a.get("max_temp") or a.get("max") or BOOST_MAX_C))
        to = min(top, cur + BOOST_C) if not boosted else float(s["boost_from"])
        if not boosted and to <= cur + 0.5:
            return  # already as hot as it may go
        if heater:
            await ha.call_service("water_heater", "set_temperature", {"entity_id": e, "temperature": to})
        else:
            await ha.call_service("number", "set_value", {"entity_id": e, "value": to})
        s["boost_since"] = None
        if boosted:
            s["boost_from"] = s["boost_to"] = None
        else:
            s["boost_from"], s["boost_to"] = cur, to

    async def _tick_machine(self, ha: Any, t: dict[str, Any], now: datetime, price: float | None, sell: float,
                            grid_w: float | None, dt_s: float, act: bool = True) -> None:
        """A machine is never switched off: only started when it is ready and the time has come - unless it resumes
        by itself after a power cut and the user said so: then its plug is switched off when it starts, on at the time."""
        tid, s = t["id"], self.st(t["id"])
        w = _num(ha.states.get(t["power"])) if t.get("power") else None
        p = self.plans.get(tid) or {}
        resume = bool(t.get("resume") and t.get("switch") and t.get("power")) and act
        if s.pop("resume_now", None) and t.get("switch"):
            self._sent[t["switch"]] = now
            await ha.call_service("homeassistant", "turn_on", {"entity_id": t["switch"]})
        if resume and await self._pause(ha, t, s, w, now):
            return
        if resume and s.get("paused") and not s.get("start_sent") and not p.get("start") \
                and (now - datetime.fromisoformat(s["paused"])).total_seconds() >= NO_PLAN_S:
            p = {"start": now.isoformat()}  # no time found: it runs now rather than stay off
        go_now = bool(s.get("go_now"))
        if go_now and s.get("armed") and not s.get("running") and not s.get("start_sent"):
            p = {**p, "start": now.isoformat()}  # "Start now" (#226): not waiting for the plan's time
        # While the car charges (#453): its start waits - never a run under way, "Start now", one that must start now
        # to be done by its time, or one that has waited CAR_WAIT_MAX_H already
        due = bool(s.get("armed") and not s.get("running") and not s.get("start_sent") and p.get("start")
                   and datetime.fromisoformat(p["start"]) <= now)
        if s.get("car_since") and (now - datetime.fromisoformat(s["car_since"])).total_seconds() >= CAR_WAIT_MAX_H * 3600:
            s["car_go"] = True  # waited long enough: it starts, until the car is done
        cw = self.car_wait(t, s, now, go_now or bool(s.get("running")) or bool(s.get("start_sent")) or bool(s.get("car_go"))
                           or self._late(t, now, self.need(t)[1]))
        s["held"] = cw if due else None
        if not due:
            s.pop("car_since", None)  # (the wait for the car counts from the start time on)
        if due and not cw:
            s["start_sent"] = now.isoformat()
            if resume and s.get("paused"):  # the plug on again: the machine goes on where it was
                self._sent[t["switch"]] = now
                await ha.call_service("homeassistant", "turn_on", {"entity_id": t["switch"]})
            elif (st := t.get("start")) and (act or go_now):  # in shadow the user is only told - unless they pressed "Start now"
                domain = st.split(".")[0]
                if domain == "button":
                    await ha.call_service("button", "press", {"entity_id": st})
                elif domain in ("switch", "input_boolean"):
                    await ha.call_service(domain, "turn_on", {"entity_id": st})
            else:
                await ha.call_service("persistent_notification", "create", {
                    "notification_id": f"energy_pilot_{tid}", "title": "Energy Pilot",
                    "message": f"▶ {t.get('name') or 'Machine'}: start it now."})
        _, minutes, kw = self.need(t)
        running_now = (w is not None and w > RUN_W) or (w is None and s.get("start_sent") is not None)
        if running_now and not s.get("running"):
            s["running"], s["started"], s["paused"] = True, now.isoformat(), None
        if s.get("running"):
            self._measure(s, w if w is not None else kw * 1000, now, self._price_now(price, sell, grid_w), dt_s)
            ended = False
            if w is not None:
                if w < IDLE_W:
                    s["quiet_since"] = s.get("quiet_since") or now.isoformat()
                    ended = (now - datetime.fromisoformat(s["quiet_since"])).total_seconds() >= MACHINE_END_S
                else:
                    s["quiet_since"] = None
            else:
                ended = float(s.get("min_now") or 0) >= minutes
            if ended:
                if w is not None:  # the resting minutes at the end are not part of the run
                    s["min_now"] = max(0.0, float(s.get("min_now") or 0) - MACHINE_END_S / 60)
                self._finish(s, now)
                s["running"], s["armed"], s["start_sent"], s["started"] = False, False, None, None
                s.pop("go_now", None)  # back to planning by price and sun for the next run
        elif s.get("start_sent") and w is not None:
            sent = datetime.fromisoformat(s["start_sent"])
            remote = t.get("start") or (resume and s.get("paused"))
            if (now - sent).total_seconds() > 30 * 60 and not remote:
                pass  # told the user; still waiting for them to press start - keep waiting
            elif (now - sent).total_seconds() > 10 * 60 and remote:
                s["start_sent"] = None  # the start didn't take (door open, remote start off): try again next round

    async def _pause(self, ha: Any, t: dict[str, Any], s: dict[str, Any], w: float | None, now: datetime) -> bool:
        """The user pressed start on a machine that resumes after a power cut: its plug off now, a start time planned."""
        if s.get("running") or s.get("paused") or s.get("start_sent") or w is None or w <= RUN_W:
            return False
        if (ha.states.get(t["switch"]) or {}).get("state") != "on":
            return False
        last = (s.get("last") or {}).get("end")
        if last and (now - datetime.fromisoformat(last)).total_seconds() < REARM_S:
            return False  # still the run that just ended
        self._sent[t["switch"]] = now
        await ha.call_service("homeassistant", "turn_off", {"entity_id": t["switch"]})
        s["armed"], s["paused"], s["quiet_since"] = True, now.isoformat(), None
        self.replan = True
        return True

    async def hp_release(self, ha: Any, tid: str | None = None) -> None:
        """Stop / everything back to shadow: the heat pump contacts Energy Pilot switched on - off now, not next round."""
        async with self.hp.lock:
            for k, s in list(self.s.items()):
                if (tid is None or k == tid) and isinstance(s, dict) and s.get("by_us") and s.get("on_entity"):
                    await self.hp.release(ha, s, self.save, "stop")

    def owns(self) -> bool:
        """A heat pump contact or a battery heater Energy Pilot switched on (it must be switched off, even with no things
        left)."""
        return any(isinstance(s, dict) and ((s.get("by_us") and s.get("on_entity")) or (s.get("bh_by_us") and s.get("bh_switch")))
                   for s in self.s.values())

    def start_now(self, tid: str) -> None:
        """"Start now" (#226): ready and started at once, whatever the price or sun - a planned start is replaced. A
        machine paused on its plug (it resumes after a power cut) gets its plug back on. Back to normal after the run."""
        s = self.st(tid)
        if s.get("running"):
            return
        if s.get("paused"):
            s["paused"], s["resume_now"], s["armed"] = None, True, False
            return
        s["armed"], s["go_now"], s["start_sent"] = True, True, None
        self.replan = True

    def arm(self, tid: str, armed: bool, kind: str | None = None) -> None:
        s = self.st(tid)
        if kind == "heatpump":  # Stop - or the contact confirmed again (after it turned the pump down)
            if not armed:
                self.hp.stop(s, datetime.now().astimezone())
            else:
                for k in ("blocked", "verify", "stop_until", "quiet", "drops", "checked"):
                    s.pop(k, None)
            return
        s["armed"] = bool(armed)
        if not armed:
            s["start_sent"] = None
            s.pop("go_now", None)
            if s.get("paused"):
                s["paused"], s["resume_now"] = None, True  # cancelled while paused: the plug on again, it runs now

    # ---------- for the page ----------

    def view(self, settings: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
        out = []
        for t in self.items(settings):
            tid, s = t["id"], self.st(t["id"])
            p = self.plans.get(tid) or {}
            kwh, minutes, _ = self.need(t)
            if t.get("kind") == "pump":
                status = "done" if self.full_today(tid, now) else "running" if self._in_hours(tid, now) else \
                    "planned" if p.get("hours") else "idle"
            elif t.get("kind") == "heatpump":
                hp = self.hp.view(t, s, now, getattr(self, "registry", None) or [])
                status = hp["status"]
            elif t.get("kind") == "heater":
                status = ("cold" if s.get("cold") else "pause") if self._in_off(tid, now) else "sun_boost" if s.get("boost_from") is not None \
                    else "pre_heat" if s.get("pre_from") is not None else "heat"
            elif t.get("kind") == "battery_heater":
                status = ("would_now" if s.get("would") else "owner" if s.get("on") else "would" if p.get("hours") else "idle") \
                    if s.get("shadow") else "heating" if s.get("bh_by_us") and s.get("on") else "owner" if s.get("on") \
                    else "planned" if p.get("hours") else "idle"
            elif t.get("kind") == "machine":
                status = "running" if s.get("running") else "waiting_start" if s.get("start_sent") else \
                    "planned" if s.get("armed") and p.get("start") else "armed" if s.get("armed") else \
                    "done" if s.get("last") and datetime.fromisoformat(s["last"]["end"]).date() == now.date() else "idle"
            else:
                on = bool(self._in_hours(tid, now))
                status = "full" if self.full_today(tid, now) else "charging" if on else "planned" if p.get("hours") else "idle"
            out.append({"id": tid, "name": t.get("name") or "", "icon": t.get("icon") or "", "kind": t.get("kind") or "battery",
                        "status": status, "hours": p.get("hours") or [], "start": p.get("start"), "sun": p.get("sun", False),
                        "slot_h": p.get("slot_h"), "kwh_now": round(float(s.get("kwh_now") or 0), 2), "need_kwh": round(kwh, 2),
                        "minutes": round(minutes), "learned": self.learned(tid), "last": s.get("last"),
                        "done_at": s.get("done"), "armed": bool(s.get("armed")), "paused": bool(s.get("paused")), "go_now": bool(s.get("go_now")),
                        "remote": bool(t.get("start")),
                        # waiting for the car now (#453): "car" (set so) or "phase" (a phase near the main fuse)
                        "car_wait": (s.get("held") or None) if getattr(self, "car_on", False) and t.get("kind") in ("battery", None, "pump", "heater", "machine") else None,
                        "while_car": t.get("while_car") or "auto",
                        "resume": bool(t.get("resume") and t.get("switch") and t.get("power")), "off": p.get("off") or [],
                        "hp": hp if t.get("kind") == "heatpump" else None,
                        "run_h": round(self.ran_today(tid, now) / 60, 1), "temp": s.get("temp") if t.get("kind") in ("heater", "battery_heater") else None, "need_h": self.pump_hours(t) if t.get("kind") == "pump" else None,
                        **({"charge_at": p.get("charge_at"), "below": self.heat_below(t), "cabinet": (self.batt_temp or {}).get("cabinet")}
                           if t.get("kind") == "battery_heater" else {})})
        return out


# ---------- finding them ----------

MACHINE_WORDS = re.compile(r"wash|vaske|vask_|dish|opvask|geschirr|spuel|spül|dryer|tørre|toerre|tumble|trockner|lave.?linge|"
                           r"lave.?vaisselle|seche|sèche|vaatwas|wasmachine|droger|tvatt|tvätt|disk|tork|oppvask", re.I)
BATTERY_WORDS = re.compile(r"mower|plæne|plaene|automower|rasenm|tondeuse|maaier|grasklipp|gräsklipp|gressklipp|e.?bike|"
                           r"elcykel|cykel|bike|fahrrad|velo|vélo|fiets|sykkel|tool|værktøj|vaerktoej|werkzeug|outil|gereedschap|verktyg", re.I)
POOL_WORDS = re.compile(r"pool|swim|spa_|_spa|jacuzzi|hot.?tub|whirlpool|svømme|svoemme|bassin|schwimm|piscine|zwembad|bassäng|basseng", re.I)
HEATER_WORDS = re.compile(r"water.?heater|boiler|vvb|varmtvand|varmvand|varmvann|varmvatten|elpatron|immersion|warmwasser|"
                          r"warmwater|chauffe.?eau|ballon|eddi", re.I)
NOT_THING = re.compile(r"phone|iphone|pixel|galaxy|ipad|tablet|laptop|macbook|watch|_tv|tv_|television|heat.?pump|varmepumpe|"
                       r"light|lys|lamp|inverter|growatt|battery_soc|ev_|charger|wallbox|keba|easee|zappi|car_|"
                       # a floor heating valve or a thermostat runs by its own room temperature (#432: a telestat offered)
                       r"telestat|termostat|thermostat|aktuator|actuator|ventil|valve|radiator|gulvvarme|floor_?heat|fussboden|stellantrieb", re.I)


ROOM_WORDS = re.compile(r"vaskerum|vaskehus|bryggers|laundry|utility|waschk|buanderie|wasruimte|tvättstuga|vaskerom|_room|rum_|fp300|presence|motion|sensor", re.I)
SMART_DOMAINS = ("lawn_mower", "vacuum")
START = re.compile(r"(?<!re)(?<!re_)start(?!_time)", re.I)


def icon_for(text: str) -> str:
    t = text.lower()
    for key, words in (("dish", r"dish|opvask|geschirr|vaisselle|vaatwas|disk|oppvask|spül|spuel"),
                       ("dryer", r"dryer|tørre|toerre|tumble|trockner|seche|sèche|droger|tork"),
                       ("wash", r"wash|vask|linge|wasmachine|tvatt|tvätt"),
                       ("mower", r"mower|plæne|plaene|rasenm|tondeuse|maaier|klipp"),
                       ("bike", r"bike|cykel|fahrrad|velo|vélo|fiets|sykkel"),
                       ("tool", r"tool|værktøj|vaerktoej|werkzeug|outil|gereedschap|verktyg")):
        if re.search(words, t):
            return key
    return "plug"


def find(registry: list[dict[str, Any]], devices: dict[str, dict[str, Any]], states: dict[str, Any],
         taken: set[str], dismissed: list[str]) -> list[dict[str, Any]]:
    """Machines and small batteries in Home Assistant worth offering - only what clearly is one: a machine that can be
    started or measured, a mower or bike battery on a switch. Never phones, lights, the car or the house battery."""
    by_dev: dict[str, list[dict[str, Any]]] = {}
    for e in registry:
        if e.get("disabled_by") or e.get("platform") == "mobile_app" or e["entity_id"] not in states or not e.get("device_id"):
            continue
        by_dev.setdefault(e["device_id"], []).append(e)
    out = []
    for dev, ents in by_dev.items():
        if dev in dismissed:
            continue
        d = devices.get(dev) or {}
        dname = str(d.get("name_by_user") or d.get("name") or "")
        text = " ".join([dname, str(d.get("model") or ""), str(d.get("manufacturer") or "")]
                        + [e["entity_id"] for e in ents]).lower().replace(" ", "_")
        dn = dname.lower().replace(" ", "_")
        if NOT_THING.search(dn) or ROOM_WORDS.search(dn):
            continue  # a sensor in the laundry room is not the washing machine
        ids = [e["entity_id"] for e in ents]
        if any(i in taken for i in ids) or any(i.split(".")[0] in SMART_DOMAINS for i in ids):
            continue  # a robot mower or vacuum runs its own dock: nothing to switch
        power = next((i for i in ids if i.startswith("sensor.") and (states[i].get("attributes") or {}).get("device_class") == "power"), None)
        switch = next((i for i in ids if i.startswith("switch.") and not re.search(r"child|lock|led|light|lys|sound|beep|mode|indicator", i)), None)
        if switch and not power and not HEATER_WORDS.search(switch) and not re.search(r"plug|outlet|socket|stik|stikkontakt|relay|relæ|power|strom|steckdose|prise|shelly|tasmota|sonoff|grillplats|tradfri", switch + " " + text):
            switch = None  # only a switch that powers something: a smart plug or a relay
        start = next((i for i in ids if i.startswith("button.") and START.search(i)), None) or \
            next((i for i in ids if i.startswith("switch.") and re.search(r"remote_start", i)), None)
        if POOL_WORDS.search(text) and switch and not HEATER_WORDS.search(text) and not re.search(r"heat|varme|wärme|chauff|warmte|värme", text):
            out.append({"device": dev, "kind": "pump", "name": dname or ids[0], "icon": "pool", "switch": switch, "power": power, "hours_day": PUMP_H})
        elif HEATER_WORDS.search(text) and switch:
            out.append({"device": dev, "kind": "heater", "name": dname or ids[0], "icon": "heater", "switch": switch, "power": power})
        elif MACHINE_WORDS.search(dn + " " + str(d.get("model") or "").lower()) and (start or power):
            out.append({"device": dev, "kind": "machine", "name": dname or ids[0], "icon": icon_for(text), "start": start, "power": power,
                        "remote": bool(start)})
        elif BATTERY_WORDS.search(text) and switch:
            out.append({"device": dev, "kind": "battery", "name": dname or ids[0], "icon": icon_for(text), "switch": switch, "power": power})
    return sorted(out, key=lambda c: (c["kind"] != "machine", c["name"].lower()))


def dismissed_after(old: Any, new: Any, reg: dict[str, dict[str, Any]], dismissed: Any) -> list[str]:
    """The devices said no to once things are saved: a thing removed is a thing said no to, so its device isn't
    offered again (#432: a removed suggestion came back)."""
    keep = {t.get("id") for t in new or [] if isinstance(t, dict)}
    gone = {(reg.get(v) or {}).get("device_id") for t in old or [] if isinstance(t, dict) and t.get("id") not in keep
            for v in t.values() if isinstance(v, str) and v in reg}
    out = list(dismissed or [])
    return out + [d for d in sorted(x for x in gone if x) if d not in out]


# ---------- what to pick from (Settings) ----------

PLUG_WORDS = re.compile(r"plug|outlet|socket|stik|stikkontakt|relay|relæ|power|strom|steckdose|prise|shelly|tasmota|sonoff|grillplats|tradfri", re.I)
NOT_SWITCH = re.compile(r"growatt|inverter|varmepumpe|heat.?pump|child|lock|led|light|lys|lamp|sound|beep|mode|indicator|display|buzzer|alarm|update|auto|ai_|schedule|night|eco|"
                        r"boost|vacation|frost|mop|wash_|dock|camera|motion|privacy", re.I)
MAIN_POWER = re.compile(r"(^|[._])(pv|ev|l1|l2|l3|net|grid|sol|solar|house|load)([._]|$)|inverter|growatt|battery|batteri|husets|phase|charger|"
                        r"lader|keba|easee|zappi|wallbox|kamst|meter|måler|maaler|gateway|elmåler", re.I)


def options(registry: list[dict[str, Any]], devices: dict[str, dict[str, Any]], states: dict[str, Any], used: set[str]) -> dict[str, Any]:
    """The switches, start buttons and power sensors that make sense for a thing - and all of them, for 'show all'."""
    by_id = {e["entity_id"]: e for e in registry}
    phones = {e["entity_id"] for e in registry if e.get("platform") == "mobile_app"}
    power_devs = {e.get("device_id") for e in registry if e["entity_id"].startswith("sensor.") and e.get("device_id")
                  and (states.get(e["entity_id"], {}).get("attributes") or {}).get("device_class") == "power"}
    smart = {e.get("device_id") for e in registry if e["entity_id"].split(".")[0] in ("lawn_mower", "vacuum", "light", "climate", "media_player")}

    def row(e: str) -> dict[str, Any]:
        return {"entity_id": e, "name": str((states[e].get("attributes") or {}).get("friendly_name") or e),
                "device": (by_id.get(e) or {}).get("device_id") or ""}

    sw_all, pw_all, switches, starts, power, climate = [], [], [], [], [], []
    for e, s in states.items():
        if e in phones or e in used:
            continue
        domain = e.split(".")[0]
        dev = (by_id.get(e) or {}).get("device_id")
        if domain == "climate":
            climate.append(row(e))  # a thermostat can be a battery heater
        if domain in ("switch", "button", "input_boolean"):
            sw_all.append(row(e))
            text = e + " " + str((s.get("attributes") or {}).get("friendly_name") or "").lower().replace(" ", "_")
            if (domain == "button" and START.search(e) or re.search(r"remote_start", e)) and not re.search(r"stream|p2p|camera|record|doorbell|ringeklokke", text):
                starts.append(row(e))
            elif domain == "switch" and not NOT_SWITCH.search(text) and dev not in smart and (dev in power_devs or PLUG_WORDS.search(text)):
                switches.append(row(e))
        elif domain == "sensor" and (s.get("attributes") or {}).get("device_class") == "power":
            pw_all.append(row(e))
            name = e + " " + str((s.get("attributes") or {}).get("friendly_name") or "").lower().replace(" ", "_")
            if not MAIN_POWER.search(name) and dev and dev not in smart:
                power.append(row(e))
    key = lambda x: x["name"].lower()  # noqa: E731
    return {"switches": sorted(switches, key=key), "starts": sorted(starts, key=key), "power": sorted(power, key=key),
            "all_switches": sorted(sw_all, key=key), "all_power": sorted(pw_all, key=key),
            # a battery heater: a thermostat or a plug/relay - and every switch or thermostat, for "show all"
            "heaters": sorted(climate + switches, key=key),
            "all_heaters": sorted(climate + [x for x in sw_all if not x["entity_id"].startswith("button.")], key=key)}
