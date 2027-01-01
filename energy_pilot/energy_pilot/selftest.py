"""Test your system: Energy Pilot tries each thing it can tell the battery and the charger to do, watches whether it
really happens, mends what it can by itself, and puts everything back as it was.

Safe by design:
- Only the controls the brand's profile uses are touched - the same ones Energy Pilot controls anyway.
- At most 1 kW, a couple of minutes per step, and only when the user presses the button. A stop button puts it all
  back at once.
- Before the test every control's value is saved - on disk, so a restart in the middle still puts them back.
- A step only passes when the battery has done the right thing for 30 seconds in a row, after at least a minute.
- When a step fails, the control's other options are tried one at a time (never off-grid, calibration, factory …).
  One that works is kept for this installation and shown, and the user can undo it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any
from urllib.parse import quote

from . import adapters, react

_LOGGER = logging.getLogger(__name__)

REPO = "https://github.com/Clahen86/Energy-pilot/issues/new"
TEST_W = 1000  # at most this much power during a test
SAMPLE_S = 10  # how often the battery is looked at
STEADY_S = 30  # right this long in a row …
MIN_S = 60  # … and never sooner than this after a command
WAIT_S = {"local": 120, "slow": 300, "cloud": 600, "car": 180}  # a cloud (AlphaESS, Tesla, EcoFlow) can take several minutes
# Through a cloud a change can take minutes to show (Anker: about 5) - judged after 2 they failed though they worked.
# Predbat gives every mode 5 minutes for the same reason ("cloud integrations can take minutes to report it").
CLOUD = {"alphaess", "tesla", "ecoflow", "foxess", "growatt_server", "anker_solix", "ep_cube"}
SLOW_CHARGERS = {"wallbox", "nexblue", "nexblue_hass", "easee", "zaptec", "ohme", "myenergi", "monta", "defa_power", "chargeamps"}
SLOW = {"luxpower", "luxpython", "solplanet", "hanchu", "enphase_envoy", "solax_modbus_growatt", "growatt_modbus", "solis_cloud"}  # slow to act or read back: up to 5 minutes a step (#158, #277, #286; Enphase's reserve goes through its cloud, #341; Growatt VPP charged only after 2 minutes, #435; Growatt Modbus: 30 s between VPP writes, a Shine dongle, #444; SolisCloud: through its cloud, #240)
HOLD_MAX_S = 1200  # a battery may take this long down to the floor a hold set 2 % under its level (#460)
HOLD_AFTER_S = 180  # ... and this long there to come to rest
FOX_KEY = "fox_schedule"  # among the saved settings: the owner's own Mode Scheduler times
READY_WAIT_S = 900  # an inverter waking up (a profile's "ready" sensor) gets this long before the clock starts
WEEKDAY = re.compile(r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I)
MAX_TRIES = 5  # other options tried for one step
# Options never tried: they could take the house off the grid, wipe settings or stop the inverter.
UNSAFE = re.compile(r"off.?grid|island|\beps\b|backup|calibrat|factory|reset|emergenc|maint|\btest|update|firmware|"
                    r"shut.?down|power.?off|standby|forbid|disable|\boff\b|sleep|debug|service|external|"
                    r"third.?party|dispatch|remote|fully.?fed|feed.?all", re.I)  # (External EMS: dropped without a heartbeat, #161;
# Huawei EMMA's "third party dispatch" cut the battery off and left the inverter stuck in a forced charge, #278)


def _norm(x: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(x).lower())


_ERR_KINDS = (
    ("rate_limit", r"rate.?limit|too many|429|quota|throttl"),
    ("auth", r"unauthori[sz]|401|403|forbidden|token|login|credential"),
    ("timeout", r"time.?out|timed out"),
    ("car_not_ready", r"not plugged|unplugged|plug|not charging|car is not|vehicle is not|not ready|asleep|sleep"),
    ("unavailable", r"unavailable|offline|not connected|not available|no connection|unreachable|connect"),
    ("not_supported", r"not supported|unsupported|not allowed|read.?only|not implemented|cannot be changed"),
    ("bad_option", r"option|not a valid|invalid choice"),
    ("bad_value", r"out of range|must be|invalid|value|minimum|maximum|between"),
    ("no_service", r"service .* not found|action .* not found|unknown service|not found"),
)


def error_kind(err: str) -> str:
    """A refusal for the developer, without names: the service and what kind of error - "switch.turn_on:rate_limit"."""
    svc, _, msg = str(err).partition(": ")
    svc = svc if re.fullmatch(r"[a-z_]+\.[a-z_]+", svc) else "?"
    kind = next((k for k, pat in _ERR_KINDS if re.search(pat, msg, re.I)), "other")
    return f"{svc}:{kind}"[:50]


def _expect(intent: str, f: dict[str, Any], base: dict[str, Any]) -> bool | None:
    """Is the battery doing what the step asked for? None: there is nothing to tell by."""
    b, g = f.get("battery"), f.get("grid")
    if b is None:
        return None
    if intent == "charge":
        return b >= 250  # a quarter of the test's 1 kW, as Predbat judges - a tapering or cold battery takes less
    if intent == "hold":
        # not discharging (the sun may still charge it) - a trickle under a tenth of what the house uses is a hold too: a
        # Deye at its SOC target gives ~160 W of a 2 kW load (#184)
        # ... and not charging from the grid: a "hold" that buys is no hold (#459: a Fox in Force Charge passed)
        if b >= 500 and g is not None and g >= 500 and b > (f.get("pv") or 0) + 100:
            return False
        if b >= -max(150.0, 0.1 * (_used(f) or 0.0)):
            return True
        # a small steady reading that was there before the step too is the sensor's own offset, not a discharge: an
        # Emaldo's battery power made from house - grid showed -200 W all evening, idle or not (#349)
        b0 = base.get("battery")
        return b0 is not None and b >= -300 and b >= float(b0) - 100
    if intent == "export":
        return b <= -300 and (g is None or g <= -100)
    # normal: the battery covers the house again - not charging from the grid, not selling, and not standing idle while
    # the house buys from the grid with charge left (a limit elsewhere, like Victron's "Max inverter power" at 0)
    soc = f.get("soc")
    # above the user's own floor (+5): at its minimum the battery rests on purpose (a Sungrow at 30 % failed at a fixed 20)
    floor = max(20.0, float(base.get("min_soc") if base.get("min_soc") is not None else 10) + 5)
    idle_buying = -150 < b < 150 and (g or 0) > 300 and (soc is None or soc > floor)
    return not (b > 300 and (g or 0) > 300) and not (b < -300 and (g or 0) < -300) and not idle_buying


def _charges_backwards(f: dict[str, Any]) -> bool:
    """Told to charge, the sensor says the battery gives - but the grid delivers the house's use and the charge on top:
    it charges, its sensor counts the other way (#461: a Zappi clamp, minus while charging)."""
    b, g, h = f.get("battery"), f.get("grid"), f.get("house")
    if b is None or g is None or h is None or b > -300:
        return False
    return g >= 300 and g - max(0.0, h - (f.get("pv") or 0)) >= 0.5 * -b


def _used(f: dict[str, Any]) -> float | None:
    """What the house and the car use together, from the meters (W)."""
    if f.get("grid") is None:
        return None
    return (f.get("pv") or 0) + f["grid"] - (f.get("battery") or 0)


def _expect_car(step: str, f: dict[str, Any], base: dict[str, Any]) -> bool | None:
    ev = f.get("ev")
    if step == "stop" and not base.get("est"):
        # A relay that cuts the charger's power (#308: go-e behind a contactor): its power sensor goes unavailable, and
        # in between it shows its last reading frozen. After a stop that is the charger off - not "still charging".
        if ev is None and f.get("ev_gone"):
            base["stop_gone"] = True
            return True
        if base.get("stop_gone") and ev is not None and ev == base.get("stop_frozen"):
            return True
        if ev is not None and not base.get("stop_gone"):
            base["stop_frozen"] = ev  # the last reading before the power went: the value a frozen sensor keeps showing
    kw, used, used0 = base.get("kw") or 0, _used(f), base.get("used0")
    jump = used - used0 if base.get("cloud") and f.get("grid_measured") and used is not None and used0 is not None and kw else None
    if ev is None:
        if jump is None:
            return None
        ev = 0.0  # a cloud car's power unavailable: the meters alone tell
    # The car's own power only from its maker's cloud (#107): it can say 0 for many minutes while charging. The jump on
    # the meters tells instead - up by most of the charger's power at the start, back down at the stop (an oven going
    # on at the same time can't do both).
    if step == "start" and (ev < 1000 or f.get("ev_est")):
        if jump is not None and jump >= kw * 600:
            base["est"] = True
            return True
        if f.get("ev_est"):
            return False  # only Energy Pilot's own guess: the meters must show the jump
    if step == "stop" and (base.get("est") or jump is not None):
        # A cloud car: only the meters, also when the cloud saw the start in time - its reading lags the other way too
        # and can say 5.5 kW minutes after the stop (#107)
        return None if jump is None else jump <= kw * 300
    if step == "start":
        return ev >= 1000
    if step == "low":
        return ev >= 500 and ev <= (base.get("ev_high") or 99999) * 0.75
    return ev < 200  # stop


CAR_FULL = 98        # a car this full isn't tested: it takes no power
CAR_FULL_AFTER = 80  # no reaction at this level: the car's own charge limit, not the charger


class SelfTest:
    def __init__(self, controller: Any, overview: Any) -> None:
        self.ctl, self.ov = controller, overview
        self._task: asyncio.Task | None = None
        self._stop = False

    # ---------- what the page shows ----------
    @property
    def state(self) -> dict[str, Any]:
        return self.ov.settings.get("selftest") or {}

    def _save(self, **kw: Any) -> None:
        self.ov.save({"selftest": {**self.state, **kw}})

    def status(self) -> dict[str, Any]:
        s = dict(self.state)
        s.pop("saved", None)
        s["running"] = bool(self._task and not self._task.done())
        s["can"] = self.can()
        s["fixes"] = self.fixes_list()
        s["report_url"] = self.report_url() if s.get("results") else None
        s["share"] = self.share_info(s)
        return s

    def share_info(self, s: dict[str, Any]) -> dict[str, Any] | None:
        """An own profile ("Chosen by you") that passed normal, hold and charge on the real system: it may be shared
        with one tap (profileshare.py). None: nothing to offer."""
        from . import profileshare

        if s.get("running") or self.ctl.profile_key("battery") != "custom" or not profileshare.passed(s.get("results") or []):
            return None
        custom = self.ov.settings.get("custom_profile") or {}
        if not all(custom.get(i) for i in profileshare.NEEDED):
            return None
        if s.get("profile_sig") != profileshare.signature(custom):
            return None  # changed since the test: test it again first
        return {"shared": self.ov.settings.get("profile_shared") == profileshare.signature(custom),
                "model": str(getattr(self.ctl, "model", "") or "") or None}

    def can(self) -> dict[str, Any]:
        """What can be tested now - and why not."""
        f = self.ov.flow()
        out: dict[str, Any] = {}
        from .control import supplier_runs_battery

        if self.ctl.profile_steps("battery") and (f.get("has") or {}).get("battery"):
            out["battery"] = None if f.get("battery") is not None else "no_power"
            if supplier_runs_battery(self.ctl.ha.states) and not self.ov.settings.get("supplier_ok"):  # (#149: not linked)
                out["battery"] = "supplier"  # Octopus Intelligent Flux runs it: no test that would fight it
            if self.ov.settings.get("offgrid"):
                out["battery"] = "offgrid"  # no plan for the battery, and never steered: nothing to test (#456)
        else:
            out["battery"] = "no_battery"
        if self.ctl.entities.get("car") or self.ctl.platforms.get("car"):
            # any charger with a car in it: the others are tested too, each skipped when empty (#274)
            out["car"] = None if f.get("plug") or any(c.get("plug") for c in f.get("cars") or []) else "not_plugged"
        else:
            out["car"] = "no_charger"
        return out

    def fixes_list(self) -> list[dict[str, Any]]:
        fx = self.ov.settings.get("profile_fixes") or {}
        from .control import safe_shared_fix

        # (one saved by an older version that is no longer used isn't shown as in use)
        return [{"part": p, "intent": i, "entity": e, **v} for p, by in fx.items() for i, ents in by.items() for e, v in ents.items()
                if safe_shared_fix(i, str(v.get("from")), str(v.get("to")))]

    # ---------- start / stop ----------
    def start(self, parts: list[str]) -> bool:
        if self._task and not self._task.done():
            return False
        can = self.can()
        parts = [p for p in parts if p in ("battery", "car") and can.get(p) is None]
        if not parts:
            return False
        self._stop = False
        from . import profileshare

        custom = self.ov.settings.get("custom_profile") or {}  # the own profile as tested (sharing: not a later change)
        extra = self._extra_cars() if "car" in parts else []
        self._save(parts=parts + extra, names=self._car_names(), results=[], step=None, started=time.time(), finished=None, restored=None, stopped=False,
                   profile_sig=profileshare.signature(custom) if self.ctl.profile_key("battery") == "custom" else None)
        self._task = asyncio.create_task(self._run(parts))
        return True

    def stop(self) -> None:
        self._stop = True

    def night_check(self, now: Any) -> bool:
        """The test by itself (only when the user said yes once - "auto_test"): at night, 2-5, while Energy Pilot
        doesn't control the battery (in control, daily control tests it - control._observe), when this profile hasn't
        passed yet - new, mended, or failed more than a week ago. The same test as the button, nothing more."""
        s = self.ov.settings
        prof = self.ctl.profile_key("battery")
        done = s.get("auto_tested") or {}
        if done.get("pending") and not self.status()["running"]:  # the night's test has ended: what it found
            res = [r for r in (s.get("selftest") or {}).get("results") or [] if r.get("part") == "battery"]
            ok = bool(res) and all(r.get("result") in ("ok", "fixed", "skipped") for r in res)
            self.ov.save({"auto_tested": {"profile": done.get("profile"), "t": time.time(), "ok": ok}})
            return False
        if not s.get("auto_test") or not prof or not (2 <= now.hour < 5):
            return False
        if self.ctl.mode("battery") == "control" or self.status()["running"] or self.can().get("battery") is not None:
            return False
        if done.get("profile") == prof and (done.get("ok") or time.time() - float(done.get("t") or 0) < 7 * 86400):
            return False
        if self.start(["battery"]):
            self.ov.save({"auto_tested": {"profile": prof, "t": time.time(), "pending": True}})
            _LOGGER.info("Testing the battery by itself tonight (profile %s)", prof)
            return True
        return False

    def undo(self, part: str, intent: str, entity: str) -> None:
        fx = dict(self.ov.settings.get("profile_fixes") or {})
        fx.get(part, {}).get(intent, {}).pop(entity, None)
        self.ov.save({"profile_fixes": fx})
        self.ctl.last.pop(part, None)

    async def recover(self) -> None:
        """After a restart in the middle of a test: put the saved values back."""
        if self.state.get("saved") and not self.state.get("restored"):
            _LOGGER.info("A test was cut short - putting the saved settings back")
            parts = set(self.state.get("parts") or ["battery", "car"])
            # The parts are left alone meanwhile, as during the test: the round can't write its order while the
            # saved settings go back (and have them written over it after) - it sets its own afresh after.
            self.ctl.testing = set(getattr(self.ctl, "testing", set())) | parts
            try:
                await self._restore()
            finally:
                self.ctl.testing = set(getattr(self.ctl, "testing", set())) - parts
                for p in parts:
                    self.ctl.last.pop(p, None)

    # ---------- the test ----------
    def _extra_cars(self) -> list[str]:
        """The extra chargers (car2, car3 …) - tested after the first one (#274: only charger 1 was)."""
        try:
            return list(self.ctl.car_parts()) if hasattr(self.ctl, "car_parts") else []
        except Exception:  # noqa: BLE001
            return []

    def _car_names(self) -> dict[str, str]:
        """Each charger's car by name, for the results ("Nissan Leaf · Start charging")."""
        out: dict[str, str] = {}
        try:
            ev = (self.ov.ev() if hasattr(self.ov, "ev") else None) or {}
            c = ev.get("car") or {}
            out["car"] = next((x.get("name") for x in c.get("choices") or [] if x.get("id") == c.get("id")), "") or ev.get("name") or ""
            for x in (self.ov.cars() if hasattr(self.ov, "cars") else None) or []:
                out[f"car{x['n']}"] = x.get("name") or ""
        except Exception:  # noqa: BLE001 - names are only for show
            pass
        return {k: v for k, v in out.items() if v}

    async def _run(self, parts: list[str]) -> None:
        extra = self._extra_cars() if "car" in parts else []
        self.ctl.testing = set(parts) | set(extra)
        try:
            # A charger or inverter chosen a moment ago (#267: a Zappi set up and tested at once): its controls are
            # looked for first, so the test doesn't fail on "no controls" before the next round finds them
            ents = getattr(self.ctl, "entities", None) or {}
            if any(not ents.get(p) for p in parts) and hasattr(self.ctl, "discover"):
                try:
                    await self.ctl.discover()
                except Exception:  # noqa: BLE001 - tested with what there is
                    pass
            snap = self._snapshot(parts + extra)
            snap.update(await self._reg_snapshot(parts))
            snap.update(self._fox_snapshot(parts))
            self._mem = snap  # kept here too: put back even if the file can't hold it
            self._save(saved=snap)
            if snap and self.state.get("saved") != snap:
                raise RuntimeError("the saved settings could not be stored - nothing is tried")
            if "battery" in parts:
                await self._battery()
            if "car" in parts and not self._stop:
                await self._car()
                for i, part in enumerate(extra):
                    if self._stop:
                        break
                    await self._car_more(i, part)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Test failed", exc_info=True)
            self._result("error", "error", "failed", note="error")
        finally:
            await self._restore()
            self.ctl.testing = set()
            for p in parts + extra:
                self.ctl.last.pop(p, None)  # the plan takes over again at once
            self._save(step=None, finished=time.time(), stopped=self._stop)
            tel = getattr(self.ov, "telemetry", None)
            if tel and not self._stop:
                tel.test_result(self.state.get("results") or [])

    def _result(self, part: str, step: str, result: str, **kw: Any) -> None:
        res = [r for r in self.state.get("results") or [] if not (r["part"] == part and r["step"] == step)]
        self._save(results=res + [{"part": part, "step": step, "result": result, **kw}])

    def _entities(self, part: str) -> list[str]:
        """Every control the profile (or the charger) could touch."""
        if part == "battery":
            steps = self.ctl.profile_steps("battery") or {}
            try:
                want = (self.ctl.intents().get("battery") or {"ctx": {}})["ctx"]
            except Exception:  # noqa: BLE001
                want = {}
            ids: set[str] = set()
            for intent, st in steps.items():
                if intent in ("normal", "hold", "charge", "export") and isinstance(st, list):
                    try:
                        from . import adapters
                        for c in adapters.resolve(st, self.ctl._pool("battery"), {**_ctx_defaults(), **want}):
                            e = (c.get("data") or {}).get("entity_id")
                            if isinstance(e, str):
                                ids.add(e)
                    except Exception:  # noqa: BLE001
                        continue
            return sorted(ids)
        return sorted(e for e in self.ctl.entities.get(part, []) if e.split(".")[0] in ("select", "number", "switch"))

    def _snapshot(self, parts: list[str]) -> dict[str, str]:
        out = {}
        for p in parts:
            for e in self._entities(p):
                st = self.ctl.ha.states.get(e) or {}
                v = st.get("state")
                # (time too: a Sofar's or SolaX's charge window the test sets is the owner's own again afterwards)
                if e.split(".")[0] in ("select", "number", "switch", "time") and v not in (None, "unavailable", "unknown"):
                    out[e] = v
        return out

    def _fox_snapshot(self, parts: list[str]) -> dict[str, str]:
        """Fox ESS' cloud: the owner's own Mode Scheduler times, which the charge step writes over (#461)."""
        fox = self.ctl.fox_schedule("battery") if "battery" in parts and hasattr(self.ctl, "fox_schedule") else None
        return {FOX_KEY: json.dumps(fox)} if fox and fox["groups"] else {}

    async def _fox_restore(self, saved: dict[str, str]) -> list[dict[str, str]]:
        """The owner's own times back before their switch. Times that can't be put back: the scheduler is left off - on,
        it would charge every day at the test's times - and the owner is told. -> what is left to set by hand."""
        raw = saved.pop(FOX_KEY, None)
        sw = next((e for e in saved if e.startswith("switch.") and e.endswith("_mode_scheduler")), None)
        if not sw or not hasattr(self.ctl, "fox_schedule") or self.ctl.profile_key("battery") != "foxess":
            return []
        fox = json.loads(raw) if raw else None
        now = self.ctl.fox_schedule("battery")
        if fox and now and now["groups"] == fox["groups"]:
            return []  # the test never wrote it (stopped before the charge)
        if fox and await self.ctl._send([self.ctl.fox_schedule_call(fox)], force=True) == "ok":
            return []
        was, saved[sw] = saved.get(sw), "off"
        return [{"entity": sw, "value": "on"}] if was == "on" else []

    async def _reg_snapshot(self, parts: list[str]) -> dict[str, str]:
        """The registers the test may write straight to the inverter (a Sofar ME's timed program), read now - put back
        afterwards like the entities. Keys: "reg:<field>:<device>:<address>"."""
        regs = self.ctl.regs_for("battery") if "battery" in parts and hasattr(self.ctl, "regs_for") else None
        if not regs or not regs.get("device"):
            return {}
        try:
            pool = self.ctl._pool("battery")
            addrs = sorted({c["addr"] for pat, c in regs["controls"].items() if not _adapters()._find(pat, pool)})
            raw = await self.ctl._read_now(regs["device"], addrs) if addrs else {}
        except Exception:  # noqa: BLE001
            raw = {}
        if addrs and set(raw) != set(addrs):
            # never write what couldn't be put back
            raise RuntimeError("the inverter's registers could not be read - nothing is tried")
        field = regs.get("field") or "address"
        return {f"reg:{field}:{regs['device']}:{a}": str(w) for a, w in raw.items()}

    @staticmethod
    def _restore_calls(saved: dict[str, str]) -> list[dict[str, Any]]:
        calls = []
        regs = sorted(((k.split(":", 3), v) for k, v in saved.items() if k.startswith("reg:")), key=lambda x: int(x[0][3]))
        addrs = [int(r[3]) for r, _ in regs]
        if regs and addrs == list(range(addrs[0], addrs[0] + len(addrs))) and len({r[2] for r, _ in regs}) == 1:
            # one run of registers (a Sofar ME's timed program): back in one write, the way it takes them (control._send
            # writes it register by register, the mode last, if the inverter refuses that)
            (_r, field, dev, _a) = regs[0][0]
            calls.append({"domain": "solarman", "service": "write_multiple_registers",
                          "data": {"device": dev, field: addrs[0], "values": [int(v) for _, v in regs]}})
        else:
            for (_r, field, dev, addr), v in regs[1:] + regs[:1]:  # the first register (a mode) last
                calls.append({"domain": "solarman", "service": "write_multiple_registers",
                              "data": {"device": dev, field: int(addr), "values": [int(v)]}})
        # SolaX' lock (#214, #173): unlocked first, never put back to "Locked" - a locked Gen3 ignores every setting
        # after it, and it locks again by itself
        for e in [e for e in saved if e.startswith("select.") and e.endswith("lock_state")]:
            calls.append({"domain": "select", "service": "select_option", "data": {"entity_id": e, "option": "Unlocked - Advanced"}})
        for e, v in saved.items():
            if e.startswith("reg:") or (e.startswith("select.") and e.endswith("lock_state")):
                continue
            if e.startswith("number.") and e.endswith("grid_export_limit"):
                continue  # SolaX Gen3's one-shot export amount (with its "grid export" button): no setting of the owner's (#173)
            d = e.split(".")[0]
            if d == "select":
                calls.append({"domain": "select", "service": "select_option", "data": {"entity_id": e, "option": v}})
            elif d == "number":
                try:
                    n = float(v)
                except ValueError:
                    continue
                calls.append({"domain": "number", "service": "set_value", "data": {"entity_id": e, "value": int(n) if n.is_integer() else n}})
            elif d == "switch" and v in ("on", "off"):
                calls.append({"domain": "switch", "service": f"turn_{v}", "data": {"entity_id": e}})
            elif d == "time":
                calls.append({"domain": "time", "service": "set_value", "data": {"entity_id": e, "time": v}})
        return calls

    def _followed(self) -> set[str]:
        """The power controls "Energy Pilot covers the house" writes all the time (#153): back to the owner's value
        they can't stay - follow mode sets them again at once. Not a setting left behind, so not reported."""
        out: set[str] = set()
        try:
            from . import adapters

            for part in ("battery", *self.ctl.bat_parts()):
                if not self.ctl.follow_on(part):
                    continue
                pat = (adapters.PROFILES.get(self.ctl.profile_key(part) or "") or {}).get("follow_power")
                out |= {e for e in self.ctl._pool(part) if pat and adapters.hit(pat, e)}
        except Exception:  # noqa: BLE001 - only a note left out; never stops the restore
            pass
        return out

    def _offline(self, e: str | None) -> bool:
        return (self.ctl.ha.states.get(e or "") or {}).get("state") in (None, "unavailable", "unknown")

    async def _restore(self) -> None:
        saved = dict(self.state.get("saved") or getattr(self, "_mem", None) or {})
        # An EMMA on the owner's own TOU plan: the test wrote its periods over the owner's (the EMMA keeps one plan), so
        # TOU again would run Energy Pilot's - it charged from the grid at full power, through restarts (#278). Left on
        # maximum self-consumption, and the owner is told to put the own periods back first.
        emma_tou = [e for e, v in saved.items() if re.search(r"emma_ess_control_mode$", e) and re.search(r"time.?of.?use", str(v), re.I)]
        for e in emma_tou:
            saved.pop(e)
        fox_left = await self._fox_restore(saved)
        calls = self._restore_calls(saved)
        result = await self._put_back(calls)
        left = [c["data"]["entity_id"] for c in calls if self.ctl._matches(c) is False]
        left = [e for e in left if e not in self._followed() and not e.endswith("lock_state")]  # the unlock isn't kept
        # What is offline now (the charger's integration gone) goes back by itself once it returns (retry_pending).
        pending = {e: saved[e] for e in left if self._offline(e)}
        regs_left = [{"entity": f"register 0x{int(k.split(':')[3]):04X}", "value": v} for k, v in saved.items()
                     if k.startswith("reg:") and str(result).startswith("failed")]  # said, never silently dropped
        self._mem = {}
        self._save(saved={}, restored={"result": result, "left": [{"entity": e, "value": saved[e]} for e in left] + regs_left + fox_left,
                                       "pending": pending or None, "pending_since": time.time() if pending else None,
                                       "emma_tou": bool(emma_tou) or None})

    async def _put_back(self, calls: list[dict[str, Any]]) -> str:
        """Each setting back on its own, within its control's limits: a value the control won't take (SolaX' 6553.5,
        the register's "not set") no longer keeps the ones after it from going back (#249 reports). The first
        failure is the result."""
        if not calls:
            return "ok"
        if hasattr(self.ctl, "_clamp"):
            try:
                calls[:] = self.ctl._clamp(calls)
            except Exception:  # noqa: BLE001 - as they were
                pass
        result = "ok"
        for c in calls:
            # (the scheduler's switch always: writing its times may have turned it on before Home Assistant shows it)
            r = await self.ctl._send([c], force=True) if str((c.get("data") or {}).get("entity_id")).endswith("_mode_scheduler") \
                else await self.ctl._send([c])
            if r != "ok" and result == "ok":
                result = r
        return result

    async def retry_pending(self) -> None:
        """Settings the test couldn't put back because their device was offline: put back as soon as it's online
        again - once, and not after two days (by then they may have been changed on purpose)."""
        r = self.state.get("restored") or {}
        pending = r.get("pending") or {}
        if not pending or (self._task and not self._task.done()):
            return
        if time.time() - (r.get("pending_since") or 0) > 2 * 86400:
            self._save(restored={**r, "pending": None})
            return
        back = {e: v for e, v in pending.items() if not self._offline(e)}
        if not back:
            return
        calls = self._restore_calls(back)
        result = await self.ctl._send(calls) if calls else "ok"
        wrong = {c["data"]["entity_id"] for c in calls if self.ctl._matches(c) is False and not c["data"]["entity_id"].endswith("lock_state")}
        still = {e: v for e, v in pending.items() if e not in back}
        left = [{"entity": e, "value": v} for e, v in pending.items() if e in still or e in wrong]
        _LOGGER.info("Put back %d setting(s) the test left while offline", len(back) - len(wrong))
        self._save(restored={**r, "result": "ok" if not left else result, "left": left, "pending": still or None})

    async def _watch(self, check: Any, wait_s: int, base: dict[str, Any]) -> tuple[bool | None, dict[str, Any]]:
        """Look every 10 s; right for 30 s in a row and at least a minute after the command = passed.
        A hold that is a floor a little under the level (base "hold_to"): the battery runs on down to it first, so it is
        given the time (HOLD_MAX_S) and HOLD_AFTER_S more there (#460). A charge read as a discharge is said at once:
        the battery may be at the test's level, and stand still, long before the wait is over (#461)."""
        t0, good_since, seen, last = time.time(), None, False, {}
        back_since, limit, hold_to = None, wait_s, base.get("hold_to")
        while time.time() - t0 < limit and not self._stop:
            await asyncio.sleep(SAMPLE_S)
            last = self._own(self.ov.flow())
            if hold_to is not None:
                if (last.get("soc") or 0) > hold_to:
                    limit = max(wait_s, HOLD_MAX_S)
                elif limit > wait_s:
                    limit, hold_to = max(wait_s, time.time() - t0 + HOLD_AFTER_S), None
            if base.get("charging"):
                back_since = (back_since or time.time()) if _charges_backwards(last) else None
                if back_since and time.time() - back_since >= STEADY_S and time.time() - t0 >= MIN_S:
                    return False, last
            ok = check(last, base)
            if ok is None:
                good_since = None
                continue
            seen = True
            good_since = (good_since or time.time()) if ok else None
            if good_since and time.time() - good_since >= STEADY_S and time.time() - t0 >= MIN_S:
                self._react_s = good_since - (getattr(self, "_sent_t", None) or t0)  # from the command to the power right (react.py)
                return True, last
        return (False if seen else None), last

    def _own(self, f: dict[str, Any]) -> dict[str, Any]:
        """With more batteries, battery 1's own power and level: only it is tested - the others go on as they were and
        must not be read as its reaction (#152: a second Marstek kept discharging, "hold" read as failed)."""
        packs = (f or {}).get("batteries") or []
        if len(packs) < 2 or packs[0].get("power") is None:
            return f
        return {**f, "battery": packs[0]["power"], "soc": packs[0].get("soc", f.get("soc"))}

    def _seen_react(self, part: str, secs: float) -> None:
        eng = getattr(self.ctl, "engine", None)
        if eng is not None and getattr(eng, "learning", None) is not None:
            kind = (getattr(self.ctl, "platforms", None) or {}).get("car") if part.startswith("car") else self.ctl.profile_key("battery")
            react.seen(eng.learning.state, "car" if part.startswith("car") else part, secs, kind)

    async def _wake(self, part: str, intent: str) -> None:
        """An inverter that was asleep (a Kostal at night) first starts up and checks the grid - several minutes. The
        clock starts once its profile's "ready" sensor says it is running, or when it gave up waiting."""
        if part != "battery" or intent not in ("charge", "export") or not hasattr(self.ctl, "ready"):
            return
        t0 = time.time()
        while self.ctl.ready(part) is False and time.time() - t0 < READY_WAIT_S and not self._stop:
            self._save(step={"part": part, "step": intent, "since": t0, "waiting": "inverter_start"})
            await asyncio.sleep(SAMPLE_S)

    def _errored(self, sent: Any) -> bool:
        return str(sent).startswith("failed") and not re.search(r"time(d)?[ _-]?out", str(getattr(self.ctl, "last_send_error", None) or ""), re.I)

    async def _step(self, part: str, intent: str, calls: list[dict[str, Any]], check: Any, wait_s: int,
                    base: dict[str, Any]) -> None:
        self._save(step={"part": part, "step": intent, "since": time.time()})
        if not calls:  # nothing to send: the profile's controls weren't found - not "no reaction" from the inverter
            # for the developer: which integration the controls came from and how many there were (no names)
            plat = (getattr(self.ctl, "platforms", None) or {}).get(part) or "?"
            n = len((getattr(self.ctl, "entities", None) or {}).get(part) or [])
            # for the user: which controls are missing, in words - the test said only "no controls" (#219)
            try:
                hlp = self.ctl.missing_help(part) if part == "battery" and hasattr(self.ctl, "missing_help") else None
            except Exception:  # noqa: BLE001
                hlp = None
            hlp = hlp or {}
            # a cloud integration that only reads (Deye Cloud) or a better-fitting profile, said plainly (#232)
            self._result(part, intent, "failed", why="read_only" if hlp.get("read_only") else "no_controls", offline=f"{plat}:{n}"[:50],
                         missing=[] if hlp.get("read_only") else list(hlp.get("missing") or [])[:6],
                         **({"better": hlp["better"]} if hlp.get("better") else {}))
            return
        if hasattr(self.ctl, "wait_back"):  # one just gone for a moment (Sigenergy's Remote EMS, #239): back first
            await self.ctl.wait_back(calls)
        # Offline before anything was sent: only then is "offline" the reason - a control that drops away after a
        # write that went through (a charger's switch only there while it charges) keeps the real reason.
        before = {c["data"]["entity_id"] for c in calls if isinstance((c.get("data") or {}).get("entity_id"), str)
                  and self._offline(c["data"]["entity_id"])}
        self._sent_t = time.time()
        sent = await self.ctl._send(calls, force=True)
        split = {"writes": "one_by_one"} if getattr(self.ctl, "last_split", False) is True else {}
        # A register write the inverter refused: failed, whatever the battery happens to be doing (a hold "passed" on a
        # battery that was resting anyway - #79)
        reg_refused = str(sent).startswith("failed: solarman.") or (
            sent == "not_confirmed" and all(c.get("domain") == "solarman" for c in calls))  # read back twice: not taken
        # Any other command that errored: never "works", whatever the battery does by itself - a Growatt WIT that got no
        # command at all passed hold and charge on the sun (#456). (One with no answer in time may still have worked.)
        errored = self._errored(sent)
        if reg_refused or errored:
            ok, f = False, self.ov.flow() or {}
        else:
            await self._wake(part, intent)
            ok, f = await self._watch(check, wait_s, base)
        if ok:
            secs = round(getattr(self, "_react_s", 0) or 0)
            self._seen_react(part, secs)
            self._result(part, intent, "ok", secs=secs, **split)
            return
        if self._stop:
            return
        # Still above the floor the hold set: it may run down to there, and nothing can be told - no fault, and no other
        # mode is tried (that is how a Fox's hold became "Force Charge", #459)
        if part == "battery" and intent == "hold" and not reg_refused and not errored and base.get("hold_to") is not None \
                and f and (f.get("soc") or 0) > base["hold_to"]:
            self._result(part, intent, "skipped", why="hold_level", seen={k: f.get(k) for k in ("battery", "grid", "soc")})
            return
        # The battery did the opposite of what was asked, at about the asked power: its sensor counts the other way
        # (Marstek's "+ discharging", #110) - turned round, and the step watched again; kept only if it then passes.
        bw = (f or {}).get("battery") or 0
        if part == "battery" and intent in ("charge", "export") and not reg_refused and not errored and f \
                and (bw <= -300 if intent == "charge" else bw >= 300) \
                and not (hasattr(self.ov, "battery_pair") and self.ov.battery_pair()):
            # also a direction set by hand: kept turned only when the step then passes - a Growatt MIN charged 1317 W
            # while read as -1319 W with "reversed" chosen, every test failed on it (#441)
            was = self.ov.settings.get("battery_sign")
            self.ov.save({"battery_sign": -self.ov.battery_sign()})
            ok, f = await self._watch(check, wait_s, base)
            if ok:
                self._result(part, intent, "fixed", entity=self.ov.role("battery_power"), option_from="+", option_to="-")
                return
            self.ov.save({"battery_sign": was})
            if self._stop:
                return
        # The battery already discharged but nothing was sold: the control worked, selling is limited in the inverter
        # (zero export). Said at once - other modes would only take 5 more minutes each and tell no more (#287).
        if part == "battery" and intent == "export" and not reg_refused and not errored and ok is False and _discharged_only(f):
            self._result(part, intent, "skipped", why="export_limited", seen={k: f.get(k) for k in ("battery", "grid")})
            return
        # Not right: try the control's other options, one at a time.
        # A profile that knows its one working recipe (SolPlanet's selling: Custom mode and a discharge slot) isn't
        # tried in other modes: they never sell, one of them charges, and each takes 5 minutes (#289)
        fixed = intent in ((_adapters().PROFILES.get(self.ctl.profile_key(part) or "") or {}).get("no_alternatives") or ())
        for c, opt in ([] if reg_refused or fixed else self._alternatives(calls, intent)):
            if self._stop:
                return
            self._save(step={"part": part, "step": intent, "since": time.time(), "trying": {"entity": c["data"]["entity_id"], "option": opt}})
            tried = [x if x is not c else {**c, "data": {**c["data"], "option": opt}} for x in calls]
            if self._errored(await self.ctl._send(tried, force=True)):
                continue
            ok, f = await self._watch(check, wait_s, base)
            if ok:
                e = c["data"]["entity_id"]
                fx = dict(self.ov.settings.get("profile_fixes") or {})
                fx.setdefault(part, {}).setdefault(intent, {})[e] = {"from": c["data"]["option"], "to": opt}
                self.ov.save({"profile_fixes": fx})
                self._result(part, intent, "fixed", entity=e, option_from=c["data"]["option"], option_to=opt)
                return
        # Sent, but the value wasn't seen back ("not_confirmed": a slow cloud, a control that shows something else) is
        # not a refusal - judged by what the power did, like a confirmed write.
        refused = sent != "ok" and sent != "not_confirmed"
        why = "rejected" if refused else ("no_reaction" if ok is False else "no_data")
        gone = [c["data"]["entity_id"] for c in calls if isinstance(c["data"].get("entity_id"), str) and self._offline(c["data"]["entity_id"])
                and (refused or c["data"]["entity_id"] in before)]
        offline_kind = None
        if gone:
            why = "offline"  # the device's integration went away in Home Assistant (e.g. evcc unreachable), not a refusal
            # which kind of control (for the developer): its domain and the integration's own key - never the user's name
            reg = (getattr(self.ctl, "_ent_reg", None) or {}).get(gone[0]) or {}
            offline_kind = f"{gone[0].split('.')[0]}:{reg.get('translation_key') or '?'}"
        err = getattr(self.ctl, "last_send_error", None) if refused else None
        from .checks import ALPHA_PERIOD
        if err and ALPHA_PERIOD.search(err):
            why = "alpha_period"  # AlphaESS changes only a period that exists: one has to be made in its app first
        from .checks import victron_limit
        if intent == "normal" and part == "battery" and why == "no_reaction" and self.ctl.profile_key("battery") != "victron_ha" and victron_limit(self.ctl.ha.states if hasattr(self.ctl, "ha") else {}):
            why = "victron_limit"  # the battery may not discharge: Victron's own persistent limit is 0
        if intent == "normal" and part == "battery" and why == "no_reaction" and f and _meterless(self.ctl, f):
            why = "meterless"  # stood still while the house bought: maybe no meter of its own - asked, not claimed
        if part == "battery" and why == "no_reaction" and hasattr(self.ov, "role") and power_still(
                getattr(getattr(self.ctl, "ha", None), "states", None) or {}, self.ov.role("battery_power"),
                float((getattr(self, "state", None) or {}).get("started") or 0)):
            why = "power_still"  # the battery's power sensor hasn't moved since the test began: a limit, not a meter (#322)
        if part == "battery" and why == "no_reaction" and self.ctl.profile_key("battery") == "foxess_modbus":
            if intent == "charge" and re.search(r"H3-Pro|P3-Pro|H3-.*Smart|P3-[\d.]+-SH", str(getattr(self.ctl, "model", "") or ""), re.I):
                # FoxESS H3 Pro / H3 Smart: the integration drops a force charge - it reads 0 W charge headroom in
                # Back-up and falls back to it, day or night (foxess_modbus #1244/#1255, fixed in its PR #1286, not
                # released yet) - not Energy Pilot's profile (#52, #208)
                why = "fox_bug"
            elif intent == "export" and (f.get("pv") or 0) >= 700:
                # Fox's force discharge sets the inverter's output, not the battery's: with that much sun the sun gives
                # it and the battery rests - nothing to tell by in daylight. Not a fault: tried again another time.
                self._result(part, intent, "skipped", why="sun_covers")
                return
        # A battery at its very bottom that took no charge: a Sungrow SH-RT in its low-SoC standby (its level is scaled
        # between its own min and max, so 0 % is the floor) ignores a forced charge - nothing to tell by then (#177)
        standby = (_adapters().PROFILES.get(self.ctl.profile_key("battery") or "") or {}).get("standby_soc") if part == "battery" else None
        if standby is not None and intent == "charge" and why == "no_reaction" and f and f.get("soc") is not None \
                and float(f["soc"]) <= standby:
            self._result(part, intent, "skipped", why="empty", seen={"soc": f.get("soc")})
            return
        # (Or the grid at about zero with a house using power and no sun to speak of: only the battery can be covering
        # it - Solis shows its battery power with the wrong sign while forced to discharge, #127.)
        if part == "battery" and intent == "export" and why == "no_reaction" and _discharged_only(f):
            # The battery discharged but nothing was sold: an export limit in the inverter (zero export) or a house
            # using it all - the control worked, selling is just limited here (#61). Not a fault.
            self._result(part, intent, "skipped", why="export_limited", seen={k: f.get(k) for k in ("battery", "grid") if f})
            return
        if part == "battery" and intent == "charge" and why == "no_reaction" and _charge_unseen(f):
            why = "charge_unseen"  # the grid gave more than the house used, the battery read 0: a sensor of one direction (#325)
        from .control import predbat_steers
        if part == "battery" and why in ("no_reaction", "rejected") and predbat_steers(getattr(getattr(self.ctl, "ha", None), "states", None) or {}):
            why = "predbat"  # Predbat steers the battery too and writes its own mode back (#212)
        if part == "car" and why == "no_reaction":
            soc = self._car_soc()
            if soc is not None and soc >= CAR_FULL_AFTER:
                # A full car (or one at its own charge limit) doesn't take power - the charger did nothing wrong (most
                # of the shared "start: no reaction")
                self._result(part, intent, "skipped", why="car_full", seen={"soc": soc})
                return
            s0, s1 = base.get("sess0"), self._session_kwh()
            if intent == "start" and s0 is not None and s1 is not None and s1 - s0 >= 0.05:
                # The session's energy went up: the car did charge, briefly (a nearly full car that stops again), and a
                # cloud's power reading missed it (#160) - the charger did what it was told
                self._result(part, intent, "ok", seen={"session_kwh": round(s1 - s0, 2)})
                return
            why = "car_no_reaction"  # (said about the charger and the car, not "the battery")
            if _supplier_runs_car(getattr(getattr(self.ctl, "ha", None), "states", None) or {}):
                why = "supplier_car"  # Octopus Intelligent's smart charge runs the charger through its own cloud (report 397)
        if part == "battery" and why == "no_reaction" and not err and (left := self._left_out(intent)):
            why, err = "rejected", left  # the step's action was left out (refused before, or not in this Home Assistant)
        if why == "rejected" and err and not offline_kind:
            offline_kind = error_kind(err)  # for the developer: what kind of refusal (no names)
        rejected = [{"entity": c["data"].get("entity_id"), "value": c["data"].get("option", c["data"].get("value"))}
                    for c in calls if self.ctl._matches(c) is False]
        # for the developer (no names): how the write went, how many controls were sent and how many didn't stick -
        # tells "the inverter ignored it" from "a value didn't take" in the shared results (Solarman, cars)
        self._result(part, intent, "failed", why=why, rejected=rejected, error=err,
                     seen={k: f.get(k) for k in ("battery", "grid", "ev") if f}, **({"offline": offline_kind} if offline_kind else {}), **split,
                     sent=str(sent)[:20], ncalls=len(calls), nmiss=len(rejected))

    def _left_out(self, intent: str) -> str | None:
        """Why the battery step's action wasn't sent: refused before as never working here (a password login to
        growatt_server, #429), or missing from this Home Assistant. None when nothing of it was left out."""
        p = _adapters().PROFILES.get(self.ctl.profile_key("battery") or "") or {}
        pats = [s[0] for s in p.get(intent) or [] if len(s) > 1 and s[1] == "service" and s[0] in (p.get("may_refuse") or [])]
        refused = set((getattr(self.ov, "settings", None) or {}).get("refused_steps") or [])
        svc = getattr(self.ctl, "services", None)
        for pt in pats:
            if pt in refused:
                return (getattr(self.ctl, "refused_why", None) or {}).get(pt) or f"{pt}: refused before - left out"
            if svc is not None and pt not in svc:
                return f"{pt}: action not found in Home Assistant"
        return None

    def _alternatives(self, calls: list[dict[str, Any]], intent: str = "") -> list[tuple[dict[str, Any], str]]:
        """Other safe options for the selects in a step, the most alike first; at most a handful in all. Never the
        other way: hold or normal isn't "fixed" into Force Discharge because the battery happened to look right (#84)."""
        from .control import safe_shared_fix

        out = []
        if getattr(self.ctl, "behind_emma", lambda: None)():
            return []  # behind a Huawei EMMA nothing else is tried: its modes hand the battery to other systems (#278)
        for c in calls:
            if c.get("service") != "select_option":
                continue
            e, want = c["data"]["entity_id"], str(c["data"].get("option"))
            opts = ((self.ctl.ha.states.get(e) or {}).get("attributes") or {}).get("options") or []
            words = set(re.findall(r"[a-z]{3,}", want.lower()))
            # (safe_shared_fix: never a day of the week - Deye's "Week" -> "Week -Wednesday" was noise that passed, #179)
            cands = [o for o in opts if str(o) != want and not UNSAFE.search(str(o)) and safe_shared_fix(intent, want, str(o))]
            cands.sort(key=lambda o: -len(words & set(re.findall(r"[a-z]{3,}", str(o).lower()))))
            out += [(c, str(o)) for o in cands]
        return out[:MAX_TRIES]

    def _own_limits_ctx(self) -> dict[str, Any]:
        """The inverter's own charge/discharge limits as they stood just before the test (its snapshot): "back to
        normal" writes those, never the plan's guess (#263/#265: a Sungrow at 10600 W was set to 3000). Noted for the
        plan too."""
        snap = getattr(self, "_mem", None) or self.state.get("saved") or {}
        out: dict[str, Any] = {}
        try:
            limits = self.ctl._limit_numbers("battery")
        except Exception:  # noqa: BLE001 - a controller without them
            return out
        seen = {}
        for e, kind, kw in limits:
            try:
                v = float(snap.get(e))
            except (TypeError, ValueError):
                continue
            if (v if kw else v / 1000) < 0.3:
                continue  # a hold's tiny limit left from before isn't the battery's power
            seen[e] = v
            unit = "kw" if kw else "w"
            out[f"max_{'charge' if kind == 'charge' else 'power'}_{unit}"] = round(v, 2) if kw else round(v)
        if seen:
            try:
                self.ctl.note_own_limits_from(seen)
            except Exception:  # noqa: BLE001 - only a note
                pass
        return out

    def _no_plan_ctx(self) -> dict[str, Any]:
        """What the commands need besides the plan: the inverter's device (an action without it fails: "Device not
        found", #456) and the battery's real power - 1 kW is a few percent of it, not 100 %. The plan's own, when
        there is one, go over these."""
        out: dict[str, Any] = {"device_id": getattr(self.ctl, "service_device", None) or getattr(self.ctl, "battery_device", None) or "",
                               "serial": getattr(self.ctl, "battery_serial", "") or ""}
        try:
            b = self.ctl.engine.settings()
            out.update(max_charge_w=round(b.max_charge_kw * 1000), max_charge_kw=round(b.max_charge_kw, 2),
                       max_power_w=round(b.max_discharge_kw * 1000), max_power_kw=round(b.max_discharge_kw, 2), min_soc=round(b.min_soc))
        except Exception:  # noqa: BLE001 - not known yet: the defaults
            pass
        return out

    async def _battery(self) -> None:
        f = self.ov.flow()
        soc = f.get("soc")
        try:
            want = self.ctl.intents().get("battery") or {"ctx": {}}
        except Exception:  # noqa: BLE001 - no plan yet: the test still runs
            want = {"ctx": {}}
        # the time windows from now, never the plan's: its hour may have started long ago, and a SolPlanet slot from
        # 11:30 is over at 14:22 - the inverter then did nothing (#289)
        from datetime import datetime

        ctx = {**_ctx_defaults(), **self._no_plan_ctx(), **want["ctx"], **_adapters().alpha_windows(datetime.now())}
        ctx = _limit(ctx, soc)
        ctx.update(self._own_limits_ctx())
        from .control import out_w
        ctx["out_w"] = out_w(f.get("house"), ctx.get("power_w"))  # the house plus the test's sale (SolPlanet, #287)
        steps = self.ctl.profile_steps("battery") or {}
        key = self.ctl.profile_key("battery") or ""
        slow = key in SLOW or bool(getattr(self.ctl, "behind_emma", lambda: None)())  # (the EMMA's 3-minute charge must run out)
        wait_s = react.wait(WAIT_S["cloud" if key in CLOUD else "slow" if slow else "local"], self.ov.settings, react.key("battery", key))
        plan = ["hold", "charge"]
        if steps.get("export"):
            plan.append("export")
        plan.append("normal")
        base = {"battery": f.get("battery"), "grid": f.get("grid"), "min_soc": ctx.get("min_soc")}
        for intent in plan:
            if self._stop:
                return
            if intent == "charge" and (self.ctl.no_grid_charge() if hasattr(self.ctl, "no_grid_charge") else _adapters().PROFILES.get(key, {}).get("grid_charge") is False):
                bp = key == "goodwe" and not (_adapters().PROFILES.get(key, {}).get("grid_charge") is False)
                self._result("battery", intent, "skipped", why="goodwe_bp" if bp else "no_grid_charge")  # it can't charge from the grid
                continue
            emma = self.ctl.behind_emma() if hasattr(self.ctl, "behind_emma") else None
            if intent == "hold" and emma and self.ov.settings.get("emma_force"):
                self._result("battery", intent, "skipped", why="emma")  # a timed charge only: the EMMA's own self-consumption
                continue
            if intent == "charge" and emma and not self.ctl.emma_mode_ok():
                self._result("battery", intent, "skipped", why="emma_mode")  # only tested in maximum self-consumption
                continue
            # near full a battery tapers to a trickle (and a cold one takes little): no telling by its power then
            if intent == "charge" and soc is not None and soc >= 92:
                self._result("battery", intent, "skipped", why="full")
                continue
            # an inverter whose cut-off goes no higher (Luxpower: 90 %) can't be held above it - no telling then (#172)
            top = _adapters().PROFILES.get(key, {}).get("hold_max")
            if intent == "hold" and top and soc is not None and soc > top:
                self._result("battery", intent, "skipped", why="full")
                continue
            if intent == "export" and not self.ov.settings.get("battery_export"):
                self._result("battery", intent, "skipped", why="export_off")  # said, not left out without a word (#277)
                continue
            if intent == "export":
                # the house as it is now, minutes after the start (SolPlanet's whole output: house + sale) - at the start
                # it used 430 W, when selling began 2.6 kW, and 1500 W didn't even cover the house (#283)
                from .control import out_w
                ctx["out_w"] = out_w((self.ov.flow() or {}).get("house"), ctx.get("power_w"))
                ctx.update(_adapters().alpha_windows(datetime.now()))  # and the selling slot from now
            min_soc = float(ctx.get("min_soc") if ctx.get("min_soc") is not None else 10)
            if intent == "export" and soc is not None and soc <= min_soc + 5:
                self._result("battery", intent, "skipped", why="empty")
                continue
            c = dict(ctx)
            if intent == "export":
                c["target"] = c["_export_target"]
            elif intent == "hold" and soc is not None:
                c["target"] = round(soc)
            calls = self.ctl.calls("battery", {"intent": intent, "ctx": c})
            if intent == "export" and hasattr(self.ctl, "_restore"):
                # The owner's own selling settings (Deye's "Limit control mode") are remembered before the sale changes
                # them - as the controller does - so the normal step can put them back; it sold on at 1.2 kW (#327)
                try:
                    self.ctl._restore("battery", "export")
                except Exception:  # noqa: BLE001
                    pass
            if intent != "export" and hasattr(self.ctl, "_restore"):
                # After selling: the grid setpoint the sale set below 0 back to 0 (Victron sells on as told) - as the
                # controller does; it read "no reaction" for normal (#87). The owner's own value is put back at the end.
                try:
                    calls = calls + self.ctl._restore("battery", intent)
                except Exception:  # noqa: BLE001
                    pass
            b2 = dict(base)
            if intent == "hold" and "{soc_hold}" in str(steps.get("hold")) and soc is not None and soc > c["soc_hold"]:
                b2["hold_to"] = c["soc_hold"]
            if intent == "charge" and not (hasattr(self.ov, "battery_pair") and self.ov.battery_pair()):
                b2["charging"] = True
            await self._step("battery", intent, calls, lambda fl, b, i=intent: _expect(i, fl, b), wait_s, b2)

    def _car_soc(self) -> float | None:
        """The car's own level (%), when Home Assistant knows it."""
        try:
            v = self.ov._ev_soc().get("soc")
            return float(v) if v is not None else None
        except Exception:  # noqa: BLE001 - no car level: tested as before
            return None

    def _session_kwh(self) -> float | None:
        """The charger's energy this session (kWh), when it has a sensor for it."""
        try:
            e = self.ov.role("ev_session")
            st = (self.ctl.ha.states or {}).get(e) if e else None
            if not st:
                return None
            v = float(st.get("state"))
            return v / 1000 if str((st.get("attributes") or {}).get("unit_of_measurement", "")).lower() == "wh" else v
        except Exception:  # noqa: BLE001 - unknown or unavailable: not used
            return None

    async def _car(self) -> None:
        base: dict[str, Any] = {}
        base["sess0"] = self._session_kwh()
        top = 16
        # Not plugged in: there is nothing to start - it counted as "no reaction" (or "offline": Zaptec's switch is only
        # there while a car waits), and made the chargers look broken in the shared results.
        if self.ov.flow().get("plug") is False:
            for step in ("start", "low", "stop"):
                self._result("car", step, "skipped", why="not_plugged")
            return
        if getattr(self.ctl, "car_timer", None):
            # Charged through its own timer (cartimer.py): no start or stop to try - turning its timer off would start it
            for step in ("start", "low", "stop"):
                self._result("car", step, "skipped", why="car_timer")
            return
        if self._charger_locked():
            for step in ("start", "low", "stop"):
                self._result("car", step, "skipped", why="charger_locked")  # its switch is gone while locked (Wallbox)
            return
        soc = self._car_soc()
        if soc is not None and soc >= CAR_FULL:
            for step in ("start", "low", "stop"):
                self._result("car", step, "skipped", why="car_full", seen={"soc": soc})
            return
        f0 = self.ov.flow()
        base["used0"] = _used(f0) if (f0.get("ev") or 0) < 200 else None  # before the start, the car not charging
        eng = getattr(self.ov, "engine", None)
        try:
            base["kw"] = float(eng.charger_kw() if eng is not None and hasattr(eng, "charger_kw") else self.ov.settings.get("charger_kw") or 0)
        except (TypeError, ValueError):
            base["kw"] = 0
        # only a car measured through its maker's cloud is judged by the meters too - a charger on the wall measures itself
        base["cloud"] = getattr(self.ov, "ev_cloud", lambda: None)() is not None
        if not base["cloud"] and f0.get("ev") is None and f0.get("grid") is not None and base["used0"] is not None \
                and not getattr(self.ov, "role", lambda _r: None)("ev_power"):
            # No power sensor for the car at all (#313: an OCPP charger, its power sensor not chosen - the car took
            # 7.5 kW, the home battery covered it, and the start read as "no reaction"): the meters tell, as for a
            # charger 2 without one (#308)
            base["cloud"] = True
            base["kw"] = base["kw"] or 3.7
        onoff =bool(getattr(self.ctl, "onoff", lambda _p: False)("car"))
        low = max(6, int(getattr(self.ctl, "min_amps", lambda _p: None)("car") or 6))
        car_plat = (getattr(self.ctl, "platforms", None) or {}).get("car")
        # Wallbox's cloud is read every 90 s per Wallbox set up: two of them and the whole usual wait is one reading
        # (Wallbox, and chargers read from a cloud once a minute - NexBlue, #277: started, turned down and stopped,
        # but the power came too late for the test)
        # A switch chosen by hand has no charger profile (platform None): its own integration tells a slow one (#277:
        # NexBlue's switch picked under Control got the short wait)
        sw = (getattr(self.ctl, "chosen", None) or {}).get("car")
        sw_plat = ((getattr(self.ctl, "_ent_reg", None) or {}).get(sw or "") or {}).get("platform")
        slow_car = car_plat in SLOW_CHARGERS or sw_plat in SLOW_CHARGERS
        car_wait = react.wait(WAIT_S["car"] * (2 if slow_car else 1), self.ov.settings, react.key("car", car_plat))
        for step, intent, amps in (("start", "charge", top), ("low", "charge", low), ("stop", "stop", top)):
            if self._stop:
                return
            if step == "low" and onoff:
                continue
            if step == "low" and int((adapters.CHARGER_SERVICES.get(car_plat or "") or {}).get("current_every_s") or 0) >= 600:
                # Zaptec: the current may change only once every 15 minutes - start and stop are tested, not a lower
                # current a minute after the start (#165)
                self._result("car", "low", "skipped", why="slow_current")
                continue
            if step == "low" and base.get("est"):
                self._result("car", "low", "skipped", why="cloud_car")  # slower charging can't be seen on the meters for sure
                continue
            calls = self.ctl.calls("car", {"intent": intent, "ctx": {"current": amps}})
            await self._step("car", step, calls, lambda fl, b, s=step: _expect_car(s, {**fl, "ev_gone": self._ev_gone()}, b), car_wait, base)
            if step == "low" and (self.state.get("results") or [{}])[-1].get("result") == "failed" \
                    and (self.ov.flow().get("ev") or 0) < 200 and amps < 10 \
                    and not any(getattr(self.ctl, "_cur_waits", lambda _c: False)(c) for c in calls):
                # The charging stopped at this current (some cars stop at 6 A, and the charger then won't start again
                # until plugged in anew): it is never asked for less again, and tried once one amp higher
                self.ov.save({"car_min_a": {**(self.ov.settings.get("car_min_a") or {}), "car": amps + 1}})
                _LOGGER.info("The car stopped charging at %d A - %d A is the least from now on", amps, amps + 1)
                await self._step("car", "start", self.ctl.calls("car", {"intent": "charge", "ctx": {"current": top}}),
                                 lambda fl, b: _expect_car("start", fl, b), car_wait, base)
                # (the start again replaces the first start's line; the low step's new result replaces the failed one)
                calls = self.ctl.calls("car", {"intent": "charge", "ctx": {"current": amps + 1}})
                await self._step("car", "low", calls, lambda fl, b: _expect_car("low", fl, b), car_wait, base)
            if step == "start" and onoff:
                # Full power or nothing: there is no slower charging to test (it failed as "no reaction")
                self._result("car", "low", "skipped", why="onoff")
            if step == "start":
                base["ev_high"] = self.ov.flow().get("ev")
                if base.get("est") and (base["ev_high"] or 0) < 1000:
                    base["ev_high"] = base["kw"] * 1000  # seen on the meters, not the car's own sensor (#107)
                if not base["ev_high"] or base["ev_high"] < 1000:
                    self._result("car", "low", "skipped", why="not_charging")
                    self._result("car", "stop", "skipped", why="not_charging")
                    return

    def _ev_gone(self) -> bool:
        """The charger's own power sensor is unavailable (its power cut by a relay, #308)."""
        try:
            e = self.ov.roles().get("ev_power")
            st = (self.ov.ha.states.get(e or "") or {}).get("state")
        except Exception:  # noqa: BLE001 - a test double without roles or states
            return False
        return str(st).lower() in ("unavailable", "unknown")

    async def _car_more(self, i: int, part: str) -> None:
        """An extra charger (car2 …): start, a lower current and stop, like the first - judged by its own power."""
        def power(fl: dict[str, Any] | None) -> float | None:
            cars = (fl or {}).get("cars") or []
            return cars[i].get("power") if i < len(cars) else None

        cars0 = (self.ov.flow() or {}).get("cars") or []
        if not (i < len(cars0) and cars0[i].get("plug")):
            for step in ("start", "low", "stop"):
                self._result(part, step, "skipped", why="not_plugged")
            return
        plat = (getattr(self.ctl, "platforms", None) or {}).get(part)
        onoff = bool(getattr(self.ctl, "onoff", lambda _p: False)(part))
        low = max(6, int(getattr(self.ctl, "min_amps", lambda _p: None)(part) or 6))
        wait = react.wait(WAIT_S["car"] * (2 if plat in SLOW_CHARGERS else 1), self.ov.settings, react.key("car", plat))
        base: dict[str, Any] = {}
        from .chargers import extras
        cfg = (extras(self.ov.settings) if isinstance(getattr(self.ov, "settings", None), dict) else [])
        cfg = cfg[i] if i < len(cfg) else {}
        fl0 = self.ov.flow() or {}
        if not cfg.get("power") and fl0.get("grid") is not None:
            # No power sensor on this charger (#308: a Leaf behind a plain relay): the jump on the grid meter tells,
            # as for a car measured only by its maker's cloud
            base.update(cloud=True, kw=float(cfg.get("charger_kw") or 3.7), used0=_used(fl0))
        meters = lambda fl: {k: (fl or {}).get(k) for k in ("grid", "pv", "battery", "grid_measured")} if base.get("cloud") else {}
        for step, intent, amps in (("start", "charge", 16), ("low", "charge", low), ("stop", "stop", 16)):
            if self._stop:
                return
            if step == "low" and (onoff or base.get("est")):
                self._result(part, "low", "skipped", why="onoff" if onoff else "cloud_car")
                continue
            calls = self.ctl.calls(part, {"intent": intent, "ctx": {"current": amps}})
            await self._step(part, step, calls, lambda fl, b, s=step: _expect_car(s, {"ev": power(fl), **meters(fl)}, b), wait, base)
            if step == "start":
                base["ev_high"] = power(self.ov.flow())
                if base.get("est") and (base["ev_high"] or 0) < 1000:
                    base["ev_high"] = base["kw"] * 1000  # seen on the meters
                if not base["ev_high"] or base["ev_high"] < 1000:
                    self._result(part, "low", "skipped", why="not_charging")
                    self._result(part, "stop", "skipped", why="not_charging")
                    return

    def _charger_locked(self) -> bool:
        """The charger's own lock is on (Wallbox): it takes no start - and Energy Pilot never unlocks it."""
        reg = getattr(self.ctl, "_ent_reg", None) or {}
        devs = {(reg.get(e) or {}).get("device_id") for e in (getattr(self.ctl, "entities", None) or {}).get("car", [])} - {None}
        states = getattr(getattr(self.ctl, "ha", None), "states", None) or {}
        from .detect import CAR_PLATFORMS, CHARGERS

        def charger_lock(eid: str, r: dict) -> bool:
            # The charger's own lock (Wallbox's "Locked/unlocked") - never the car's doors on the same device (a Polestar
            # whose "charging" switch is the car's: its door lock read as a locked charger, #274)
            plat = r.get("platform")
            return plat not in CAR_PLATFORMS and (plat in CHARGERS or bool(re.search(r"charg|lader|wallbox|evse", eid)))

        return any(eid.startswith("lock.") and r.get("device_id") in devs and (states.get(eid) or {}).get("state") == "locked"
                   and charger_lock(eid, r) for eid, r in reg.items())

    # ---------- the report ----------
    def report_url(self) -> str | None:
        s = self.state
        res = s.get("results") or []
        if not res:
            return None
        import os
        prof = self.ctl.profile_key("battery")
        lines = [f"**Energy Pilot** {os.environ.get('BUILD_VERSION', 'dev')} · profile `{prof}` · model `{getattr(self.ctl, 'model', None)}`",
                 f"Battery integration `{self.ctl.platforms.get('battery')}` · charger `{self.ctl.platforms.get('car')}`", "",
                 "| Part | Step | Result | Details |", "|---|---|---|---|"]
        mark = {"ok": "✅", "fixed": "🔧", "failed": "❌", "skipped": "⏭️"}
        for r in res:
            det = ""
            if r["result"] == "fixed":
                det = f"`{r.get('entity')}`: `{r.get('option_from')}` → `{r.get('option_to')}`"
            elif r["result"] == "failed":
                bad = ", ".join("`%s`=%s" % (x["entity"], x["value"]) for x in r.get("rejected") or [])
                det = f"{r.get('why')} {bad} seen {r.get('seen')}"
            elif r["result"] == "skipped":
                det = str(r.get("why"))
            lines.append(f"| {r['part']} | {r['step']} | {mark.get(r['result'], r['result'])} | {det} |")
        left = (s.get("restored") or {}).get("left") or []
        if left:
            lines += ["", "Not put back: " + ", ".join("`%s`=%s" % (x["entity"], x["value"]) for x in left)]
        body = "\n".join(lines)[:6000]
        title = f"Test result: {prof or 'battery'}"
        return f"{REPO}?title={quote(title)}&labels=test-result&body={quote(body)}"


def _discharged_only(f: dict[str, Any] | None) -> bool:
    """The battery gave power (or the grid sat at about zero under a house with no real sun: only the battery can be
    covering it, Solis #127) - but nothing went out to the grid."""
    if not f:
        return False
    covers = f.get("grid") is not None and (f.get("house") or 0) >= 300 \
        and abs(f["grid"]) <= 150 and (f.get("pv") or 0) < (f.get("house") or 0) / 2
    return (f.get("battery") or 0) <= -300 or covers


def _charge_unseen(f: dict[str, Any] | None) -> bool:
    """Asked to charge, the battery's power read about 0 - but the grid gave clearly more than the house and the
    sun's lack explain: something took it, and with no car charging, that is the battery. Its sensor shows only one
    direction (a Fronius "Entladeleistung", 0 while it charges, #325)."""
    if not f or f.get("grid") is None or abs(f.get("battery") or 0) >= 100 or (f.get("ev") or 0) > 100:
        return False
    return f["grid"] - (f.get("house") or 0) + (f.get("pv") or 0) >= 400


def power_still(states: dict[str, Any], entity: str | None, since: float) -> bool:
    """The chosen battery power hasn't changed since `since` (seconds) while it shows something other than 0: no
    battery's real power stands exactly still - it is a limit or a reference (a Fronius "Referenz für
    Batterieleistungsbegrenzung", 10240 W for ever, #322)."""
    from datetime import datetime

    s = (states or {}).get(entity or "") or {}
    try:
        if abs(float(s.get("state"))) < 1:
            return False  # an idle battery reads 0 for hours
        changed = datetime.fromisoformat(str(s.get("last_changed"))).timestamp()
    except (TypeError, ValueError):
        return False
    return bool(since) and changed < since


def _supplier_runs_car(states: dict[str, Any]) -> bool:
    """The energy supplier's smart charging is on (Octopus Intelligent's "smart charge" switch): its cloud runs the
    charger (a Hypervolt, an Ohme...) and overrides what Energy Pilot sets - a start that didn't take is that, not the
    charger or the car."""
    return any(e.startswith("switch.") and e.endswith("intelligent_smart_charge") and (st or {}).get("state") == "on"
               for e, st in states.items())


def _meterless(ctl: Any, f: dict[str, Any]) -> bool:
    """A battery that can follow the house itself (follow.py) stood at about 0 W on "normal" while the house bought:
    perhaps it has no meter of its own. Only a question to the user - a metered one in its app's manual mode does the same."""
    from . import adapters

    prof = adapters.PROFILES.get(ctl.profile_key("battery") or "") or {}
    return bool(prof.get("follow_start")) and not ctl.ov.settings.get("follow_house") \
        and abs(f.get("battery") or 0.0) < 30 and (f.get("grid") or 0.0) > 200


def _adapters() -> Any:
    from . import adapters  # imported late, like the rest of this file
    return adapters


def _ctx_defaults() -> dict[str, Any]:
    from datetime import datetime

    from . import adapters

    return {"grid_charge": True, "min_soc": 10, "soc": 50, "soc_floor": 50, "target": 50, "rate": 10, "power_w": TEST_W, "max_power_w": TEST_W,
            "max_charge_w": TEST_W, "power_kw": TEST_W / 1000, "max_charge_kw": TEST_W / 1000, "max_power_kw": TEST_W / 1000,
            "export_w": 800, "sell_cap_w": TEST_W, "house_w": 0, "out_w": TEST_W, "device_id": "", "serial": "", "charge_a": 20,
            **adapters.alpha_windows(datetime.now())}


def _limit(ctx: dict[str, Any], soc: float | None) -> dict[str, Any]:
    """1 kW (800 W selling), and a target a few percent away - so a step can't run on. Not the plan's own power:
    a hold hour carries a tiny rate (250 W seen), too little to tell from the house's own swings."""
    out = dict(ctx)
    cap = float(out.get("max_charge_w") or out.get("max_power_w") or TEST_W)
    for k, top in (("power_w", TEST_W), ("export_w", 800)):
        out[k] = min(top, cap) if cap > 0 else top
    out["power_kw"] = round(out["power_w"] / 1000, 2)
    # The percent too (Growatt VPP's "vpp power", Sofar and others): it kept the plan's own - a hold hour's 8 % asked
    # for ~250 W, which the house's swings hide, and the charge step said "no reaction" (#419)
    # (a Fronius takes it of its own WChaMax, #450)
    base = float(out.get("rate_ref_w") or 0) or float(out.get("max_charge_w") or 0) or float(out.get("max_power_w") or 0)
    if base > 0:
        out["rate"] = max(1, min(100, round(100 * out["power_w"] / base)))
    out["sell_cap_w"] = out["power_w"]  # the test sells little: the whole export held to it, as before
    if "charge_a" in out:
        out["charge_a"] = max(1, min(int(out["charge_a"] or 20), 20))
    if out.get("emma_min"):
        out["emma_min"] = 3  # behind a Huawei EMMA: a 3-minute charge, ended by the inverter's own timer within the test (#278)
    if soc is not None:
        out["soc"] = round(soc)
        out["soc_floor"] = int(soc)
        out["soc_hold"] = int(max(float(out.get("min_soc") or 0), int(soc) - 2))  # (as control.HOLD_BELOW)
        out["target"] = round(min(100, soc + 5))
    out["_export_target"] = round(max(float(out.get("min_soc") if out.get("min_soc") is not None else 10), (soc or 50) - 5))
    return out
