"""Self-check: settings that make the plan worse, each with a plain explanation and (when it can) a one-tap fix.

A wrong number - an import limit set too low, a battery size off by a few kWh - quietly spoils the plan, and
nothing told the user. These checks look at what Energy Pilot has measured and planned, and say so.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any

from . import adapters


class GridPeak:
    """The most the house has really bought from the grid (kW, two-minute average) - kept for 30 days."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self._recent: list[float] = []

    def see(self, now: datetime, grid_w: float | None) -> None:
        if grid_w is None:
            return
        self._recent = (self._recent + [max(0.0, grid_w) / 1000])[-4:]  # 4 x 30 s
        if len(self._recent) < 4:
            return
        kw = sum(self._recent) / 4
        p = self.state.get("grid_peak") or {}
        old = p.get("at")
        stale = old is None or (now - datetime.fromisoformat(old)).days >= 30
        if stale or kw > p.get("kw", 0):
            self.state["grid_peak"] = {"kw": round(kw, 2), "at": now.isoformat()}

    def kw(self) -> float | None:
        return (self.state.get("grid_peak") or {}).get("kw")


class ExportCap:
    """A limit on what may go out to the grid (the grid company's, or set in the inverter), found by itself: on sunny
    days the most sent out stops at the same level again and again. Kept for 30 days."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self._recent: list[float] = []

    def see(self, now: datetime, grid_w: float | None) -> None:
        if grid_w is None:
            return
        self._recent = (self._recent + [max(0.0, -grid_w)])[-4:]  # 4 x 30 s, sent out
        if len(self._recent) < 4:
            return
        w = sum(self._recent) / 4
        days = self.state.setdefault("export_days", {})
        day = now.date().isoformat()
        if w > days.get(day, 0):
            days[day] = round(w)
        for d in sorted(days)[:-30]:
            days.pop(d)

    def kw(self) -> float | None:
        """The limit in kW - only when at least 4 of the last days stopped within 3 % of the same top."""
        vals = [v for v in (self.state.get("export_days") or {}).values() if v > 500]
        if len(vals) < 7:
            return None
        top = max(vals)
        return round(top / 1000, 2) if sum(1 for v in vals if v >= top * 0.97) >= 4 else None


# Battery integrations that can only read (or where another system already runs the battery): the integration that
# can control it instead, and which message.
# Not READ_ONLY (the links further down): that name was given twice, so this one was overwritten and the check failed
# for every home with one of them - and took all its other checks with it.
BATTERY_READ_ONLY = {"powerwall": ("Teslemetry", "readonly"), "solis": ("Solis Modbus", "readonly"), "sems": ("GoodWe (local)", "readonly"),
             "hanchuess": (None, "readonly"), "omnibattery": (None, "other_ems")}


# The most common main fuse for a house, by country: (kW, as people know it). Only where one size is common.
USUAL_FUSE = {"DK": (17, "3 × 25 A"), "SE": (17, "3 × 25 A"), "FI": (17, "3 × 25 A"), "DE": (24, "3 × 35 A"),
              "AT": (24, "3 × 35 A"), "NL": (17, "3 × 25 A"), "GB": (23, "100 A"), "IE": (14, "63 A")}


VICTRON_LIMIT = re.compile(r"^number\..*ess_max_inverter_power(_limit)?$")


def victron_limit(states: dict[str, Any]) -> str | None:
    """The Victron entity holding the persistent ESS discharge limit, when it is set to 0 (-1 means no limit)."""
    for e, s in states.items():
        if VICTRON_LIMIT.match(e):
            try:
                if float((s or {}).get("state")) == 0:
                    return e
            except (TypeError, ValueError):
                continue
    return None


def run(engine: Any, hours: list, b: Any, plan: Any, end_value: float) -> list[dict[str, Any]]:
    """The checks for the plan just made. Each: key, level (warn/info), values for the text, fix (settings) or goto."""
    from .engine import plan_battery

    out: list[dict[str, Any]] = []
    st = engine.ov.settings
    f = engine.ov.flow() or {}

    # 1. The import limit stops the battery charging in the cheap hours.
    # "It's on purpose": a limit from the contract, not the fuse (#247) - hidden until the limit changes.
    limit_ok = st.get("limit_ok")
    if (b.import_limit_kw is not None and plan is not None and hours
            and not (limit_ok is not None and abs(float(limit_ok) - b.import_limit_kw) < 0.01)):
        from dataclasses import replace

        free = plan_battery(hours, f["soc"], replace(b, import_limit_kw=None), end_value=end_value)
        lost = round(plan.cost - free.cost, 2)
        if lost > max(0.5, 0.02 * abs(plan.cost_without or 0)):
            out.append({"key": "fuse_blocks", "level": "warn", "vals": {"limit": b.import_limit_kw, "x": lost},
                        "fix": {"import_limit_kw": None}, "dismiss": {"limit_ok": b.import_limit_kw}, "goto": "grid"})
    peak = engine.grid_peak.kw() if getattr(engine, "grid_peak", None) else None
    # "Not now": a peak the user knows about (another system charged at full power while Energy Pilot watched, #92)
    # is put aside - a higher one brings the note back.
    seen = float(st.get("fuse_peak_ok") or 0)
    if (b.import_limit_kw is not None and peak and peak > b.import_limit_kw * 1.05 and peak > seen + 0.1
            and not any(c["key"] == "fuse_blocks" for c in out)):
        out.append({"key": "fuse_low", "level": "warn", "vals": {"limit": b.import_limit_kw, "peak": round(peak, 1)},
                    "fix": {"import_limit_kw": None}, "dismiss": {"fuse_peak_ok": round(peak, 2)}, "goto": "grid"})
    # The limit is still the 10 kW new installs start with: the usual main fuse in the country is a better guess.
    st0 = engine.ov.settings
    country = str(((getattr(engine, "ha", None) and engine.ha.config) or {}).get("country") or "").upper()
    usual = USUAL_FUSE.get(country)
    if (usual and st0.get("import_limit_kw") == 10 and not st0.get("fuse_ok") and (peak or 0) <= usual[0]
            and not any(c["key"] in ("fuse_blocks", "fuse_low") for c in out)):
        out.append({"key": "fuse_default", "level": "info", "vals": {"kw": usual[0], "fuse": usual[1]},
                    "fix": {"import_limit_kw": usual[0]}, "dismiss": {"fuse_ok": True}, "goto": "grid"})

    # Off-grid is on, but the house buys from a grid (#456: taken for something else, and the battery was never steered).
    # Not with a generator set up: its power shows on the same sensor.
    if st.get("offgrid") and not st.get("offgrid_ok") and (f.get("grid") or 0) > 300 and not (st.get("roles") or {}).get("generator_switch"):
        out.append({"key": "offgrid_grid", "level": "warn", "vals": {}, "fix": {"offgrid": False}, "dismiss": {"offgrid_ok": True}, "goto": "grid"})

    # 2. Battery size: the usable kWh it has measured differs from what's set.
    from . import batteries

    learned = engine.batt_learn.capacity()
    sure = getattr(engine.batt_learn, "reliable", lambda: True)()  # long runs, full within two weeks (#214)
    if learned and sure and not st.get("capacity_ok") and not batteries.extras(st) and st.get("battery_kwh") \
            and abs(float(st["battery_kwh"]) - learned) / learned > 0.05:
        out.append({"key": "capacity", "level": "info", "vals": {"set": float(st["battery_kwh"]), "learned": round(learned, 1)},
                    "fix": {"battery_kwh": None}, "dismiss": {"capacity_ok": True}, "keep": True, "goto": "battery"})

    # 3. Is the car part of the house use? The user's choice says otherwise than what it has seen.
    chosen, seen = st.get("ev_in_house"), engine.ev_detected
    if chosen is not None and seen is not None and bool(chosen) != bool(seen):
        out.append({"key": "ev_house", "level": "info", "vals": {"seen": bool(seen)}, "fix": {"ev_in_house": None}, "goto": "car"})

    # 3a2. The grid meter doesn't see the car (#346): told, and the car is added to the grid by itself (evgrid.py)
    from .evgrid import chosen, outside

    # (not when the owner said so - "Grid meter sees the car", #437)
    if chosen(st) is None and outside(((getattr(getattr(engine, "learning", None), "state", None) or {}).get("ev_grid"))):
        out.append({"key": "ev_grid", "level": "info", "vals": {}, "goto": "car"})

    # 3b. The car is in control but nothing tells whether a car is plugged in: it is held off (#195) - said, not silent.
    ctl = getattr(engine.ov, "controller", None)
    try:
        car_ctl = bool(ctl) and ctl.mode("car") == "control"
    except Exception:  # noqa: BLE001
        car_ctl = False
    if car_ctl and engine.ov.role("ev_power") and f.get("plug") is None:
        out.append({"key": "no_plug", "level": "warn", "vals": {}, "goto": "car"})

    # 3a. The price is a select (Peak / Off Peak): a name, not a price - the plan can't use it. The own tariff plan
    #     (the times and prices of each period) does the job.
    pe = engine.ov.role("price")
    if pe and pe.split(".")[0] in ("select", "input_select"):
        out.append({"key": "price_text", "level": "warn", "vals": {"e": pe}, "goto": "grid"})

    # 3d. The car charger's power is another appliance's (a user's "aircon power"), or the house battery's level is a
    #     car's or a phone's (an old version took a HAVAL's) - the plan would be wrong. Told, never changed.
    from .detect import NOT_EV_POWER, NOT_HOME_BATTERY

    states = getattr(getattr(engine.ov, "ha", None), "states", None) or {}
    def name(e: str) -> str:
        return ((states.get(e) or {}).get("attributes") or {}).get("friendly_name") or e
    # 3c2. A sensor picked by hand that can't be that part (a power in W as the feed-in price, the battery's health as
    #      its level, a myenergi "lock when plugged in" as the plug) - passed over, and the user is told which.
    for role, e in (engine.ov.unfit_picks() if hasattr(engine.ov, "unfit_picks") else []):
        out.append({"key": "role_unfit", "level": "warn", "vals": {"e": name(e), "role": role}, "goto": "roles"})
    # The same battery added twice (#131): an extra battery whose level has followed battery 1's all along.
    from . import batteries as _bats

    twins = (getattr(getattr(engine, "learning", None), "state", None) or {}).get("battery_twins")
    more = _bats.extras(engine.ov.settings)
    not_twins = list(engine.ov.settings.get("not_twins") or [])  # the owner said: two batteries, not one twice (#153)
    for x in more:
        if x.get("soc") and x["soc"] not in not_twins and _bats.is_twin(twins, x["soc"]):
            out.append({"key": "battery_twin", "level": "warn", "vals": {"e": x.get("name") or name(x["soc"])},
                        "fix": {"batteries": [y for y in (engine.ov.settings.get("batteries") or []) if y.get("soc") != x["soc"]]},
                        "dismiss": {"not_twins": not_twins + [x["soc"]]}})
    from .detect import SOH

    for x in more:
        if x.get("soc") and SOH.search(x["soc"]):  # an extra battery's level set to its health (#152)
            out.append({"key": "battery_soh", "level": "warn", "vals": {"e": x.get("name") or name(x["soc"]), "m": name(x["soc"])}, "goto": "roles"})
    # A sensor picked where something must be switched (#154): Energy Pilot can't turn it on or off.
    from .ha import READ_ONLY

    sw = [engine.ov.role("generator_switch"), engine.ov.role("ev_manual"), st.get("ev_switch")]
    sw += [c.get("switch") for c in (st.get("chargers") or []) if isinstance(c, dict)]
    for e in dict.fromkeys(x for x in sw if isinstance(x, str) and x.split(".")[0] in READ_ONLY):
        out.append({"key": "read_only", "level": "warn", "vals": {"e": name(e)}, "goto": "roles"})
    meters = {engine.ov.role(k) for k in ("grid_power", "house_power", "pv_power")} - {None}
    for x in more:
        if x.get("power") in meters:  # an extra battery's power is the grid's (or house's, sun's) meter (#145)
            out.append({"key": "battery_meter", "level": "warn", "vals": {"e": x.get("name") or name(x["power"]), "m": name(x["power"])}, "goto": "roles"})
    if len(more) >= 2 and _bats.is_sum((getattr(getattr(engine, "learning", None), "state", None) or {}).get("battery_sum")):
        out.append({"key": "battery_sum", "level": "warn", "vals": {}, "goto": "roles"})  # battery 1 = the others added up (#119)
    if (ee := engine.ov.role("ev_power")) and NOT_EV_POWER.search(f"{ee} {name(ee)}"):
        out.append({"key": "ev_power_other", "level": "warn", "vals": {"e": name(ee)}, "goto": "roles"})
    reg = {r.get("entity_id"): r for r in getattr(getattr(engine.ov, "controller", None), "registry", None) or []}
    if (se := engine.ov.role("battery_soc")) and (reg.get(se) or {}).get("platform") in NOT_HOME_BATTERY:
        out.append({"key": "soc_not_house", "level": "warn", "vals": {"e": name(se)}, "goto": "roles"})
    # 3d. The meters don't add up (sun + grid = house + battery) and no one sensor mends it (autofix.py): said plainly.
    bal = getattr(getattr(engine.ov, "autofix", None), "balance_state", None) or {}
    if bal.get("ok") is False and not bal.get("fix"):
        out.append({"key": "balance_off", "level": "warn", "vals": {"p": round(100 * float(bal.get("off") or 0))}, "goto": "roles",
                    "meters": {r: name(e) if (e := engine.ov.role(r)) else None  # which sensors it means (#235)
                               for r in ("pv_power", "grid_power", "house_power", "battery_power")}})
    # 3e. The battery comes from an integration that can only read it (found in users' setups): said plainly, with the
    #     integration that can control it - or, for a battery another system already runs, that one controls it.
    plat = (reg.get(se) or {}).get("platform") if se else None
    if plat in BATTERY_READ_ONLY:
        alt, why = BATTERY_READ_ONLY[plat]
        key = "battery_" + why + ("_alt" if alt else "")
        out.append({"key": key, "level": "info", "vals": {"i": plat, **({"alt": alt} if alt else {})}, "goto": "battery"})
    # 3f. Sigenergy without its controls (#107): the plant's Remote EMS and ESS limits are switched off (disabled) in
    #     Home Assistant, so nothing can be controlled - which ones to switch on, by name.
    ctl = getattr(engine.ov, "controller", None)
    if plat == "sigen" and not (ctl and ctl.profile_key("battery")) and not engine.ov.settings.get("custom_profile"):
        # (newer installs name the limits "ess_maximum_…_power_limit" - those were never listed, #174)
        want = re.compile(r"remote_ems|ess_max(imum)?_(dis)?charging(_power)?_limit")
        ems = [(e, r) for e, r in reg.items() if (r or {}).get("platform") == "sigen" and e.split(".")[0] in ("number", "select", "switch")
               and want.search(f"{e} {r.get('translation_key') or ''}")]
        if not [e for e, r in ems if not r.get("disabled_by")]:
            off = [r.get("name") or r.get("original_name") or e for e, r in ems if r.get("disabled_by")]
            out.append({"key": "sigen_no_ems", "level": "warn", "vals": {"list": ", ".join(off[:4]) or "Remote EMS"}, "goto": "battery"})
    # 3f2. HomeWizard Plug-In Battery whose mode select is switched off (#174): Home Assistant adds it switched off when
    #      the P1 meter had no battery yet (enabled only when a battery is there at that moment) - and it stays off.
    if plat == "homewizard" and not (ctl and ctl.profile_key("battery")) and not engine.ov.settings.get("custom_profile"):
        hw = [(e, r) for e, r in reg.items() if (r or {}).get("platform") == "homewizard" and e.startswith("select.")
              and re.search(r"battery_group_mode|strateg|battery_group", f"{e} {r.get('translation_key') or ''}")]
        if hw and not [e for e, r in hw if not r.get("disabled_by")]:
            off = [r.get("name") or r.get("original_name") or e for e, r in hw]
            out.append({"key": "homewizard_no_mode", "level": "warn", "vals": {"list": ", ".join(off[:2])}, "goto": "battery"})
    # 3g. The battery's power is the whole plant's (Sigenergy's "plant active power": sun, battery and grid together) -
    #     the plan would count the sun as the battery. Told, never changed.
    if (bp := engine.ov.role("battery_power")) and re.search(r"plant_active_power", f"{bp} {(reg.get(bp) or {}).get('translation_key') or ''}"):
        out.append({"key": "battery_power_plant", "level": "warn", "vals": {"e": name(bp)}, "goto": "roles"})

    # 3c. Victron's persistent ESS limit "Max inverter power" (/Settings/CGwacs/MaxDischargePower) at 0: the battery can't
    #     discharge whatever Energy Pilot allows through the Hub4 override. Told, never changed.
    # 3d. No internet: the plan runs on the last known prices and its own guesses - said, so a different plan isn't a
    #     surprise. An inverter controlled through its maker's cloud can't be steered until it's back.
    if (off := (engine.offline_for() if hasattr(engine, "offline_for") else None)) is not None and off >= 900:
        from datetime import datetime as _dt
        from .selftest import CLOUD

        c = getattr(engine.ov, "controller", None)
        key = c.profile_key("battery") if c is not None and hasattr(c, "profile_key") else None
        since = _dt.fromtimestamp(time.time() - off, engine.tz).strftime("%H:%M")
        out.append({"key": "offline_cloud" if key in CLOUD else "offline", "level": "warn", "vals": {"t": since}})

    ctl_ = getattr(engine.ov, "controller", None)
    gx = bool(ctl_ and hasattr(ctl_, "profile_key") and ctl_.profile_key("battery") == "victron_ha")  # its hold is that very limit at 0 - on purpose
    if not gx and (e := victron_limit(getattr(getattr(engine.ov, "ha", None), "states", None) or {})):
        out.append({"key": "victron_limit", "level": "warn", "vals": {"e": e}, "goto": "battery"})

    # 3b. Sell the sun instead of storing it - offered to those who had Energy Pilot before it came (new installs
    #     have it on). Only when the plan does sell surplus sun while the battery would take it anyway.
    st_keys = engine.ov.settings
    ctl = getattr(engine.ov, "controller", None)
    sell_sun = getattr(engine.ov, "sell_sun", None)
    if callable(sell_sun) and "sell_sun" not in st_keys and not sell_sun() and plan is not None and ctl and ctl.can_block_sun():
        kwh = sum(-s.grid_kwh for s in plan.steps if s.action == "hold" and s.grid_kwh < -0.01 and s.soc_end < b.max_soc - 1)
        if kwh >= 1:
            out.append({"key": "sell_sun", "level": "info", "vals": {"kwh": round(kwh, 1)}, "fix": {"sell_sun": True}, "goto": "battery"})

    # Selling, but no feed-in price at all (0 all day) while the market prices are here: many dynamic deals (the
    # Netherlands …) pay just that - one tap follows it (#96).
    # A sale deal that brings its own prices (Strømligning, the Belgian deals, the own tariff plan) is a price too
    # (#Facebook, Energi Fyn Produktion via Strømligning).
    deal_prices = getattr(engine, "sell_prices", None)
    suggest = bool(st.get("sell") and not st.get("sell_price") and not st.get("sell_market") and not engine.ov.role("sell_price")
                   and hasattr(engine, "market_spot") and engine.market_spot()
                   and not (callable(deal_prices) and deal_prices()))
    if suggest:
        out.append({"key": "sell_market_suggest", "level": "info", "vals": {}, "fix": {"sell_market": True}, "goto": "prio"})

    # 4. Selling from the battery.
    if st.get("battery_export"):
        if not b.export:
            out.append({"key": "export_blocked", "level": "info", "vals": {}, "goto": "battery"})
        elif not st.get("sell") and not engine.ov.role("sell_price"):
            out.append({"key": "export_no_price", "level": "warn", "vals": {}, "fix": {"sell": True}, "goto": "prio"})
        elif plan is not None and hours and not suggest and not any(s.action == "export" for s in plan.steps):
            best = max(h.sell for h in hours)
            # What the power in the battery saves: the cheapest hour the plan lets the battery cover the house in.
            price = {h.start: h.price for h in hours}
            used = [price[x.start] for x in plan.steps if x.action == "discharge" and x.start in price]
            buys = sorted(h.price for h in hours)
            worth = min(used) if used else buys[len(buys) // 2]  # kept for later: about a usual hour's price
            if best < worth:  # otherwise something else holds it back - nothing plain to say
                # no feed-in price typed in and no sensor (0 all day): a tap goes to the field (#96)
                empty = best <= 0 and not st.get("sell_price") and not engine.ov.role("sell_price")
                out.append({"key": "export_no_gain", "level": "info", "vals": {"sell": round(best, 2), "worth": round(worth, 2)},
                            **({"goto": "prio"} if empty else {})})

    # 5. Another battery in Home Assistant that isn't set up.
    main = engine.ov.role("battery_soc")
    if main and not st.get("offgrid"):
        more = batteries.extras(st)
        taken = [b.get(k) for b in more for k in ("soc", "power", "power_in", "power_out")]
        for cand in batteries.find(engine.ha.states, main, taken, list(st.get("battery_dismissed") or []),
                                    getattr(getattr(engine.ov, "controller", None), "phones", None) or frozenset())[:1]:
            new = {"name": cand["name"], "soc": cand["soc"], "power": cand["power"],
                   **{k: cand[k] for k in ("power_in", "power_out") if cand.get(k)}}
            out.append({"key": "battery_found", "level": "info", "vals": {"name": cand["name"]},
                        "fix": {"batteries": list(st.get("batteries") or []) + [new]},
                        "dismiss": {"battery_dismissed": list(st.get("battery_dismissed") or []) + [cand["soc"]]}, "goto": "battery"})

    # 6. The learning models can't run on this CPU (see mlcheck.py) - the simple forecasts are used.
    from . import mlcheck

    if mlcheck.why() == "cpu":
        out.append({"key": "ml_cpu", "level": "info", "vals": {}})

    # 7. Another charger in Home Assistant that isn't set up.
    from . import chargers

    if engine.ov.role("ev_power") or engine.ov.role("ev_plug"):
        more = chargers.extras(st)
        taken = [x for c in more for x in (c.get("power"), c.get("plug"))]
        for cand in chargers.find(engine.ha.states, engine.ov.role("ev_power"), engine.ov.role("ev_plug"), taken,
                                  list(st.get("charger_dismissed") or []))[:1]:
            new = {k: cand[k] for k in ("name", "power", "plug", "session")}
            out.append({"key": "charger_found", "level": "info", "vals": {"name": cand["name"]},
                        "fix": {"chargers": list(st.get("chargers") or []) + [new]},
                        "dismiss": {"charger_dismissed": list(st.get("charger_dismissed") or []) + [cand["power"]]}, "goto": "car"})

    # 6b. A machine or a small battery that could run cheaply (Settings → Things that run cheaply) - one at a time.
    ctl = getattr(engine.ov, "controller", None)
    for cand in (getattr(ctl, "thing_candidates", None) or [])[:1]:
        import uuid

        new = {"id": uuid.uuid4().hex[:8], "mode": "sun_cheap"} | {k: v for k, v in cand.items() if k not in ("device", "remote") and v}
        if cand.get("kind") == "heatpump":
            new.pop("mode", None)
            new["confirmed"] = cand.get("lever") == "dhw"  # a relay: the owner says which contact it is, on its card
        key = {"heater": "heater_found", "heatpump": "heatpump_found" if cand.get("lever") == "sg" else "heatpump_dhw_found"}.get(cand.get("kind"), "thing_found")
        out.append({"key": key, "level": "info", "vals": {"name": cand["name"]},
                    "fix": {"things": list(st.get("things") or []) + [new]},
                    "dismiss": {"things_dismissed": list(st.get("things_dismissed") or []) + [cand["device"]]}, "goto": "things"})

    out += heatpump_checks(engine, st)

    # 7. Things it can't see.
    # Not when the owner said there's no battery ("I don't have" for its level): nothing to see (#180)
    if f.get("soc") is None and not st.get("offgrid") and (st.get("roles") or {}).get("battery_soc") != "":
        out.append({"key": "no_soc", "level": "warn", "vals": {}, "goto": "roles"})

    out += sell_price_check(engine, hours)
    out += sell_unreadable(engine)
    out += nl_2027(engine, st)
    out += be_twice(engine, st)
    out += house_history(engine, st)
    out += battery_one_way(engine)
    out += read_only(engine, st)
    out += solaredge_storage(engine, st)
    out += custom_fits(engine, st)
    sw = st.get("profile_switched") or {}
    if sw.get("to") and time.time() - float(sw.get("at") or 0) < 7 * 86400 and st.get("inverter_profile") == sw["to"]:
        names = {k: (adapters.PROFILES.get(sw.get(k) or "") or {}).get("name") or sw.get(k) for k in ("from", "to")}
        out.append({"key": "profile_switched", "level": "info", "vals": names, "goto": "battery",
                    "dismiss": {"profile_switched": {}}})
    out += alpha_period(engine)
    out += inverter_floor(engine, b)
    out += peak_shaving(engine, b)
    return out


PEAK = re.compile(r"grid_peak_shaving(_power)?$")


def peak_shaving(engine: Any, b: Any) -> list[dict[str, Any]]:
    """The inverter's own "grid peak shaving" below the main fuse set here: the inverter turns the battery's charging
    down to keep the grid under its own number (a Deye at 10 kW held a 15 kW house there while the car charged).
    Offered: set it to the limit here, in one tap."""
    if b is None or not b.import_limit_kw:
        return []
    states = getattr(getattr(engine.ov, "ha", None), "states", None) or {}
    for e in sorted(states):
        if not e.startswith("number.") or not PEAK.search(e.split(".", 1)[1]):
            continue
        sw = states.get("switch." + e.split(".", 1)[1].removesuffix("_power"))
        if sw is not None and sw.get("state") == "off":
            continue  # peak shaving turned off: the number does nothing
        a = (states.get(e) or {}).get("attributes") or {}
        try:
            v = float(states[e].get("state"))
        except (TypeError, ValueError):
            continue
        kw = v / 1000 if str(a.get("unit_of_measurement") or "W").lower() == "w" else v
        want = float(b.import_limit_kw)
        if 0 < kw < want - 0.5:
            mx = a.get("max")
            val = want * 1000 if str(a.get("unit_of_measurement") or "W").lower() == "w" else want
            if mx is not None:
                try:
                    val = min(val, float(mx))
                except (TypeError, ValueError):
                    pass
            return [{"key": "peak_shaving", "level": "warn", "vals": {"inv": round(kw, 1), "ep": round(want, 1)},
                     "fix": {"_set_number": {"entity_id": e, "value": val}}, "goto": "grid"}]
    return []


# Integrations that can only read the battery - and the one that can control it instead (with a link that opens it).
READ_ONLY = {
    "powerwall": ("Powerwall", "Teslemetry", "https://my.home-assistant.io/redirect/config_flow_start/?domain=teslemetry"),
    "solaredge": ("SolarEdge", "SolarEdge Modbus Multi",
                  "https://my.home-assistant.io/redirect/hacs_repository/?owner=WillCodeForCats&repository=solaredge-modbus-multi&category=integration"),
    "fusion_solar": ("Huawei", "Huawei Solar", "https://my.home-assistant.io/redirect/hacs_repository/?owner=wlcrs&repository=huawei_solar&category=integration"),
    # Found in the shared setups: GoodWe through its cloud (SEMS) and Solis through its cloud - both read only.
    "sems": ("GoodWe", "GoodWe", "https://my.home-assistant.io/redirect/config_flow_start/?domain=goodwe"),
    # HA's own SolaX integration (the Pocket WiFi's local API) only reads: SolaX Modbus can control it (X1/X3 Gen4+).
    "solax": ("SolaX", "SolaX Modbus", "https://my.home-assistant.io/redirect/hacs_repository/?owner=wills106&repository=homeassistant-solax-modbus&category=integration"),
    "solis": ("Solis", "Solis Modbus", "https://my.home-assistant.io/redirect/hacs_repository/?owner=Pho3niX90&repository=solis_modbus&category=integration"),
    # Kostal's own HA integration reads, and sets little more than the battery's minimum: Kostal Plenticore Battery
    # Control (its own profile here) charges and discharges it.
    "kostal_plenticore": ("Kostal", "Kostal Plenticore Battery Control",
                          "https://my.home-assistant.io/redirect/hacs_repository/?owner=mbuhansen&repository=kostal_plenticore_battery_control&category=integration"),
    # The old Solarman integration (StephanJoubert, same domain "solarman") only reads - davidrapan's controls a Deye
    # or a Sofar (ZCS Azzurro is a Sofar).
    "solarman_old": ("Deye / Sofar", "Solarman (davidrapan)",
                     "https://my.home-assistant.io/redirect/hacs_repository/?owner=davidrapan&repository=ha-solarman&category=integration"),
}


def read_only(engine: Any, st: dict[str, Any]) -> list[dict[str, Any]]:
    """The battery comes from an integration that can only read it, and nothing else to control it with: one quiet line
    that says which integration can - with a button that opens it, and "Not now" that hides it for good."""
    ctl = getattr(engine.ov, "controller", None)
    reg = getattr(ctl, "_ent_reg", None) or {}
    soc = engine.ov.role("battery_soc")
    plat = (reg.get(soc or "") or {}).get("platform")
    if plat == "solarman":
        # The same domain for both: the old one makes no controls (no programme SOC, no time of use) - say so, even if a
        # Deye profile was guessed from the model (its steps would find nothing)
        mine = [e for e, r in reg.items() if (r or {}).get("platform") == "solarman" and re.match(r"(number|select)\..*(program_\d_soc|time_of_use|storage_control_mode|passive_(minimum|maximum)_battery_power|timed_charge_power|work_mode)$", e)]
        if mine:
            return []
        plat = "solarman_old"
    elif plat not in READ_ONLY:
        return []
    elif ctl and (ctl.profile_key("battery") or st.get("custom_profile")):
        return []  # something to control it with was found (or set up by hand): nothing to say
    if plat not in READ_ONLY or plat in (st.get("readonly_dismissed") or []) or st.get("custom_profile"):
        return []
    name, use, link = READ_ONLY[plat]
    return [{"key": "read_only", "level": "info", "vals": {"name": name, "use": use}, "link": link,
             "dismiss": {"readonly_dismissed": list(st.get("readonly_dismissed") or []) + [plat]}}]


def solaredge_storage(engine: Any, st: dict[str, Any]) -> list[dict[str, Any]]:
    """SolarEdge Modbus Multi makes its battery controls only when "Storage Control" is turned on in its options - off by
    default, so homes with it showed up as "no profile" (#50). One line that says where, with a button to the options."""
    ctl = getattr(engine.ov, "controller", None)
    reg = getattr(ctl, "_ent_reg", None) or {}
    soc = engine.ov.role("battery_soc")
    if (reg.get(soc or "") or {}).get("platform") != "solaredge_modbus_multi" or "solaredge_storage" in (st.get("readonly_dismissed") or []):
        return []
    if ctl and ctl.profile_key("battery"):
        return []
    return [{"key": "solaredge_storage", "level": "info", "vals": {},
             "link": "https://my.home-assistant.io/redirect/integration/?domain=solaredge_modbus_multi",
             "dismiss": {"readonly_dismissed": list(st.get("readonly_dismissed") or []) + ["solaredge_storage"]}}]


def heatpump_checks(engine: Any, st: dict[str, Any]) -> list[dict[str, Any]]:
    """A heat pump that needs the owner: its contact turned the pump down instead of up (the pause contact, probably),
    a contact that can't switch itself off, or a pause that the measurements now say would pay (asked, never by itself)."""
    things = getattr(engine, "things", None)
    if things is None:
        return []
    out = []
    now = datetime.now().astimezone()
    lst = list(st.get("things") or [])
    for i, t in enumerate(lst):
        if not isinstance(t, dict) or t.get("kind") != "heatpump" or not t.get("switch"):
            continue
        v = things.hp.view(t, things.st(t["id"]), now, getattr(things, "registry", None) or [])
        name = t.get("name") or t["switch"]
        if v.get("blocked") in ("reverse", "forced"):
            out.append({"key": "heatpump_reverse", "level": "warn", "vals": {"name": name}, "goto": "things"})
        elif t.get("live") and t.get("confirmed") and not v.get("timer"):
            fixed = [dict(x) for x in lst]
            fixed[i]["auto_off_ok"] = True
            out.append({"key": "heatpump_timer", "level": "warn", "vals": {"name": name}, "fix": {"things": fixed}, "goto": "things"})
        if v.get("lock_offer") and not t.get("lockout") and t["id"] not in (st.get("readonly_dismissed") or []):
            fixed = [dict(x) for x in lst]
            fixed[i]["lockout"] = True
            out.append({"key": "heatpump_lock", "level": "info", "vals": {"name": name}, "fix": {"things": fixed}, "goto": "things",
                        "dismiss": {"readonly_dismissed": list(st.get("readonly_dismissed") or []) + [t["id"]]}})
    return out


def custom_fits(engine: Any, st: dict[str, Any]) -> list[dict[str, Any]]:
    """An own profile ("custom") on an inverter a built-in profile controls in full: one line that says so, with a
    button that takes it. The built-in one sets the powers too (a hand-made "Passive" alone keeps whatever powers were
    left), and is tested in other homes. Not again once dismissed for that profile."""
    ctl = getattr(engine.ov, "controller", None)
    chosen = st.get("inverter_profile")
    if ctl is None or not chosen:
        return []
    try:
        ents = list((ctl.entities or {}).get("battery") or [])
        regs = getattr(ctl, "regs", None) or {}
        guess = adapters.guess_profile(ents, {(ctl.platforms or {}).get("battery") or ""}, getattr(ctl, "model", None), set(regs))
    except (AttributeError, TypeError):
        return []
    if chosen != "custom":
        # A built-in profile none of whose controls are here (the wrong one picked by hand, #113): the one that fits
        mine = adapters.PROFILES.get(chosen)
        if not mine or guess == chosen:
            return []
        own = [pat for i in ("normal", "hold", "charge") for pat, k, _v in mine.get(i, []) if k != "service"]
        if not own:
            return []
        mine_steps = {i: mine[i] for i in ("normal", "hold", "charge") if i in mine}
        if not adapters.missing(adapters.check(mine_steps, ents, mine.get("optional"), regs=regs.get(chosen))):
            return []  # the chosen one has all it needs: left as it is
    p = adapters.PROFILES.get(guess or "")
    tag = f"fits:{guess}"
    if not p or tag in (st.get("readonly_dismissed") or []):
        return []
    steps = {i: p[i] for i in ("normal", "hold", "charge") if i in p}
    if adapters.missing(adapters.check(steps, ents, p.get("optional"), regs=regs.get(guess))):
        return []  # only half of it is there: the own profile may be the better one
    return [{"key": "custom_fits", "level": "info", "vals": {"name": p.get("name") or guess},
             "fix": {"inverter_profile": guess}, "goto": "battery",
             "dismiss": {"readonly_dismissed": list(st.get("readonly_dismissed") or []) + [tag]}}]


# AlphaESS' integration only changes a period that exists, on the weekdays it already runs: one made in its app fixes it.
ALPHA_PERIOD = re.compile(r"no existing period|create it in the alpha|does not run today|in the alphaess app", re.I)


def alpha_period(engine: Any) -> list[dict[str, Any]]:
    """The last battery command was refused by AlphaESS for want of a period in its app: say how to make one."""
    ctl = getattr(engine.ov, "controller", None)
    log = list((getattr(ctl, "log", None) or {}).get("battery") or [])
    last = next((e for e in log if e.get("mode") == "control"), None)
    if not last or last.get("result") == "ok" or not ALPHA_PERIOD.search(str(last.get("error") or "")):
        return []
    return [{"key": "alpha_period", "level": "warn", "vals": {}}]


def house_history(engine: Any, st: dict[str, Any]) -> list[dict[str, Any]]:
    """The house sensor keeps no statistics in Home Assistant (no state_class): no history to learn the house from.
    Energy Pilot can keep the history itself - offered with one tap; once on, how many days it has so far."""
    stats_h = getattr(engine, "house_stats_hours", None)
    house_e = engine.ov.role("house_power") or engine.ov.role("grid_power")
    if stats_h is not None and stats_h < 24 * 7 and house_e:
        attrs = ((engine.ha.states.get(house_e) or {}).get("attributes") or {})
        if not st.get("own_history") and not attrs.get("state_class"):
            return [{"key": "house_no_stats", "level": "warn", "vals": {"sensor": attrs.get("friendly_name") or house_e},
                        "fix": {"own_history": True}, "goto": "roles"}]
        elif st.get("own_history") and engine.house_hist.days() < 7:
            return [{"key": "house_own_history", "level": "info", "vals": {"d": str(engine.house_hist.days())}}]
    return []


def one_way(rows: list[dict[str, Any]], drop: float = 10.0) -> str | None:
    """The battery power sensor shows only one way: the level fell (or rose) by `drop` points or more in one stretch
    while the sensor never showed the battery giving (or taking) - a "charging power" sensor, or one without its sign
    (#359: a Sungrow fell from 98 to 20 % in an evening while its sensor read 0 W). "discharge" / "charge": the way
    it doesn't show. None: it showed both, or nothing to tell by."""
    pts = [(float(r["soc"]), float(r["battery"])) for r in rows if r.get("soc") is not None and r.get("battery") is not None]
    for way, sign in (("discharge", -1), ("charge", 1)):
        if any(b * sign > 50 for _, b in pts):
            continue  # it has shown that way
        lowest = prev = None  # the level counted the way it moves (down for a discharge): its lowest so far
        for soc, _ in pts:
            v = -soc if way == "discharge" else soc
            # a jump of more than 10 points in one look is a sensor's glitch, not the battery: a new stretch
            lowest = v if lowest is None or abs(v - prev) > 10 else min(lowest, v)
            prev = v
            if v - lowest >= drop:
                return way
    return None


def battery_one_way(engine: Any) -> list[dict[str, Any]]:
    """The chosen battery power sensor never shows the battery discharging (or charging) though its level moved that
    way: the plan and the self-test can't see what the battery does - another sensor is to be chosen."""
    e = engine.ov.role("battery_power")
    tl = getattr(engine.ov, "timeline", None)
    if not e or not tl:
        return []
    try:
        way = one_way(tl.last())
    except Exception:  # noqa: BLE001
        return []
    if not way:
        return []
    name = ((engine.ha.states.get(e) or {}).get("attributes") or {}).get("friendly_name") or e
    return [{"key": f"battery_no_{way}", "level": "warn", "vals": {"sensor": name}, "goto": "roles"}]


# The inverter's own lowest battery level: below it the inverter won't discharge, whatever is asked (Deye's
# "Battery Low SOC" and "Shutdown SOC", Solis' over-discharge SOC, SolaX' "Selfuse Discharge Min SOC", Kostal's
# "Battery minimum SoC limit" ...).
FLOOR = re.compile(r"(^|_)min_soc|(low|minimum|shut_?down|cut_?off|over_?discharge|discharge_?min|min_?discharge|end_?of_?discharge)[a-z_]*soc|soc[a-z_]*(low|min|cut_?off|shut_?down)$|soc_min_on_?grid$", re.I)
RESTART = re.compile(r"restart[a-z_]*soc|soc[a-z_]*restart", re.I)
# "charge_cutoff_soc" is where charging stops (Solinteg, #92) - the top, not the floor; "discharge_cutoff" still is one.
# Solinteg's "peak shaving minimum SOC" is only for its peak shaving - its floor is "battery SOC min on grid" (#258)
NOT_FLOOR = re.compile(r"peak_?shav|program_|time_point|energ(i|y)_?pilot|charg(e|ing)_(soc|start)|(?<!dis)charg(e|ing)_cut_?off|max", re.I)


def inverter_floors(states: dict[str, Any], entities: list[str], restart: bool = False) -> list[tuple[str, float]]:
    """(name, %) of the inverter's settings that keep the battery from going lower; restart: also the level it waits
    for after it has been empty (Deye's "Restart SOC")."""
    out = []
    for e in entities:
        if not e.startswith("number."):
            continue
        name = e.split(".", 1)[1]
        if NOT_FLOOR.search(name) or not (FLOOR.search(name) or restart and RESTART.search(name)):
            continue
        st = states.get(e) or {}
        unit = (st.get("attributes") or {}).get("unit_of_measurement")
        try:
            v = float(st.get("state"))
        except (TypeError, ValueError):
            continue
        if unit in (None, "%") and 0 < v <= 100:
            out.append((name, v))
    return out


def inverter_floor(engine: Any, b: Any) -> list[dict[str, Any]]:
    """The inverter stops discharging above the minimum Energy Pilot plans with: offer to use the inverter's level."""
    ctl = getattr(engine.ov, "controller", None)
    if ctl is None or b is None or ctl.mode("battery") != "control":
        return []
    if ((getattr(ctl, "last", None) or {}).get("battery") or {}).get("intent") in ("hold", "charge"):
        # Energy Pilot itself raises such a level to hold (Luxpower's on-grid cut-off, as Predbat warns, GH#4013):
        # offering it as the user's minimum would ratchet the minimum up and up
        return []
    ents = (getattr(ctl, "entities", None) or {}).get("battery") or []
    floors = inverter_floors(engine.ov.ha.states, ents)
    # A level the profile itself writes (SolPlanet's SOC min set to the charge's target, 97 %) is Energy Pilot's own
    # order, never the owner's minimum - after a restart the last order isn't known, and it was offered as "the
    # inverter's 97 %, use it?" (#369)
    own = _own_levels(ctl, ents)
    floors = [(n, v) for n, v in floors if n not in own]
    if not floors:
        return []
    name, v = max(floors, key=lambda x: x[1])
    if v <= (b.min_soc or 0) + 0.5:
        return []
    return [{"key": "inv_floor", "level": "warn", "vals": {"inv": int(v) if float(v).is_integer() else v, "ep": int(b.min_soc or 0), "name": name},
             "fix": {"battery_min_soc": int(round(v))}, "goto": "battery"}]


def _own_levels(ctl: Any, ents: list[str]) -> set[str]:
    """The names (as inverter_floors gives them) of the controls Energy Pilot's profile writes a planned value to."""
    from . import adapters

    try:
        steps = ctl.profile_steps("battery") or {}
    except Exception:  # noqa: BLE001
        return set()
    out: set[str] = set()
    for items in steps.values():
        for pat, kind, value in items or []:
            if kind == "number" and "{" in str(value) and (e := adapters._find(pat, ents)):
                out.add(e.split(".", 1)[-1])
                out.add(e)
    return out


class FollowWatch:
    """Does the battery do what it's told? If the plan wants it to cover the house (or charge) and it stays at 0 W for
    10 minutes, something on the inverter holds it back - often a rate or limit left at 0 by another system. It says
    so, with the inverter's settings that stand at 0, so it's found for every inverter, known or not."""

    WAIT = 600  # seconds the battery must stay still before it's told
    WORDS = {"discharge": r"discharg|dischg|output|export", "charge": r"(?<!dis)charg|(?<!dis)chg|input"}
    LIMIT = r"rate|power|limit|current|level|max"

    def __init__(self) -> None:
        self.since: datetime | None = None
        self.kind: str | None = None
        self.found: dict[str, Any] | None = None

    def see(self, now: datetime, mode: str | None, want: dict[str, Any] | None, f: dict[str, Any],
            states: dict[str, Any], entities: list[str]) -> None:
        kind = self._expect(mode, want, f)
        batt, grid = f.get("battery"), f.get("grid") or 0.0
        stuck = kind == "discharge" and batt is not None and batt > -100 and grid > 300 \
            or kind == "charge" and batt is not None and batt < 100
        if not stuck:
            self.since, self.kind, self.found = None, None, None
            return
        if self.kind != kind:
            self.since, self.kind, self.found = now, kind, None
        if (now - self.since).total_seconds() >= self.WAIT and self.found is None:
            self.found = {"kind": kind, "at": now.isoformat(), "suspects": self.suspects(kind, states, entities, f.get("soc"))}
            import logging

            logging.getLogger("energy_pilot.control").warning("The battery doesn't follow the plan (%s): %s", kind, self.found["suspects"])

    @staticmethod
    def _expect(mode: str | None, want: dict[str, Any] | None, f: dict[str, Any]) -> str | None:
        if mode != "control" or not want or f.get("soc") is None:
            return None
        ctx, soc = want.get("ctx") or {}, f["soc"]
        need = (f.get("house") or 0.0) - (f.get("pv") or 0.0)
        if want.get("intent") == "normal" and need > 400 and soc > (ctx.get("min_soc") or 0) + 3:
            return "discharge"
        if want.get("intent") == "charge" and soc < (ctx.get("target") or 0) - 3:
            return "charge"
        return None

    @classmethod
    def suspects(cls, kind: str, states: dict[str, Any], entities: list[str], soc: float | None = None) -> list[str]:
        """The inverter's numbers that sound like they limit this way and stand at 0 or at their lowest (Sungrow's
        "no battery discharge" is 10 W, the least it takes): "free_mode_discharge_rate = 0"."""
        import re

        out = []
        # The inverter's own lowest level (or the level it waits for after empty) at or above the battery now.
        if kind == "discharge" and soc is not None:
            out += [f"{n} = {int(v) if v.is_integer() else v} %" for n, v in inverter_floors(states, entities, restart=True) if v >= soc - 1]
        for e in entities:
            if not e.startswith("number."):
                continue
            name = e.split(".", 1)[1]
            if not (re.search(cls.WORDS[kind], name) and re.search(cls.LIMIT, name)):
                continue
            st = states.get(e) or {}
            try:
                v = float(st.get("state"))
            except (TypeError, ValueError):
                continue
            attrs = st.get("attributes") or {}
            lo, hi = attrs.get("min"), attrs.get("max")
            lowest = isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and 0 < lo and hi >= 20 * lo and v <= lo
            if v == 0 or lowest:
                out.append(f"{name} = {int(v) if v.is_integer() else v}")
        # Modes and switches that stop it outright: Victron's "Keep batteries charged", GivEnergy's pause, "disable charge".
        block = {"discharge": r"keep batteries charged|pause discharg|pause both", "charge": r"pause charg|pause both"}[kind]
        for e in entities:
            st = str((states.get(e) or {}).get("state") or "")
            name = e.split(".", 1)[1]
            if e.startswith("select.") and re.search(block, st, re.I):
                out.append(f"{name} = {st}")
            elif e.startswith("switch.") and st == "on" and re.search(r"disable_charg" if kind == "charge" else r"disable_discharg", name):
                out.append(f"{name} = on")
        return out[:4]

    def check(self) -> list[dict[str, Any]]:
        if not self.found:
            return []
        names = ", ".join(self.found["suspects"])
        key = f"follow_{self.found['kind']}" + ("_why" if names else "")
        return [{"key": key, "level": "warn", "vals": {"list": names}, "goto": "battery"}]


def be_twice(engine: Any, st: dict[str, Any]) -> list[dict[str, Any]]:
    """Belgium: the picked supply contract already adds its own fixed part (VREG's "EPEX x 1 + 1.2 c€") - the same
    amount typed again in the transport or surcharge field counts it twice (#320: 16 cents where the bill says 14.7)."""
    country = str(((getattr(engine, "ha", None) and engine.ha.config) or {}).get("country") or "").upper()
    terms = st.get("be_buy_terms") if country == "BE" else None
    try:
        add = float((terms or {}).get("add") or 0)
    except (TypeError, ValueError):
        return []
    if add <= 0:
        return []
    try:
        vat = float(st.get("vat", 0.06))
    except (TypeError, ValueError):
        vat = 0.06
    inc = 1 + vat if st.get("price_fields_vat") else 1.0
    t = st.get("transfer") or {}

    def same(v: Any) -> bool:
        try:
            return abs(float(v) / inc - add) < 0.0006
        except (TypeError, ValueError):
            return False

    if same(t.get("day")) and (same(t.get("night")) or not t.get("night")):
        return [{"key": "be_twice", "level": "warn", "vals": {"x": f"{round(add * 100, 2):g}"},
                 "fix": {"transfer": {**t, "day": None, "night": None}}, "goto": "bolt"}]
    if same(st.get("markup")):
        return [{"key": "be_twice", "level": "warn", "vals": {"x": f"{round(add * 100, 2):g}"}, "fix": {"markup": None}, "goto": "bolt"}]
    return []


def nl_2027(engine: Any, st: dict[str, Any], today: Any = None) -> list[dict[str, Any]]:
    """The Netherlands, 1 January 2027: net metering (salderen) ends and the energy tax changes. Prices typed in by
    hand don't follow by themselves - a reminder around the change, until the owner says it's checked."""
    from datetime import date

    country = str(((getattr(engine, "ha", None) and engine.ha.config) or {}).get("country") or "").upper()
    d = today or date.today()
    if country != "NL" or st.get("nl_2027_ok") or not (date(2026, 12, 15) <= d < date(2027, 3, 1)):
        return []
    return [{"key": "nl_2027", "level": "info", "vals": {}, "dismiss": {"nl_2027_ok": True}, "goto": "bolt", "keep": True}]


def sell_price_check(engine: Any, hours: list) -> list[dict[str, Any]]:
    """A feed-in price sensor that can't be right: as high as (or higher than) what power costs to buy, most of the
    day - nearly always the buy price chosen by mistake. And one that only shows the price now (no coming hours):
    then its own last day is used for the coming hours, and it is said."""
    e = engine.ov.role("sell_price")
    if not e or not hours:
        return []
    out: list[dict[str, Any]] = []
    from statistics import median

    buys = [h.price for h in hours if h.price is not None]
    sells = [h.sell for h in hours if h.sell is not None]
    octopus_export = "octopus_energy" in e and "export" in e  # (Flux/Agile Outgoing can really pay as much)
    if not octopus_export and len(buys) >= 8 and len(sells) >= 8 and median(sells) >= median(buys) * 0.95 and median(buys) > 0:
        out.append({"key": "sell_high", "level": "warn", "vals": {"sell": round(median(sells), 2), "buy": round(median(buys), 2)},
                    "fix": {"roles": {"sell_price": ""}}, "goto": "roles"})
    if getattr(engine, "sell_now_only", False):
        out.append({"key": "sell_now_only", "level": "info", "vals": {}, "goto": "roles"})
    return out


def sell_unreadable(engine: Any) -> list[dict[str, Any]]:
    """The chosen feed-in price can't be read as a price (text like "about 7p", a word): the plan counts 0 for selling
    and never sells - said, not left silent (#358)."""
    from .pricefeed import state_price

    e = engine.ov.role("sell_price")
    s = (engine.ha.states.get(e) or {}) if e else {}
    st = s.get("state")
    if not e or st in (None, "", "unknown", "unavailable") or state_price(st) is not None:
        return []
    name = (s.get("attributes") or {}).get("friendly_name") or e
    return [{"key": "sell_unreadable", "level": "warn", "vals": {"sensor": name, "state": str(st)[:30]}, "goto": "roles"}]
