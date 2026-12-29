"""Stop selling solar when the price is negative: the inverter's export limit goes to 0 while selling would cost money,
and back to what it was afterwards. The house and the battery still use all the sun - only the grid gets none.

It follows the battery's mode: in shadow it only shows what it would do; in control it sets the chosen setting.
Off until the user turns it on and picks the setting (Settings -> Solar), because it changes the inverter.
"""

from __future__ import annotations

from datetime import datetime
import logging
import re
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)
# Settings that limit what goes to the grid, by brand: a number in W or %, a mode to choose, or a switch.
PATTERNS = [
    # (input_number/input_select: mkaiser's older Sungrow package keeps them as helpers its automations write, #416)
    r"^(input_)?number\..*(export_limit|export_power_limit|feed_?in_limit|max_feed_?in|grid_export_limit|export_control_user_limit|export_power_rate|active_power_limit|zero_export|export_max)",
    r"^(input_)?select\..*(export_limiter|active_power_control|export_rule|allow_export|limit_control_mode|export_limit_mode|export_power_limit_mode|zero_export)",
    r"^switch\..*(export_limit|export_power_limit|feed_?in|zero_export|grid_export|solar_sell$)",
]
# By brand (the battery's inverter profile): the settings that stop the export, and the value. Growatt needs the
# limiter on AND the limit at 0 %.
PRESETS = {
    "growatt": [(r"^select\..*export_limiter$", "Enabled"), (r"^number\..*export_power_rate$", "0")],
    # Deye through ESPHome: its "Solar sell" switch off - the sun still covers the house and the battery (#109)
    "deye_esphome": [(r"^switch\..*solar_sell$", "off")],
    "growatt_tlxh": [(r"^select\..*export_limit(er)?(_enabled|_mode)?$", "Enabled"), (r"^number\..*export_(power_rate|limit_power_rate)$", "0")],
}
# Huawei Solar has no export-limit entity: its active power control is a service on the inverter's device (#219) -
# set_zero_power_grid_connection stops the export, reset_maximum_feed_grid_power gives it back. Kept as a setting of
# its own, "huawei_solar:<device id>", with the values "zero" and "reset".
HUAWEI = "huawei_solar:"


def _is(e: str, kind: str) -> bool:
    """A number/select/switch - or Home Assistant's own helper of that kind (input_number, input_select)."""
    return e.startswith((f"{kind}.", f"input_{kind}."))


def huawei_inverter(registry: list[dict[str, Any]] | None) -> str | None:
    """The Huawei inverter's device (its input or active power sensor) - the one the export services act on."""
    for e in registry or []:
        eid = e.get("entity_id") or ""
        # By its name, or - with the entity named in another language ("sensor.omvormer_ingangsvermogen", #275) - by
        # the integration's own key for it
        keys = f"{eid} {e.get('translation_key') or ''} {e.get('unique_id') or ''}"
        if e.get("platform") == "huawei_solar" and e.get("device_id") and eid.startswith("sensor.") \
                and re.search(r"(input_power|active_power)(\s|$)", keys) and not re.search(r"meter|batter|grid_", keys):
            return e["device_id"]
    return None


TEST_S = 120  # the test: how long it waits for the export to stop
RESET_S = 1800  # set again every 30 minutes while it lasts (an inverter may put its own value back)
DAY_STARTS = 6  # at most this many stops a day: fewer writes to the inverter (a flash that wears, a link that drops)
BRIDGE_S = 1800  # a gap of up to 30 minutes between two negative stretches: the limit stays at 0 through it
VERIFY_WAIT_S = 60  # the first stop on an installation: the export is looked at after a minute …
VERIFY_S = 300  # … and if it still goes out after 5 minutes, this setting doesn't stop it
VERIFY_LEFT_W = 100  # "stopped": at most this much still going out (or a tenth of what went out before)


def candidates(states: dict[str, Any]) -> list[dict[str, Any]]:
    """The settings in Home Assistant that look like an export limit - for the user to pick from."""
    out = []
    for e, st in states.items():
        if any(re.search(p, e) or re.search(p, re.sub(r"_\d+$", "", e)) for p in PATTERNS) and (st.get("state") not in (None, "unavailable")):
            a = st.get("attributes") or {}
            out.append({"entity_id": e, "name": a.get("friendly_name") or e, "state": st.get("state"), "options": a.get("options"),
                        "unit": a.get("unit_of_measurement"), "min": a.get("min")})
    return sorted(out, key=lambda c: (not _is(c["entity_id"], "number"), c["name"]))


PUT_BACK_TRIES = 10  # rounds the owner's value is written again until the entity shows it

class Curtail:
    def __init__(self, ha: Any, ov: Any, controller: Any) -> None:
        self.ha, self.ov, self.ctl = ha, ov, controller
        self.last: dict[str, Any] = {}
        self.testing = False
        self._gap_since: float | None = None  # when the price last went above the limit while selling was stopped

    def suggest(self) -> dict[str, Any] | None:
        """What to use, from the brand: the known settings for the inverter - else the first export limit found (to 0)."""
        key = self.ctl.profile_key("battery") if self.ctl and hasattr(self.ctl, "profile_key") else None
        found = []
        for pat, val in PRESETS.get(key or "", []):
            # (Home Assistant's "_2" for a re-added integration counts too - #109)
            e = next((x for x in sorted(self.ha.states) if re.search(pat, x) or re.search(pat, re.sub(r"_\d+$", "", x))), None)
            if e:
                found.append((e, val))
        if found:
            return {"entity": found[0][0], "value": found[0][1], "extra": [list(x) for x in found[1:]], "from": key}
        num = next((c for c in candidates(self.ha.states) if _is(c["entity_id"], "number") and "solar_sell" not in c["entity_id"]), None)
        if num:
            return {"entity": num["entity_id"], "value": "0", "extra": [], "from": None}
        if (dev := huawei_inverter(getattr(self.ctl, "registry", None) if self.ctl else None)):
            return {"entity": HUAWEI + dev, "value": "zero", "extra": [], "from": "huawei_solar"}
        return None

    def targets(self) -> list[tuple[str, str]]:
        out = [(self.cfg["entity"], self.target())] if self.cfg.get("entity") and self.target() is not None else []
        return out + [(str(e), str(v)) for e, v in self.cfg.get("extra") or [] if e and e in self.ha.states]

    @property
    def cfg(self) -> dict[str, Any]:
        return self.ov.settings.get("curtail") or {}

    def sell_now(self) -> float | None:
        """What selling one kWh earns now: the feed-in price when it changes (a sensor or the tariff plan); otherwise
        the buying price itself when that is below 0 (then selling surely costs too)."""
        eng = self.ov.engine
        if not eng:
            return None
        return self.sell_at(datetime.now(eng.tz))

    def sell_at(self, now: datetime) -> float | None:
        """What selling one kWh earns at that time (now, or a little ahead) - as sell_now()."""
        eng = self.ov.engine
        if not eng:
            return None
        sells = eng.sell_prices()
        if sells:
            return eng.sell_at(sells, now, 0.0)
        if self.ov.settings.get("sell") and hasattr(eng, "sell_fixed"):
            # A fixed feed-in price (less its fee) is what selling earns - not the buying price: paid 0.6 a kWh while
            # buying is below 0 isn't a reason to stop, and a fee above the price is (every kWh sold costs).
            return eng.sell_fixed()
        rows = [h for h in (self.ov.plan() or {}).get("hours") or [] if h.get("t") and h.get("price") is not None]
        past = [h for h in rows if datetime.fromisoformat(h["t"]) <= now]
        price = past[-1]["price"] if past else None
        return price if price is not None and price < 0 else 1.0

    def target(self) -> str | None:
        """The value that stops selling: 0 for a number, the chosen option for a mode, on/off for a switch."""
        e, c = self.cfg.get("entity") or "", self.cfg
        if _is(e, "number"):
            return str(c.get("value") if c.get("value") not in (None, "") else 0)
        if (_is(e, "select") or e.startswith("switch.")):
            return str(c.get("value") or "") or None
        if e.startswith(HUAWEI):
            return "zero"
        return None

    def _fit(self, e: str, v: str) -> tuple[str | None, bool]:
        """The value as the entity takes it: a number inside its min/max on its step, an option it has. Returns
        (value, exact) - exact False when it had to be moved; None when it can't be set at all."""
        if e.startswith(HUAWEI):
            return (v, True) if v in ("zero", "reset") else (None, False)
        a = (self.ha.states.get(e) or {}).get("attributes") or {}
        if _is(e, "number"):
            try:
                n = float(v)
            except (TypeError, ValueError):
                return None, False
            lo, hi, step = (a.get(k) for k in ("min", "max", "step"))
            m = n
            try:
                if lo is not None:
                    m = max(m, float(lo))
                if hi is not None:
                    m = min(m, float(hi))
                if step and float(step) > 0:
                    base = float(lo or 0)
                    m = base + round((m - base) / float(step)) * float(step)
                    if hi is not None:
                        m = min(m, float(hi))
            except (TypeError, ValueError):
                m = n
            m = round(m, 6)
            return (str(int(m)) if float(m).is_integer() else str(m)), abs(m - n) < 1e-6
        if _is(e, "select") and a.get("options") and v not in a["options"]:
            return None, False
        return v, True

    async def _set(self, e: str, v: str) -> bool:
        try:
            if e.startswith(HUAWEI):
                dev = e[len(HUAWEI):]
                await self.ha.call_service("huawei_solar", "set_zero_power_grid_connection" if v == "zero" else "reset_maximum_feed_grid_power",
                                           {"device_id": dev})
                self.__dict__.setdefault("_svc", {})[e] = v  # a service has no state to read back: what was sent last
                return True
            if _is(e, "number"):
                n = float(v)
                await self.ha.call_service(e.split(".")[0], "set_value", {"entity_id": e, "value": int(n) if n.is_integer() else n})
            elif _is(e, "select"):
                await self.ha.call_service(e.split(".")[0], "select_option", {"entity_id": e, "option": v})
            elif e.startswith("switch."):
                await self.ha.call_service("switch", f"turn_{'on' if v == 'on' else 'off'}", {"entity_id": e})
            return True
        except Exception as err:  # noqa: BLE001 - the inverter said no (shown, not an error in Energy Pilot itself)
            from .selftest import error_kind

            _LOGGER.warning("Could not set %s to %s: %s", e, v, err)
            self.last = {**(self.last or {}), "failed": error_kind(f"{e.split('.')[0]}.set: {err}")}
            return False

    async def tick(self) -> None:
        c = self.cfg
        if not self.testing:
            self._mend_huawei_test()
        if c.get("on") and not c.get("entity") and (sg := self.suggest()):
            self.ov.save({"curtail": {**c, **sg}})  # turned on: chosen from the brand (it can be changed)
            c = self.cfg
        if not self.testing and not c.get("on") and (left := self.ov.settings.get("curtail_saved")) is not None:
            # Turned off while selling was stopped: the owner's values still go back (they were left at 0 before).
            self.ov.save({"curtail_saved": await self._put_back(left) or None})
        if self.testing or not c.get("on") or not self.targets():
            if not c.get("on"):
                self.last = {}
            return
        sell = self.sell_now()
        below = float(c.get("below", 0) or 0)
        want = sell is not None and sell < below
        mode = self.ctl.mode("battery") if self.ctl else "shadow"
        saved = self.ov.settings.get("curtail_saved")
        self.last = {"want": want, "sell": sell, "mode": mode, "active": saved is not None, "t": time.time()}
        if mode != "control":
            if saved is not None:  # left stopped when control ended: the owner's values back (tried again until done)
                self.ov.save({"curtail_saved": await self._put_back(saved) or None})
            return
        if self.verdict() == "failed":
            # Tried here once and the export went on: this setting doesn't stop it on this inverter - not used again
            # (the self-check says so), and nothing is left at 0
            self.last = {**self.last, "no_effect": True}
            if saved is not None:
                self.ov.save({"curtail_saved": await self._put_back(saved) or None})
            return
        if not want and saved is not None and self._bridged(below):
            want = True  # only a short gap until the price is below 0 again: kept at 0, not lifted and set again
            self.last = {**self.last, "bridged": True}
        elif want or saved is None:
            self._gap_since = None
        if want and saved is None and self._starts_today() >= DAY_STARTS:
            self.last = {**self.last, "capped": True}  # enough stops today: the inverter is left alone
            return
        # The battery is selling, or the test drives it: the same setting (a Deye's limit mode) is the battery's now.
        busy = self.ctl and ("battery" in getattr(self.ctl, "testing", set())
                             or ((getattr(self.ctl, "last", None) or {}).get("battery") or {}).get("intent") == "export")
        if want and busy:
            return
        if want:
            # A stop the setting can't take (an export limit that can't go to 0, an option it doesn't have) isn't
            # written over and over: shown as not possible here instead - and selling isn't shown as stopped.
            fits = [(e, *self._fit(e, v)) for e, v in self.targets()]
            bad = [e for e, v, exact in fits if v is None or not exact]
            if bad:
                self.last = {**self.last, "unsupported": bad[0]}
            if not any(v is not None and exact for _e, v, exact in fits):
                return
            starting = saved is None
            if saved is None:
                saved = {e: st for e, _v in self.targets() if (st := ("reset" if e.startswith(HUAWEI) else (self.ha.states.get(e) or {}).get("state")))
                         not in (None, "unknown", "unavailable")}
                self.ov.save({"curtail_saved": saved})  # the owner's own values, put back afterwards
            again = time.time() - float(c.get("_t") or 0) > RESET_S
            todo = [(e, v) for e, v, exact in fits if v is not None and exact and (again or not self._shows(e, v))]
            ok = [await self._set(e, v) for e, v in todo]
            if todo and all(ok):
                _LOGGER.info("Selling stopped - the price is %s", sell)
                self.ov.save({"curtail": {**c, "_t": time.time()}})
                if starting:
                    self._started()
            if await self._verify(saved):
                return
        elif saved is not None:
            # Only what was put back is forgotten: a value that couldn't be written (the link was down) is kept and
            # tried again next round - else the export limit stayed at 0 for good, and the next stop would even save
            # that 0 as the owner's own value.
            self.ov.save({"curtail_saved": await self._put_back(saved) or None})
            self._check_set(pending=None)  # lifted before it could be seen: looked at again the next time

    # ---------- fewer stops, short gaps bridged, and the first stop checked ----------

    def _key(self) -> str:
        """What the first-stop check is kept for: the inverter's profile and the setting used."""
        prof = self.ctl.profile_key("battery") if self.ctl and hasattr(self.ctl, "profile_key") else None
        return f"{prof or 'own'}:{self.cfg.get('entity') or ''}"

    def _check(self) -> dict[str, Any]:
        return dict(self.ov.settings.get("curtail_check") or {})

    def _check_set(self, **changes: Any) -> None:
        cur = self._check()
        if all(cur.get(k) == v for k, v in changes.items()):
            return  # nothing new: the settings file isn't written
        self.ov.save({"curtail_check": {**cur, **changes}})

    def verdict(self) -> str | None:
        """"ok" when a stop was seen to work here, "failed" when the export went on, None: not seen yet."""
        return (self._check().get("verified") or {}).get(self._key())

    def _verdict_set(self, verdict: str) -> None:
        self._check_set(verified={**(self._check().get("verified") or {}), self._key(): verdict}, pending=None)

    def _today(self) -> str:
        eng = getattr(self.ov, "engine", None)
        return datetime.now(eng.tz).date().isoformat() if eng and getattr(eng, "tz", None) else time.strftime("%Y-%m-%d")

    def _starts_today(self) -> int:
        ch = self._check()
        return int(ch.get("starts") or 0) if ch.get("day") == self._today() else 0

    def _started(self) -> None:
        """A new stop: counted for the day, and - the first time here - looked at to see the export really stops."""
        changes: dict[str, Any] = {"day": self._today(), "starts": self._starts_today() + 1}
        grid = self._grid()
        if self.verdict() is None and grid is not None and grid < -150:
            changes["pending"] = {"key": self._key(), "t": time.time(), "before": grid}  # (no sun going out: nothing to see)
        self._check_set(**changes)

    def _grid(self) -> float | None:
        """The grid's power as measured (- = going out), None when there is no meter to go by."""
        flow = getattr(self.ov, "flow", None)
        f = (flow() if callable(flow) else None) or {}
        return f.get("grid") if f.get("grid_measured", True) else None

    def _bridged(self, below: float) -> bool:
        """Is the price back below the limit within BRIDGE_S of when it went above it? (the gap so far counts)"""
        now_t = time.time()
        since = getattr(self, "_gap_since", None) or now_t
        self._gap_since = since
        eng = getattr(self.ov, "engine", None)
        if not eng or not getattr(eng, "tz", None):
            return False
        now = datetime.now(eng.tz)
        from datetime import timedelta

        for k in range(1, BRIDGE_S // 300 + 1):
            ahead = now + timedelta(seconds=300 * k)
            if ahead.timestamp() - since > BRIDGE_S:
                break
            p = self.sell_at(ahead)
            if p is not None and p < below:
                return True
        return False

    async def _verify(self, saved: dict[str, Any]) -> bool:
        """The first stop on an installation: did the export fall to (nearly) 0? When it still goes out after
        VERIFY_S, this setting doesn't stop it here: the owner's values go back and it isn't used again. Returns
        True when it was given up."""
        p = self._check().get("pending")
        if not p or p.get("key") != self._key():
            return False
        gone = time.time() - float(p.get("t") or 0)
        if gone < VERIFY_WAIT_S:
            return False
        g = self._grid()
        if g is None:
            if gone > 3 * VERIFY_S:
                self._check_set(pending=None)  # no meter reading all along: looked at again the next time
            return False
        before = abs(float(p.get("before") or 0))
        if -g <= max(VERIFY_LEFT_W, 0.1 * before):
            _LOGGER.info("Selling stopped: the export fell from %.0f W to %.0f W - this setting works here", before, -g)
            self._verdict_set("ok")
            return False
        if gone < VERIFY_S:
            return False
        if g > -150:
            self._check_set(pending=None)  # the sun went meanwhile: can't tell - the next stop looks again
            return False
        _LOGGER.warning("Selling stopped, but %.0f W still went out after %d minutes - %s doesn't stop the export on this "
                        "inverter; put back and not used again", -g, VERIFY_S // 60, self.cfg.get("entity"))
        self._verdict_set("failed")
        self.ov.save({"curtail_saved": await self._put_back(saved) or None})
        self.last = {**self.last, "no_effect": True}
        return True

    def checks(self) -> list[dict[str, Any]]:
        """For the self-check: the setting chosen to stop selling doesn't stop the export on this inverter."""
        c = self.cfg
        if not c.get("on") or self.verdict() != "failed":
            return []
        return [{"key": "curtail_no_effect", "level": "warn", "vals": {"e": str(c.get("entity") or "")}, "label": "turn_off",
                 "fix": {"curtail": {**c, "on": False}}}]

    def _mend_huawei_test(self) -> None:
        """A stop-selling test before 1.46.0 left a Huawei at 0 W to the grid (nothing was kept to put back, #338): put
        back once now - "reset" goes into what the next round puts back, and the test is marked as mended."""
        t = self.ov.settings.get("curtail_test") or {}
        bad = [e for e, v in (t.get("saved") or {}).items() if e.startswith(HUAWEI) and v is None]
        if not bad:
            return
        left = dict(self.ov.settings.get("curtail_saved") or {})
        for e in bad:
            left.setdefault(e, "reset")
        _LOGGER.info("Putting back what the stop-selling test left at 0 W (%s)", ", ".join(bad))
        self.ov.save({"curtail_saved": left, "curtail_test": {**t, "saved": {**t["saved"], **{e: "reset" for e in bad}}}})

    def _shows(self, e: str, v: Any) -> bool | None:
        """Does the entity show this value now? None: it can't tell (gone, unknown)."""
        if e.startswith(HUAWEI):
            return (self.__dict__.get("_svc") or {}).get(e) == v if (self.__dict__.get("_svc") or {}).get(e) else None
        st = (self.ha.states.get(e) or {}).get("state")
        if st in (None, "unknown", "unavailable"):
            return None
        try:
            return abs(float(st) - float(v)) < 0.01
        except (TypeError, ValueError):
            return str(st) == str(v)

    async def _put_back(self, saved: dict[str, Any]) -> dict[str, Any]:
        """The owner's values back. Returns those not back yet: written, but only forgotten once the entity really
        shows the value (Home Assistant saying "done" while the inverter kept 0 isn't enough) - at most a few rounds
        for one that never shows it (a write-only control). Only rounds where the inverter answers count: while it's
        offline or the write fails, the owner's value is kept until it can go back (#190)."""
        if "entity" in saved and "value" in saved and len(saved) == 2:
            saved = {saved["entity"]: saved["value"]}  # (an older version kept one)
        tries = dict(self.ov.settings.get("curtail_tries") or {})
        left = {}
        for e, v in saved.items():
            if v is None or self._shows(e, v):
                tries.pop(e, None)
                continue  # back: done
            if not e.startswith(HUAWEI) and (self.ha.states.get(e) or {}).get("state") in (None, "unknown", "unavailable"):
                left[e] = v  # the inverter doesn't answer (connection lost): kept, not counted - written once it's back
                continue
            if not await self._set(e, str(v)):
                left[e] = v  # refused or no connection: kept, not counted (#190: Solar Sell left off after 10 failures)
                continue
            _LOGGER.info("Selling allowed again - %s back to %s", e, v)
            if self._shows(e, v):
                tries.pop(e, None)
                continue  # already seen back
            tries[e] = tries.get(e, 0) + 1  # it answered and took the write, but doesn't show it (a write-only control)
            if tries[e] < PUT_BACK_TRIES:
                left[e] = v
            else:
                _LOGGER.warning("Could not see %s back at %s after %d tries - left as it is", e, v, tries[e])
                tries.pop(e, None)
        self.ov.save({"curtail_tries": tries})
        return left

    async def test(self) -> dict[str, Any]:
        """The guide's test: stop selling for up to 2 minutes and see the export fall to (nearly) 0 - then put it back."""
        import asyncio

        if self.testing:
            return self.ov.settings.get("curtail_test") or {}
        res: dict[str, Any] = {"t": time.time(), "targets": self.targets()}
        grid = (self.ov.flow() or {}).get("grid")
        res["grid_before"] = grid
        if not self.targets():
            res["result"] = "no_setting"
        elif bad := [e for e, v in self.targets() if not self._fit(e, v)[1]]:
            res["result"], res["unsupported"] = "rejected", bad[0]  # it can't take that value - tested as a refusal
        elif grid is None:
            res["result"] = "no_grid"  # no grid meter reading: selling can't be seen (told apart from "nothing sold")
        elif grid > -150:
            res["result"] = "no_sun"  # nothing is sold right now - nothing to see
        else:
            self.testing = True
            # (Huawei's power control is a service with no state: "reset" is what puts it back - as a real stop keeps it.
            # Saved as nothing, the test left the inverter at 0 W to the grid for good, #338)
            saved = {e: ("reset" if e.startswith(HUAWEI) else (self.ha.states.get(e) or {}).get("state")) for e, _v in self.targets()}
            res["saved"] = saved
            try:
                sent = [await self._set(e, v) for e, v in self.targets()]
                if not all(sent):
                    res["result"] = "rejected"
                else:
                    res["result"] = "failed"
                    for _ in range(TEST_S // 5):
                        await asyncio.sleep(5)
                        g = (self.ov.flow() or {}).get("grid")
                        res["grid_after"] = g
                        if g is not None and g > -60:
                            res["result"] = "ok"
                            break
                res["states_after"] = {e: (self.ha.states.get(e) or {}).get("state") for e, _v in self.targets()}
            finally:
                if failed := await self._put_back(saved):
                    self.ov.save({"curtail_saved": failed})  # tried again by the next rounds (tick)
                self.testing = False
        self.ov.save({"curtail_test": res})
        if res["result"] == "ok":
            self._verdict_set("ok")  # seen to work here: the first real stop needn't look again
        _LOGGER.info("Stop-selling test: %s", res["result"])
        return res

    def status(self) -> dict[str, Any]:
        cands = candidates(self.ha.states)
        if (dev := huawei_inverter(getattr(self.ctl, "registry", None) if self.ctl else None)):
            cands.append({"entity_id": HUAWEI + dev, "name": "Huawei – active power control (0 W to the grid)", "state": None,
                          "options": None, "unit": None, "min": None})
        return {**self.last, "candidates": cands, "suggest": self.suggest(), "testing": self.testing,
                "test": self.ov.settings.get("curtail_test")}
