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
    r"^number\..*(export_limit|export_power_limit|feed_?in_limit|max_feed_?in|grid_export_limit|export_control_user_limit|export_power_rate|active_power_limit|zero_export|export_max)",
    r"^select\..*(export_limiter|active_power_control|export_rule|allow_export|limit_control_mode|export_limit_mode|zero_export)",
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
TEST_S = 120  # the test: how long it waits for the export to stop
RESET_S = 1800  # set again every 30 minutes while it lasts (an inverter may put its own value back)


def candidates(states: dict[str, Any]) -> list[dict[str, Any]]:
    """The settings in Home Assistant that look like an export limit - for the user to pick from."""
    out = []
    for e, st in states.items():
        if any(re.search(p, e) or re.search(p, re.sub(r"_\d+$", "", e)) for p in PATTERNS) and (st.get("state") not in (None, "unavailable")):
            a = st.get("attributes") or {}
            out.append({"entity_id": e, "name": a.get("friendly_name") or e, "state": st.get("state"), "options": a.get("options"),
                        "unit": a.get("unit_of_measurement"), "min": a.get("min")})
    return sorted(out, key=lambda c: (not c["entity_id"].startswith("number."), c["name"]))


PUT_BACK_TRIES = 10  # rounds the owner's value is written again until the entity shows it

class Curtail:
    def __init__(self, ha: Any, ov: Any, controller: Any) -> None:
        self.ha, self.ov, self.ctl = ha, ov, controller
        self.last: dict[str, Any] = {}
        self.testing = False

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
        num = next((c for c in candidates(self.ha.states) if c["entity_id"].startswith("number.") and "solar_sell" not in c["entity_id"]), None)
        return {"entity": num["entity_id"], "value": "0", "extra": [], "from": None} if num else None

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
        now = datetime.now(eng.tz)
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
        if e.startswith("number."):
            return str(c.get("value") if c.get("value") not in (None, "") else 0)
        if e.startswith(("select.", "switch.")):
            return str(c.get("value") or "") or None
        return None

    def _fit(self, e: str, v: str) -> tuple[str | None, bool]:
        """The value as the entity takes it: a number inside its min/max on its step, an option it has. Returns
        (value, exact) - exact False when it had to be moved; None when it can't be set at all."""
        a = (self.ha.states.get(e) or {}).get("attributes") or {}
        if e.startswith("number."):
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
        if e.startswith("select.") and a.get("options") and v not in a["options"]:
            return None, False
        return v, True

    async def _set(self, e: str, v: str) -> bool:
        try:
            if e.startswith("number."):
                n = float(v)
                await self.ha.call_service(e.split(".")[0], "set_value", {"entity_id": e, "value": int(n) if n.is_integer() else n})
            elif e.startswith("select."):
                await self.ha.call_service("select", "select_option", {"entity_id": e, "option": v})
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
        want = sell is not None and sell < float(c.get("below", 0) or 0)
        mode = self.ctl.mode("battery") if self.ctl else "shadow"
        saved = self.ov.settings.get("curtail_saved")
        self.last = {"want": want, "sell": sell, "mode": mode, "active": saved is not None, "t": time.time()}
        if mode != "control":
            if saved is not None:  # left stopped when control ended: the owner's values back (tried again until done)
                self.ov.save({"curtail_saved": await self._put_back(saved) or None})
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
            if saved is None:
                saved = {e: st for e, _v in self.targets() if (st := (self.ha.states.get(e) or {}).get("state")) not in (None, "unknown", "unavailable")}
                self.ov.save({"curtail_saved": saved})  # the owner's own values, put back afterwards
            again = time.time() - float(c.get("_t") or 0) > RESET_S
            todo = [(e, v) for e, v, exact in fits if v is not None and exact and (again or not self._shows(e, v))]
            ok = [await self._set(e, v) for e, v in todo]
            if todo and all(ok):
                _LOGGER.info("Selling stopped - the price is %s", sell)
                self.ov.save({"curtail": {**c, "_t": time.time()}})
        elif saved is not None:
            # Only what was put back is forgotten: a value that couldn't be written (the link was down) is kept and
            # tried again next round - else the export limit stayed at 0 for good, and the next stop would even save
            # that 0 as the owner's own value.
            self.ov.save({"curtail_saved": await self._put_back(saved) or None})

    def _shows(self, e: str, v: Any) -> bool | None:
        """Does the entity show this value now? None: it can't tell (gone, unknown)."""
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
        for one that never shows it (a write-only control)."""
        if "entity" in saved and "value" in saved and len(saved) == 2:
            saved = {saved["entity"]: saved["value"]}  # (an older version kept one)
        tries = dict(self.ov.settings.get("curtail_tries") or {})
        left = {}
        for e, v in saved.items():
            if v is None or self._shows(e, v):
                tries.pop(e, None)
                continue  # back: done
            tries[e] = tries.get(e, 0) + 1
            if await self._set(e, str(v)):
                _LOGGER.info("Selling allowed again - %s back to %s", e, v)
                if self._shows(e, v):
                    tries.pop(e, None)
                    continue  # already seen back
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
            saved = {e: (self.ha.states.get(e) or {}).get("state") for e, _v in self.targets()}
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
        _LOGGER.info("Stop-selling test: %s", res["result"])
        return res

    def status(self) -> dict[str, Any]:
        return {**self.last, "candidates": candidates(self.ha.states), "suggest": self.suggest(), "testing": self.testing,
                "test": self.ov.settings.get("curtail_test")}
