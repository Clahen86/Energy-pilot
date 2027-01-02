"""Start: connect to Home Assistant, run the apps (shadow first), serve the panel."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime
import json
import logging
import os
from pathlib import Path

from aiohttp import web

from . import batteries as batteries_mod
from .ha import HomeAssistant
from .cards import Cards
from .chargers import live as chargers_live
from .control import Controller
from .engine import Engine
from .overview import Overview
from .runner import Runner
from .web import make_app

DEFAULT_APPS = [
    {"name": "growatt_parallel", "module": "growatt_parallel", "class": "GrowattParallel"},
    {"name": "ev_charge_controller", "module": "ev_charge_controller", "class": "EvChargeController"},
]


def seed(data_dir: Path, source: Path | None, patterns: list[str], shared: list[str]) -> None:
    """First start: copy the apps' own files (models, logs, state) from where they run now, so they continue
    with what they have learned. Folders other apps keep writing (e.g. heating data) are linked, read only."""
    import shutil

    marker = data_dir / ".energy_pilot_seeded"
    if source is None or not source.is_dir():
        return
    for name in shared:
        link = data_dir / name
        if not link.exists() and (source / name).exists():
            link.symlink_to(source / name)
    if marker.exists():
        return
    for pattern in patterns:
        for path in source.glob(pattern):
            dest = data_dir / path.name
            if dest.exists():
                continue
            if path.is_dir():
                shutil.copytree(path, dest)
            else:
                shutil.copy2(path, dest)
    marker.write_text("seeded from " + str(source))


def options() -> dict:
    try:
        return json.loads(Path("/data/options.json").read_text())
    except (OSError, ValueError):
        return {}


async def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    opts = options()
    apps_dir = Path(os.environ.get("APPS_DIR") or opts.get("apps_dir") or "/config/apps")
    data_dir = Path(os.environ.get("DATA_DIR") or opts.get("data_dir") or ("/config" if os.environ.get("SUPERVISOR_TOKEN") else "/data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    source = opts.get("seed_from") or os.environ.get("SEED_FROM")
    seed(data_dir, Path(source) if source else None,
         opts.get("seed_files") or ["growatt_*", "ev_session_state.json"],
         opts.get("shared") or [])
    ha = HomeAssistant()
    # Your own AppDaemon apps run only when they are there (in Docker and for most homes: none - the engine plans).
    apps = [a for a in (opts.get("apps") or DEFAULT_APPS) if (apps_dir / f"{a['module']}.py").is_file()]
    runner = Runner(ha, apps_dir, data_dir, apps)
    asyncio.create_task(ha.run())
    overview = Overview(ha, data_dir)
    overview._loop, overview._loop_thread = asyncio.get_running_loop(), threading.get_ident()  # saves from the plan's thread (#216)

    async def detect_hourly() -> None:
        while True:
            await ha.connected.wait()
            await overview.async_detect()
            await asyncio.sleep(3600)

    asyncio.create_task(detect_hourly())

    async def loop_lag() -> None:
        """How late a 1-second sleep wakes up: how long something held the app up in between (#216) - measured only."""
        from .timing import add

        while True:
            t0 = asyncio.get_running_loop().time()
            await asyncio.sleep(1)
            add("loop_lag", max(0.0, asyncio.get_running_loop().time() - t0 - 1))
            await asyncio.sleep(9)

    asyncio.create_task(loop_lag())
    from .timing import watch as _watch

    _watch(asyncio.get_running_loop())  # where the app stands still, when it does (timing.py)
    engine = Engine(ha, overview)
    overview.engine = engine
    controller = Controller(ha, overview, engine)
    overview.controller = controller
    controller.watch_plugs()  # a car plugged in: the charger's round within seconds (#447)
    from .curtail import Curtail

    curtail = Curtail(ha, overview, controller)  # stop selling solar when the price is negative
    from .replan import Replan

    replan = Replan(ha, overview)  # a new plan as soon as the prices change
    overview.curtail = curtail
    from .selftest import SelfTest

    overview.selftest = SelfTest(controller, overview)
    from .autofix import AutoFix

    overview.autofix = AutoFix(overview)
    from .telemetry import ErrorHandler, Telemetry
    from .web import REPORT_URL

    overview.telemetry = Telemetry(overview, REPORT_URL)
    logging.getLogger("energy_pilot").addHandler(ErrorHandler(overview.telemetry))

    async def run_telemetry() -> None:
        await ha.connected.wait()
        await asyncio.sleep(600)  # let it settle first: the plan, the parts, the ledger
        await overview.telemetry.run()

    asyncio.create_task(run_telemetry())

    async def run_recover() -> None:
        """A test cut short by a restart: its saved settings go back first."""
        await ha.connected.wait()
        await asyncio.sleep(15)
        try:
            await overview.selftest.recover()
        except Exception:  # noqa: BLE001
            logging.getLogger("energy_pilot.selftest").warning("Could not put the test's settings back", exc_info=True)

    asyncio.create_task(run_recover())

    from .timeline import Timeline, snapshot

    overview.timeline = Timeline(data_dir / "energy_pilot_timeline.jsonl")  # the last two days, sent with a report
    from .whatif import Hourly

    overview.hourly = Hourly(data_dir / "energy_pilot_hours.json")  # 30 days of hours, for "what if"
    from .tariffs import Tariffs

    overview.tariffs = Tariffs(data_dir)  # which electricity deal would have been cheapest
    from .gridco import GridCompany

    overview.gridco = GridCompany(data_dir)  # Denmark: the grid company, found from the price (for the bill)
    from .ptsource import PowerTariffSource

    overview.ptsource = PowerTariffSource(data_dir)  # Norway: the grid company's capacity steps, offered with one tap
    from .autotariffs import AutoTariffs

    overview.autotariffs = AutoTariffs(data_dir)  # Flanders' and Sweden's tariffs, fetched by themselves

    async def run_engine() -> None:
        await ha.connected.wait()
        await asyncio.sleep(20)  # let the parts be found first
        learned = 0.0
        log = logging.getLogger("energy_pilot.engine")
        while True:
            # Each step on its own: a price source or a learning step that fails must never keep the battery's own
            # round from running - it falls back to normal when the plan has run out, and the guard keeps its limits.
            # (One failing step used to skip the rest, and the last forced order was kept alive meanwhile.)
            try:
                own_changed = bool(overview.settings.get("own_history")) != engine.own_at_learn  # turned on: learn from it at once
                # Another meter chosen (or found): learn again at once - at most every 10 minutes, so a meter that
                # comes and goes can't have the 60 days of history asked for every round.
                meters_changed = engine.roles_at_learn is not None and engine.learn_roles() != engine.roles_at_learn \
                    and asyncio.get_running_loop().time() - learned > 600
                if asyncio.get_running_loop().time() - learned > 86400 or not engine.profile or own_changed or meters_changed:
                    await engine.learn()
                    learned = asyncio.get_running_loop().time()
            except Exception:  # noqa: BLE001 - tries again next round
                log.warning("Learning failed", exc_info=True)
            for step in (replan.refresh, engine.refresh_sources, engine.refresh_service_prices, engine.refresh_agile_predict,
                         engine.refresh_house_today, engine.refresh_retro):  # retro: "what you would have saved" for a new install
                try:
                    r = step()
                    if asyncio.iscoroutine(r):
                        await r
                except Exception:  # noqa: BLE001
                    log.warning("Engine step %s failed", getattr(step, "__name__", step), exc_info=True)
            try:
                # The controls first: the plan asks them whether the battery can sell - planned before they were
                # found (the first round after a start), it planned without selling and said selling was blocked.
                if (not controller.discovered or not controller.entities["battery"] and not controller.entities["car"] or int(asyncio.get_running_loop().time()) % 3600 < 300
                        or any(p not in controller.entities for p in controller.car_parts() + controller.bat_parts())):  # a charger or battery was just added
                    await controller.discover()
                    await engine.refresh_counters()  # which kWh counters the battery has (battcount.py)
            except Exception:  # noqa: BLE001
                log.warning("Finding the controls failed", exc_info=True)
            try:
                await engine.run_async()  # in a thread: the panel and the companion answer meanwhile (#216)
                await engine.review()
            except Exception:  # noqa: BLE001 - the last plan stays; the controller falls back to normal when it runs out
                log.warning("Engine round failed", exc_info=True)
            try:
                await controller.tick()
            except Exception:  # noqa: BLE001
                log.warning("Control round failed", exc_info=True)
            try:
                await curtail.tick()
                overview.timeline.add(snapshot(overview, engine, controller))
                fl, ns = overview.flow() or {}, getattr(engine, "now_slot", None) or {}
                overview.hourly.add(datetime.now(engine.tz), fl.get("house"), fl.get("sun", fl.get("pv")), ns.get("base_price", ns.get("price")), ns.get("base_sell", ns.get("sell")))
                await engine.refresh_whatif()
                await engine.join_power_down()
                await engine.refresh_tariffs()
                await engine.refresh_gridco()
                await engine.refresh_ptsource()
                await engine.refresh_autotariffs()
            except Exception:  # noqa: BLE001 - tries again next round
                log.warning("Engine round failed", exc_info=True)
            # Every 5 minutes, and just after each quarter hour starts - prices change on the quarter, so the battery
            # follows the plan from the first minute of a slot instead of up to 5 minutes late.
            import time as _time

            to_quarter = 900 - _time.time() % 900 + 5
            if await replan.sleep(min(300, to_quarter)):
                logging.getLogger("energy_pilot.engine").info("Prices changed - making a new plan")

    asyncio.create_task(run_engine())

    async def run_car() -> None:
        """Every minute: the car's current follows the sun's surplus and the fuse (see carspeed.py)."""
        await ha.connected.wait()
        await asyncio.sleep(60)
        while True:
            try:
                await overview.async_plug_marks()  # what the meter showed at plug-in (charged this session)
                await engine.refresh_evcc()  # evcc's own API, when its address is set: the connected car's limits
                if controller.entities["car"] or controller.platforms["car"] or controller.car_parts():
                    await controller.tick(("car",))  # charger 1 and the extra chargers (car2 …)
                # A car that starts (or stops) charging where the battery mustn't feed it (#189: "car not from the
                # battery", or a charger Energy Pilot doesn't control): the battery's round now, not up to 5 minutes
                # later - the battery gave 2.5 kW to the car until the next round.
                # (its order it got in the chargers' round above; this makes the plan that counts the car in - once)
                if controller.mode("battery") == "control" and controller.car_draws_changed(overview.flow() or {}):
                    replan.wake.set()
            except Exception as err:  # noqa: BLE001
                seen = getattr(run_car, "_seen", set())
                kind = f"{type(err).__name__}:{err}"[:120]
                log = logging.getLogger("energy_pilot.car")
                if kind not in seen:
                    seen.add(kind)
                    run_car._seen = seen
                    log.warning("Car round failed", exc_info=True)
            await asyncio.sleep(60)

    asyncio.create_task(run_car())

    from .alerts import Alerts

    overview.alerts = Alerts(overview)

    async def run_alerts() -> None:
        """Every minute: a message when something needs the owner (alerts.py) - only to the phones they picked."""
        await ha.connected.wait()
        await asyncio.sleep(120)
        while True:
            try:
                await overview.alerts.tick(datetime.now(engine.tz))
            except Exception:  # noqa: BLE001
                logging.getLogger("energy_pilot.alerts").debug("Alerts round failed", exc_info=True)
            await asyncio.sleep(60)

    asyncio.create_task(run_alerts())

    from .nightupdate import NightUpdate

    night_update = NightUpdate(overview, ha)

    async def run_peak() -> None:
        """Every 10 seconds, with a power tariff: the house nearing the month's peak (a sauna, an oven) is met at once -
        the battery covers it, not 5 minutes later at the plan's next round (#275: a 6 kW peak went to the grid)."""
        await ha.connected.wait()
        await asyncio.sleep(60)
        while True:
            try:
                last = (controller.last.get("battery") or {}) if hasattr(controller, "last") else {}
                if controller.mode("battery") == "control" and engine.power_tariff():
                    fl = overview.flow() or {}
                    near = controller._peak_guard(fl)
                    if near and last.get("intent") in ("hold", "charge", "normal"):
                        # (normal now: the battery covers what goes over the peak - its cap follows the house; a round
                        # writes only when the cap has moved a step)
                        await controller.tick(("battery", *controller.bat_parts()))
                    elif not near and last.get("intent") == "charge" and controller._peak_charge_over(fl):
                        await controller.tick(("battery", *controller.bat_parts()))  # a charge over the peak: turned down (#279)
                    elif not near and last.get("intent") == "normal" and getattr(controller, "_peak_until", 0.0):
                        controller._peak_until = 0.0
                        await controller.tick(("battery", *controller.bat_parts()))  # the peak over: back to the plan
            except Exception:  # noqa: BLE001
                logging.getLogger("energy_pilot.engine").debug("Peak check failed", exc_info=True)
            await asyncio.sleep(10)

    asyncio.create_task(run_peak())

    async def run_keep() -> None:
        """Every minute: inverters that forget their settings (Victron) get them again on time (see Controller.keep)."""
        await ha.connected.wait()
        await asyncio.sleep(90)
        while True:
            try:
                # A grid charge under an import limit: looked at every minute, so it gives way soon when the house
                # suddenly takes more (the oven, the kettle) - the plan's own round can be five minutes.
                last = (controller.last.get("battery") or {}) if hasattr(controller, "last") else {}
                if last.get("intent") == "charge" and controller.mode("battery") == "control" and (engine.settings().import_limit_kw or overview.settings.get("fuse_a")):
                    await controller.tick(("battery", *controller.bat_parts()))
                elif controller.mode("battery") == "control" and (last.get("intent") == "hold" or controller.sun_in()) and controller._sun_in_ok():
                    # holding: sun nobody foresaw is let into the battery within minutes (Controller._sun_into_hold)
                    await controller.tick(("battery", *controller.bat_parts()))
            except Exception:  # noqa: BLE001
                logging.getLogger("energy_pilot.engine").debug("Charge limit check failed", exc_info=True)
            for job in (controller.resync, controller.keep, controller.guard, controller.recheck, controller.finish_hand_back,
                        controller.outside_watch):
                try:
                    await job()
                except Exception:  # noqa: BLE001
                    logging.getLogger("energy_pilot.engine").debug("Minute check failed", exc_info=True)
            try:
                overview.autofix.run()
            except Exception:  # noqa: BLE001
                logging.getLogger("energy_pilot.autofix").debug("Autofix failed", exc_info=True)
            try:
                from . import trial as _trial

                await _trial.tick(overview, datetime.now(__import__("zoneinfo").ZoneInfo(ha.config.get("time_zone") or "UTC")))  # 24 h over: shadow again
            except Exception:  # noqa: BLE001
                logging.getLogger("energy_pilot.trial").debug("Trial check failed", exc_info=True)
            try:
                await night_update.tick(datetime.now(__import__("zoneinfo").ZoneInfo(ha.config.get("time_zone") or "UTC")))  # a waiting version, at night
            except Exception:  # noqa: BLE001
                logging.getLogger("energy_pilot.nightupdate").debug("Night update check failed", exc_info=True)
            await asyncio.sleep(60)

    asyncio.create_task(run_keep())

    async def run_follow() -> None:
        """Every 10 seconds: batteries without a meter of their own follow the house (follow.py) - only when turned on."""
        await ha.connected.wait()
        await asyncio.sleep(60)
        while True:
            try:
                await controller.follow_tick()
            except Exception:  # noqa: BLE001 - tried again in 10 seconds
                logging.getLogger("energy_pilot.engine").debug("Follow the house failed", exc_info=True)
            await asyncio.sleep(10)

    asyncio.create_task(run_follow())

    async def run_ledger() -> None:
        """Every half minute: what the battery holds and what it cost, and what it saved."""
        from datetime import datetime as _dt
        from zoneinfo import ZoneInfo as _Z

        from .pricefeed import collect

        await ha.connected.wait()
        await asyncio.sleep(30)
        while True:
            try:
                tz = _Z(ha.config.get("time_zone") or "UTC")
                now = _dt.now(tz)
                if getattr(overview, "selftest", None):
                    try:
                        overview.selftest.night_check(now)  # only if the user said yes to testing by itself
                    except Exception:  # noqa: BLE001
                        logging.getLogger("energy_pilot.selftest").debug("Night check failed", exc_info=True)
                prices, _ = collect(ha.states, overview.role("price"), engine.own_prices or [], tz, engine.service_prices or [], overview.price_scale() * overview.spot_factor(),
                                     *overview.spot_extra())
                if overview.settings.get("price_hourly"):
                    from .overview import hourly_avg

                    prices = hourly_avg(prices)  # billed per hour: the savings count the hour's average, like the plan
                past = [k for k in prices if k <= now]
                price = prices[max(past)] if past else None
                st, b = overview.settings, engine.settings()
                sell = engine.sell_at(engine.sell_prices(), now, engine.sell_fixed())  # a changing feed-in price, when chosen
                if (be := overview.role("battery_power")) and (bs := ha.states.get(be)) and not overview.battery_pair():
                    try:
                        raw = float(bs.get("state")) * (1000 if str((bs.get("attributes") or {}).get("unit_of_measurement", "")).lower() == "kw" else 1) \
                            * float((st.get("role_scale") or {}).get("battery_power") or 1)  # (a kW sensor without a unit, found)
                    except (TypeError, ValueError):
                        raw = None
                    packs = overview.flow().get("batteries")
                    # battery 1's own level - with more batteries the flow's level is all of them together
                    engine.watch_sign(raw, packs[0]["soc"] if packs else overview.flow().get("soc"))
                packs1 = overview.flow().get("batteries")
                main_soc = packs1[0]["soc"] if packs1 else overview.flow().get("soc")
                for x in batteries_mod.extras(st):  # the same battery added twice (#131): its level follows battery 1's
                    if x.get("soc"):
                        batteries_mod.watch_twin(engine.learning.state.setdefault("battery_twins", {}), x["soc"], main_soc,
                                                 batteries_mod._num(ha.states.get(x["soc"])))
                if packs1 and len(packs1) >= 3:  # battery 1 the others added up (#119): all counted twice
                    batteries_mod.watch_sum(engine.learning.state.setdefault("battery_sum", {}), packs1[0].get("power"),
                                            [x.get("power") for x in packs1[1:]])
                for x in batteries_mod.extras(st):  # each extra battery's own direction, from its own level
                    if x.get("power") and x.get("sign") not in (1, -1):
                        bs2 = ha.states.get(x["power"])
                        batteries_mod.watch_sign(engine.learning.state.setdefault("battery_signs", {}), engine.__dict__.setdefault("_signs_prev", {}),
                                                 x["power"], batteries_mod._watts(bs2), batteries_mod._num(ha.states.get(x.get("soc") or "")))
                f = overview.flow()
                from . import evgrid as evgrid_mod, evsplit as evsplit_mod

                if st.get("ev_in_house") is None and evsplit_mod.watch(engine.learning.state.setdefault("ev_house", {}), f, __import__("time").time()):
                    engine.ev_detected = True  # the house's sensor has the car in it: not counted twice (#465)
                votes = engine.learning.state.setdefault("ev_grid", {})
                was_out = votes.get("side") == "out"
                evgrid_mod.watch(votes, f, __import__("time").time())  # #346
                if was_out and votes.get("side") == "in":
                    engine.learning.state.pop("grid_peak", None)  # learned wrong (#437): the highest buy had the car twice
                try:  # the battery's own kWh counters, once they have shown they agree with its power (battcount.py)
                    counted = engine.batt_counters.step(ha.states, f.get("battery"), __import__("time").time(),
                                                        max(b.max_charge_kw, b.max_discharge_kw))
                except Exception:  # noqa: BLE001 - the ledger goes on from the power, as before
                    counted = None
                # Octopus free power (Power Up) costs nothing, though the price sensor doesn't show it; an Axle export
                # event pays its reward on top - the savings count what was really paid and earned
                from . import axle as _ax, powerdown as _pdn

                try:
                    if price is not None and price > 0 and any(ss["start"] <= now < ss["end"] for ss in _pdn.free_sessions(ha.states, now.tzinfo, overview.settings, now)):
                        price = 0.0
                    from .engine import iog_cheap_now, supplier_car_w  # Octopus' car slot now: the whole house on the cheap rate (#204)
                    if price is not None and (iog := iog_cheap_now(ha.states, now, supplier_car_w(ha.states, f, now), prices, overview.settings, f.get("grid"))) is not None:
                        price = min(price, iog)
                    if (aev := _ax.running(ha.states, now)) and aev["kind"] == "export":
                        sell = (sell or 0.0) + _ax.REWARD
                except TypeError:
                    pass
                engine.ledger.tick(now, f, price, sell, b.capacity_kwh, b.min_soc, b.efficiency,
                                   st.get("solar_value") or "free", b.max_charge_kw, b.max_discharge_kw, counted=counted)
                engine.battstats.tick(now, f, b.min_soc)
                try:  # what the car's charge costs, with the sun's and the battery's share (uselog.py)
                    from . import chargers as _chg

                    main_name = str(((overview.ev() or {}).get("car") or {}).get("name") or "")
                    more = f.get("cars") or []
                    if more and _chg.extras(st):
                        # each charger its own charge (#274): the first takes what's left of the cars' power together
                        first = float(f.get("ev") or 0.0) - sum(float(c.get("power") or 0.0) for c in more)
                        parts = [("car", main_name, max(0.0, first), f.get("plug"))]
                        from .carlist import GUEST_NAME, car_in as _car_in, is_guest

                        # a guest in an extra charger is counted as "Gæst", not under the charger's car (#352)
                        parts += [(f"car{i + 2}", GUEST_NAME if is_guest(_car_in(st, f"car{i + 2}")) else str(c.get("name") or ""),
                                   c.get("power"), c.get("plug")) for i, c in enumerate(more)]
                        engine.uselog.tick_all(now, f, price, sell, parts)
                    else:
                        engine.uselog.tick(now, f, price, sell, main_name)
                except Exception:  # noqa: BLE001
                    logging.getLogger("energy_pilot.uselog").debug("Use log failed", exc_info=True)
                try:  # the owner's own plan against Energy Pilot's, while the battery is in shadow (rival.py)
                    engine.rival.tick(now, f, price, sell, controller.mode("battery") == "shadow", b)
                except Exception:  # noqa: BLE001
                    logging.getLogger("energy_pilot.rival").debug("Rival failed", exc_info=True)
                if engine.price_model.remember(prices, now, overview.price_scale()):
                    engine.mixer.state.pop("price", None)  # its errors were measured at the wrong scale
                ev = overview.ev() or {}
                engine.habits.see(now, f.get("plug"), ev.get("session_kwh"))
                # each charger's real charge, measured beside the one Energy Pilot would make (for chargers in shadow)
                extra = f.get("cars") or []
                # more cars than chargers: which car is in each charger now (carlist.py)
                from . import carlist

                plugged = {"car": bool(f.get("plug")), **{f"car{i + 2}": bool(c.get("plug")) for i, c in enumerate(extra)}}
                watch = getattr(engine, "car_watch", None) or carlist.PowerWatch()
                engine.car_watch = watch
                own = None if f.get("ev") is None else f["ev"] - sum((c.get("power") or 0.0) for c in extra)
                done = watch.see(plugged, {"car": own, **{f"car{i + 2}": c.get("power") for i, c in enumerate(extra)}})
                if done and carlist.cars(st) and (learned := carlist.learn(st, done)):
                    overview.save(learned)  # what each car takes, from charges where it was sure which car it was
                await carlist.refresh_levels(ha, st, plugged, engine)  # a sleepy car's level asked for at 5 and 15 min
                homes = carlist.homes(st, getattr(controller, "_ent_reg", None) or {}, ha.states) if carlist.cars(st) else {}
                if moved := carlist.assign(st, ha.states, plugged, {p: watch.now_kw(p) for p in plugged},
                                           {p: watch.kwh.get(p, 0.0) for p in plugged}, home=homes):
                    overview.save(moved)
                    engine.run_soon()  # another car: its level, target and ready time - a new plan now
                own_w = None if f.get("ev") is None else f["ev"] - sum((c.get("power") or 0.0) for c in extra)
                try:  # the car charging in Octopus Intelligent's slot: the rest of the half hour is cheap for the battery too
                    if engine.see_dispatch(datetime.now(engine.tz), float(f.get("ev") or 0.0)):
                        engine.run_soon()
                except Exception:  # noqa: BLE001 - seen again next minute
                    log.debug("Dispatch watch failed", exc_info=True)
                plug1 = f.get("plug")
                if plug1 is None and overview.role("ev_power") and not overview.role("ev_plug"):
                    plug1 = engine.ghosts.plug_from_power("car", now, own_w)  # only a power meter (#147): learned from its charges
                engine.ghosts.see("car", now, plug1, own_w, price, 30,
                                  engine.ghosts.sun_to_car(own_w, f.get("pv"), f.get("grid"), f.get("battery")), sell)
                for i, c in enumerate(extra):
                    engine.ghosts.see(f"car{i + 2}", now, c.get("plug"), c.get("power"), price, 30)
                for i, (c, x) in enumerate(zip(chargers_live(st), extra)):  # what each charger really gives (#274)
                    engine.charger_power(c, f"car{i + 2}").see(x.get("plug"), x.get("power"))
                try:  # a car charged until full (carfull.py): seen full, its hours are freed - and its kWh learned
                    from . import carfull

                    if carfull.watch_all(engine, controller, overview, ha.states, f, ev, own_w, plug1, time.time()):
                        engine.run_soon()
                except Exception:  # noqa: BLE001 - seen again next round
                    log.debug("Full watch failed", exc_info=True)
                car1 = carlist.car_in(st, "car")
                if car1 is None:  # with more cars on one charger the size is each car's own, not learned as one
                    if controller is not None and hasattr(controller, "car_model"):
                        engine.car_size.model = controller.car_model()  # for other homes' size of the same car
                    engine.car_size.see(f.get("plug"), ev.get("soc_raw", ev.get("soc")), ev.get("session_kwh"), own_w)
                from .evsoc import trip_off

                away = engine.__dict__.setdefault("_trip_away", {})
                if trip_off(away, "car", bool((car1 or {}).get("trip") if car1 else st.get("ev_trip")), f.get("plug"), ev.get("soc"), time.time()):
                    # the car left (full, or unplugged 10 minutes): back to the everyday target
                    overview.save(carlist.update_car(st, car1["id"], {"trip": False}) if car1 else {"ev_trip": False})
                try:
                    from .evsoc import end_charge_now

                    await end_charge_now(overview, ha, getattr(engine, "_was_plugged", False), getattr(engine, "_was_plugged_extra", {}))
                except Exception:  # noqa: BLE001 - tried again when it is plugged in and out next time
                    logging.getLogger("energy_pilot.engine").warning("Could not turn off charge now", exc_info=True)
                engine._was_plugged = bool(f.get("plug"))
                # an extra car's trip button the same: off when it leaves full
                was = getattr(engine, "_was_plugged_extra", {})
                conf = list(st.get("chargers") or [])
                from .chargers import extras as _extras

                for i, (c, x) in enumerate(zip(_extras(st), extra)):
                    car = carlist.car_in(st, f"car{i + 2}")
                    if trip_off(away, f"car{i + 2}", bool((car or c).get("trip")), x.get("plug"), x.get("soc"), time.time()):
                        if car:
                            overview.save(carlist.update_car(st, car["id"], {"trip": False}))
                        else:
                            conf[conf.index(c)] = {**c, "trip": False}
                            overview.save({"chargers": conf})
                engine._was_plugged_extra = {i: bool(x.get("plug")) for i, x in enumerate(extra)}
                bc = getattr(engine, "batt_counters", None)
                ratio = (float(bc.s.get("ratio_in", 1.0)), float(bc.s.get("ratio_out", 1.0))) if bc is not None and bc.verified else None
                engine.batt_learn.see(f.get("battery"), f.get("soc"), 30 / 3600, packs=f.get("batteries"), ratio=ratio)
                if f.get("grid_measured"):
                    engine.ac_steps.see(__import__("time").time(), f)  # only on a real grid meter: a worked-out grid jumps by 1:1
                    # a sun or car sensor that is set up but has no value now is unknown, not zero (cycles.py)
                    has = {**(f.get("has") or {}), "pv": bool(overview.role("pv_power")) or bool((f.get("has") or {}).get("pv")),
                           "ev": bool(overview.role("ev_power")) or bool((f.get("has") or {}).get("ev"))}
                    engine.cycles.see(__import__("time").time(), {**f, "has": has}, engine.ac_steps.share_out)  # whole points
                else:
                    engine.cycles.reset()  # no measured grid this time: the point under way isn't whole
                # only a charge at the battery's own pace (blend.full_ask): its slow charging asked by us isn't learned (#452)
                try:
                    from .blend import full_ask as _full_ask

                    lb = (controller.last.get("battery") if hasattr(controller, "last") else None) or {}
                    b_now = engine.settings()
                    free = _full_ask(lb.get("intent"), lb.get("ctx"), b_now.full_charge_kw or b_now.max_charge_kw,
                                     controller.mode("battery"), f.get("pv"), f.get("house"))
                except Exception:  # noqa: BLE001 - not learned this time
                    free = False
                engine.batt_learn.see_temp(f.get("battery"), f.get("soc"), engine.battery_temp(), full=free)
                # the car added by what was learned, not the owner's "No": the meter's own value (#437 - a wrong "out"
                # made a 23 kW "highest buy" on a 16 kW limit, and the note offered to clear the limit)
                engine.grid_peak.see(now, f.get("grid_raw") if f.get("ev_grid_learned") else f.get("grid"))
                engine.export_cap.see(now, f.get("grid"))
                # The house's own history (used when HA keeps no statistics) - without a heat pump on its own meter.
                engine.house_hist.see(now, engine.house_without_extra(f.get("house")))
                if st.get("things") or engine.things.owns():
                    # in shadow nothing is switched: the things act only when Energy Pilot controls something
                    engine.things.registry = getattr(controller, "registry", None) or []  # a water heater's own temperature
                    engine.things.sun_held_w = engine.sun_pot.usable_w(time.time())  # held back sun (sunpot.py)
                    engine.things.batt_temp = engine.battery_temps()  # a battery heater: how cold the battery is now
                    await engine.things.tick(ha, st, now, price, sell, f.get("grid"), act=any(controller.mode(p) == "control" for p in controller.parts()),
                                             flow=f, temp=((engine.weather.at(now) or {}).get("temp") if engine.weather else None),
                                             has_bat=bool(overview.role("battery_soc") or overview.role("battery_power")),
                                             # the cars' charging and the room on the busiest phase (#453): things wait
                                             car_w=f.get("ev"),
                                             room_a=overview.phase_room_a() if st.get("ev_fuse_guard", True) else None)
                    if engine.things.replan:  # a machine was just paused: its start time now
                        engine.things.replan = False
                        engine.run_soon()
                if getattr(overview, "selftest", None):
                    await overview.selftest.retry_pending()  # settings a test left while their device was offline
                bp = controller.last.get("battery") if hasattr(controller, "last") else None
                engine.follow.see(now, controller.mode("battery"), bp, f,
                                  ha.states, controller.entities.get("battery") or [])
                from .powertariff import counts as _pt_counts, kind as _pt_kind, nth as _pt_nth, share as _pt_share

                engine.month_peak.see(now, f.get("grid"), _pt_kind(st, ha.config.get("country"))[0], _pt_counts(st, now),
                                      _pt_share(st, now), _pt_nth(st))
                # The sun held back now - selling stopped, or what goes out sits at the export limit: not learned from.
                lim_kw = float(st["export_limit_kw"]) if st.get("export_limit_kw") else engine.export_cap.kw()
                held = (st.get("curtail_saved") is not None and (f.get("pv") or 0) > 100) or bool(
                    lim_kw and f.get("grid") is not None and -f["grid"] >= 0.95 * lim_kw * 1000)
                if held:
                    engine.learning.mark_limited(now)
                # A light sensor picked (Settings -> Sun, #221): what the sun could give while it is held back
                light_e = overview.role("light_sensor")
                if light_e or engine.sun_pot.now:
                    from .overview import _num as _light_num
                    from .sunshape import sun_pos

                    where = engine.home()
                    engine.sun_pot.see(now, light_e, _light_num(ha.states.get(light_e)) if light_e else None, f.get("pv"),
                                       sun_pos(now, *where)[0] if where else None, held)
                if now.minute % 10 == 0 and now.second < 30:
                    engine.learning.save()
            except Exception as err:  # noqa: BLE001
                # Told once per kind of error (a failure every 30 s would fill the log): the savings stand still meanwhile
                seen = getattr(run_ledger, "_seen", set())
                kind = f"{type(err).__name__}:{err}"[:120]
                if kind not in seen:
                    seen.add(kind)
                    run_ledger._seen = seen
                    logging.getLogger("energy_pilot.ledger").warning("Ledger round failed", exc_info=True)
            await asyncio.sleep(30)

    asyncio.create_task(run_ledger())
    asyncio.create_task(Cards(ha, overview, os.environ.get("BUILD_VERSION", "dev")).run())

    async def companion_setup() -> None:
        from . import companion

        await ha.connected.wait()
        companion.install()
        await companion.announce(ha.session)

    asyncio.create_task(companion_setup())
    from .web import panel_password

    web_runner = web.AppRunner(make_app(runner, overview, panel_password(data_dir)))
    await web_runner.setup()
    await web.TCPSite(web_runner, "0.0.0.0", int(os.environ.get("PORT", 8099))).start()
    await runner.start()
    # Stopped by the Supervisor (SIGTERM): let go of the battery first, so nothing is left standing while away.
    import signal

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            pass
    await stop.wait()
    if overview.controller:
        try:
            await overview.controller.let_go()
        except Exception:  # noqa: BLE001
            logging.getLogger("energy_pilot").warning("Stopping: could not let go of the battery", exc_info=True)


if __name__ == "__main__":
    asyncio.run(main())
