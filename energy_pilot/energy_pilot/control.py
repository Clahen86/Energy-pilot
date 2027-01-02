"""The engine's hands: turning the plan into what the inverter and the charger are told - in shadow first.

Every few minutes: what the plan wants now (battery: normal / hold / charge; car: charge / stop) is turned into
service calls through the adapter. In shadow they are only written down ("would do"); in control they are sent -
only when the intent changes, and again every half hour in case something else changed it. After sending, the
controls are read back to see that they took.

Safety:
- Starts in shadow, one part at a time.
- Won't take the battery while another system plans it (your AppDaemon), unless you say so.
- "Everything back to shadow" puts the battery back to normal before letting go.
- Won't control if a control the profile needs is missing (another model, renamed, disabled) - never half a command.
"""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
import logging
import math
import re
import time
from typing import Any
from zoneinfo import ZoneInfo

from . import adapters, outside, react, registers

# Platforms that hold anything (helpers, sums, MQTT): their entities never belong to one inverter or charger.
GENERIC_PLATFORMS = ("mqtt", "template", "group", "min_max", "integration", "utility_meter", "statistics", "filter",
                     "derivative", "threshold", "trend", "compensation", "powercalc", "sql", "rest", "command_line")

# Read the battery through these, never controlled through them (evcc has its own selects and switches - for its loadpoints)
NOT_INVERTER = ("evcc_intg",)


def _profile_hits(ents: list[str]) -> int:
    """How many of these entities some built-in profile steers - the inverter's controls, not a BMS's few switches."""
    pats = {st[0] for p in adapters.PROFILES.values() for k in ("normal", "hold", "charge") for st in p.get(k, []) if st[1] != "service"}
    return sum(1 for e in ents if any(adapters.hit(pt, e) for pt in pats))

def _chosen_device(p: dict, entities: list[dict]) -> tuple[str, str, list[str]] | None:
    """The device with the chosen profile's controls: (device, platform, its controls) - the one with the most of its
    normal/hold/charge controls, and only when it has at least half of them."""
    pats = list({st[0] for k in ("normal", "hold", "charge") for st in p.get(k, []) if st[1] != "service"})
    if not pats:
        return None
    by_dev: dict[str, list[dict]] = {}
    for e in entities:
        if e.get("device_id") and not e.get("disabled_by") and e["entity_id"].split(".")[0] in ("select", "number", "switch", "button", "time"):
            by_dev.setdefault(e["device_id"], []).append(e)
    best, score = None, 0
    for d, es in by_dev.items():
        n = sum(1 for pt in pats if any(adapters.hit(pt, e["entity_id"]) for e in es))
        if n > score:
            best, score = d, n
    if best is None or score < max(1, len(pats) // 2):
        return None
    es = by_dev[best]
    return best, es[0].get("platform"), [e["entity_id"] for e in es]


# A hold that keeps the battery through its own minimum (Fox ESS's "Min SoC on Grid"): set a little under the level now.
# At the level itself (rounded up) the Fox charged from the grid at full power to get back above it (#347).
HOLD_BELOW = 2
SP_STEP_W, SP_STEP_SHARE = 500, 0.3  # SolPlanet's charge power only written again in a block when it moved this much (#399)
CONTROL_DOMAINS = ("number", "select", "switch", "button", "time")  # what an integration can be steered through (#232)
_LOGGER = logging.getLogger(__name__)
EMMA_CHARGE_MIN = 20  # a charge behind a Huawei EMMA runs this long and is renewed while the plan charges (#278)
CUR_REFUSED_S = 15 * 60  # a charger current refused: tried again after this long (#162)
CAR_START_S = 180  # a car told to charge has this long to start drawing: the battery keeps its room meanwhile (#241)
REASSERT_S = 1800
RETRY_FAILED_S = 300  # a battery write that failed: tried again after this long (#119)
FLOOR_GAP = 2.0  # points under the minimum before the battery is charged back from the grid (#179)
TOPUP_GAP = 3.0  # a battery just short of its target (a point or two) isn't charged again: no charge/hold flapping (#334)
RATE_BAND = 5  # % of the charge power: a smaller change while charging isn't written (fewer writes to the inverter)
TARGET_BAND = 3  # % on the stop level, likewise - as long as the battery isn't close to the old one


HOLD_BAND = 3  # % - holding, the level written as the floor follows the battery only in steps this big


def steady(prev: dict | None, want: dict, eeprom_floor: bool = False) -> dict:
    """While the battery charges from the grid, small changes in the power and the stop level are left out: the old
    values are kept, so nothing new is written. A change of intent, or a bigger step, goes through as always.

    Holding too, for a profile whose hold writes the level now as a floor kept in EEPROM (SolaX G4's Self Use floor):
    not rewritten at every percent the sun adds - EEPROM wears with every write (#56)."""
    if eeprom_floor and prev and prev.get("intent") == "hold" and want.get("intent") == "hold":
        old, new = prev.get("ctx") or {}, dict(want.get("ctx") or {})
        try:
            if abs(float(new["soc"]) - float(old["soc"])) < HOLD_BAND:
                new["soc"] = old["soc"]
                return {**want, "ctx": new}
        except (KeyError, TypeError, ValueError):
            pass
        return want
    if not prev or prev.get("intent") != "charge" or want.get("intent") != "charge":
        return want
    old, new = prev.get("ctx") or {}, dict(want.get("ctx") or {})
    try:
        # The rate is a share of the battery's top power: a new top (set by the user) at the same share is a new power
        # all the same, and goes through (DK Deye, 2026-11-27: 7 kW -> 5 kW at 100 % kept the old current).
        same_top = old.get("max_charge_w") == new.get("max_charge_w")
        if same_top and abs(float(new["rate"]) - float(old["rate"])) < RATE_BAND:
            for k in ("rate", "power_w", "power_kw", "charge_a"):
                if k in old:
                    new[k] = old[k]
        if abs(float(new["target"]) - float(old["target"])) <= TARGET_BAND and float(old["target"]) >= float(new.get("soc") or 0) + 2:
            new["target"] = old["target"]
    except (KeyError, TypeError, ValueError):
        return want
    return {**want, "ctx": new}


YAML_CONTROLS = re.compile(r"^(select\.(ems_mode|battery_forced_charge_discharge)|number\.battery_(forced_charge_discharge_power|"
                           r"max_charge_power|max_discharge_power|min_soc|max_soc)"
                           # mkaiser's older package: input helpers its own automations write to the registers (#418)
                           r"|input_select\.set_sg_(ems_mode|battery_forced_charge_discharge_cmd)"
                           r"|input_number\.set_sg_(forced_charge_discharge_power|battery_max_charge_power|battery_max_discharge_power|min_soc|max_soc|export_power_limit)"
                           r"|input_select\.set_sg_export_power_limit_mode"
                           # Alpha ESS through Modbus TCP (the hillviewlodge package): its own helpers start a dispatch (#164)
                           r"|input_(boolean|number)\.alphaess_helper_force_(charging|discharging)(_power|_duration|_cutoff_soc)?)$")



# A shared fix (from other installations) may only name the same kind of mode: never the other way (charging made
# discharging or selling, or back), and never a mode that could take the house off the grid or stop the inverter.
_OUT = re.compile(r"dis.?charg|export|sell|feed|discharge", re.I)
# the inverter's everyday mode (self-use, default, automatic): it charges only from the sun
_PLAIN = re.compile(r"self|default|general|auto|normal", re.I)
_IN = re.compile(r"(?<!dis)(?<!dis_)(?<!dis-)(?<!dis )charg|import|buy", re.I)


def safe_shared_fix(intent: str, frm: str, to: str) -> bool:
    from .selftest import UNSAFE

    from .selftest import WEEKDAY

    if UNSAFE.search(to):
        return False
    if WEEKDAY.search(to) and not WEEKDAY.search(frm):
        return False  # a day of the week is a schedule's days, not a mode (Deye "Week" -> "Week -Wednesday", #179)
    if intent in ("charge", "hold", "normal", "start") and _OUT.search(to) and not _OUT.search(frm):
        return False
    if intent in ("export", "stop") and _IN.search(to) and not _IN.search(frm):
        return False
    # Nor a hold (or normal) into a charge: "Force Charge" never discharges, so it passed as a hold - a Fox ESS then
    # bought 5 kW at the day's price every time it was to rest, for a week (#459). One saved before is ignored too.
    if intent in ("hold", "normal") and _IN.search(to) and not _IN.search(frm):
        return False
    # A forced charge (or sale) turned into a plain mode is no fix: it only looked right because the sun charged the
    # battery (or sold) by itself - Sigenergy's "Command Charging" -> "Maximum Self-consumption" left it never grid
    # charging (#316)
    if intent == "charge" and _IN.search(frm) and not _IN.search(to) and _PLAIN.search(to):
        return False
    if intent == "export" and _OUT.search(frm) and not _OUT.search(to) and _PLAIN.search(to):
        return False
    return True

NOT_TAKEN = 3  # rounds in a row the inverter didn't take the commands: the user is told
XBLOCK_S = 900  # two batteries: one kept from charging while the other empties - at least this long (#106)
XLEAK_S = 60  # ... and if it still charges this long after being told not to, the one emptying is held instead (#103)


def _custom_kind(entity: str, kind: str | None) -> str:
    """A step of the user's own profile: input_number / input_select / input_button set like number / select /
    button - a step saved as "on" for one sent input_number.turn_on, which doesn't exist (#298)."""
    dom = str(entity).split(".", 1)[0]
    return {"input_number": "number", "input_select": "select", "input_button": "press"}.get(dom) or kind or "on"

# A mode the inverter needs a moment in before the settings under it are taken (Sofar's Passive, #298): seconds after it
SETTLE_S = {r"select\..*storage_control_mode$": 4}
# A mode select that makes the controls under it appear: Anker's official integration shows its direction and power
# setpoint only in "third party control" - until the new mode is read back they are unavailable, and a write to them
# is dropped by Home Assistant (the self-test's charge did nothing, #211). Waited for, like Sigenergy's Remote EMS.
UNLOCK_SELECT = re.compile(r"select\..*(anker|solix).*operating_mode|select\..*operating_mode_device_runs_by_command")
# An action that can never work on this install - not a cloud's hiccup (rate limit, no connection): only then is a
# profile's "may_refuse" action left out from now on (growatt_server's time segment with a password login, #429)
# A hold without sun to spare (#434): the sun over the house under DARK_W for DARK_S, over LIGHT_W the sun can charge again
DARK_W, LIGHT_W, DARK_S = 30, 100, 600
SERVICE_GONE = re.compile(r"token authentication|not configured for actions|not a growatt device|"
                          r"(service|action) .*not found|unknown (service|action)", re.I)

class _OneByOne(Exception):
    """An inverter known to take its register block only one register at a time (control._send)."""


def _deye_evse(ents: Any, by_id: dict[str, dict[str, Any]]) -> bool:
    """The charger's device has ha-solarman's Deye EVSE power limit (deye_evse.yaml): run as "deye_evse" whatever the
    sensor it was found by (a template on the same device, say) - #190."""
    return any(adapters.hit(r"^number\..*charging_power_limit$", e) and (by_id.get(e) or {}).get("platform") == "solarman" for e in ents)

class Controller:
    # (also on the class: tests build a Controller without __init__)
    regs: dict[str, dict[str, Any]] = {}
    service_fields: dict[str, set[str]] = {}

    def __init__(self, ha: Any, overview: Any, engine: Any) -> None:
        self.ha, self.ov, self.engine = ha, overview, engine
        self.entities: dict[str, list[str]] = {"battery": [], "car": []}
        self.platforms: dict[str, str | None] = {"battery": None, "car": None}
        self.model: str | None = None
        self.services: set[str] | None = None
        self.service_fields: dict[str, set[str]] = {}
        # Profiles whose missing controls were found in the inverter's own registers (registers.py): key -> what
        # resolve() needs ("controls", "raw", "device", "field"). Read again at most every half hour.
        self.regs: dict[str, dict[str, Any]] = {}
        self.regs_why: dict[str, str] = {}  # profile key -> why its registers weren't used (shown in the app)
        self._regs_at: dict[tuple[str, str], tuple[float, dict[str, Any] | None]] = {}
        self.last: dict[str, dict[str, Any]] = {}
        self.log: dict[str, deque] = {"battery": deque(maxlen=60), "car": deque(maxlen=60), "generator": deque(maxlen=60)}
        self.car_devices: dict[str, str | None] = {}  # the extra chargers' devices (car2, car3 …)
        self.bat_info: dict[str, dict[str, Any]] = {}  # the extra batteries' inverter: device, model, serial
        self.bat_devices: dict[str, list[dict[str, Any]]] = {}  # the devices an extra battery's controls can come from (#442)
        self._sun_on_more: dict[str, bool] = {}
        self.more_why: dict[str, str] = {}
        self._sun_on = False  # the car is charging on the sun's surplus (for the start/stop margin)
        from .battfull import Spill

        self.spill = Spill()  # the house battery takes no more of the sun - the car may have it (battfull.py)
        self._short_since: dict[str, float] = {}  # when each car's sun began falling short of its lowest step
        self._phase_at: dict[str, float] = {}  # when each charger last changed between 1 and 3 phases
        self.car_why = ""
        self.car_hold = False  # the battery held for a car Energy Pilot doesn't control (intents)
        self.car_house_only = False  # ... or covering only the house while that car charges (#259)
        self.lone_ok: dict[str, bool] = {}  # a charger's only switch may start it (found on its own device)
        self.chosen: dict[str, str] = {}  # the switch picked for a charger in the settings
        self.currents: dict[str, str] = {}  # the current control picked for a charger in the settings (#233)
        self.current_options: list[dict[str, Any]] = []
        self.phase_options: list[dict[str, Any]] = []  # what can set a charger to 1 or 3 phases (#233)
        self.relays: dict[str, str] = {}  # a relay that powers a charger (its contactor): on before it starts, off after it stops
        self.switch_options: list[dict[str, Any]] = []
        self._devices: dict[str, dict[str, Any]] = {}
        self.registry: list[dict[str, Any]] = []
        self.discovered = False  # the controls looked up at least once since the start
        self._sunin: dict[str, Any] = {}  # sun let into the battery while the plan holds (_sun_into_hold)
        self.thing_candidates: list[dict[str, Any]] = []  # machines and small batteries worth offering (things.find)
        # Controls that went back to another value after they were set (Victron's defaults, Predbat, an automation):
        # part -> [(time, entity)], the last hour.
        self.drift: dict[str, list[tuple[float, str]]] = {}
        self._gone: dict[str, set[str]] = {}  # controls seen unavailable since the last send (sent again when back)
        self.testing: set[str] = set()  # parts the self-test drives right now - left alone meanwhile
        self.community_used: dict[str, dict[str, Any]] = {}  # shared fixes in use here (shown with an undo)
        self.safe_until: dict[str, float] = {}  # the battery did the opposite of what it was told: normal until then
        self._wrong: dict[str, float] = {}
        self._car_idle: dict[str, float] = {}
        self._kicked: dict[str, bool] = {}
        self.car_stuck: dict[str, bool] = {}
        self._bat_lock = asyncio.Lock()  # the battery's round and the minute's keep-alive never send at once

    # ---------- settings ----------

    def car_parts(self) -> list[str]:
        """The extra chargers as parts of their own: car2, car3 … - each starts in shadow and is turned on by itself."""
        from . import chargers

        return [f"car{i + 2}" for i in range(len(chargers.extras(self.ov.settings)))]

    def bat_parts(self) -> list[str]:
        """The extra batteries (bat2, bat3 …): each talks to its own inverter, starts in shadow, turned on by itself."""
        from . import batteries

        return [f"bat{i + 2}" for i in range(len(batteries.extras(self.ov.settings)))]

    def parts(self) -> list[str]:
        return ["battery", *self.bat_parts(), "car", "generator", *self.car_parts()]

    @staticmethod
    def is_battery(part: str) -> bool:
        return part == "battery" or part.startswith("bat")

    def mode(self, part: str) -> str:
        return ((self.ov.settings.get("control") or {}).get(part)) or "shadow"

    async def hand_back(self, part: str) -> None:
        """A battery leaving control: normal again and the owner's own settings back (a grid setpoint left selling
        would go on selling in shadow). A charger with its own planning (evcc) gets it back."""
        if self.mode(part) != "control" or self.blocked(part):
            return
        await self._hand_back_now(part)

    async def _hand_back_now(self, part: str) -> None:
        if part.startswith("car"):
            self._leaving_parts().add(part)
            calls = self._clamp(self._with_owner(part, self._charger_hand_back(part))) + (self.__dict__.pop("_owner_calls", None) or [])
            if not calls or await self._send(calls, force=True) == "ok":
                self._owner_done(part)  # put back (or nothing to put back): the next takeover writes down a fresh one
            return
        if not self.is_battery(part):
            return
        # Marked as leaving before anything is sent: a round already writing (or about to) gives way, and the
        # hand-back waits for it to finish - so the last word on the inverter is "normal", never the old order.
        self._leaving_parts().add(part)
        async with self._lock():
            want = self.intents(letting_go=True).get(part)
            if want:
                # A battery whose own planner takes over when Energy Pilot's orders are cleared (an Emaldo's AI, #352): its
                # "hand_back" at once - its normal would run on for the rest of the lease after the switch to shadow
                try:
                    hb = (adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("hand_back")
                except AttributeError:  # (not discovered yet: the normal way)
                    hb = None
                own = adapters.resolve(hb, self._pool(part), want.get("ctx") or {}) if hb else self.calls(part, {**want, "intent": "normal"})
                calls = self._with_owner(part, own + self._restore(part, "normal"))
                await self._hand_back_or_later(part, calls, self.__dict__.pop("_owner_calls", None))

    async def _hand_back_or_later(self, part: str, calls: list[dict[str, Any]], owner: list[dict[str, Any]] | None) -> None:
        """In an Axle event the way back waits until it ends (finish_hand_back sends it then): Axle runs the battery
        meanwhile, and Energy Pilot's own order was let go of when the event began."""
        if self.axle_hold(part):
            # the owner's own settings are read again when it is sent (Axle may change them meanwhile)
            self._due_set(part, {"calls": calls, "owner_retry": True, "since": time.time(), "tries": 0, "next": 0})
            return
        await self._hand_back_send(part, calls, owner)

    # ---------- the owner's own settings: written down at takeover, put back when Energy Pilot lets go ----------

    def _owned_controls(self, part: str) -> list[tuple[str, str]]:
        """(entity, kind) of every setting Energy Pilot may change on this part: its profile's selects, numbers,
        times and switches. Never a button, an action or a charger's start/stop switch."""
        out: dict[str, str] = {}
        if self.is_battery(part):
            # In the order the profile sets a whole programme (its charge steps first): Growatt wants its mode before
            # the time slot, a Sofar ME its mode after the windows - the owner's settings go back the same way.
            steps = self.profile_steps(part) or {}
            pool = self._pool(part)
            for intent in ("charge", "export", "hold", "normal", "hold_sun", "hold_car_sun"):
                for pat, kind, _v in steps.get(intent) or []:
                    if kind in ("select", "number", "time", "on", "off", "grid") and (e := adapters._find(pat, pool)):
                        out.setdefault(e, kind)
        elif part.startswith("car"):
            # A charger's current only: a mode ("now" in evcc) or a switch would start the car
            ents = self.entities.get(part) or []
            prof = adapters.CHARGER_SERVICES.get(self.platforms.get(part) or "") or {}
            pats = [st[0] for steps in prof.values() if isinstance(steps, list) for st in steps if st[1] == "number"]
            pats += [adapters.CHARGER_CURRENT] if not prof else []
            for pat in pats:
                if (e := next((x for x in ents if adapters.hit(pat, x)), None)) and e.split(".")[0] == "number":
                    out.setdefault(e, "number")
            if part == "car" and (tm := getattr(self, "car_timer", None)):
                # The car's own timer (cartimer.py): its times and whether it was on go back as the owner had them
                out.update({tm["start"]: "time", tm["end"]: "time", tm["switch"]: "on"})
        return [(e, k) for e, k in out.items() if not self._not_owned(part, e)]

    def _not_owned(self, part: str, e: str) -> bool:
        """A control of the profile that is an order, never a setting of the owner's (the profile's "not_owned")."""
        prof = (adapters.PROFILES.get(self.profile_key(part) or "") or {}) if self.is_battery(part) else {}
        return any(re.search(p, e) for p in prof.get("not_owned") or [])

    def _mine(self, part: str, snap: dict[str, Any]) -> dict[str, Any]:
        """The owner's values to put back - also from a snapshot an older version wrote down with too much in it."""
        return {e: v for e, v in self._owner_values(snap).items() if not self._not_owned(part, e)}

    async def _owner_snapshot(self, part: str) -> None:
        """The owner's settings as they are now - before Energy Pilot's first command (and never again until it lets
        go, so a restart never takes Energy Pilot's own values for the owner's). Only what can be read."""
        pending = [p for p in (self.ov.settings.get("owner_pending") or []) if p != part]
        snaps = dict(self.ov.settings.get("owner_settings") or {})
        if part not in snaps:
            values = {}
            for e, _kind in self._owned_controls(part):
                if e.endswith("lock_state"):
                    continue  # SolaX' unlock: never put back to "Locked" first - the rest put back would be ignored (#214)
                st = (self.ha.states.get(e) or {}).get("state")
                if st not in (None, "", "unknown", "unavailable") and self._owner_values({"values": {e: st}}):
                    values[e] = st  # (a selling setpoint or a limit of 0 left by Energy Pilot isn't the owner's)
            regs = self.regs_for(part) if self.is_battery(part) else None
            raw: dict[str, int] = {}
            if regs:
                # Only what is written by register (a control the integration has as an entity is above), read now
                pool = self._pool(part)
                addrs = sorted({c["addr"] for pat, c in regs["controls"].items() if not adapters._find(pat, pool)})
                raw = {str(a): w for a, w in (await self._read_now(regs["device"], addrs)).items()}
                if addrs and not raw:
                    _LOGGER.warning("%s: the registers couldn't be read - they won't be put back", part)
            if not values and not raw and not self._owned_controls(part):
                return  # its controls aren't found yet: written down at a later round
            # One order for entities and registers together - the profile's (a Sofar ME's mode after its windows)
            order: list[str] = []
            pool = self._pool(part) if self.is_battery(part) else []
            for intent in ("charge", "export", "hold", "normal", "hold_sun", "hold_car_sun"):
                for pat, _k, _v in (self.profile_steps(part) or {}).get(intent) or [] if self.is_battery(part) else []:
                    e = adapters._find(pat, pool)
                    key = e if e in values else (f"reg:{regs['controls'][pat]['addr']}" if regs and pat in regs["controls"]
                                                 and str(regs["controls"][pat]["addr"]) in raw else None)
                    if key and key not in order:
                        order.append(key)
            order += [k for k in [*values, *(f"reg:{a}" for a in raw)] if k not in order]
            snaps[part] = {"at": time.time(), "values": values, "regs": raw, "order": order, "device": (regs or {}).get("device")}
            if (fox := self.fox_schedule(part)) and fox["groups"]:
                snaps[part]["schedule"] = fox
            _LOGGER.info("%s: the owner's own settings written down (%d)", part, len(values) + len(raw))
        self.ov.save({"owner_settings": snaps, "owner_pending": pending})

    def fox_schedule(self, part: str = "battery") -> dict[str, Any] | None:
        """Fox ESS' cloud Mode Scheduler as it is now: {entity, sn, groups}. A charge or a sale writes one group of its
        own over the owner's (foxess.set_schedule), so the switch alone put back ran Energy Pilot's times (#461). None
        when it can't be read, or for another inverter."""
        if part != "battery" or self.profile_key(part) != "foxess":
            return None
        e = adapters._find(r"switch\..*_mode_scheduler$", self._pool(part))
        groups = ((self.ha.states.get(e) or {}).get("attributes") or {}).get("scheduler_groups") if e else None
        sn = getattr(self, "battery_serial", "") or ""
        if not sn or not isinstance(groups, list):
            return None
        # (the cloud fills up to 8 with empty ones, 00:00-00:00: not sent back)
        used = [dict(g) for g in groups if isinstance(g, dict)
                and (g.get("startHour"), g.get("startMinute")) != (g.get("endHour"), g.get("endMinute"))]
        return {"entity": e, "sn": sn, "groups": used[:8]}

    @staticmethod
    def fox_schedule_call(s: dict[str, Any]) -> dict[str, Any]:
        """The owner's own groups written back. The switch is set after it: writing the groups may turn it on."""
        return {"domain": "foxess", "service": "set_schedule",
                "data": {"device_sn": s["sn"], "enable": False, "is_default": False, "groups": s["groups"]}}

    async def _read_now(self, dev: str, addrs: list[int]) -> dict[int, int]:
        """Registers read at this moment (never the half-hour-old ones)."""
        out: dict[int, int] = {}
        rfields = self.service_fields.get(registers.SOLARMAN_READ) or set()
        rfield = "address" if "address" in rfields or not rfields else "register"
        domain, service = registers.SOLARMAN_READ.split(".", 1)
        for start, count in registers.blocks(addrs):
            try:
                res = await self.ha.call_service(domain, service, {"device": dev, rfield: start, "count": count}, response=True)
            except Exception:  # noqa: BLE001
                return {}
            for k, v in (((res or {}).get("response", res) if isinstance(res, dict) else None) or {}).items():
                try:
                    if int(k) in addrs:
                        out[int(k)] = int(v)
                except (TypeError, ValueError):
                    continue
        return out

    @classmethod
    def _safe_back(cls, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A way back never sells or stops charging: a grid setpoint below 0 is written as 0, a charge/discharge
        limit of 0 left out (the inverter keeps the normal one)."""
        out = []
        for c in calls:
            d = c.get("data") or {}
            e, v = str(d.get("entity_id") or ""), d.get("value")
            if c.get("service") == "set_value" and _negative(e, v):
                c = {**c, "data": {**d, "value": 0}}
            elif c.get("service") == "set_value" and re.search(r"max(imum)?_(dis)?charge_(power|current)", e) and _num(v) == 0:
                continue
            out.append(c)
        return out

    @staticmethod
    def _owner_values(snap: dict[str, Any]) -> dict[str, Any]:
        """The owner's values as they may be put back: never one that is Energy Pilot's own order left from before (a
        grid setpoint selling, a charge or discharge limit of 0 from a hold) - those would sell the battery or stop it
        charging after letting go (#86). Such a control simply gets the normal value."""
        out = {}
        for e, v in (snap.get("values") or {}).items():
            if _negative(e, v):
                continue
            if re.search(r"max(imum)?_(dis)?charge_(power|current)", e) and _num(v) == 0:
                continue
            out[e] = v
        return out

    def _with_owner(self, part: str, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The way back: "normal", but where the owner had a setting of their own, theirs instead - never both for
        the same control (they would fight over it)."""
        snap = (self.ov.settings.get("owner_settings") or {}).get(part)
        if not snap:
            return calls
        owner = self._clamp(self._owner_back(part))
        mine = ({(c.get("data") or {}).get("entity_id") for c in owner} | set(self._mine(part, snap))) - {None}
        addrs = {(c.get("data") or {}).get("address", (c.get("data") or {}).get("register")) for c in owner if c.get("domain") == "solarman"}
        keep = [c for c in calls if (c.get("data") or {}).get("entity_id") not in mine
                and not (c.get("domain") == "solarman" and (c.get("data") or {}).get("address", (c.get("data") or {}).get("register")) in addrs)]
        self._owner_calls = owner  # sent after these, all of them and in order (see _hand_back_send)
        return keep

    def _owner_back(self, part: str) -> list[dict[str, Any]]:
        """The calls that put the owner's settings back, in the order the profile sets a whole programme (entities
        and registers together). When anything differs, all of it is written: SolarAssistant puts its own time slot
        over a Growatt's when the mode changes, so a slot that looked right before can be gone after."""
        self.__dict__.setdefault("_owner_missing", set()).discard(part)
        snap = (self.ov.settings.get("owner_settings") or {}).get(part)
        if not snap:
            return []
        values, raw = self._mine(part, snap), dict(snap.get("regs") or {})
        regs = self.regs_for(part) if self.is_battery(part) else None
        if raw and (not snap.get("device") or not regs or regs.get("device") != snap["device"]):
            _LOGGER.warning("%s: the inverter changed since - its registers are not put back", part)
            raw = {}
        fields = self.service_fields.get(registers.SOLARMAN_WRITE) or set()
        field = "address" if "address" in fields or not fields else "register"
        wdomain, wservice = registers.SOLARMAN_WRITE.split(".", 1)
        order = snap.get("order") or [*values, *(f"reg:{a}" for a in raw)]
        calls: list[dict[str, Any]] = []
        differs = bool(raw)
        for key in order:
            if key.startswith("reg:"):
                a = key[4:]
                if a in raw:
                    calls.append({"domain": wdomain, "service": wservice, "data": {"device": snap["device"], field: int(a), "values": [int(raw[a])]}})
                continue
            e, v = key, values.get(key)
            now = (self.ha.states.get(e) or {}).get("state")
            if v is None:
                continue
            if now in (None, "unavailable"):
                # away right now: the hand-back isn't confirmed (the owner's value is written when it is back -
                # the snapshot isn't forgotten while a control is missing)
                self.__dict__.setdefault("_owner_missing", set()).add(part)
                continue
            dom = e.split(".")[0]
            try:
                same = abs(float(now) - float(v)) < 1e-6 if dom == "number" else str(now) == str(v)
            except (TypeError, ValueError):
                same = False
            differs = differs or not same
            if dom == "number":
                try:
                    calls.append({"domain": "number", "service": "set_value", "data": {"entity_id": e, "value": float(v)}})
                except (TypeError, ValueError):
                    continue
            elif dom == "select":
                calls.append({"domain": "select", "service": "select_option", "data": {"entity_id": e, "option": v}})
            elif dom == "time":
                calls.append({"domain": "time", "service": "set_value", "data": {"entity_id": e, "time": v}})
            elif dom in ("switch", "input_boolean") and v in ("on", "off"):
                calls.append({"domain": dom, "service": f"turn_{v}", "data": {"entity_id": e}})
        if (fox := snap.get("schedule")) and (self.fox_schedule(part) or {}).get("groups") != fox.get("groups"):
            calls.insert(0, self.fox_schedule_call(fox))  # the owner's own times first, then their switch (#461)
            differs = True
        if calls and regs and regs.get("block"):  # put back as the inverter takes it: its block in one write
            calls = registers.merge(calls, regs["block"], {int(a): int(w) for a, w in raw.items()}, field)
        return calls if differs else []

    OWNER_LAST_S = 7 * 24 * 3600  # what was put back, kept this long - for the report and the user (#358)

    def _owner_done(self, part: str, left: list[str] | None = None) -> None:
        snaps = dict(self.ov.settings.get("owner_settings") or {})
        snap = snaps.pop(part, None)
        if snap is None:
            return
        # What was put back is kept for a week (it was gone the moment it was done: a battery left without its night
        # charge couldn't be explained afterwards, #358) - and said once, so the owner can check it at once
        now = time.time()
        last = {k: v for k, v in (self.ov.settings.get("owner_last") or {}).items()
                if isinstance(v, dict) and now - float(v.get("restored_at") or 0) < self.OWNER_LAST_S}
        values = {e: v for e, v in self._mine(part, snap).items() if e not in (left or [])}  # (left: changed by the owner meanwhile)
        last[part] = {"restored_at": now, "taken_at": snap.get("at"), "values": values}
        self.ov.save({"owner_settings": snaps, "owner_last": last})
        if values:
            _LOGGER.info("%s: the owner's own settings put back: %s", part, ", ".join(f"{e}={v}" for e, v in values.items()))
            self._say_put_back(part, values)

    def _say_put_back(self, part: str, values: dict[str, Any]) -> None:
        """One notification in Home Assistant: what Energy Pilot put back when it let go - names as the owner sees them."""
        states = getattr(getattr(self, "ha", None), "states", None) or {}
        lang = str(((getattr(getattr(self, "ha", None), "config", None) or {}).get("language") or "en"))[:2]
        def name(e: str) -> str:
            return ((states.get(e) or {}).get("attributes") or {}).get("friendly_name") or e
        lines = [f"- {name(e)}: {v}" for e, v in list(values.items())[:12]]
        head = {"da": "Energy Pilot har givet styringen tilbage og sat dine egne indstillinger tilbage – tjek, at de passer:",
                "de": "Energy Pilot hat die Steuerung zurückgegeben und deine eigenen Einstellungen wiederhergestellt – prüfe sie bitte:",
                "nl": "Energy Pilot heeft de besturing teruggegeven en je eigen instellingen teruggezet – controleer ze even:",
                "sv": "Energy Pilot har lämnat tillbaka styrningen och återställt dina egna inställningar – kontrollera att de stämmer:",
                }.get(lang, "Energy Pilot handed control back and put your own settings back – please check them:")
        msg = head + "\n" + "\n".join(lines)
        ha = getattr(self, "ha", None)
        if ha is None or not hasattr(ha, "call_service"):
            return
        async def _go() -> None:
            try:
                await ha.call_service("persistent_notification", "create", {
                    "notification_id": f"energy_pilot_put_back_{part}", "title": "Energy Pilot", "message": msg})
            except Exception:  # noqa: BLE001 - only a note
                _LOGGER.debug("Couldn't say what was put back", exc_info=True)
        try:
            asyncio.get_running_loop().create_task(_go())
        except RuntimeError:
            pass  # (no loop: a test)

    # ---------- a hand-back that didn't take ----------

    HAND_BACK_GIVE_UP_S = 24 * 3600

    async def _hand_back_send(self, part: str, calls: list[dict[str, Any]], owner: list[dict[str, Any]] | None = None) -> str:
        """Send a battery's way back to normal. When the inverter doesn't take it (Solarman drops a write, the link
        is down) it's kept - also over a restart - and tried again every minute (finish_hand_back): a battery is never
        left charging from the grid or selling after Energy Pilot let go."""
        calls = self._safe_back(calls)
        owner = self._safe_back(owner) if owner else owner
        normal_calls = calls
        before = self._shown([*calls, *(owner or [])])
        res = await self._send(calls)
        if owner:
            # The owner's programme: every step, in its order - not only what differs now (a Growatt's mode change
            # puts SolarAssistant's slot over the owner's, so the slot is written again after it)
            res2 = await self._send(owner, force=True)
            res = res if res != "ok" else res2
            calls = calls + owner
        missing = part in self.__dict__.get("_owner_missing", set())
        if res == "ok" and missing:
            # Normal is back, but one of the owner's own controls was away: kept, and put back when it returns
            _LOGGER.info("%s: back to normal - an owner setting waits for its control to be back", part)
            self._due_set(part, {"calls": [], "owner_retry": True, "since": time.time(), "tries": 1, "next": time.time() + 60,
                                 "took": self._took_back(calls, before)})
        elif res == "ok":
            self._due_set(part, None)
            self._owner_done(part)  # put back: the next takeover writes down a fresh one
        elif calls:
            _LOGGER.warning("%s: back to normal not confirmed (%s) - tried again every minute", part, res)
            # the owner's own settings are read again at each try - one away now is written when it is back
            self._due_set(part, {"calls": normal_calls, "owner_retry": bool(owner) or missing, "since": time.time(), "tries": 1,
                                 "next": time.time() + 60, "took": self._took_back(calls, before)})
        return res

    def _shown(self, calls: list[dict[str, Any]]) -> dict[str, str]:
        """What each of these controls shows now - only what can be read."""
        ids = {(c.get("data") or {}).get("entity_id") for c in calls}
        now = {e: (self.ha.states.get(e) or {}).get("state") for e in ids if isinstance(e, str)}
        return {e: str(v) for e, v in now.items() if v not in (None, "", "unknown", "unavailable")}

    def _took_back(self, calls: list[dict[str, Any]], before: dict[str, str], old: dict[str, Any] | None = None) -> dict[str, Any]:
        """The controls of a way back that took their value: {entity: what it showed before Energy Pilot wrote it}."""
        took = dict(old or {})
        for c in calls:
            e = (c.get("data") or {}).get("entity_id")
            if isinstance(e, str) and e not in took and self._matches(c) is True:
                took[e] = before.get(e)
        return took

    def _changed_since(self, calls: list[dict[str, Any]], took: dict[str, Any]) -> list[str]:
        """Controls the owner changed while the way back was still tried: one that had taken its value and now shows
        another. Not one back at what it showed before the write - that is an inverter that didn't keep it, and it is
        written again (never left charging or selling)."""
        shown = self._shown(calls)
        return [e for c in calls if (e := (c.get("data") or {}).get("entity_id")) in took and e in shown
                and self._matches(c) is False and shown[e] != str(took[e])]

    async def finish_hand_back(self) -> None:
        """Every minute: a battery whose way back to normal wasn't confirmed gets it again - until it takes, Energy
        Pilot controls it again, or a day has gone (then the owner has had the warning that long)."""
        for part in list((self.ov.settings.get("hand_back_due") or {}).keys()):
            if part in self._leaving_parts():
                continue  # a hand-back or release is on its way right now: it has the word
            async with self._lock():
                d = (self.ov.settings.get("hand_back_due") or {}).get(part)  # read again: it may have changed meanwhile
                now_t = time.time()
                if (not isinstance(d, dict) or not (d.get("calls") or d.get("owner_retry")) or self.mode(part) == "control"
                        or now_t - float(d.get("since") or 0) > self.HAND_BACK_GIVE_UP_S):
                    self._due_set(part, None)  # controlled again (its round sets it), or given up after a day
                    continue
                if (part in getattr(self, "testing", set()) or part in self._leaving_parts() or now_t < float(d.get("next") or 0)
                        or self.axle_hold(part)):
                    continue  # (in an Axle event: put back when it ends)
                calls = self._safe_back(d.get("calls") or [])  # (one kept by an older version may hold a sale)
                if d.get("owner_retry"):
                    self.__dict__.setdefault("_owner_missing", set()).discard(part)
                    calls = calls + self._clamp(self._owner_back(part))  # read again: what is back now is written
                # Changed by the owner since (a charge time set by hand, #454): theirs, never written over again
                left = list(d.get("left") or [])
                left += [e for e in self._changed_since(calls, d.get("took") or {}) if e not in left]
                if left:
                    calls = [c for c in calls if (c.get("data") or {}).get("entity_id") not in left]
                    d = {**d, "left": left}
                before = self._shown(calls)
                res = await self._send(calls, force=bool(d.get("owner_retry"))) if calls else "ok"
                if res == "ok" and part in self.__dict__.get("_owner_missing", set()):
                    res = "waiting"  # still a control away
                if res == "ok":
                    _LOGGER.info("%s: back to normal now confirmed", part)
                    self._due_set(part, None)
                    self._owner_done(part, left)
                else:
                    tries = int(d.get("tries") or 0) + 1
                    self._due_set(part, {**d, "took": self._took_back(calls, before, d.get("took")), "tries": tries, "next": time.time() + (60 if tries < 10 else 600)})

    def _due_set(self, part: str, entry: dict[str, Any] | None) -> None:
        """Change one battery's entry only - the others are read fresh, so one battery never wipes another's."""
        due = dict(self.ov.settings.get("hand_back_due") or {})
        if entry is None:
            if due.pop(part, None) is None:
                return
        else:
            due[part] = entry
        self.ov.save({"hand_back_due": due})

    def _guard(self, part: str, want: dict[str, Any]) -> dict[str, Any]:
        """The last check before anything is written to a battery - apart from the plan, so a mistake in the plan (or
        anything that comes later) can't send an order outside the battery's own limits. The power is kept within what
        the battery and the grid connection allow; an order that breaks a rule (grid charging turned off, quiet hours,
        selling from the battery off, at its lowest or highest level, the battery's level unknown, over the main fuse
        already) becomes "normal" - the inverter's own way - and the reason is logged."""
        intent, ctx = want.get("intent"), dict(want.get("ctx") or {})
        if intent == "normal":
            return want
        why = None
        f = self.ov.flow() or {}
        soc = _num(f.get("soc"))
        eng = getattr(self, "engine", None)
        # The same rules for every battery (bat2, bat3 … too): each by its own level where it is known
        bat = eng.settings() if eng and self.is_battery(part) else None
        packs = f.get("batteries") or []
        own_unknown = False
        if packs:
            try:
                own = _num(packs[0 if part == "battery" else int(part[3:]) - 1].get("soc"))
            except (ValueError, IndexError, AttributeError):
                own = None
            # This battery's own level can't be read (its Modbus link dropped, #119) while the others plan on: it is
            # held - never left charging or discharging on an order meant for a level nobody sees
            own_unknown = own is None and self.is_battery(part) and intent in ("charge", "export")
            soc = own if own is not None else soc
        gone = getattr(self.ov, "gone_roles", lambda: {})() if hasattr(self.ov, "gone_roles") else {}
        if intent not in ("hold", "charge", "export"):
            why = f"unknown order {intent!r}"
        elif gone:
            why = "a chosen sensor is gone: " + ", ".join(e for ids in gone.values() for e in ids)
        elif soc is None:
            why = "the battery's level is unknown"
        elif bat is not None:
            tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
            if intent == "charge":
                ra = getattr(self.ov, "phase_room_a", lambda: None)()
                from .phases import VOLT, battery_phases

                now_a = max(0.0, _num(f.get("battery")) or 0.0) / (VOLT * battery_phases(bat.max_charge_kw, (getattr(self, "entities", None) or {}).get("battery")))
                if not bat.grid_charge:
                    why = "charging from the grid is turned off"
                elif datetime.now(tz).hour in bat.quiet:
                    why = "quiet hours"
                elif soc >= bat.grid_max_soc + 1:
                    why = "already above the grid charging limit"
                elif ra is not None and ra + now_a < 0:
                    why = "the busiest phase is over the main fuse even without the battery"
            elif intent == "export":
                if not bat.export:
                    why = "selling from the battery is turned off"
                elif soc <= bat.min_soc:
                    why = "at its lowest level"
            if why is None and part == "battery":  # (the power limits are the main battery's)
                cap_kw = bat.max_charge_kw if intent == "charge" else bat.max_discharge_kw
                if (pw := _num(ctx.get("power_w"))) is not None:
                    ctx["power_w"] = round(min(max(pw, 0.0), cap_kw * 1000))
                if (r := _num(ctx.get("rate"))) is not None:
                    ctx["rate"] = round(min(max(r, 0.0), 100.0))
                if (ew := _num(ctx.get("export_w"))) is not None:
                    lim = bat.export_limit_kw * 1000 if bat.export_limit_kw else cap_kw * 1000
                    ctx["export_w"] = int(min(max(ew, 0.0), lim))
        if why is None and own_unknown and (self.profile_steps(part) or {}).get("hold"):
            why = "its own level is unknown - held"
            seen = self.__dict__.setdefault("_refused", {})
            if seen.get(part, (None, None))[1] != why:
                _LOGGER.warning("%s: %s not sent - %s", part, intent, why)
            seen[part] = (time.time(), why)
            return {**want, "intent": "hold", "ctx": ctx}
        if why is None and own_unknown:
            why = "its own level is unknown"
        if why is None:
            return {**want, "ctx": ctx}
        seen = self.__dict__.setdefault("_refused", {})  # not "guarded": that is the method status() calls
        if seen.get(part, (None, None))[1] != why:
            _LOGGER.warning("%s: %s not sent - %s; the battery runs as normal", part, intent, why)
        seen[part] = (time.time(), why)
        return {**want, "intent": "normal", "ctx": ctx}

    def _leaving_parts(self) -> set[str]:
        if getattr(self, "_leaving", None) is None:
            self._leaving = set()
        return self._leaving

    def _leaves(self, part: str) -> bool:
        """Is this part on its way out of control (a hand-back, the end of a trial)? Then nothing more is written."""
        return part in self._leaving_parts() or self.mode(part) != "control"

    def _charger_hand_back(self, part: str) -> list[dict[str, Any]]:
        return adapters.charger_hand_back(self.platforms.get(part), self.entities.get(part, []))

    def set_mode(self, part: str, mode: str) -> None:
        modes = dict(self.ov.settings.get("control") or {})
        if mode == "control" and self.mode(part) != "control" and part != "generator":
            # Taking over: the owner's own settings are written down at the first round, before anything is sent
            pending = sorted(set(self.ov.settings.get("owner_pending") or []) | {part})
            self.ov.save({"owner_pending": pending})
        elif mode != "control" and part in (self.ov.settings.get("owner_pending") or []):
            self.ov.save({"owner_pending": [p for p in self.ov.settings.get("owner_pending") or [] if p != part]})
        modes[part] = mode
        due = dict(self.ov.settings.get("hand_back_due") or {})
        if mode == "control" and due.pop(part, None) is not None:
            self.ov.save({"control": modes, "hand_back_due": due})  # controlled again: its round sets the battery
        else:
            self.ov.save({"control": modes})
        self._leaving_parts().discard(part)  # the mode is now what it is: no longer on its way out
        self.last.pop(part, None)  # act again at once

    async def _car_limit(self) -> None:
        """The car's own charge limit raised to Energy Pilot's target while it charges here, the owner's back after
        (carlimit.py, #171). Only with the car in control and Energy Pilot steering it (not a supplier's car)."""
        from . import carlimit

        try:
            mem = self.ov.settings.get("ev_limit") or {}
            ev = self.ov.ev() if hasattr(self.ov, "ev") else None
            steering = ev is not None and self.mode("car") == "control" and not self.blocked("car")
            ent = mem.get("entity") or (carlimit.find(self.ha.states, self.registry, self.ov.role("ev_soc")) if steering else None)
            if not ent:
                return
            before = dict(mem)
            plugged = bool((self.ov.flow() or {}).get("plug")) if steering else False
            todo = carlimit.calls(ent, self.ha.states, plugged, (ev or {}).get("target") if steering else None, mem)
            for c in todo:
                await self.ha.call_service(c["domain"], c["service"], dict(c["data"]))
                _LOGGER.info("The car's charge limit %s set to %s", ent, c["data"]["value"])
            if mem != before:
                self.ov.save({"ev_limit": dict(mem)})
        except Exception:  # noqa: BLE001 - the car's limit never stops the rest of the round
            _LOGGER.debug("Car limit failed", exc_info=True)

    async def _supplier_car_back(self) -> None:
        """Intelligent Octopus Go found while Energy Pilot controlled the car: the charger is given back to its own
        smart charging once (an Ohme left "paused" by Energy Pilot would miss Octopus' slots - #193)."""
        try:
            back = self.mode("car") == "control" and self.blocked("car") == "supplier_car"
        except (AttributeError, KeyError, TypeError):
            return
        done = bool(self.ov.settings.get("supplier_car_back"))
        if not back:
            if done:
                self.ov.save({"supplier_car_back": False})  # off IOG (or taken over on purpose): ready for next time
            return
        if done:
            return
        calls = self._clamp(self._charger_hand_back("car"))
        if not calls or await self._send(calls, force=True) == "ok":
            self.ov.save({"supplier_car_back": True})
            _LOGGER.info("Intelligent Octopus Go: the car is left to Octopus and the charger")

    def blocked(self, part: str) -> str | None:
        """Why the engine may not control this part (None: it may)."""
        if self.is_battery(part) and self.ov.role("battery_plan") and not self.ov.settings.get("battery_takeover"):
            return "other_system"  # another system plans the battery: never two at once
        if self.is_battery(part) and not self.profile_steps(part):
            return "no_profile"
        if self.is_battery(part) and adapters.missing(self.check(part)):
            return "missing_controls"
        if self.is_battery(part) and supplier_runs_battery(self.ha.states) and not self.ov.settings.get("supplier_ok"):
            return "supplier"  # Octopus Intelligent Flux runs the battery itself: two at once would fight
        if self.is_battery(part) and self.ov.settings.get("offgrid"):
            return "offgrid"  # no grid to charge from: the inverter runs the battery, the engine runs the generator
        if part == "generator" and not self.ov.role("generator_switch"):
            return "no_generator"
        if part == "car" and supplier_runs_car(self.ha.states) and not self.ov.settings.get("supplier_car_ok") \
                and not other_car_in(self.ov.settings, self.ha.states):
            return "supplier_car"  # Intelligent Octopus Go: Octopus (with the charger) charges the car in its own slots (#193)
        if part.startswith("car") and not self._can_drive(part):
            return "no_charger"
        return None

    # ---------- what the controls are ----------

    def no_grid_charge(self) -> bool:
        """This battery can't charge from the grid: its profile says so (EcoFlow PowerStream), or it is a GoodWe of the
        older BP family - the GoodWe library can't set its grid charging yet (#120)."""
        key = self.profile_key() or ""
        if (adapters.PROFILES.get(key) or {}).get("grid_charge") is False:
            return True
        return key == "goodwe" and bool(re.search(r"-BP\b", str(getattr(self, "model", None) or "")))

    def _battery_anchor(self, by_id: dict[str, Any]) -> str | None:
        """The sensor whose device has the inverter's controls: the battery's level - or its power, when the level is
        read through evcc (its device has evcc's controls, not the inverter's: "no controls" in the test). None when
        both are: the controls are then looked for by the profile's integration."""
        for role in ("battery_soc", "battery_power"):
            e = self.ov.role(role)
            if e and (by_id.get(e) or {}).get("platform") not in NOT_INVERTER:
                return e
        return None

    def _car_anchor(self, by_id: dict[str, Any]) -> str | None:
        """The sensor whose device has the charger's controls: the power sensor's - or, when that is a sum/group/template
        of several (no device), the plug's or the session's (a Zappi behind an "All EV power" group). A charger's own
        integration first: the car's power from a meter of its own (a Shelly EM in W, #200) and the plug from the Ohme
        - the Shelly's device has no charger controls (its relay must never be taken for the charger's)."""
        return charger_anchor(by_id, [self.ov.role(r) for r in ("ev_power", "ev_plug", "ev_session")])

    async def discover(self) -> None:
        """The inverter's and the charger's controls: select/number/switch/button entities on the same device."""
        try:
            entities = await self.ha.command({"type": "config/entity_registry/list"})
        except Exception:  # noqa: BLE001
            return
        by_id = {e["entity_id"]: e for e in entities}
        self._ent_reg = by_id  # (the setup for the developer: setupinfo.py)
        # Entity ids in the user's language: the integration's own key as a second name the profiles match too.
        adapters.ALIASES = {e["entity_id"]: a for e in entities if (a := adapters.alias_for(e["entity_id"], e.get("translation_key")))}
        self.phones = {e["entity_id"] for e in entities if e.get("platform") == "mobile_app"}  # phones and tablets
        try:
            devices = {d["id"]: d for d in await self.ha.command({"type": "config/device_registry/list"})}
            self._devices = devices
            dev = devices.get((by_id.get(self._battery_anchor(by_id) or "") or {}).get("device_id") or "") or {}
            parts = [x for x in (dev.get("model"), dev.get("model_id"), dev.get("name")) if x]
            self.model = " ".join(dict.fromkeys(parts)) or None  # "Growatt SPH", not "Growatt SPH Growatt SPH"
        except Exception:  # noqa: BLE001
            self.model = None
        try:  # the areas' names: taken out of the names sent to the developer (setupinfo.py)
            self._areas = [a.get("name") or "" for a in await self.ha.command({"type": "config/area_registry/list"})]
        except Exception:  # noqa: BLE001
            self._areas = []
        try:  # ... and the floors' (setupinfo.py)
            self._floors = [f.get("name") or "" for f in await self.ha.command({"type": "config/floor_registry/list"})]
        except Exception:  # noqa: BLE001
            self._floors = []
        try:
            svc = await self.ha.command({"type": "get_services"})
            self.services = {f"{d}.{n}" for d, names in svc.items() for n in names}
            self.service_fields = {f"{d}.{n}": set((v or {}).get("fields") or {}) for d, names in svc.items()
                                   for n, v in names.items() if isinstance(names, dict) and isinstance(v, dict)}
        except Exception:  # noqa: BLE001
            self.services = None
        for part, role in (("battery", "battery_soc"), ("car", "ev_power")):
            anchor = self._battery_anchor(by_id) if part == "battery" else self._car_anchor(by_id)
            def around(a: str | None, part: str = part) -> tuple[Any, Any, list[str]]:
                d = (by_id.get(a) or {}).get("device_id")
                pl = (by_id.get(a) or {}).get("platform")
                return d, pl, [e["entity_id"] for e in entities if not e.get("disabled_by") and e["entity_id"].split(".")[0] in ("select", "number", "switch", "button", "time")
                               and ((d and e.get("device_id") == d) or (pl and e.get("platform") == pl and pl not in GENERIC_PLATFORMS
                                                                         and not (part == "car" and d)))]

            dev, plat, found = around(anchor)
            if part == "battery" and (other := self.ov.role("battery_power")) and other != anchor \
                    and (by_id.get(other) or {}).get("platform") not in NOT_INVERTER:
                # The level from the battery's own BMS (an ESPHome board with a few switches of its own), the power from
                # the inverter: the controls are where a profile's are (#126-128: "no controls" on a Deye)
                d2, p2, f2 = around(other)
                if _profile_hits(f2) > _profile_hits(found):
                    dev, plat, found = d2, p2, f2
            # The charger: only its own device when it has one - Tuya, say, also has the air conditioner and the cat's
            # litter box, and their switches must never be taken for the charger's.
            if not found and anchor and part == "battery":  # MQTT inverters: same name prefix (never for a charger)
                prefix = anchor.split(".", 1)[1].split("_")[0]
                found = [e for e in self.ha.states if e.split(".")[0] in ("select", "number", "switch") and e.split(".", 1)[1].startswith(prefix + "_")]
            if part == "battery" and (not dev or plat in ("modbus", "template")):
                # mkaiser's Sungrow package (and YAML inverters like it): its battery controls are template selects
                # and numbers without a device - picked up by their fixed names.
                found += [e["entity_id"] for e in entities if not e.get("disabled_by") and e["entity_id"] not in found
                          and YAML_CONTROLS.match(e["entity_id"])]
                # (YAML helpers have no registry entry: from the states)
                found += sorted(e for e in self.ha.states if e not in found and e.startswith("input_") and YAML_CONTROLS.match(e))
            if part == "battery" and (not found or not _profile_hits(found)):
                # The battery read from one integration (SolaX's own, local; a Powerwall's local one - #149) and steered
                # through another (SolaX Modbus; Teslemetry) on a device of its own: the controls of the chosen
                # profile's integration - or of the one inverter integration here that has controls.
                p = adapters.PROFILES.get(self.ov.settings.get("inverter_profile") or "") or {}
                chosen = p.get("platform") or self.ov.settings.get("inverter_profile")
                alt = {pl: k for k, q in adapters.PROFILES.items() for pl in q.get("steered_by", ())}  # Teslemetry -> tesla
                known = {k for k in adapters.PROFILES} | {q.get("platform") for q in adapters.PROFILES.values() if q.get("platform")} | set(alt)
                ctl = [e for e in entities if not e.get("disabled_by") and e["entity_id"].split(".")[0] in ("select", "number", "switch", "button", "time")
                       and e.get("platform") in known and e.get("platform") not in GENERIC_PLATFORMS]
                have = {e.get("platform") for e in ctl}
                mine = sorted(pl for pl in have if alt.get(pl) and alt[pl] == (self.ov.settings.get("inverter_profile") or alt[pl]))
                # Not chosen: only an integration whose controls a profile fits - a HomeWizard P1 meter's and Energy
                # Sockets' switches (the washer's socket) were taken for the battery's controls once HomeWizard had a
                # profile of its own (#174); one that fits among several is taken too.
                fit = sorted(pl for pl in have if adapters.guess_profile([e["entity_id"] for e in ctl if e.get("platform") == pl], {pl}))
                pick = chosen if chosen in have else mine[0] if mine else (fit[0] if len(fit) == 1 else None)
                if pick and found and not _profile_hits([e["entity_id"] for e in ctl if e.get("platform") == pick]):
                    pick = None  # nothing better there: the anchor's own device as it was
                if pick:
                    found = [e["entity_id"] for e in ctl if e.get("platform") == pick]
                    plat = pick
            if part == "battery" and found and not (dev and any((by_id.get(e) or {}).get("device_id") == dev for e in found)):
                # The level from another integration (Predbat's sensors, a template) and the controls found by their
                # integration: the controls' own device, for services that want it (GivEnergy Local's timed charge
                # was sent with an empty device_id and never charged - #197)
                counts: dict[str, int] = {}
                for e in found:
                    if (d := (by_id.get(e) or {}).get("device_id")):
                        counts[d] = counts.get(d, 0) + 1
                if counts:
                    dev = max(counts, key=lambda d: counts[d])
            if part == "battery" and (p := adapters.PROFILES.get(self.ov.settings.get("inverter_profile") or "")) \
                    and not adapters.PROFILES[self.ov.settings["inverter_profile"]].get("platform"):
                # The profile picked by hand, its controls on another device than the level's (#175: the level from a
                # BMS sensor without a device - an Enphase Envoy's switches were taken instead of the Deye's ESPHome)
                pats = {st[0] for k in ("normal", "hold", "charge") for st in p.get(k, []) if st[1] != "service"}
                have = sum(1 for pt in pats if any(adapters.hit(pt, e) for e in found))
                if have < max(1, len(pats) // 2) and (best := _chosen_device(p, entities)):
                    dev, plat, found = best
            if part == "battery":
                # Controls on more than one inverter (two Deye in parallel, a cascade of Huawei): which ones are
                # shown, and once the owner picked one, only that one's (and the devices right above and below it).
                by_dev: dict[str, int] = {}
                for e in found:
                    if (d := (by_id.get(e) or {}).get("device_id")):
                        by_dev[d] = by_dev.get(d, 0) + 1
                devs = getattr(self, "_devices", None) or {}
                pick = self.ov.settings.get("battery_control_device")
                # One inverter split into sub-devices (Growatt Modbus: "Growatt", "Growatt Battery", "Growatt Grid",
                # #444) is one inverter: asked only between real inverters - each shown by its main device
                from . import batteries as _bat

                inv = _bat.inverters(devs, list(by_dev) + ([dev] if dev else []))
                by_inv: dict[str, int] = {}
                for d, n in by_dev.items():
                    by_inv[inv[d]] = by_inv.get(inv[d], 0) + n
                self.control_devices = [{"id": d, "name": (devs.get(d) or {}).get("name_by_user") or (devs.get(d) or {}).get("name") or d,
                                         "n": n, "soc": d == inv.get(dev, dev)} for d, n in sorted(by_inv.items())] if len(by_inv) > 1 else []
                if pick and pick in by_dev and pick not in by_inv:
                    pick = inv[pick]  # picked before 1.68 as a sub-device: its inverter
                if pick and (len(by_inv) <= 1 or pick not in by_inv):
                    pick = None  # one inverter only (an old pick of its sub-device narrows nothing), or the pick is gone
                if pick:
                    by_dev = {d: n for d, n in by_dev.items() if inv[d] == pick}
                    by_dev.setdefault(pick, 0)  # (the inverter's main device may hold no control itself)
                if pick and pick in by_dev:
                    near = {pick, (devs.get(pick) or {}).get("via_device_id")} | {d for d, i in devs.items() if i.get("via_device_id") == pick} \
                        | {d for d in by_dev if inv.get(d) == pick}
                    found = [e for e in found if (by_id.get(e) or {}).get("device_id") in near]
                    dev = pick  # its services (Huawei, GivEnergy) are sent to this one too
                    pd = devs.get(pick) or {}
                    self.model = " ".join(dict.fromkeys(x for x in (pd.get("model"), pd.get("model_id"), pd.get("name")) if x)) or self.model
            # The anchor's own device first: with two inverters on one integration (a Kostal G3 and a Plenticore Plus)
            # a profile's pattern then finds this one's controls, not whichever sorts first.
            own = {e["entity_id"] for e in entities if dev and e.get("device_id") == dev}
            if part == "car" and _deye_evse(own, by_id):
                plat = "deye_evse"  # the Deye charger through ha-solarman's own profile, not the inverter (#190)
            self.entities[part], self.platforms[part] = sorted(found, key=lambda e: (e not in own, e)), plat
            if part == "car":
                self.car_device = dev  # Easee's actions want the charger's device
                self.lone_ok["car"] = bool(dev)
                # No charger to control, but the car's own timer (#145, a BYD): charged through its start and end time
                from . import cartimer

                plain = plat not in adapters.CHARGER_SERVICES and not any(adapters.hit(adapters.CHARGER_CURRENT, e) for e in found)
                self.car_timer = cartimer.find(found) if plain else None
            if part == "battery":
                self.battery_device = dev  # for services that want the device (Huawei, GivEnergy)
                # The device its actions are sent to: growatt_modbus.set_battery_mode wants "the Growatt inverter
                # device" (its services.yaml, 2.0.11) - it finds the inverter through the device's config entry, so a
                # sub-device works too, but the inverter's main device is sent, not the "Growatt Battery" the level is
                # on (#444). battery_device itself stays: the battery's own sensors (temperature) are found on it.
                from . import batteries as _bat

                self.service_device = _bat.inverter_of(getattr(self, "_devices", None) or {}, dev) if plat == "growatt_modbus" and dev else None
                # (also with a device picked by hand - #270: the EMMA picked, and Huawei refused "stop forcible charge")
                if plat == "huawei_solar":
                    # Huawei's forcible services want the Batteries device - the level may come from the EMMA or the
                    # inverter (#223: "Could not retrieve Huawei Solar device"): the device of its battery controls
                    # (#225: the battery's numbers can sit on the Inverter device - its "stop forcible charge" button
                    # is always on the Batteries device, so that one first)
                    bdev = next(((by_id.get(e) or {}).get("device_id") for pat in (r"button\..*stop_forcible_charge$", r"number\..*maximum_discharging_power$")
                                 for e in sorted(found) if re.search(pat, e) and (by_id.get(e) or {}).get("device_id")), None)
                    # A selected Batteries device is already the correct service target. The power
                    # number used for discovery can belong to its parent inverter instead.
                    selected_battery = pick if pick in by_dev and (devs.get(pick) or {}).get("model") == "Batteries" else None
                    self.battery_device = selected_battery or bdev or dev
                    # The EMMA's own device: its TOU periods are set on it (the fallback charge behind an EMMA)
                    self.emma_device = next(((by_id.get(e) or {}).get("device_id") for e in sorted(by_id)
                                             if re.search(r"^select\..*emma_ess_control_mode$", e)), None)
                d = (devices or {}).get(dev or "") if "devices" in dir() else None
                self.battery_serial = (d or {}).get("serial_number") or ""  # Alpha ESS wants the serial

        await self._read_registers()
        self._mend_wrong_profile()

        # The extra chargers: the controls on the device of their power (or plug) sensor.
        from . import chargers

        for part, c in zip(self.car_parts(), chargers.extras(self.ov.settings)):
            anchor = charger_anchor(by_id, [c.get("power"), c.get("plug"), c.get("session")])
            dev = (by_id.get(anchor) or {}).get("device_id")
            plat = (by_id.get(anchor) or {}).get("platform")
            found = [e["entity_id"] for e in entities if not e.get("disabled_by") and dev and e.get("device_id") == dev
                     and e["entity_id"].split(".")[0] in ("select", "number", "switch", "button", "time")]
            if _deye_evse(found, by_id):
                plat = "deye_evse"  # (#190, as for the first charger)
            self.entities[part], self.platforms[part], self.car_devices[part] = sorted(found), plat, dev
            self.lone_ok[part] = bool(dev)

        # The switch chosen for a charger (Settings → Car → Control): it starts and stops the car, and a current
        # control on its device (Tuya Local, ESPHome …) sets the speed. Only charging switches are offered.
        skip = {d for d in [getattr(self, "battery_device", None)] if d}
        self.registry = entities  # for Settings → Runs cheaply (what to pick from)
        self._chosen_switches(entities, by_id, skip)
        self._charger_relatives(entities)  # after the chosen switch: its device's list is the one completed
        self._chosen_currents(entities, by_id, skip)  # last: the picked current is used whatever was found
        try:
            from . import things as _things

            taken = {x for t in (self.ov.settings.get("things") or []) for x in (t.get("switch"), t.get("start"), t.get("power")) if x}
            taken |= {x for x in (self.ov.role("ev_power"), self.ov.role("battery_power"), self.ov.role("house_power")) if x}
            taken |= {t["lock"] for t in (self.ov.settings.get("things") or []) if t.get("lock")}
            self.thing_candidates = _things.find(entities, self._devices, self.ha.states, taken,
                                                 list(self.ov.settings.get("things_dismissed") or []))
            from . import heatpump as _hp

            if not any(t.get("kind") == "heatpump" for t in (self.ov.settings.get("things") or [])):
                # a heat pump first: it uses the most, and is offered only where one is clearly there
                self.thing_candidates = _hp.find(entities, self._devices, self.ha.states, taken,
                                                 list(self.ov.settings.get("things_dismissed") or [])) + self.thing_candidates
        except Exception:  # noqa: BLE001
            self.thing_candidates = []
        self.discovered = True

        # The extra batteries: the controls of the inverter their level sensor sits on.
        from . import batteries

        for part, bt in zip(self.bat_parts(), batteries.extras(self.ov.settings)):
            reg = by_id.get(bt.get("soc")) or {}
            dev, plat = reg.get("device_id"), reg.get("platform")
            devs = getattr(self, "_devices", None) or {}
            # Its own device and the devices under it only - never another inverter's of the same integration: Growatt
            # Server gives an SPH no controls of its own, and a MIN's on the same account were taken for it (#428).
            # Its device's parent too, when that one is no hub shared by several inverters (SolaX Modbus: an SPH's VPP
            # controls on a device "connected via" it, #442) - or the device the owner picked for it (and those under it).
            pick = bt.get("control_device") if isinstance(bt.get("control_device"), str) and bt.get("control_device") in devs else None
            main_devs = {x for x in [getattr(self, "battery_device", None), (by_id.get(self.ov.role("battery_soc") or "") or {}).get("device_id")] if x}
            near = batteries.control_near(devs, entities, dev, pick, main_devs)
            if near and not near & main_devs:
                # this battery's own inverter: its controls are never battery 1's too (the same integration found them
                # for battery 1 - an SPH's VPP controls sat in a MIN's list, #442)
                self.entities["battery"] = [e for e in self.entities.get("battery", []) if (by_id.get(e) or {}).get("device_id") not in near]
            same = plat and plat not in ("mqtt", "template") and plat != self.platforms.get("battery") and not pick
            found = [e["entity_id"] for e in entities if not e.get("disabled_by") and e["entity_id"].split(".")[0] in ("select", "number", "switch", "button", "time")
                     and ((near and e.get("device_id") in near) or (same and e.get("platform") == plat and not (dev and e.get("device_id"))))]
            self.__dict__.setdefault("bat_devices", {})[part] = batteries.control_devices(devs, entities, plat, near)
            if pick:
                dev = pick  # its services and model are the picked device's
            d = devs.get(dev or "")
            # the owner's own name for the device first: two "Marstek Venus Modbus" told apart (#119)
            model = " ".join(dict.fromkeys(x for x in ((d or {}).get("name_by_user"), (d or {}).get("model"), (d or {}).get("model_id"), (d or {}).get("name")) if x)) or None
            self.entities[part], self.platforms[part] = sorted(found), plat
            self.bat_info[part] = {"device": dev or "", "model": model, "serial": (d or {}).get("serial_number") or ""}

    def _chosen_switches(self, entities: list[dict[str, Any]], by_id: dict[str, dict[str, Any]], skip: set[str]) -> None:
        from . import chargers

        more = chargers.extras(self.ov.settings)
        anchors = [self.ov.role("ev_power"), self.ov.role("ev_plug")] + [x for c in more for x in (c.get("power"), c.get("plug"))]
        for b in (self.ov.settings.get("batteries") or []):
            if isinstance(b, dict) and (d := (by_id.get(b.get("soc") or "") or {}).get("device_id")):
                skip.add(d)
        self.switch_options = chargers.switch_options(entities, self._devices, self.ha.states, [a for a in anchors if a], skip)
        chosen = {"car": self.ov.settings.get("ev_switch")} | {p: c.get("switch") for p, c in zip(self.car_parts(), more)}
        # A relay in front of the charger (#274: a Shelly on a contactor, the go-e behind it only online once powered)
        relays = {"car": self.ov.settings.get("ev_relay")} | {p: c.get("relay") for p, c in zip(self.car_parts(), more)}
        self.relays = {p: r for p, r in relays.items() if isinstance(r, str) and r in by_id and r != chosen.get(p)}
        self.chosen = {}
        # (also one the owner disabled: it was still shown as in use and nothing else could be picked, report 402)
        gone = [p for p, sw in chosen.items() if isinstance(sw, str) and sw and by_id
                and ((sw not in by_id and sw not in self.ha.states) or (by_id.get(sw) or {}).get("disabled_by"))]
        if gone:
            # The chosen switch is gone from Home Assistant (its integration removed): forgotten, so the charger's
            # own controls are found again by themselves - it was kept and shown as in use (#318)
            upd: dict[str, Any] = {}
            if "car" in gone:
                upd["ev_switch"] = None
            if any(p != "car" for p in gone):
                ext = [p for p in self.car_parts()]
                lst = [dict(c) if isinstance(c, dict) else c for c in (self.ov.settings.get("chargers") or [])]
                live = [c for c in lst if isinstance(c, dict) and (c.get("power") or c.get("plug"))]
                for p, c in zip(ext, live):
                    if p in gone:
                        c["switch"] = None
                upd["chargers"] = lst
            _LOGGER.info("The chosen charger switch is gone from Home Assistant or disabled - finding the charger's controls again (%s)", ", ".join(gone))
            self.ov.save(upd)
            chosen = {p: (None if p in gone else sw) for p, sw in chosen.items()}
        for part, sw in chosen.items():
            reg = by_id.get(sw or "")
            if not reg or reg.get("platform") == "energy_pilot":
                # (Energy Pilot's own "Charge now" chosen as the charger's switch: it only switched itself and the
                # charger's own Start/Stop were never used - a Growatt THOR, #348; its own controls are found instead)
                continue
            dev = reg.get("device_id")
            # A known charger integration (Wallbox, Zaptec, Peblar …) keeps its own way even with its switch chosen by
            # hand - the generic way paused a Wallbox and lost Zaptec's services. Else the switch and a current control.
            plat = reg.get("platform") if reg.get("platform") in adapters.CHARGER_SERVICES else None
            if plat is None and self.platforms.get(part) in adapters.CHARGER_SERVICES:
                # The owner's own start/stop switch (a template, a script) beside a known charger (Easee): the
                # charger keeps its own way - current, pause, resume - and the switch is used as well.
                self.entities[part] = sorted(set(self.entities.get(part) or []) | {sw})
                self.chosen[part] = sw
                continue
            kinds = r"(number|select|switch|button)\." if plat else r"(number|select)\."
            own = [e["entity_id"] for e in entities if not e.get("disabled_by") and dev and e.get("device_id") == dev
                   and re.match(kinds, e["entity_id"])]
            self.entities[part] = sorted(set(own) | {sw})
            self.platforms[part], self.chosen[part] = plat, sw
            if part == "car":
                self.car_device = dev
            else:
                self.car_devices[part] = dev

    def _can_drive(self, part: str) -> bool:
        """A charger can be run: by its integration's own actions, a switch, or a current control."""
        if self.platforms.get(part) in adapters.CHARGER_SERVICES:
            return True
        ents = self.entities.get(part) or []
        return bool(self.auto_switch(part)) or bool(adapters.charger_buttons(ents)) or bool((getattr(self, "currents", None) or {}).get(part)) \
            or any(re.search(adapters.CHARGER_CURRENT, e) for e in ents)

    def _chosen_currents(self, entities: list[dict[str, Any]], by_id: dict[str, dict[str, Any]], skip: set[str]) -> None:
        """The current control picked for a charger (Settings → Car → Current, #233): a number or a list (select)
        that sets the charging current - used instead of the one guessed by its name. One gone from Home Assistant
        or disabled is forgotten, as a chosen switch is (#318, #402): the charger's own is found again."""
        from . import chargers

        more = chargers.extras(self.ov.settings)
        devs = {"car": getattr(self, "car_device", None)} | {p: (getattr(self, "car_devices", None) or {}).get(p) for p in self.car_parts()}
        self.current_options = chargers.current_options(entities, self.ha.states, {d for d in devs.values() if d}, skip)
        self.phase_options = chargers.phase_options(entities, self.ha.states, {d for d in devs.values() if d})
        picked = {"car": self.ov.settings.get("ev_current")} | {p: c.get("current") for p, c in zip(self.car_parts(), more)}
        self.currents = {}
        gone = [p for p, e in picked.items() if isinstance(e, str) and e and by_id
                and ((e not in by_id and e not in self.ha.states) or (by_id.get(e) or {}).get("disabled_by"))]
        if gone:
            upd: dict[str, Any] = {}
            if "car" in gone:
                upd["ev_current"] = None
            if any(p != "car" for p in gone):
                lst = [dict(c) if isinstance(c, dict) else c for c in (self.ov.settings.get("chargers") or [])]
                live = [c for c in lst if isinstance(c, dict) and (c.get("power") or c.get("plug"))]
                for p, c in zip(self.car_parts(), live):
                    if p in gone:
                        c["current"] = None
                upd["chargers"] = lst
            _LOGGER.info("The chosen charger current is gone from Home Assistant or disabled - finding the charger's own again (%s)", ", ".join(gone))
            self.ov.save(upd)
            picked = {p: (None if p in gone else e) for p, e in picked.items()}
        for part, e in picked.items():
            if isinstance(e, str) and re.match(r"(number|select)\.", e):
                self.currents[part] = e
                self.entities[part] = sorted(set(self.entities.get(part) or []) | {e})

    def current_used(self, part: str) -> str | None:
        """The current control this charger is set with now - picked, or found by itself (#233)."""
        return (getattr(self, "currents", None) or {}).get(part) or adapters.found_current(
            (getattr(self, "entities", None) or {}).get(part) or [], (getattr(self, "platforms", None) or {}).get(part))

    def _charger_relatives(self, entities: list[dict[str, Any]]) -> None:
        """A known charger whose control sits on a device next to it: Zaptec's current on its installation (the device
        above the charger), OCPP's start/stop on the connector (a device under the station). Only what its own device
        lacks, of the same integration - from a device under it only when exactly one has it. A charger that has it
        all on its own device is left exactly as it was."""
        devices = getattr(self, "_devices", None) or {}
        for part in ["car", *self.car_parts()]:
            plat = self.platforms.get(part)
            dev = self.car_device if part == "car" else self.car_devices.get(part)
            prof = adapters.CHARGER_SERVICES.get(plat or "")
            if not prof or not dev or dev not in devices:
                continue
            own = self.entities.get(part) or []
            pats = {st[0] for steps in prof.values() if isinstance(steps, list) for st in steps if st[1] != "service"}
            missing = [pt for pt in pats if not any(adapters.hit(pt, e) for e in own)]
            if not missing:
                continue
            parent = devices[dev].get("via_device_id")
            grand = (devices.get(parent) or {}).get("via_device_id") if parent else None  # Zaptec 0.7: charger, circuit, installation
            children = {d for d, info in devices.items() if info.get("via_device_id") == dev}
            ctl = [e for e in entities if not e.get("disabled_by") and e.get("platform") == plat
                   and e["entity_id"].split(".")[0] in ("select", "number", "switch", "button", "time")]
            taken = {e for other, ents in self.entities.items() if other != part for e in ents}  # another car's: never
            ctl = [e for e in ctl if e["entity_id"] not in taken]
            add = []
            below: dict[str, list[str]] = {}
            for pt in missing:
                up = [e["entity_id"] for up_dev in (parent, grand) if up_dev for e in ctl
                      if e.get("device_id") == up_dev and adapters.hit(pt, e["entity_id"])]
                if up:
                    add.append(up[0])
                    continue
                for e in ctl:
                    if e.get("device_id") in children and adapters.hit(pt, e["entity_id"]):
                        below.setdefault(e["device_id"], []).append(e["entity_id"])
            if len(below) == 1:  # all from one connector - never start on one and stop on another
                add += next(iter(below.values()))
            if add:
                self.entities[part] = sorted(set(own) | set(add))

    def _shared_circuit(self, part: str) -> bool:
        """An Easee that shares its circuit with another Easee (the same site and circuit on their status sensors):
        the circuit's limit is then left alone - written for one car, it would slow the other one down."""
        if getattr(self, "platforms", {}).get(part) != "easee":
            return False
        dev = getattr(self, "car_device", None) if part == "car" else getattr(self, "car_devices", {}).get(part)
        reg = getattr(self, "_ent_reg", None) or {}
        states = getattr(getattr(self, "ha", None), "states", None) or {}

        def circuit(entity_id: str) -> tuple | None:
            a = (states.get(entity_id) or {}).get("attributes") or {}
            site, c = a.get("site_id", a.get("site.id")), a.get("circuit_id", a.get("circuit.id"))
            return (site, c) if site not in (None, "") and c not in (None, "") else None  # unknown is never "the same"

        status = [(e, r.get("device_id")) for e, r in reg.items() if r.get("platform") == "easee" and r.get("translation_key") == "easee_status"]
        mine = next((circuit(e) for e, d in status if d == dev), None)
        return mine is not None and any(d != dev and circuit(e) == mine for e, d in status)

    def car_model(self, soc_entity: str | None = None) -> str | None:
        """The car's make and model from its own integration's device ("Renault Megane E-Tech") - never the name the
        owner gave it. For the shared car sizes (common "cars")."""
        e = soc_entity or self.ov.role("ev_soc")
        dev = (getattr(self, "_devices", None) or {}).get(((getattr(self, "_ent_reg", None) or {}).get(e or "") or {}).get("device_id") or "") or {}
        mk, md = str(dev.get("manufacturer") or "").strip(), str(dev.get("model") or "").strip()
        if not md:
            return None
        name = md if mk and md.lower().startswith(mk.lower()) else f"{mk} {md}".strip()
        return name[:60]

    def onoff(self, part: str) -> bool:
        """A charger that can only be switched on and off (a Shelly, a smart plug, or an Ohme / evcc / zappi through
        its integration's mode): full power or nothing. A current picked in the settings (#233): never."""
        if (getattr(self, "currents", None) or {}).get(part):
            return False
        if getattr(self, "platforms", {}).get(part) in adapters.CHARGER_SERVICES:
            return bool(adapters.CHARGER_SERVICES[self.platforms[part]].get("onoff"))
        ents = getattr(self, "entities", {}).get(part) or []
        return bool(ents) and not any(adapters.hit(adapters.CHARGER_CURRENT, e) or adapters.hit(adapters.CHARGER_CURRENT_SELECT, e) for e in ents)

    def _cur_every(self, c: dict[str, Any]) -> int:
        """The least time between two changes of this charger's current (its platform's "current_every_s"), else 0."""
        if not self._car_current(c):
            return 0
        e = c["data"]["entity_id"]
        for part, ents in (getattr(self, "entities", {}) or {}).items():
            if part.startswith("car") and e in (ents or []):
                return int((adapters.CHARGER_SERVICES.get((getattr(self, "platforms", {}) or {}).get(part) or "") or {}).get("current_every_s") or 0)
        return 0

    def _cur_waits(self, c: dict[str, Any]) -> bool:
        """This charger current may not be changed yet."""
        return self._car_current(c) and (self.__dict__.get("_cur_wait") or {}).get(c["data"]["entity_id"], 0) > time.time()

    def _car_current(self, c: dict[str, Any]) -> bool:
        """Is this call a charger's current limit?"""
        e = (c.get("data") or {}).get("entity_id")
        return c.get("domain") == "number" and isinstance(e, str) and any(
            e in (v or []) for k, v in (getattr(self, "entities", {}) or {}).items() if k.startswith("car"))

    def auto_switch(self, part: str) -> str | None:
        """The switch this charger is started and stopped with now - chosen, or found by itself."""
        ents = self.entities.get(part) or []
        return self.chosen.get(part) or adapters.charger_switch(ents, self.lone_ok.get(part, False))

    def _extra_battery(self, part: str) -> dict[str, Any]:
        from . import batteries

        more = batteries.extras(self.ov.settings)
        i = self.bat_parts().index(part) if part in self.bat_parts() else -1
        return more[i] if 0 <= i < len(more) else {}

    def _solarman_ctx(self) -> dict[str, str]:
        """The battery's Solarman device, for values that must go in one register write (a Sofar G3, #298)."""
        dev = getattr(self, "battery_device", None)
        if (getattr(self, "platforms", None) or {}).get("battery") != "solarman" or not dev \
                or registers.SOLARMAN_WRITE not in (getattr(self, "services", None) or set()):
            return {}
        fields = (getattr(self, "service_fields", None) or {}).get(registers.SOLARMAN_WRITE) or set()
        return {"solarman_device": dev, "solarman_field": "register" if fields and "address" not in fields and "register" in fields else "address"}

    async def _read_registers(self) -> None:
        """A Solarman inverter whose definition file lacks the profile's controls (a personalized or older YAML): its
        registers read, and each profile they fit can write them itself (registers.py). Read at most every half hour."""
        found: dict[str, dict[str, Any]] = {}
        self.regs_why = {}  # rebuilt every round (from the cache): never an old inverter's reason
        dev, model = getattr(self, "battery_device", None), str(self.model or "")
        svc = self.services or set()
        if self.platforms.get("battery") == "solarman" and dev and registers.SOLARMAN_WRITE in svc and registers.SOLARMAN_READ in svc:
            fields = self.service_fields.get(registers.SOLARMAN_WRITE) or set()
            field = "address" if "address" in fields or not fields else "register" if "register" in fields else "address"
            rfields = self.service_fields.get(registers.SOLARMAN_READ) or set()
            rfield = "address" if "address" in rfields or not rfields else "register"
            pool = self.entities.get("battery") or []
            whole = adapters.guess_profile(pool, {"solarman"}, self.model)
            wp = adapters.PROFILES.get(whole or "") or {}
            if whole and not adapters.missing(adapters.check({i: wp[i] for i in ("normal", "hold", "charge") if i in wp},
                                                             pool, wp.get("optional") or [], svc)):
                self.regs = {}  # a profile has all its controls as entities (a Sofar G3): its registers are never read
                return
            for key in registers.MAPS:
                p = adapters.PROFILES.get(key) or {}
                if not p.get("models") or not re.search(p["models"], model, re.I):
                    continue  # only the profiles made for this inverter's model
                steps = {i: p[i] for i in ("normal", "hold", "charge") if i in p}
                if not adapters.missing(adapters.check(steps, pool, p.get("optional") or [], svc)):
                    continue  # its integration has every control: nothing to write by register
                cache = self.__dict__.setdefault("_regs_at", {})
                at, got = cache.get((dev, key), (0.0, None))
                if time.time() - at > 1800:
                    got = await self._probe(key, dev, rfield)
                    cache[(dev, key)] = (time.time(), got)
                if got and got.get("controls"):
                    found[key] = {**got, "device": dev, "field": field}
                elif got:
                    self.regs_why[key] = got.get("why") or "values"
        self.regs = found

    async def _probe(self, key: str, dev: str, rfield: str) -> dict[str, Any] | None:
        """Each variant of the profile in turn: its identity read first (Deye's type register, Sofar's serial number),
        then only its own registers - the first whose identity and every value fit."""
        raw: dict[int, int] = {}
        domain, service = registers.SOLARMAN_READ.split(".", 1)

        async def read(addrs: list[int], svc: str = service) -> bool:
            for start, count in registers.blocks([a for a in addrs if a not in raw]):
                try:
                    res = await self.ha.call_service(domain, svc, {"device": dev, rfield: start, "count": count}, response=True)
                except Exception:  # noqa: BLE001 - asleep, offline, or not this variant's registers
                    _LOGGER.debug("Could not read registers %s+%s", start, count, exc_info=True)
                    return False
                data = (res or {}).get("response", res) if isinstance(res, dict) else None
                for k, v in (data or {}).items():
                    try:
                        raw[int(k)] = int(v)
                    except (TypeError, ValueError):
                        continue
            return True

        known = getattr(self, "battery_serial", "") or None
        read_any = False
        for variant in registers.MAPS[key]:
            ident = variant.get("identify")
            first = [ident[0]] if ident else list(range(variant["serial"][0], variant["serial"][0] + variant["serial"][1]))
            # Sofar's serial number is an input register (function 0x04): read with the input service where there is one
            inp = variant.get("serial_input") and not ident and registers.SOLARMAN_READ_INPUT in (self.services or set())
            ok = await read(first, registers.SOLARMAN_READ_INPUT.split(".", 1)[1] if inp else service)
            read_any = read_any or ok
            if not ok or not registers.identified(variant, raw, known):
                continue
            if not await read(registers.addresses(variant)):
                continue
            read_any = True
            if registers.pick(key, raw, known) is variant:
                _LOGGER.info("%s's missing controls are written to its registers (%s)", key, variant["definition"])
                return {"controls": variant["controls"], "raw": raw, "definition": variant["definition"], "block": variant.get("block")}
        why = registers.reason(key, raw, known) if read_any else "unread"
        _LOGGER.info("The registers don't look like %s - not written by register (%s)", key, why)
        return {"why": why}  # (the reason is shown; nothing is written)

    def better_profile(self, part: str = "battery") -> str | None:
        """Another built-in profile that finds every control it needs on this inverter, when the one in use doesn't
        (#232: an ESPHome Deye set to the Sunsynk add-on's profile). Only one made for this integration or these names."""
        own = self.entities.get(part, []) if part != "battery" else self.entities.get("battery", [])
        plat = self.platforms.get(part) or ""
        best = None
        for k, p in adapters.PROFILES.items():
            if p.get("manual_only") or k == "custom":
                continue
            steps = {i: p[i] for i in ("normal", "hold", "charge") if i in p}
            if not any(s[1] != "service" for st in steps.values() for s in st):
                continue  # all by services: nothing on the inverter to tell it by
            if not (p.get("platform") == plat or any(adapters.hit(p["match"], e) for e in own)):
                continue
            if adapters.missing(adapters.check(steps, own, p.get("optional") or [], self.services, self.regs.get(k))):
                continue
            if p.get("platform") == plat:
                return k
            best = best or k
        return best

    def missing_help(self, part: str = "battery") -> dict[str, Any] | None:
        """What is missing, said plainly: the profile made for this inverter's model (also when another one is
        chosen), the controls it lacks in words, and - on Solarman - the definition file that has them."""
        key = self.profile_key(part)
        chk = self.check(part)
        if chk and not adapters.missing(chk):
            return None  # the profile in use has all it needs
        model = str(self.model or "")
        made_for = next((k for k, p in adapters.PROFILES.items() if not p.get("manual_only") and p.get("models")
                         and re.search(p["models"], model, re.I) and (k in registers.MAPS or k == key)), None) if model else None
        use = made_for or key
        p = adapters.PROFILES.get(use or "") or {}
        if not p or use == "custom":
            return None
        steps = {i: p[i] for i in ("normal", "hold", "charge") if i in p}
        miss = adapters.missing(adapters.check(steps, self._pool(part), p.get("optional") or [], self.services, self.regs.get(use or "")))
        if not miss:
            return None
        out: dict[str, Any] = {"name": p.get("name") or use, "missing": sorted({registers.nice(m) for m in miss}),
                               "other": bool(made_for and made_for != key)}
        own = self.entities.get(part, []) if part != "battery" else self.entities.get("battery", [])
        if not any(e.split(".")[0] in CONTROL_DOMAINS for e in own):
            out["read_only"] = True  # nothing to set at all (Deye Cloud, #232): no profile can steer it
        elif (better := self.better_profile(part)) and better != key:
            out["better"] = {"key": better, "name": adapters.PROFILES[better].get("name") or better}
        if self.platforms.get(part) == "solarman" and use in registers.MAPS:
            out["definition"] = " / ".join(dict.fromkeys(v["definition"] for v in registers.MAPS[use]))
            if why := (getattr(self, "regs_why", None) or {}).get(use):
                out["why"] = why  # why the registers couldn't stand in for the missing controls
        return out

    async def _registers_off(self, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Of the register writes just sent, those the inverter doesn't hold now (read back). A register that can't be
        read back is taken as written - as before."""
        writes = [c for c in calls if c.get("domain") == "solarman" and c.get("service") == "write_multiple_registers"
                  and (c.get("data") or {}).get("values")]
        if not writes or registers.SOLARMAN_READ not in (self.services or set()):
            return []
        off = []
        for dev in {(c["data"]).get("device") for c in writes}:
            mine = [c for c in writes if c["data"].get("device") == dev]
            addr = lambda c: c["data"].get("address", c["data"].get("register"))  # noqa: E731
            now = await self._read_now(dev, sorted({addr(c) + i for c in mine for i in range(len(c["data"]["values"]))}))
            off += [c for c in mine if any(addr(c) + i in now and now[addr(c) + i] != int(v) for i, v in enumerate(c["data"]["values"]))]
        if off:
            _LOGGER.info("The inverter didn't take %d register write(s) - sent again", len(off))
        return off

    async def _fresh_bits(self, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A register shared with other settings (a single-phase Deye programme's charge source is its two lowest
        bits): read just before it is written, so the other bits are kept as the inverter has them now."""
        if not self.regs or not any(c.get("domain") == "solarman" for c in calls):
            return calls
        regs = self.regs_for("battery")
        masked = {c["addr"]: c["mask"] for c in (regs or {}).get("controls", {}).values() if c.get("mask")}
        if not masked:
            return calls
        out = []
        domain, service = registers.SOLARMAN_READ.split(".", 1)
        rfields = self.service_fields.get(registers.SOLARMAN_READ) or set()
        rfield = "address" if "address" in rfields or not rfields else "register"
        for c in calls:
            d = c.get("data") or {}
            addr = d.get(regs.get("field") or "address")
            if c.get("domain") == "solarman" and addr in masked and d.get("values"):
                try:
                    res = await self.ha.call_service(domain, service, {"device": d["device"], rfield: addr, "count": 1}, response=True)
                    now = int(((res or {}).get("response", res) or {})[str(addr)])
                except Exception:  # noqa: BLE001 - not read: not written either (never old bits back)
                    _LOGGER.warning("Could not read register %s before writing it - left as it is", addr)
                    continue
                word = (now & ~masked[addr]) | (int(d["values"][0]) & masked[addr])
                regs["raw"][addr] = word
                c = {**c, "data": {**d, "values": [word]}}
            out.append(c)
        return out

    def hints(self, part: str = "battery") -> list[str]:
        """Known pitfalls of this inverter, found in its users' own reports - said plainly in the app."""
        key, pool = self.profile_key(part), self._pool(part)
        st = getattr(getattr(self, "ha", None), "states", None) or {}
        state = lambda e: (st.get(e) or {}).get("state")  # noqa: E731
        out = []
        if key == "growatt" and not any(re.search(r"select\..*work_mode_priority$", e) for e in pool) and \
                any(re.search(r"select\..*output_source_priority$", e) and state(e) == "unavailable" for e in pool):
            out.append("growatt_renamed")  # SolarAssistant renamed it (Sept. 2023): the old one is left unavailable
        if key == "goodwe" and self.platforms.get(part) == "goodwe" and not any(re.search(r"eco_mode_(power|soc)$", e) for e in pool):
            out.append("goodwe_core")  # Home Assistant's own GoodWe has the mode, not its Eco power and level
        if key == "goodwe" and re.search(r"\bET\b|-ET\b|K-ET", str(getattr(self, "model", "") or "")) and \
                any(re.search(r"ems_mode$", e) for e in pool):
            out.append("goodwe_et_ems")  # some ET firmware ignores the Eco level (#466): its EMS mode does it right
        if key == "solax_modbus_rc" and not any(re.search(r"button\..*remotecontrol_trigger", e) for e in pool):
            out.append("solax_rc_enable")  # its remotecontrol_* entities are off by default
        if key == "myenergi_libbi" and any(re.search(r"switch\..*charge_from_grid$", e) and state(e) in ("unknown", "unavailable") for e in pool):
            out.append("libbi_unknown")  # a new libbi without a charge target yet (ha-myenergi #747)
        if key == "marstek" and re.search(r"\bmini\b", str(getattr(self, "model", "") or ""), re.I):
            out.append("marstek_mini")  # Venus E mini on firmware 301 refuses Passive
        return out

    def regs_for(self, part: str = "battery") -> dict[str, Any] | None:
        return self.regs.get(self.profile_key(part) or "") if part == "battery" else None

    def _mend_wrong_profile(self) -> None:
        """A profile chosen by hand that finds none of its controls, while another one fits (Fox ESS Modbus with the
        cloud profile chosen): the one that fits is taken - saved, so the choice shows it and the change log says who."""
        chosen = self.ov.settings.get("inverter_profile")
        p = adapters.PROFILES.get(chosen or "")
        ents = self.entities.get("battery") or []
        if not p or not (ents or self.regs):
            return
        need = [s[0] for steps in (p["normal"], p["hold"], p["charge"]) for s in steps
                if s[1] not in ("service", "grid") and s[0] not in (p.get("optional") or [])]
        if not need:
            return
        found = [pat for pat in need if any(adapters.hit(pat, e) for e in ents)]
        if found:
            if len(found) < len(need):
                self._better_profile(chosen, ents)
            return
        # (with the profiles whose controls are in the inverter's registers: #60, a ZCS 3000SP kept on Sofar G3)
        guess = adapters.guess_profile(ents, {self.platforms.get("battery") or ""}, self.model, set(self.regs))
        if guess and guess != chosen:
            _LOGGER.warning("Profile %s finds none of its controls here - %s fits, and is used instead", chosen, guess)
            self.ov.save({"inverter_profile": guess}, "energy_pilot")

    def _better_profile(self, chosen: str, ents: list[str]) -> None:
        """A profile that finds only some of its controls, while another one finds them all (#146: a Zendure taken for
        a Marstek, short of the RS485 switch): the one that fits is taken - but only when Energy Pilot picked the
        first one itself. A person's own choice is left; the app suggests the better one instead (checks.custom_fits)."""
        last = next((c for c in reversed(self.ov.settings.get("change_log") or []) if c.get("key") == "inverter_profile"), None)
        if last is None or last.get("by") not in ("energy_pilot", "home_assistant"):
            return  # chosen in the app (or not known who): a person's choice
        guess = adapters.guess_profile(ents, {self.platforms.get("battery") or ""}, self.model, set(self.regs))
        p = adapters.PROFILES.get(guess or "")
        if not p or guess == chosen:
            return
        steps = {i: p[i] for i in ("normal", "hold", "charge") if i in p}
        if adapters.missing(adapters.check(steps, ents, p.get("optional"), regs=(self.regs or {}).get(guess))):
            return  # the other one isn't whole either
        _LOGGER.warning("Profile %s misses some of its controls here - %s has them all, and is used instead", chosen, guess)
        self.ov.save({"inverter_profile": guess, "profile_switched": {"from": chosen, "to": guess, "at": time.time()}},
                     "energy_pilot")

    def follow_on(self, part: str) -> bool:
        """"Energy Pilot covers the house itself" (follow.py): turned on, this battery's profile can, and in control."""
        prof = adapters.PROFILES.get(self.profile_key(part) or "") or {}
        return bool(self.ov.settings.get("follow_house")) and bool(prof.get("follow_start")) and self.mode(part) == "control"

    def follow_wanted(self, part: str) -> bool:
        """Following the house now: in control (follow_on), or the self-test's own "normal" step on this battery while
        "Energy Pilot covers the house" is on - also in shadow, where the test is the first time it runs (#396: the
        test sent the battery's own normal - standby, RS485 off - and the power follow_tick wrote was ignored)."""
        if self.follow_on(part):
            return True
        prof = adapters.PROFILES.get(self.profile_key(part) or "") or {}
        if not (self.ov.settings.get("follow_house") and prof.get("follow_start")):
            return False
        sel = getattr(self.ov, "selftest", None)
        st_ = sel.status() if sel is not None else {}
        step = (st_.get("step") or {}) if st_.get("running") else {}
        return step.get("step") == "normal" and step.get("part") == part

    async def follow_tick(self) -> None:
        """Every 10 seconds: the batteries following the house get its import as their discharge (follow.py)."""
        import time as _time

        from . import batteries, follow

        fol = self.__dict__.setdefault("_follow", {})
        at = self.__dict__.setdefault("_follow_at", {})
        sel = getattr(self.ov, "selftest", None)
        st_ = sel.status() if sel is not None else {}
        # The self-test's own "normal" step: the battery under test follows the house, as it will after the test (else it
        # stood at 0 W on its forced discharge and "normal" failed - #143). Every other step of the test: no following.
        step = (st_.get("step") or {}) if st_.get("running") else {}
        test_part = step.get("part") if step.get("step") == "normal" else None
        if test_part and not (adapters.PROFILES.get(self.profile_key(test_part) or "") or {}).get("follow_start"):
            test_part = None
        if not self.ov.settings.get("follow_house") or (st_.get("running") and not test_part):
            fol.clear()
            return
        if test_part:
            parts = [test_part]
        else:
            parts = [p for p in ("battery", *self.bat_parts()) if self.follow_on(p) and (self.last.get(p) or {}).get("intent") == "normal"]
        for p in [p for p in list(fol) if p not in parts]:
            fol.pop(p, None)  # left normal (the plan holds or charges now): its own steps took over
        if not parts:
            return
        f = self.ov.flow() or {}
        grid = f.get("grid") if f.get("grid_measured") else None
        ge = self.ov.role("grid_power")
        st = self.ha.states.get(ge or "") or {}
        try:
            from datetime import datetime as _dt

            seen = _dt.fromisoformat(str(st.get("last_reported") or st.get("last_updated"))).timestamp()
            if _time.time() - seen > follow.STALE_S:
                grid = None  # the grid meter has gone quiet: no guessing - the batteries to 0 W
        except (TypeError, ValueError):
            pass
        if grid is not None:
            # A watched battery charging (a Homevolt run by Tibber, #119) is not the house: ours never cover it - else
            # they'd discharge into it, battery to battery with losses on both sides
            grid -= sum(float(x["power"]) for x in (f.get("watched") or []) if (x.get("power") or 0) > 0)
        packs_f = f.get("batteries") or [{"soc": f.get("soc"), "power": f.get("battery")}]
        extra = batteries.extras(self.ov.settings)
        min_soc = float(self.ov.settings.get("battery_min_soc") if self.ov.settings.get("battery_min_soc") not in (None, "") else 10)
        eng = getattr(self, "engine", None)
        main_kw = float(self.ov.settings.get("battery_discharge_kw") or self.ov.settings.get("battery_charge_kw")
                        or (eng.settings().max_discharge_kw if eng and hasattr(eng, "settings") else 2.5))
        packs = []
        for p in parts:
            i = 0 if p == "battery" else int(p[3:]) - 1
            row = packs_f[i] if i < len(packs_f) else {}
            kw = main_kw if p == "battery" else float((extra[i - 1] if i - 1 < len(extra) else {}).get("discharge_kw")
                                                     or (extra[i - 1] if i - 1 < len(extra) else {}).get("charge_kw") or 2.5)
            packs.append({"part": p, "max_w": kw * 1000, "soc": row.get("soc"), "min_soc": min_soc,
                          "out_w": max(0.0, -(row.get("power") or 0.0))})
        total = follow.target(sum(fol.get(p, 0.0) for p in parts), grid, sum(x["out_w"] for x in packs),
                              sum(x["max_w"] for x in packs))
        shares = follow.split(total, packs)
        now = _time.time()
        for p in parts:
            new, prev = shares.get(p, 0.0), fol.get(p, 0.0)
            prof = adapters.PROFILES.get(self.profile_key(p) or "") or {}
            # a passive mode that runs out by itself (Marstek's Local API, 15 minutes): re-sent every 4 minutes
            keep = bool(prof.get("follow_call")) and p in fol and now - at.get(p, 0.0) >= 240
            if not follow.write_due(prev, new, now - at.get(p, 0.0)) and not keep and not (prof.get("follow_call") and p not in fol):
                continue
            if prof.get("follow_call"):
                dev = (getattr(self, "battery_device", None) if p == "battery" else (self.bat_info.get(p) or {}).get("device")) or ""
                calls = self._clamp(adapters.resolve(prof["follow_call"], self._pool(p), {"power_w": round(new), "device_id": dev}))
            else:
                calls = self._clamp(adapters.resolve([(prof["follow_power"], "number", "{power_w}")], self._pool(p), {"power_w": new}))
            if calls and await self._send(calls, part=None if test_part else p) == "ok":  # the test writes in shadow too
                fol[p], at[p] = new, now

    def profile_key(self, part: str = "battery") -> str | None:
        if part != "battery":
            chosen = self._extra_battery(part).get("profile")
            if chosen:
                return chosen
            info = self.bat_info.get(part) or {}
            return adapters.guess_profile(self.entities.get(part, []), {self.platforms.get(part) or ""}, info.get("model"))
        chosen = self.ov.settings.get("inverter_profile")
        if chosen:
            return chosen
        return adapters.guess_profile(self.entities["battery"], {self.platforms["battery"] or ""}, self.model, set(self.regs))

    def sun_through_ac(self) -> bool:
        """A hybrid: the sun goes out through the inverter's AC side with the battery, so both share its AC power.
        The profile's "sun_ac" is a pattern on the model (an AC-coupled battery inverter of the same make is not)."""
        pat = (adapters.PROFILES.get(self.profile_key("battery") or "") or {}).get("sun_ac")
        return bool(pat) and re.search(pat, str(getattr(self, "model", None) or ""), re.I) is not None

    def sets_charge_power(self) -> bool:
        """The profile's charge takes the power Energy Pilot works out (not only on and off): the plan may then charge
        calmly over several cheap slots (#279)."""
        try:
            ch = str((self.profile_steps() or {}).get("charge") or "")
        except Exception:  # noqa: BLE001 - not known: as before
            return False
        return any(k in ch for k in ("{power_w}", "{power_kw}", "{rate}", "{charge_a}"))

    def can_block_sun(self) -> bool:
        """The inverter's hold sets how much it may charge, or it has a hold of its own for selling the sun (Kostal's
        Block Charge) - then the sun can be kept out of the battery."""
        steps = self.profile_steps() or {}
        hold = str(steps.get("hold") or "")
        return bool(steps.get("hold_sun")) or "{max_charge_w}" in hold or "{max_charge_kw}" in hold

    SUN_CAR_MIN_W = 1400  # a charger's least (6 A on one phase)
    SUN_CAR_WAIT_S = 15 * 60  # held back this long and the car takes nothing: it is full, or the charger won't
    SUN_CAR_REST_S = 60 * 60

    def _sun_to_car(self, f: dict[str, Any], now: float | None = None) -> bool:
        """Keep the sun out of the battery for the car? Only with "Car first", a charger Energy Pilot doesn't run
        (it follows the sun by itself), the car plugged in and short of its target, and a surplus it can use."""
        import time as _time

        now = _time.time() if now is None else now
        st = self.ov.settings
        s = self.__dict__.setdefault("_suncar", {"since": None, "rest": 0.0})
        ev = self.ov.ev() or {}
        surplus = (f.get("pv") or 0.0) - (f.get("house") or 0.0) + max(0.0, f.get("ev") or 0.0)
        soc, target = ev.get("soc"), ev.get("target")
        want = (st.get("style") == "car_first" and self.mode("car") != "control" and bool(f.get("plug"))
                and self.can_block_sun() and surplus >= self.SUN_CAR_MIN_W and now >= s["rest"]
                and not (soc is not None and target is not None and float(soc) >= float(target)))
        if not want:
            s["since"] = None
            return False
        if (f.get("ev") or 0.0) > 300:
            s["since"] = now  # the car takes it: keep going
        elif s["since"] is None:
            s["since"] = now
        elif now - s["since"] > self.SUN_CAR_WAIT_S:
            s["since"], s["rest"] = None, now + self.SUN_CAR_REST_S  # nothing taken: the battery gets the sun again
            return False
        return True

    def _sun_car_cap(self, f: dict[str, Any], intent: str, now: float | None = None) -> int | None:
        """"Car first" with a charger Energy Pilot runs in its own surplus mode (a Zappi on Eco+, "own_sun"): such a
        charger only starts on export it sees at the grid, so a battery soaking up the whole surplus kept the car at
        0 W all day (report 20261227-68f394). While there is sun enough for the car's least, the battery may charge
        only with what is over: max(0, surplus - the car's least - a margin). None: the battery as before.
        Only where the step sets the charge limit; never on a planned charge from the grid (not normal/hold)."""
        import time as _time

        from . import carspeed

        now = _time.time() if now is None else now
        st = self.ov.settings
        s = self.__dict__.setdefault("_suncap", {"on": False, "since": None, "rest": 0.0})
        steps = self.profile_steps() or {}
        step = str(steps.get(intent) or "")
        ev = self.ov.ev() or {}
        soc, target = ev.get("soc"), ev.get("target")
        top = max(float(target or 0), float(ev.get("sun_target") or 0)) if st.get("ev_follow_sun", True) else float(target or 0)
        platforms, ents = getattr(self, "platforms", {}) or {}, getattr(self, "entities", {}) or {}
        own_sun = st.get("ev_mode") == "solar" and bool(adapters.charger_sun(platforms.get("car"), ents.get("car", [])))
        ok = (intent in ("normal", "hold") and st.get("style") == "car_first" and self.mode("car") == "control" and own_sun
              and bool(f.get("plug")) and ("{max_charge_w}" in step or "{max_charge_kw}" in step)
              and not (soc is not None and target is not None and float(soc) >= top) and now >= s["rest"]
              and f.get("pv") is not None and f.get("house") is not None)
        least = carspeed.car_min_w({**st, "onoff": False, "min_a": self.min_amps("car")})
        # (never "onoff": in its own surplus mode a Zappi goes down to 6 A by itself, #468)
        surplus = float(f["pv"]) - float(f["house"]) + max(0.0, float(f.get("ev") or 0.0)) if ok else 0.0
        # on above the car's least and a margin, off only below it less the margin: no flapping on a passing cloud
        ok = ok and surplus >= least + (-carspeed.MARGIN_W if s["on"] else carspeed.MARGIN_W)
        if not ok:
            s["on"], s["since"] = False, None
            return None
        if (f.get("ev") or 0.0) > 300 or s["since"] is None:
            s["since"] = now  # the car takes it (or just began): keep going
        elif now - s["since"] > self.SUN_CAR_WAIT_S:
            s.update(on=False, since=None, rest=now + self.SUN_CAR_REST_S)  # nothing taken: full or refusing - the sun back
            return None
        s["on"] = True
        return int(max(0.0, surplus - least - carspeed.MARGIN_W) // 100 * 100)  # whole 100 W: not re-sent at every change

    def _selling_sun_pays(self, steps: list[dict[str, Any]], bat: Any) -> bool:
        """Does selling the sun's surplus now beat storing it? The plan moves in whole steps of the level (2 % of a big
        battery is about 1 kWh), so a surplus smaller than a step shows as a hold that sells - not as a choice. A kWh of
        sun stored saves the cheapest later hour the plan buys for the house in (after the round trip and the wear);
        selling must beat that, or the sun goes into the battery as before. Nothing bought later: selling it is fine."""
        plan = getattr(self.ov, "plan", None)
        try:
            hours = {datetime.fromisoformat(h["t"]): h for h in ((plan() or {}).get("hours") or [])} if callable(plan) else {}
            hour = lambda t: datetime.fromisoformat(t).replace(minute=0, second=0, microsecond=0)  # noqa: E731
            sell = (hours.get(hour(steps[0]["t"])) or {}).get("sell")
            later = [hours[hour(s["t"])]["price"] for s in steps[1:]
                     if (s.get("grid") or 0.0) > 0.01 and s.get("action") != "charge_grid"
                     and hours.get(hour(s["t"]), {}).get("price") is not None]
        except (KeyError, TypeError, ValueError):
            return True
        if sell is None or not later:
            return True
        return sell >= bat.efficiency * min(later) - 2 * bat.wear

    def _eeprom_floor(self, part: str) -> bool:
        """The profile's hold writes a floor kept in EEPROM (rewritten only in steps, see steady)."""
        try:
            return bool((adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("eeprom_floor"))
        except AttributeError:  # (not set up yet)
            return False

    def behind_emma(self) -> str | None:
        """The battery profile's EMMA (Huawei): its ESS control mode entity, when the home has one - else None."""
        p = adapters.PROFILES.get(self.profile_key("battery") or "") or {}
        if not (emma := p.get("behind_emma")):
            return None
        states = getattr(getattr(self, "ha", None), "states", None) or {}
        return next((e for e in sorted(states) if re.search(emma["detect"], e)), None)

    def emma_mode_ok(self) -> bool:
        """The EMMA is in the mode a forcible charge was tested in (maximum self-consumption) - or there is none."""
        e = self.behind_emma()
        if not e or not self.ov.settings.get("emma_force"):
            return True  # (by the EMMA's TOU, Energy Pilot sets the EMMA's mode itself - and back after)
        p = adapters.PROFILES[self.profile_key("battery")]["behind_emma"]
        st = (getattr(self.ha, "states", {}) or {}).get(e) or {}
        return bool(re.search(p["mode_ok"], str(st.get("state") or ""), re.I))

    def profile_steps(self, part: str = "battery") -> dict[str, list] | None:
        key = self.profile_key(part)
        if key == "custom" and part == "battery":
            c = self.ov.settings.get("custom_profile") or {}
            steps = {i: [(s["entity"], _custom_kind(s["entity"], s.get("kind")), s.get("value")) for s in c.get(i, []) if s.get("entity")]
                     for i in ("normal", "hold", "charge", "export")}
            steps = {i: v for i, v in steps.items() if v or i != "export"}
            return steps if any(steps.values()) else None
        p = adapters.PROFILES.get(key or "")
        if not p:
            return None
        if part == "battery" and self.behind_emma():
            emma = p["behind_emma"]
            src = emma["force"] if self.ov.settings.get("emma_force") else emma  # the TOU refused: the timed charge
            return {i: src[i] for i in ("normal", "hold", "charge")}
        steps = {i: p[i] for i in ("normal", "hold", "hold_sun", "hold_car_sun", "charge", "export", "normal_nocharge", "normal_house") if i in p}
        gone = set((getattr(self.ov, "settings", None) or {}).get("refused_steps") or []) & set(p.get("may_refuse") or [])
        svc = getattr(self, "services", None)
        if svc is not None:  # an action the profile may do without that this Home Assistant hasn't got (older, #429)
            gone |= {pt for pt in p.get("may_refuse") or [] if re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", pt) and pt not in svc}
        if part == "battery" and p.get("charge_limited") and (getattr(self.ov, "settings", None) or {}).get("sp_charge_limited"):
            steps["charge"] = p["charge_limited"]  # charging at the planned power, in test (#369)
        if p.get("hold_without") and not adapters._find(p["hold_without"][0], self._pool(part)):
            steps["hold"] = p["hold_without"][1]  # its integration lacks the control the better hold needs
        if part == "battery" and gone:  # a control this inverter refused (#282): left out, the rest still steers
            steps = {i: [s for s in v if s[0] not in gone] for i, v in steps.items()}
        return steps

    def _limit_numbers(self, part: str = "battery") -> list[tuple[str, str, bool]]:
        """The inverter's own charge and discharge limits a profile's normal step writes back at full power: (entity,
        "charge"/"discharge", in kW)."""
        out = []
        pool = self._pool(part)
        for pat, kind, v in (self.profile_steps(part) or {}).get("normal") or []:
            m = re.fullmatch(r"\{max_(power|charge)_(w|kw)\}", str(v or ""))
            if kind == "number" and m and (e := adapters._find(pat, pool)):
                out.append((e, "charge" if m.group(1) == "charge" else "discharge", m.group(2) == "kw"))
        return out

    def note_own_limits(self, part: str = "battery") -> None:
        """The inverter's own charge/discharge limits while Energy Pilot doesn't steer it (watching, or off) - so "back
        to normal" writes what the owner had (a Sungrow at 10600 W) and never a guess of 3 kW when the battery's power
        isn't filled in (#263). Never during a self-test or the half hour after it (its own values may still stand)."""
        st = self.ov.settings.get("selftest") or {}
        if (st.get("started") and not st.get("finished")) or time.time() - float(st.get("finished") or 0) < 1800:
            return
        own = dict(self.ov.settings.get("own_limits") or {})
        changed = False
        for e, _kind, kw in self._limit_numbers(part):
            v = _num((self.ha.states.get(e) or {}).get("state"))
            # (a limit held at almost nothing - a hold of the owner's own - isn't the battery's power: the last real one stays)
            if v is not None and (v if kw else v / 1000) >= 0.3 and own.get(e) != v:
                own[e], changed = v, True
        if changed:
            self.ov.save({"own_limits": own})

    def note_own_limits_from(self, values: dict[str, float]) -> None:
        """Limits read just before a self-test (the owner's own): kept like the ones noted while watching."""
        own = dict(self.ov.settings.get("own_limits") or {})
        if any(own.get(e) != v for e, v in values.items()):
            self.ov.save({"own_limits": {**own, **values}})

    def own_limits_kw(self, part: str = "battery") -> tuple[float | None, float | None]:
        """(charge, discharge) kW the inverter itself was set to before Energy Pilot steered it - written down while
        it watched, else the owner's settings from the moment it took over. A hold's tiny limit is never one."""
        own = dict((self.ov.settings.get("owner_settings") or {}).get(part, {}).get("values") or {})
        own.update(self.ov.settings.get("own_limits") or {})
        got: dict[str, float] = {}
        for e, kind, kw in self._limit_numbers(part):
            v = _num(own.get(e))
            if v is None:
                continue
            v = v if kw else v / 1000
            if v >= 0.3:
                got[kind] = max(got.get(kind, 0.0), round(v, 2))
        return got.get("charge"), got.get("discharge")

    def max_power_kw(self, part: str = "battery") -> float | None:
        """The most the inverter lets the battery charge or discharge, in kW - a profile's "max_power" sensor (Kostal
        works it out from the battery's voltage and current), the anchor's own device first. None: none found."""
        st = self._profile_state("max_power", part)
        try:
            v = float(st.get("state"))
        except (TypeError, ValueError):
            return None
        unit = str((st.get("attributes") or {}).get("unit_of_measurement") or "W")
        kw = v if unit.lower() == "kw" else v / 1000
        return round(kw, 2) if kw > 0 else None

    def fuse_amps(self, part: str = "battery") -> float | None:
        """The house's main fuse in amps as the inverter's integration knows it - a profile's "fuse" number (Kostal's
        House Fuse Size, which its own grid protection uses), the anchor's own device first. None: none found."""
        try:
            v = float(self._profile_state("fuse", part).get("state"))
        except (TypeError, ValueError):
            return None
        return v if 0 < v <= 1000 else None

    def _profile_state(self, key: str, part: str = "battery") -> dict[str, Any]:
        """The state of the entity a profile names under key (a pattern): the anchor's own device first, then any."""
        pat = (adapters.PROFILES.get(self.profile_key(part) or "") or {}).get(key)
        if not pat:
            return {}
        reg = getattr(self, "_ent_reg", None) or {}
        dev = getattr(self, "battery_device", None) if part == "battery" else None
        cands = sorted(e for e in self.ha.states if adapters.hit(pat, e))
        own = [e for e in cands if dev and (reg.get(e) or {}).get("device_id") == dev]
        e = (own or cands or [None])[0]
        return (self.ha.states.get(e) or {}) if e else {}

    def ready(self, part: str = "battery") -> bool | None:
        """Is the inverter up and able to obey? A profile's "ready" (sensor pattern, state pattern) - a Kostal asleep
        at night first runs its start-up and grid checks, several minutes. None: the profile has no such sensor or it
        was not found."""
        r = (adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("ready")
        if not r:
            return None
        sensor, want = r
        reg = getattr(self, "_ent_reg", None) or {}
        dev = getattr(self, "battery_device", None) if part == "battery" else None
        cands = [e for e in self.ha.states if adapters.hit(sensor, e)]
        own = [e for e in cands if dev and (reg.get(e) or {}).get("device_id") == dev]
        e = (own or cands or [None])[0]
        st = str((self.ha.states.get(e) or {}).get("state", "")) if e else ""
        if not e or st in ("", "unknown", "unavailable"):
            return None
        return bool(re.search(want, st))

    def soc_limits(self, part: str = "battery") -> tuple[float | None, float | None]:
        """(lowest, highest) % the inverter lets the battery go to - a profile's "limits" (minimum and maximum number
        patterns), the anchor's own device first. None where the profile has none or the value can't be read."""
        r = (adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("limits")
        if not r:
            return None, None
        out: list[float | None] = []
        for pat in r:
            e = next((x for x in self.entities.get(part, []) if adapters.hit(pat, x)), None)
            try:
                v = float((self.ha.states.get(e) or {}).get("state")) if e else None
            except (TypeError, ValueError):
                v = None
            out.append(v if v is not None and 0 <= v <= 100 else None)
        return out[0], out[1]

    def check(self, part: str = "battery") -> dict[str, dict]:
        """Which of the profile's controls were found on the inverter, and which are missing."""
        steps = self.profile_steps(part) or {}
        key = self.profile_key(part)
        optional = (adapters.PROFILES.get(key or "") or {}).get("optional") or []
        return adapters.check(steps, self._pool(part), optional, self.services, self.regs_for(part)) if steps else {}

    def _pool(self, part: str = "battery") -> list[str]:
        """Built-in profiles look only at the inverter's own controls; a custom one may pick any entity. A profile
        with distinctive names (Victron's ess_…) also finds its controls on another device."""
        own = self.entities.get(part, []) if part != "battery" else self.entities["battery"]
        key = self.profile_key(part)
        if part == "battery" and self.regs.get(key or "") and getattr(self, "battery_device", None):
            # Written by register to this inverter: its other controls from this inverter too, never a second one's
            reg = getattr(self, "_ent_reg", None) or {}
            return [e for e in own if (reg.get(e) or {}).get("device_id") == self.battery_device]
        if part == "battery" and key == "custom":
            return own + list(self.ha.states)
        prof = adapters.PROFILES.get(key or "") or {}
        if prof.get("anywhere"):
            pats = [st[0] for i in ("normal", "hold", "charge", "export") for st in prof.get(i, []) if isinstance(st[0], str)]
            extra = [e for e in self.ha.states if e not in own and e.split(".")[0] in ("select", "number", "switch", "button", "time")
                     and any(adapters.hit(p, e) for p in pats)]
            return own + sorted(extra)
        return own

    # ---------- deciding and acting ----------

    def _windows(self, b: dict[str, Any], step: dict[str, Any]) -> dict[str, str]:
        """The inverter's time windows for the plan's block now: from where the block began (remembered, or a little
        before now) to where the same action ends in the plan. The same while the block lasts - nothing to rewrite."""
        now = datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC"))
        act = step.get("action")
        end = None
        try:
            run = 0
            for s in b.get("steps") or []:
                if s.get("action") != act:
                    break
                run += 1
            if run:
                last = datetime.fromisoformat(b["steps"][run - 1]["t"]).astimezone(now.tzinfo)
                end = last + timedelta(minutes=b.get("slot_min") or 60)
        except (KeyError, TypeError, ValueError):
            end = None
        blk = getattr(self, "_block", None)
        if not (blk and blk[0] == act and blk[1] <= now and blk[1].date() == now.date()):
            blk = self._block = (act, adapters.window_start(now))
        return adapters.alpha_windows(now, blk[1], end if act in ("charge_grid", "export") else None)

    @staticmethod
    def _live_steps(b: dict[str, Any]) -> list[dict[str, Any]]:
        """The plan's steps whose slot hasn't ended yet - and only when the first of them has begun: after a gap in the
        prices the next step lies ahead, and its order isn't followed before its time. A step without a readable time
        (or without a time zone) isn't followed at all."""
        slot = timedelta(minutes=b.get("slot_min") or 60)
        out = []
        for s in b.get("steps") or []:
            try:
                t = datetime.fromisoformat(s["t"])
            except (KeyError, TypeError, ValueError):
                continue
            if t.tzinfo is None or t + slot <= datetime.now(t.tzinfo):
                continue
            out.append(s)
        if out and datetime.fromisoformat(out[0]["t"]) > datetime.now(timezone.utc) + timedelta(minutes=1):
            return []  # nothing runs now: the battery as normal until the next step begins
        return out

    def _foreign_car(self, f: dict[str, Any]) -> bool:
        """A car charging now, measured, on a charger Energy Pilot doesn't control, that the sun doesn't cover. From
        1 kW on; once holding, until below 0.5 kW (or the sun covers it with 0.5 kW to spare) - no flapping."""
        if f.get("ev_est") or not getattr(self.ov, "role", lambda _r: None)("ev_power"):
            return False

        def controlled(part: str) -> bool:
            try:
                # a car left to its supplier (Intelligent Octopus Go) charges on its own: the battery holds for it
                return self.mode(part) == "control" and self.blocked(part) != "supplier_car"
            except (AttributeError, KeyError, TypeError):
                return True  # unknown: left to the plan

        cars = f.get("cars") or []
        extra = sum(float(c.get("power") or 0.0) for c in cars)
        foreign = 0.0 if controlled("car") else max(0.0, float(f.get("ev") or 0.0) - extra)
        foreign += sum(float(c.get("power") or 0.0) for i, c in enumerate(cars) if not controlled(f"car{i + 2}"))
        if (getattr(self.ov, "settings", None) or {}).get("car_not_battery"):
            # The owner's choice: the home battery never charges a car - Energy Pilot's own car neither (#145)
            foreign = max(0.0, float(f.get("ev") or 0.0) - extra) + extra
            foreign = max(foreign, self._car_starting_w())  # told to charge a moment ago: held before it draws (#462)
        was = bool(getattr(self, "car_hold", False))
        if foreign < (500.0 if was else 1000.0):
            return False
        return float(f.get("pv") or 0.0) < float(f.get("house") or 0.0) + foreign + (500.0 if was else 0.0)

    def _car_starting_w(self) -> float:
        """The power a car Energy Pilot told to start within the last minutes will take - before its meter shows it. A
        full car that never starts lets the battery go again after CAR_START_S."""
        total = 0.0
        for part, t in (self.__dict__.get("_car_go") or {}).items():
            last = (getattr(self, "last", None) or {}).get(part) or {}
            if last.get("intent") != "charge" or last.get("mode") != "control" or time.time() - t >= CAR_START_S:
                continue
            try:
                kw = float(self.ov.settings.get("charger_kw") or 7.4)
                if part != "car":
                    kw = float((self.ov.settings.get("chargers") or [])[int(part[3:]) - 2].get("charger_kw") or 7.4)
                amps = float((last.get("ctx") or {}).get("current") or 0)
            except (AttributeError, IndexError, TypeError, ValueError):
                kw, amps = 7.4, 0.0
            total += min(kw * 1000, amps * 230 * 3) if amps > 0 else kw * 1000
        return total

    def car_changed(self, f: dict[str, Any]) -> bool:
        """A car the battery mustn't feed started or stopped since the battery's last round. Against what that round
        knew - not car_hold: every look at the orders (the timeline, a report) sets that, and the start was missed
        until the next 5-minute round (#462)."""
        return self._foreign_car(f) != bool(self.__dict__.get("_car_told", getattr(self, "car_hold", False)))

    def car_draws_changed(self, f: dict[str, Any]) -> bool:
        """Such a car began or stopped drawing since the last look: a new plan with it in - once, not every minute it
        charges beside a battery that charges too (#244)."""
        now, was = float(f.get("ev") or 0.0) >= 500 and self._foreign_car(f), bool(self.__dict__.get("_car_drew", False))
        self._car_drew = now
        return now != was

    WATCH_BUY_W = 100.0  # the house buying more than this ...
    WATCH_BUY_S = 90.0  # ... for this long: a held watched battery giving a fixed power no longer keeps ours waiting (#227)

    def _watched_gives(self, f: dict[str, Any], bat_w: float | None, intent: str) -> bool:
        """A watched battery discharging (from 300 W; once held, until under 150 W) while ours would charge: from the
        grid on purpose, or on "normal" because the grid shows the power it sends out (or ours already takes it)."""
        import time as _time

        w = [x for x in (f.get("watched") or []) if x.get("power") is not None]
        was = bool(getattr(self, "_watch_hold", False))
        gives = sum(-float(x["power"]) for x in w if x["power"] < 0)
        grid = f.get("grid")
        now = _time.monotonic()
        # On "normal" a held watched battery that gives a fixed power (Tibber's Grid Reward: a steady 1 kW, not following
        # the house) left the house buying for hours while ours waited (#227): once the house has bought more than
        # WATCH_BUY_W for WATCH_BUY_S, ours cover what it still takes - the hold starts again when the grid sells.
        if was and intent == "normal" and grid is not None and grid > self.WATCH_BUY_W:
            since = self.__dict__.get("_watch_buy_since")
            if since is None:
                since = self._watch_buy_since = now
            if now - since >= self.WATCH_BUY_S:
                self._watch_hold, self._watch_buy_since = False, None
                _LOGGER.info("The house buys while a watched battery gives a fixed %.0f W - our batteries cover the rest", gives)
                return False
        else:
            self._watch_buy_since = None
        self._watch_hold = gives >= (150.0 if was else 300.0) and (
            was or (grid is not None and grid < -100) or (bat_w or 0) > 300 or intent == "charge")
        if self._watch_hold and not was:
            _LOGGER.info("A watched battery gives %.0f W - our batteries hold, not filling up from it", gives)
        return self._watch_hold

    def _watched_takes(self, f: dict[str, Any], bat_w: float | None) -> bool:
        """A watched battery charging (from 300 W; once held, until under 150 W) while ours, on "normal" following the
        meter by themselves, give more than the house uses: ours would fill it (#119) - they hold."""
        w = [x for x in (f.get("watched") or []) if x.get("power") is not None]
        was = bool(getattr(self, "_watch_take", False))
        takes = sum(float(x["power"]) for x in w if x["power"] > 0)
        gives = -(bat_w or 0.0)
        self._watch_take = takes >= (150.0 if was else 300.0) and (
            was or gives > float(f.get("house") or 0.0) - float(f.get("pv") or 0.0) + 300.0)
        if self._watch_take and not was:
            _LOGGER.info("A watched battery takes %.0f W - our batteries hold, not discharging into it", takes)
        return self._watch_take

    def can_cap_house(self) -> bool:
        """Its normal sets how much the battery may give (Victron's inverter power limit …), and only one battery: while a
        car charges that the battery mustn't feed, it can still cover the house - limited to what the house uses."""
        try:
            steps = self.profile_steps() or {}
        except Exception:  # noqa: BLE001
            return False
        if self.bat_parts():
            return False
        return "{max_power_w}" in str(steps.get("normal") or "") or bool(
            steps.get("normal_house") and adapters.rate_ref_w(self._profile_state("rate_ref")))

    PEAK_MARGIN_W = 200  # under the month's peak by this much: the battery steps in before the peak is passed
    PEAK_HOLD_S = 180  # and keeps covering the house this long after, so a peak that comes and goes isn't chased
    PEAK_RELEASE_W = 1000  # ... unless the house is this far under the peak again: back to the plan at once (#279)
    PEAK_MIN_S = 30  # (at the earliest this long after the peak was last seen)

    def _peak_limit_w(self) -> float | None:
        """The month's peak in W while a power tariff counts now, else None."""
        if not getattr(self, "engine", None):
            return None
        try:
            from .powertariff import counts, share

            pt = self.engine.power_tariff()
            now = datetime.now(self.engine.tz)
            if not pt or not counts(dict(self.ov.settings), now):
                return None
            # a night hour counting at 80 % (Helen, #335): the meter may show that much more before it is a peak
            return float(pt["limit_kw"]) * 1000 / share(dict(self.ov.settings), now)
        except Exception:  # noqa: BLE001 - no tariff to keep under
            return None

    @staticmethod
    def _peak_draw(f: dict[str, Any]) -> float | None:
        """What the house buys without the battery: the meter less the battery's charging, plus what it gives. A charge
        that takes the meter near the peak is no house peak - it is turned down, not answered by discharging (#279)."""
        grid = f.get("grid")
        if grid is None:
            return None
        return float(grid) - float(f.get("battery") or 0.0)  # (the battery's power: + charging, - giving)

    def _peak_guard(self, f: dict[str, Any], now: float | None = None) -> bool:
        """The house buys near or above the month's peak (a power tariff, while it counts): the battery covers it."""
        now = time.time() if now is None else now
        if (limit_w := self._peak_limit_w()) is None:
            return False
        draw = self._peak_draw(f)
        if draw is not None and draw > limit_w - self.PEAK_MARGIN_W:
            if not getattr(self, "_peak_until", 0.0) or now >= self._peak_until:
                _LOGGER.info("Buying %.1f kW, the month's peak is %.1f kW: the battery covers the house", draw / 1000, limit_w / 1000)
            self._peak_until = now + self.PEAK_HOLD_S
            self._peak_seen = now
            return True
        until = getattr(self, "_peak_until", 0.0)
        if (now < until and draw is not None and draw < limit_w - self.PEAK_MARGIN_W - self.PEAK_RELEASE_W
                and now - getattr(self, "_peak_seen", 0.0) >= self.PEAK_MIN_S):
            self._peak_until = now  # the house well under the peak again: the battery stops covering it (#279)
            return False
        return now < until

    def _peak_charge_room_w(self, f: dict[str, Any]) -> float | None:
        """Charging under a power tariff: what the battery may take before the meter reaches the month's peak (#279:
        a charge over the peak set off the guard, which discharged, and the charge came in bursts). None: no limit."""
        if (limit_w := self._peak_limit_w()) is None or (draw := self._peak_draw(f)) is None:
            return None
        return limit_w - self.PEAK_MARGIN_W - draw

    def _peak_charge_over(self, f: dict[str, Any]) -> bool:
        """The meter over the peak's margin while the battery charges: its power is turned down at once."""
        if (limit_w := self._peak_limit_w()) is None or f.get("grid") is None:
            return False
        return float(f["grid"]) > limit_w - self.PEAK_MARGIN_W

    PEAK_CAP_STEP_W = 500  # the battery's cap over a peak in steps: not a new write for every few watts

    def _peak_need_w(self, f: dict[str, Any]) -> float | None:
        """What the house buys over the month's peak (less its margin) without the battery's giving - 0 or less when
        it is under. None when not known."""
        try:
            limit_w = float(self.engine.power_tariff()["limit_kw"]) * 1000 - self.PEAK_MARGIN_W
            grid, batt = f.get("grid"), f.get("battery")
            if grid is None:
                return None
            gives = max(0.0, -float(batt or 0.0))  # (the battery's power: + charging, - giving)
            return float(grid) + gives - limit_w
        except Exception:  # noqa: BLE001
            return None

    def _peak_cap(self, f: dict[str, Any]) -> int | None:
        """Over a peak: the battery's power that keeps the grid just under the month's peak - what the house buys over
        it now, plus what the battery already gives (in 500 W steps, up). None when not known."""
        if (need := self._peak_need_w(f)) is None:
            return None
        return max(self.PEAK_CAP_STEP_W, int(math.ceil(need / self.PEAK_CAP_STEP_W) * self.PEAK_CAP_STEP_W))

    SURPRISE_W = 1000  # the house over what the plan counted on by this much: a load it didn't see coming

    def _surprise_cap(self, f: dict[str, Any], step: dict[str, Any], slot_h: float) -> int | None:
        """Covering the house with a power tariff counting: the battery's power when the house uses far more than the
        plan's slot counted on - the plan's own, or what keeps the grid just under the month's peak if more (500 W
        steps, up). None: no tariff, no limit the battery can take, or nothing unexpected (#279)."""
        limit = self._peak_limit_w()
        if limit is None or not self.can_cap_house() or f.get("house") is None:
            return None
        try:
            plan_w = max(0.0, float(step["house"]) - float(step.get("sun") or 0.0)) / max(slot_h, 0.25) * 1000
        except (KeyError, TypeError, ValueError):
            return None
        use = float(f["house"]) - max(0.0, float(f.get("pv") or 0.0))
        if use < plan_w + self.SURPRISE_W:
            return None
        need = use - (limit - self.PEAK_MARGIN_W)
        return max(500, int(math.ceil(max(plan_w, need) / 500) * 500))

    def _below_peak_reserve(self, f: dict[str, Any]) -> bool:
        """The battery is at or under the level kept for peaks (a power tariff that counts now)."""
        if not getattr(self, "engine", None) or f.get("soc") is None:
            return False
        try:
            from .engine import peak_reserve
            from .powertariff import counts

            pr = peak_reserve(self.ov.settings)
            if not pr or not self.engine.power_tariff() or not counts(dict(self.ov.settings), datetime.now(self.engine.tz)):
                return False
        except Exception:  # noqa: BLE001
            return False
        return float(f["soc"]) <= pr

    def intents(self, letting_go: bool = False) -> dict[str, dict[str, Any]]:
        """letting_go: a hand-back with no plan yet (just after a start) still gets the battery's way back to normal."""
        res = (self.engine.result or {}) if self.engine else {}
        out: dict[str, dict[str, Any]] = {}
        f = self.ov.flow()
        self._batt_keep_w = 0.0  # set below when the battery charges from the grid as planned
        b = res.get("battery")
        expired = False
        if b and b.get("steps"):
            # Only the steps not yet over: a plan that ran out (the planning stopped, an error) never drives the
            # inverter on from its last order - the battery runs as normal until a new plan is there.
            live = self._live_steps(b)
            expired = not live
            b = {**b, "steps": live}
        no_plan = not (b and b.get("steps"))
        if (expired or (no_plan and letting_go) or (no_plan and (getattr(self.ov, "price_info", None) or {}).get("none"))
                or (no_plan and f.get("soc") is None and ((getattr(self, "last", None) or {}).get("battery") or {}).get("intent") not in (None, "normal"))
                or (no_plan and self._foreign_car(f))) \
                and self.engine:
            # No prices anywhere, so no plan: the battery isn't left in its last order (a grid charge would run on
            # without a price) - it runs as normal, the house first, until the prices are back and the plan takes over.
            # The same when the plan is gone because the battery's level is unknown (its sensor gone or unavailable).
            # And with no plan while a car Energy Pilot doesn't control charges: the battery still holds for it (#213).
            soc = f["soc"] if f.get("soc") is not None else self.engine.settings().min_soc
            b = {"steps": [{"t": datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC")).isoformat(), "action": "normal",
                            "soc": soc, "grid": 0.0}], "slot_min": 60, "target": soc}
        if b and b.get("steps"):
            step = b["steps"][0]
            bat = self.engine.settings()
            intent = {"charge_grid": "charge", "hold": "hold", "export": "export"}.get(step["action"], "normal")
            # A hold only because the sun was to cover the house (nothing bought in the plan): the battery runs as
            # normal - the same in the plan, but when the house uses more than foreseen it comes from the battery,
            # not the grid. Not when the sun's surplus is to be sold instead of stored (below).
            sells_sun = (step.get("grid") or 0.0) < -0.01 and getattr(self.ov, "sell_sun", lambda: False)() and self.can_block_sun() \
                and step["action"] == "hold" and self._selling_sun_pays(b["steps"], bat)
            if intent == "hold" and (step.get("grid") or 0.0) <= 0.01 and not sells_sun:
                intent = "normal"
            # Sun the plan didn't foresee while it holds (buying, the battery kept): let it into the battery - not when
            # the plan sells the sun on purpose. Back to holding when the battery starts to give power.
            if intent == "hold" and not sells_sun and self._sun_in_ok() and self._sun_into_hold(f, bat):
                intent = "normal"
            elif intent != "hold":
                getattr(self, "_sunin", {}).clear()
            # Sun the plan counted on that doesn't come, in an hour it meant to fill the battery from the sun: "normal"
            # gave the house the battery instead (a Huawei 824 W at 0.27 €, kept for 0.29 € at 17:00 - #350). A hold
            # while the plan uses it later at a dearer price; normal again once sun goes out to the grid.
            if intent == "normal" and self._sun_short(f, b["steps"]):
                intent = "hold"
            # A car charging on a charger Energy Pilot doesn't control (Clever, a charger with only a meter - #114): the
            # plan never saw it coming, and the battery would empty itself into the car, its power meant for the house.
            # It holds while the car takes more than the sun gives; the plan's own car charging is planned with it.
            self.car_hold = intent == "normal" and self._foreign_car(f)
            house_cap = None
            if (self.car_hold and (getattr(self.ov, "settings", None) or {}).get("car_not_battery") and self.can_cap_house()
                    and f.get("house") is not None):
                # It can still cover the house - not the car: its power limited to what the house uses now (#259)
                house = float(f["house"])
                ev = float(f.get("ev") or 0)
                if ev > 1000 and house >= 0.9 * ev:
                    # A house as big as the car while it charges: the car is most likely still in it (a house sensor with
                    # the car, not found as such - #437, 10 kW to the car). The safe side: the car taken off
                    house = max(0.0, house - ev)
                house_cap = int(math.ceil((house + 150) / 100) * 100)
                self.car_hold = False
            elif self.car_hold:
                intent = "hold"
            self.car_house_only = house_cap is not None  # (shown as "the car charges from the grid, the battery is the house's")
            # A battery another system steers (#119) giving power: ours never fill up from it - no charging from the
            # grid then, and on "normal" a hold while ours would take what it sends out (power going round in a circle)
            if intent in ("charge", "normal") and self._watched_gives(f, f.get("battery"), intent):
                intent = "hold"
            # ... and the other way: one charging never takes from ours. Following the house, ours already leave it out
            # (follow_tick); a battery following the meter by itself holds while it would feed it.
            elif intent == "normal" and not self.follow_on("battery") and self._watched_takes(f, f.get("battery")):
                intent = "hold"
            # Below the minimum (#179): the plan starts at the minimum and can't see a battery under it, and a hold
            # with the grid's charging off lets the inverter's own draw empty it on (a Deye went 24 % -> 9 % and shut
            # the house down). From 2 points under the minimum it is charged from the grid back to 2 above it - on
            # until 1 above. Not while the sun already fills it.
            was_low = bool(getattr(self, "floor_fill", False))
            soc_now = f.get("soc")
            low = soc_now is not None and bool(bat.grid_charge) and intent in ("hold", "normal") and (
                (soc_now < bat.min_soc - FLOOR_GAP and float(f.get("battery") or 0.0) < 300) or (was_low and soc_now < bat.min_soc + 1))
            if low and not was_low:
                _LOGGER.warning("Battery at %.0f %%, below its minimum of %.0f %%: charged back from the grid", soc_now, bat.min_soc)
            self.floor_fill = low
            if low:
                intent = "charge"
                step = {**step, "soc": bat.min_soc + 2}
                b = {**b, "target": bat.min_soc + 2}
            # A battery a point or two short of the charge's end level, and not charging now: no new charge for that -
            # it flapped between charging and holding for 1 % after reaching its target, giving a little each time (#334)
            run = self._charge_run(b["steps"]) if intent == "charge" and not low else None
            if run and run[0] - (soc_now or 0) < TOPUP_GAP and soc_now is not None \
                    and ((getattr(self, "last", None) or {}).get("battery") or {}).get("intent") != "charge":
                intent = "hold"
            # A power tariff (Belgium's capacity tariff): a peak above the month's highest so far - a sauna, an oven -
            # is never left to the grid while the battery holds or charges. It runs as normal at once and covers the
            # house, for a few minutes after the peak has gone (#275: hold kept it from shaving a 6 kW peak).
            peak = not low and self._peak_guard(f)
            # In the minutes after a peak the house under it again: the battery keeps holding (or charging) - it gave
            # 500 W from the peak reserve for minutes with nothing to cover (#360). The next peak is caught at the
            # next look, half a minute on - the bill counts the quarter hour.
            if peak and (need := self._peak_need_w(f)) is not None and need <= 0:
                peak = False
            if intent in ("hold", "charge") and peak:
                intent = "normal"
                # Only what goes over the peak (#279): the battery's power capped at what keeps the grid just under
                # it - the house still buys up to the peak, the battery's power is kept for the rest of the evening
                if (cap := self._peak_cap(f)) is not None:
                    house_cap = min(house_cap, cap) if house_cap else cap
            elif intent in ("normal", "export") and not peak and self._below_peak_reserve(f):
                intent = "hold"  # the reserve for peaks is kept: only a peak may use it (the plan can't see under it)
            if intent == "normal" and (cap := self._surprise_cap(f, step, (b.get("slot_min") or 60) / 60)) is not None:
                # A power tariff and the house suddenly using far more than the plan counted on (a sauna): the battery
                # gives what the plan meant, or what keeps the grid under the peak if that is more - the rest is bought,
                # so the battery isn't emptied in an hour (#279)
                house_cap = min(house_cap, cap) if house_cap else cap
            slot_h = (b.get("slot_min") or 60) / 60  # the step is one price slot (a quarter of an hour in Europe)
            # The time left of the slot: the battery is to reach the step's level by its end, so the power follows
            # what is really left - not the whole slot (that left the battery above the plan when the house used less).
            left_h = slot_h
            try:
                start = datetime.fromisoformat(step["t"])
                left_h = min(slot_h, max(5 / 60, slot_h - (datetime.now(start.tzinfo) - start).total_seconds() / 3600))
            except (KeyError, TypeError, ValueError):
                pass
            charge_kw = min(bat.max_charge_kw, max(0.5, (step["soc"] - (f["soc"] or 0)) / 100 * bat.capacity_kwh / left_h))
            if intent == "charge" and not low and (run := self._charge_run(b["steps"])) and run[1] > left_h:
                # Charging over several slots in a row: one steady power to the end level of the whole run, not slot by
                # slot (a quarter-hour's level and its time left made it jump 0.5 - 2.5 kW, #334). In 100 W steps.
                run_h = run[1] - (slot_h - left_h)
                if run_h > 0:
                    charge_kw = min(bat.max_charge_kw, max(0.5, math.ceil((run[0] - (f["soc"] or 0)) / 100 * bat.capacity_kwh / run_h * 10) / 10))
            # What the plan (or the floor) wants the battery to take from the grid now, before the fuse below: the
            # car's planned hours leave it this room (carspeed.py), so both charge as the plan split them (#346)
            self._batt_keep_w = charge_kw * 1000 if intent == "charge" and (low or step.get("action") == "charge_grid") else 0.0
            if intent == "charge" and bat.import_limit_kw and f.get("house") is not None:
                # The plan counted on what the house was expected to use; the oven and the kettle on at once can take
                # the house over the import limit (the main fuse, a contract's cap) while the battery charges. The
                # charge gives way to what the house really uses now - the car's charging does the same (carspeed.py).
                from .evsplit import has_car

                ev_apart = float(f.get("ev") or 0.0)  # flow() takes the car out of the house's sensor: always added
                # A car just told to charge that isn't drawing yet: its room is kept for it, so the battery doesn't fill
                # the fuse first and get the car stopped again (#241). Only for its first minutes - a full car that never
                # starts doesn't keep the battery waiting.
                car = (getattr(self, "last", None) or {}).get("car") or {}
                if (self.mode("car") == "control" and car.get("intent") == "charge" and time.time() - float(car.get("t") or 0) < CAR_START_S
                        and ev_apart < 500):
                    ev_apart = max(ev_apart, float((getattr(self.ov, "settings", None) or {}).get("charger_kw") or 7.4) * 1000)
                if has_car(f) and float(f.get("house") or 0.0) >= float(f.get("house_raw") or 0.0):
                    ev_apart = 0.0  # the house's sensor has the car in it and that isn't taken out yet (#465)
                use_kw = max(0.0, float(f.get("house") or 0.0) + ev_apart - float(f.get("pv") or 0.0)) / 1000
                if f.get("mains") is not None:
                    # the house's main meter (a Linky) sees it all: what it shows, less what the battery takes now
                    use_kw = max(use_kw, (float(f["mains"]) - max(0.0, float(f.get("battery") or 0.0))) / 1000)
                room = bat.import_limit_kw - use_kw - 0.2  # a little margin for the next minute
                if room < charge_kw:
                    if room < 0.3:
                        intent, charge_kw = "hold", 0.5  # no room at all: wait, the plan picks it up again
                    else:
                        charge_kw = math.floor(room * 10) / 10  # in 100 W steps, not re-sent at every wobble
            if intent == "charge" and (ra := getattr(self.ov, "phase_room_a", lambda: None)()) is not None:
                # The main fuse per phase (phases.py): the busiest phase stays under it. The meter already counts what
                # the battery takes now, so that comes back on top of the room left.
                from .phases import VOLT, battery_phases

                ph = battery_phases(bat.max_charge_kw, (getattr(self, "entities", None) or {}).get("battery"))
                now_a = max(0.0, float(f.get("battery") or 0.0)) / (VOLT * ph)
                fit_kw = (ra + now_a) * VOLT * ph / 1000
                if fit_kw < charge_kw:
                    if fit_kw < 0.3:
                        intent, charge_kw = "hold", 0.5
                    else:
                        charge_kw = math.floor(fit_kw * 10) / 10
            if intent == "charge" and (room_w := self._peak_charge_room_w(f)) is not None and room_w / 1000 < charge_kw:
                # A power tariff: the charge stays under the month's peak - slower and steady, not over it (#279)
                if room_w < 300:
                    intent, charge_kw = "hold", 0.5
                else:
                    charge_kw = math.floor(room_w / 100) / 10
            export_w = 0
            if intent == "export":  # the battery's discharge power: the house's share and what is sold
                charge_kw = min(bat.max_discharge_kw, max(0.5, ((f["soc"] or 0) - step["soc"]) / 100 * bat.capacity_kwh / left_h))
                export_w = int(round(max(0.0, -(step.get("grid") or 0.0)) / slot_h * 1000 / 50) * 50)
                if f.get("house") is not None:  # what the house really uses now is covered first, the rest is sold
                    net = max(0.0, (f.get("house") or 0.0) - (f.get("pv") or 0.0))
                    export_w = int(round(max(0.0, charge_kw * 1000 - net) / 100) * 100)
                    if bat.export_limit_kw is not None:
                        # never more out of the battery than the house plus what may go out (a grid company's limit -
                        # late in a slot the power worked out over the time left would go over it)
                        charge_kw = min(charge_kw, max(0.5, (net + bat.export_limit_kw * 1000) / 1000))
                        export_w = min(export_w, int(bat.export_limit_kw * 1000))
            # A deal that pays for no import in some hours (GloBird's ZEROHERO, #208): while the battery covers the
            # house then, it gives a little more than the house uses - the kettle starting never turns the meter to
            # buying. The margin is learned (zerohero.Margin); only where the inverter can be told a discharge power.
            if (zr := self._zero_rule()) is not None:
                zm = self._zero_margin()
                zm.see(zr, datetime.now(self.engine.tz), f.get("grid"))
                if (intent == "normal" and f.get("house") is not None and not low and not house_cap
                        and (self.profile_steps() or {}).get("export") and bat.export_limit_kw != 0):
                    net = max(0.0, (f.get("house") or 0.0) - (f.get("pv") or 0.0))
                    want_w = int(math.ceil((net + zm.w) / 100) * 100)  # in 100 W steps, not re-sent at every wobble
                    if want_w / 1000 <= bat.max_discharge_kw:
                        intent, charge_kw, export_w = "export", want_w / 1000, zm.w
            out["battery"] = {"intent": intent, "ctx": {
                "emma_min": EMMA_CHARGE_MIN, "emma_device": getattr(self, "emma_device", None) or "",
                **self._solarman_ctx(),
                "grid_charge": bool(bat.grid_charge), "min_soc": round(bat.min_soc), "soc": round(max(f["soc"] or bat.min_soc, bat.min_soc)), "soc_floor": int(max(f["soc"] or bat.min_soc, bat.min_soc)), "soc_floor_below_full": min(99, int(max(f["soc"] or bat.min_soc, bat.min_soc))),
                "soc_hold": int(max(bat.min_soc, math.floor(f["soc"] if f["soc"] is not None else bat.min_soc) - HOLD_BELOW)), "target": round(b.get("target") or step["soc"]),
                "rate": round(100 * charge_kw / ((bat.max_discharge_kw if intent == "export" else bat.max_charge_kw) or 1)), "power_w": round(charge_kw * 1000),
                "max_power_w": min(round(bat.max_discharge_kw * 1000), house_cap) if house_cap else round(bat.max_discharge_kw * 1000),
                "max_charge_w": round(bat.max_charge_kw * 1000),
                "power_kw": round(charge_kw, 2), "max_charge_kw": round(bat.max_charge_kw, 2),
                "max_power_kw": round(min(bat.max_discharge_kw, house_cap / 1000) if house_cap else bat.max_discharge_kw, 2), "export_w": export_w,
                # the whole export's ceiling (sun + battery) where one setting caps both: the export limit, else the battery's
                "sell_cap_w": int(bat.export_limit_kw * 1000) if bat.export_limit_kw else round(charge_kw * 1000),
                "device_id": getattr(self, "service_device", None) or getattr(self, "battery_device", None) or "", "serial": getattr(self, "battery_serial", "") or "",
                **self._windows(b, step)}}
            if any("{charge_a}" in str(self.profile_steps(p) or {}) for p in ["battery", *self.bat_parts()]):
                # Deye limits charging from the grid by a current: the planned power over the battery's voltage.
                out["battery"]["ctx"]["charge_a"] = max(1, round(charge_kw * 1000 / self._battery_volt()))
            if ref_w := adapters.rate_ref_w(self._profile_state("rate_ref")):
                # Fronius: its % limits are of its own WChaMax, not of the battery's power typed in the app (#450)
                out["battery"]["ctx"].update(rate=adapters.ref_rate(charge_kw, ref_w), rate_ref_w=ref_w)
                if house_cap and intent == "normal":  # only the house while a car charges, in whole % of it (#462)
                    out["battery"]["ctx"]["house_rate"] = adapters.ref_rate(min(bat.max_discharge_kw, house_cap / 1000), ref_w)
            if "{sp_sensor}" in str(self.profile_steps() or {}):
                # SolPlanet's schedule services work on this sensor (#277). None found: the call fails loudly, and
                # "Custom mode" after it is never sent alone.
                out["battery"]["ctx"]["sp_sensor"] = self._schedule_sensor() or ""
                if intent == "charge" and "{sp_sensor}" in str((self.profile_steps() or {}).get("charge") or ""):
                    # Charging at the planned power (sp_charge_limited): each new power is the schedule cleared and
                    # written again, and in that gap the battery discharged for minutes (#399: -1.8 kW at 02:15). In one
                    # 2-hour block the power stays unless it moved a lot - the calm ramp's 200 W steps aren't sent.
                    self._sp_steady(out["battery"]["ctx"])
            if "{house_w}" in str(self.profile_steps() or {}):
                # Only for profiles that use it (EcoFlow), rounded - so others aren't re-sent at every small change.
                out["battery"]["ctx"]["house_w"] = int(round((f.get("house") or 0.0) / 50) * 50)
            if "{out_w}" in str(self.profile_steps() or {}):
                # SolPlanet's "Schedule Output Power" is the inverter's whole output, not the sale: the house's use is
                # added, or a 1 kW sale with an 800 W house sells 200 W (#287). Up to whole 500 W, so the schedule isn't
                # written again at every small change; never over what the battery can give.
                ctx_b = out["battery"]["ctx"]
                ctx_b["out_w"] = out_w(f.get("house"), ctx_b.get("power_w"), bat.max_discharge_kw * 1000)
            # The plan holds while the sun has a surplus it sells: the battery mustn't fill up with it anyway (a plain
            # hold still takes the sun). Only inverters whose hold sets the charge limit can do this.
            if intent == "hold" and sells_sun:
                out["battery"]["ctx"].update(max_charge_w=0, max_charge_kw=0, sell_sun=True)
            # "Car first" with a charger that follows the sun by itself (a Zappi on Eco+, a car's own solar mode):
            # the battery holds the sun back, so the surplus shows on the grid and the charger takes it.
            if intent in ("normal", "hold") and self._sun_to_car(f):
                out["battery"]["intent"] = "hold"
                out["battery"]["ctx"].update(max_charge_w=0, max_charge_kw=0, sun_car=True)
            elif (cap := self._sun_car_cap(f, intent)) is not None and cap < out["battery"]["ctx"].get("max_charge_w", cap + 1):
                # ... and one Energy Pilot runs in its own surplus mode: the battery gets only what is over the car's least
                out["battery"]["ctx"].update(max_charge_w=cap, max_charge_kw=round(cap / 1000, 2), sun_car=True)
        # The car charging: the battery plan has its charge in (engine.car_load) and decides itself whether the
        # battery helps it or holds - no fixed rule here.
        if out.get("battery") and self.bat_parts():
            out.update(self._share(out["battery"], f))
        g = res.get("generator")
        if g and self.ov.settings.get("offgrid"):
            out["generator"] = {"intent": "run" if g.get("run") else "off", "ctx": {"why": g.get("why")}}
        reserve = self._batt_reserve(f, (out.get("battery") or {}).get("intent"))
        if self.ov.ev() is not None:
            tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
            car = res.get("car") or {}
            now = datetime.now(tz)
            slot = int(car.get("slot_min") or 60)
            hour = now.replace(minute=now.minute // slot * slot if slot < 60 else 0, second=0, microsecond=0)  # the slot now
            planned = {datetime.fromisoformat(t) for t in (car.get("hours") or [])}
            # "Charge now" as the panel shows it: the owner's own helper when there is one, else the setting
            manual = bool((self.ov.ev() or {}).get("manual"))
            from .carspeed import decide

            st = dict(self.ov.settings)
            from .powertariff import counts

            if self.engine and (pt := self.engine.power_tariff()) and counts(st, datetime.now(self.engine.tz)):
                st["peak_kw"] = pt["limit_kw"]  # (a free hour - night, weekend - has no peak to keep under)
            if st.get("ev_follow_sun") is None:
                st["ev_follow_sun"] = bool(self.ov.role("pv_power"))  # on by default when there is solar
            # A charger that follows the sun by itself (evcc on "smart"): it does that between our own charging - Energy
            # Pilot only starts the planned hours and "charge now", and keeps the sun from it when selling pays more.
            # (only when the user turned it on - "Let evcc follow the sun itself", off by default: on "smart" evcc's own
            # plans may also buy from the grid, outside Energy Pilot's plan)
            rests = bool(st.get("evcc_smart")) and bool(adapters.charger_rest(getattr(self, "platforms", {}).get("car"), getattr(self, "entities", {}).get("car", [])))
            if rests:
                st["ev_follow_sun"] = False
            need = float(car.get("need_kwh") if car.get("need_kwh") is not None else 1.0)
            ev = self.ov.ev() or {}
            # "Charge now" charges to full, past the everyday target - pressed by hand, power is wanted now (#106);
            # it ends when the car is unplugged. Only a full car stops it.
            if manual and ev.get("soc") is not None and ev["soc"] >= 100:
                manual = False
            if ev.get("paused") and not manual:
                need, hour, planned = 0.0, None, set()  # stopped by hand (#241): not the plan, not the sun
            if not manual and ev.get("soc") is not None and ev["soc"] >= ev.get("target", 100):
                if ev["soc"] < ev.get("sun_target", ev.get("target", 100)) and st.get("ev_follow_sun"):
                    need = 1.0  # the sun's surplus may fill it further (to its own limit) - no grid hours are planned for it
                    hour, planned = None, set()
                else:
                    need = 0.0  # at its limit: it stops, in the sun too (spares the battery)
            st["onoff"] = self.onoff("car")
            if reserve is not None:
                st["batt_sun_w"] = reserve  # only the sun can fill it: it gets the sun first (what it takes - battfull.py)
            st["phase_room_a"] = getattr(self.ov, "phase_room_a", lambda: None)()  # the main fuse per phase (carspeed.py)
            st["min_a"] = self.min_amps("car")
            from .chargers import car_max_kw

            st["car_max_kw"] = car_max_kw(st, "car")  # the car can't take more than this (#248)
            st["car_on"] = ((getattr(self, "last", None) or {}).get("car") or {}).get("intent") in ("charge", "sun")  # told to charge (carspeed.car_draw)
            st["batt_keep_w"] = float(getattr(self, "_batt_keep_w", 0.0) or 0.0)  # the battery's planned share (carspeed.py)
            st["sun_held_w"] = self._sun_held_w()  # the sun held back now, from the light sensor (sunpot.py, #221)
            st.update(self._phase_settings("car", st))
            d = self._dwell("car", st["onoff"], self._cloud_grace(decide(f, st, hour in planned, manual, need, self._sun_on and self._short_ok("car")), st["onoff"]))
            self._sun_on, self.car_why = d["sun"], d["why"]
            self._short_seen("car", d)
            self._phase_seen("car", st, d.get("phases"))
            intent = "charge" if d["charge"] else "stop"
            if st.get("ev_mode") == "solar" and not manual and d["why"] not in ("not_plugged", "no_need", "fuse") \
                    and adapters.charger_sun(getattr(self, "platforms", {}).get("car"), getattr(self, "entities", {}).get("car", [])):
                # "Sun only" with a charger that has its own surplus mode (a Zappi's Eco+): left in it while the car
                # needs power - it follows the sun better than switching full power on and off, and never buys (#268)
                intent, self.car_why = "sun", "own_sun"
            elif rests and d["charge"] and not manual and car.get("smart_now"):
                # A planned slot with sun enough for evcc: it charges on the surplus by itself - "now" would buy the rest
                intent, self.car_why = "rest", "own_plan_sun"
            elif rests and not d["charge"] and d["why"] != "fuse":
                # Not ours to charge now: back to its own planning - unless the sun sells for more now than a later
                # car hour costs, then "off" keeps the sun from it (evcc's plans wait until it pays again). The main
                # fuse always stops it: on "smart" evcc could go on charging.
                intent = "stop" if car.get("sun_off") else "rest"
                if intent == "stop":
                    self.car_why = "sun_sold"
            out["car"] = {"intent": intent, "ctx": {"current": d["current"], **({"phases": d["phases"]} if d.get("phases") else {})}}
            if getattr(self, "car_timer", None):
                # No charger: the car's own timer gets the plan's window - never turned off (off, it charges at once)
                if (tw := self._timer_want(car, planned, slot, now, manual)) is None:
                    out.pop("car", None)
                else:
                    out["car"] = tw
        out.update(self._more_intents(f, res, out.get("car"), reserve))
        return out

    car_timer: dict[str, str] | None = None  # the car's own charge timer when there is no charger (cartimer.py)

    def _timer_want(self, car: dict[str, Any], planned: set, slot: int, now: datetime, manual: bool) -> dict[str, Any] | None:
        """The window to have in the car's timer (cartimer.py): the plan's one unbroken run, "charge now" from now - but
        the one written stays while it may not be moved. None: nothing to write (no charge planned, the car is full)."""
        from . import cartimer

        last = self.__dict__.setdefault("_timer_last", {})
        if manual:
            need = float(car.get("need_kwh") or 0.0)
            from .engine import car_kw

            try:
                kw = float(car_kw(self.engine)) if self.engine else 7.0
            except Exception:  # noqa: BLE001 - a rough length is enough for "charge now"
                kw = 7.0
            kw = kw if kw > 0 else 7.0
            try:
                held = (datetime.fromisoformat(last["start"]), datetime.fromisoformat(last["end"])) if last.get("manual") else None
            except (KeyError, TypeError, ValueError):
                held = None
            if held and held[0] - timedelta(minutes=5) <= now < held[1]:
                win = held  # "charge now" written once: not moved to "now" every minute, or the car never starts (#255)
            else:
                # a minute or two ahead: the car's timer starts when its start time comes, not one already passed
                start = now.replace(second=0, microsecond=0) + timedelta(minutes=2)
                win = (start, start + timedelta(hours=max(1.0, need / kw if need else 4.0)))
        else:
            win = cartimer.window(sorted(planned), slot / 60)
        if win is None:
            return None
        if not cartimer.due(last or None, win[0], win[1], now) and last.get("start") and not manual:
            win = (datetime.fromisoformat(last["start"]), datetime.fromisoformat(last["end"]))
        elif last.get("start") != win[0].isoformat() or last.get("end") != win[1].isoformat():
            if win[0] <= now:  # a window that has begun: the car's timer starts when its start time comes, not one passed (#254)
                win = (now.replace(second=0, microsecond=0) + timedelta(minutes=2), win[1])
            last.update(start=win[0].isoformat(), end=win[1].isoformat(), t=now.timestamp(), manual=manual)
        self.car_why = "car_timer"
        return {"intent": "timer", "ctx": {"start": win[0].strftime("%H:%M"), "end": win[1].strftime("%H:%M"),
                                           "from": win[0].isoformat(), "to": win[1].isoformat()}}

    MIN_ON_S = 15 * 60  # an on/off charger (a smart plug, a Shelly) stays on at least this long once started ...
    MIN_OFF_S = 10 * 60  # ... and off this long once stopped - a relay and a car aren't for switching every few minutes (#76)
    HARD_STOP = ("fuse", "not_plugged", "no_need")  # these stop at once: the fuse, unplugged, full

    CLOUD_GRACE_S = 180  # a car maker's cloud blinks: "unplugged" or "full" for a reading or two while it charges on

    def _cloud_grace(self, d: dict[str, Any], onoff: bool = True, now: float | None = None) -> dict[str, Any]:
        """A car measured through its maker's cloud: charging, it isn't stopped for "unplugged" or "full" until that has
        held a few minutes (#107: on at 6:00, off at 6:01:57, then ten minutes' wait). The fuse still stops at once."""
        now = time.time() if now is None else now
        last = self.__dict__.setdefault("_switched", {}).get("car")
        if not onoff or d.get("charge") or d.get("why") not in ("not_plugged", "no_need") or not (last and last["on"]):
            self.__dict__.pop("_cloud_off_since", None)
            return d
        try:
            cloud = self.ov.ev_cloud() is not None
        except Exception:  # noqa: BLE001
            cloud = False
        if not cloud:
            return d
        since = self.__dict__.setdefault("_cloud_off_since", now)
        return d if now - since >= self.CLOUD_GRACE_S else {**d, "charge": True, "why": "cloud_grace"}

    def _dwell(self, part: str, onoff: bool, d: dict[str, Any], now: float | None = None) -> dict[str, Any]:
        """An on/off charger: the sun's ups and downs don't switch it on and off every few minutes. Started, it stays
        on its minimum time; stopped, it stays off its minimum time. The fuse, unplugging, a full car and "Charge now"
        always go at once. A charger that can turn its current down isn't touched."""
        if not onoff:
            return self._calm(part, d, now)
        now = time.time() if now is None else now
        sw = self.__dict__.setdefault("_switched", {})
        last = sw.get(part)
        if last and last["on"] != d["charge"]:
            held = now - last["t"]
            if last["on"] and d["why"] not in self.HARD_STOP and held < self.MIN_ON_S:
                d = {**d, "charge": True, "why": "min_on"}
            elif not last["on"] and d["why"] != "manual" and held < self.MIN_OFF_S:
                d = {**d, "charge": False, "sun": False, "why": "min_off"}
        if not last or last["on"] != d["charge"]:
            sw[part] = {"on": d["charge"], "t": now if last else 0.0}  # (unknown at start: no wait)
        return d

    SUN_ON_S = 10 * 60  # a charger that turns its current down, on the sun: started, it charges at least this long ...
    SUN_OFF_S = 10 * 60  # ... and stopped, it pauses at least this long - not stop/start every few minutes (#392)
    CUR_STEP_S = 120  # its current is raised at most this often ...
    CUR_STEP_A = 2  # ... and only by this much or more; a drop of this much goes at once (the sun falling away)

    def _calm(self, part: str, d: dict[str, Any], now: float | None = None) -> dict[str, Any]:
        """A charger that turns its current down, following the sun: calm. It changed current every half minute and
        stopped/started about every 20 minutes as the sun came and went (#392). Started on the sun it charges its
        minimum time (at its lowest step), stopped it pauses its minimum time; the current is raised every 2 minutes at
        most and by 2 A or more, a drop of 2 A or more goes at once. The fuse, unplugging, a full car, "Charge now" and
        the planned hours are never held."""
        now = time.time() if now is None else now
        sw = self.__dict__.setdefault("_sun_switched", {})
        last = sw.get(part)
        sunny = d.get("why") in ("sun", "sun_only", "waiting", "short", None) and d.get("why") not in self.HARD_STOP
        if last and last["on"] != d.get("charge") and sunny and not d.get("manual"):
            held = now - last["t"]
            if last["on"] and last.get("sun") and held < self.SUN_ON_S:
                d = {**d, "charge": True, "sun": True, "why": "min_on", "current": 6}  # its lowest step
            elif not last["on"] and held < self.SUN_OFF_S and d.get("why") == "sun":
                d = {**d, "charge": False, "sun": False, "why": "min_off"}
        if not last or last["on"] != d.get("charge"):
            sw[part] = {"on": bool(d.get("charge")), "t": now if last else 0.0, "sun": bool(d.get("sun"))}
        cur = d.get("current")
        if d.get("charge") and d.get("sun") and isinstance(cur, (int, float)):
            cs = self.__dict__.setdefault("_sun_cur", {})
            prev = cs.get(part)
            if prev and prev["a"] is not None:
                up, drop = cur - prev["a"], prev["a"] - cur
                if drop >= self.CUR_STEP_A or (up >= self.CUR_STEP_A and now - prev["t"] >= self.CUR_STEP_S):
                    cs[part] = {"a": cur, "t": now}
                else:
                    d = {**d, "current": prev["a"]}  # a small change, or a raise too soon: the current stays
            else:
                cs[part] = {"a": cur, "t": now}
        elif not d.get("charge"):
            self.__dict__.setdefault("_sun_cur", {}).pop(part, None)
        return d

    SHORT_S = 300  # a car on the sun may fall short of its lowest step this long (a cloud) - then it stops

    def _batt_reserve(self, f: dict[str, Any], policy: Any) -> float | None:
        """The sun kept for the house battery before a car gets any (W) - None when it isn't kept (it may charge from
        the grid, or it is full). The battery's full charge power, or less when it takes less (battfull.py)."""
        from .battfull import limit_w

        if not self.engine or f.get("soc") is None:
            return None
        if getattr(self, "spill", None) is None:
            from .battfull import Spill

            self.spill = Spill()
        full = self.spill.update(f, policy, time.time())
        bat = self.engine.settings()
        if bat.grid_charge or f["soc"] >= bat.max_soc - 1:
            return None
        w = bat.max_charge_kw * 1000
        cap = None
        if not f.get("batteries"):  # one battery: its own limit (with more, one pack's limit isn't all of them)
            try:
                cap = limit_w(self.ha.states, self._battery_volt())
            except Exception:  # noqa: BLE001
                cap = None
        if cap is not None:
            w = min(w, cap)
        if full is not None:
            w = min(w, full)
        return w

    def _short_ok(self, part: str) -> bool:
        """A car on the sun keeps its margin below the lowest step only for a while: a cloud is bridged, but it
        doesn't go on taking from the battery or the grid on "Sun"."""
        since = getattr(self, "_short_since", {}).get(part)
        return since is None or time.time() - since < self.SHORT_S

    def _short_seen(self, part: str, d: dict[str, Any]) -> None:
        if not hasattr(self, "_short_since"):
            self._short_since = {}
        if d.get("sun") and d.get("short"):
            self._short_since.setdefault(part, time.time())
        else:
            self._short_since.pop(part, None)

    def _share(self, want: dict[str, Any], f: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """More batteries: the same thing to all - the same level to charge to or hold at - with the power shared by
        what each can take. Battery 1 keeps its share under "battery", the others get theirs (bat2 …)."""
        from . import batteries

        s = self.ov.settings
        more = batteries.extras(s)
        try:
            own = self.own_limits_kw()
        except Exception:  # noqa: BLE001 - controls not found yet
            own = None
        c1, d1 = batteries.main_kw(s, self.max_power_kw(), own)
        cs = [c1] + [float(b.get("charge_kw") or 3) for b in more]
        ds = [d1] + [float(b.get("discharge_kw") or b.get("charge_kw") or 3) for b in more]
        packs = f.get("batteries") or []
        ctx = want["ctx"]
        out = {}
        # Running on their own, two batteries each keep the grid at zero: one empties into the house while the other
        # (that sees it as sun - a SolarEdge on a Victron's AC-out) fills up from it, losing power both ways. With no
        # sun to spare, none of them may charge on "normal" - the house is covered, and nothing goes round in a circle.
        pv, house = float(f.get("pv") or 0.0), float(f.get("house") or 0.0) + float(f.get("ev") or 0.0)
        no_spare_sun = want["intent"] == "normal" and pv - house < 100
        # One battery emptying while another fills is the same circle, whatever the sun sensor says - a SolarEdge
        # inverter's AC power counts its own battery as "sun" (#103). So on "normal", while one gives more than 300 W
        # (and until it's under 150 W, so a limit doesn't flap), the others may not charge.
        held = getattr(self, "_xdis", set())
        dis = {i for i, p in enumerate(packs) if p.get("power") is not None
               and (p["power"] < -300 or (i in held and p["power"] < -150))} if len(packs) > 1 else set()
        self._xdis = dis
        # A battery kept from charging stays so for at least 15 minutes: on a SolarEdge it is a change of mode, and
        # those are saved in the inverter's flash - not to be flipped each time the other one starts or stops (#106).
        now = time.time()
        until = self.__dict__.setdefault("_xblock", {})
        for i in range(len(packs)):
            if want["intent"] == "normal" and dis - {i}:
                until[i] = now + XBLOCK_S
        # Some batteries don't obey "don't charge" here: a Victron with DVCC on ignores its ESS charge limit in watts
        # and takes the other's power as AC-coupled sun (#103). If one still charges a minute after being told not to,
        # the one emptying is held instead (its own "hold": the sun still covers the house, the grid the rest) - for
        # 15 minutes, so it doesn't start the circle again the moment it stops. Only with the grid measured (a hold
        # with the grid away would leave the house to the other battery alone) and only on "normal".
        if getattr(self, "_xn", None) != len(packs):  # a battery added or taken away: the old holds are gone
            self._xleak, self._xhold, self._xn = {}, {}, len(packs)
        leak, xhold = self._xleak, self._xhold
        # the grid really measured (not worked out from the rest) - a hold must leave the house on the grid
        on_grid = f.get("grid") is not None and bool(self.ov.role("grid_power")) if hasattr(self.ov, "role") else f.get("grid") is not None
        parts = ["battery", *self.bat_parts()]
        for i, p in enumerate(packs):
            # the ones emptying hard (over 300 W, not just still above the 150 W release) - timed per such set, so
            # another battery taking over starts the minute again
            src = frozenset(j for j in dis - {i} if (packs[j].get("power") or 0) < -300)
            told = want["intent"] == "normal" and i < len(parts) and self.mode(parts[i]) == "control"
            if src and told and p.get("power") is not None and p["power"] > 300:
                since = leak.get(i)
                if not since or since[1] != src:
                    leak[i] = since = (now, src)
                if now - since[0] >= XLEAK_S and on_grid:
                    for j in src:
                        if xhold.get(j, 0) <= now:  # not stretched while held: after 15 minutes it is looked at anew
                            _LOGGER.info("Battery %s keeps charging from battery %s - holding battery %s instead", i + 1, j + 1, j + 1)
                            xhold[j] = now + XBLOCK_S
            else:
                leak.pop(i, None)
        holding = {j for j, t in xhold.items() if t > now} if want["intent"] == "normal" and on_grid else set()
        for i in range(len(packs)):
            if holding - {i}:
                until[i] = max(until.get(i, 0), now + 60)  # the others stay kept from charging while one is held
        for i, part in enumerate(["battery", *self.bat_parts()]):
            cshare, dshare = cs[i] / sum(cs), ds[i] / sum(ds)
            share = dshare if want["intent"] == "export" else cshare
            own = packs[i]["soc"] if i < len(packs) and packs[i].get("soc") is not None else ctx["soc"]
            info = {"device": getattr(self, "battery_device", None) or "", "serial": getattr(self, "battery_serial", "") or ""} if i == 0 \
                else self.bat_info.get(part) or {}
            c = {**ctx, "soc": round(max(own, ctx.get("min_soc") or 0)), "soc_floor": int(max(own, ctx.get("min_soc") or 0)), "soc_floor_below_full": min(99, int(max(own, ctx.get("min_soc") or 0))),
                 "soc_hold": int(max(ctx.get("min_soc") or 0, math.floor(own) - HOLD_BELOW)), "power_w": round(ctx["power_w"] * share), "power_kw": round(ctx["power_kw"] * share, 2),
                 "max_power_w": round(ctx["max_power_w"] * dshare), "max_power_kw": round(ctx["max_power_kw"] * dshare, 2),
                 "max_charge_w": round(ctx["max_charge_w"] * cshare), "max_charge_kw": round(ctx["max_charge_kw"] * cshare, 2),
                 "export_w": int(round(ctx.get("export_w", 0) * dshare / 50) * 50),
                 **({"charge_a": max(1, round(ctx["charge_a"] * cshare))} if "charge_a" in ctx else {}),
                 "device_id": info.get("device") or "", "serial": info.get("serial") or ""}
            if no_spare_sun or (want["intent"] == "normal" and (dis - {i} or holding - {i})):
                c.update(max_charge_w=0, max_charge_kw=0)
            if want["intent"] == "normal" and until.get(i, 0) > now:
                c["no_charge"] = True  # held 15 minutes: only for the profiles that change mode for it (SolarEdge)
            out[part] = {"intent": "hold" if i in holding else want["intent"], "ctx": c}
        return out

    def _more_intents(self, f: dict[str, Any], res: dict[str, Any], first: dict[str, Any] | None,
                      reserve: float | None = None) -> dict[str, dict[str, Any]]:
        """The extra chargers, one after the other: charger 1 comes first, then 2 … - the sun's surplus and the room
        under the main fuse that the chargers before have taken are gone for the next. So the last one is turned
        down (and stopped) first."""
        from . import chargers
        from .carspeed import VOLT, decide

        more = chargers.extras(self.ov.settings)
        if not more:
            return {}
        tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
        now = datetime.now(tz)
        st = self.ov.settings

        def watts(want: dict[str, Any] | None, kw: float, phases: Any) -> float:
            if not want or want["intent"] != "charge":
                return 0.0
            ph = int(phases or (3 if kw > 7.5 else 1))
            return float(want["ctx"]["current"]) * VOLT * ph

        main_kw = float(st.get("charger_kw") or 7.4)
        taken = watts(first, main_kw, ((first or {}).get("ctx") or {}).get("phases") or st.get("charger_phases"))
        cars_now = sum(max(0.0, x.get("power") or 0.0) for x in (f.get("cars") or []))
        main_now = max(0.0, (f.get("ev") or 0.0) - cars_now)  # flow's ev has all the chargers in it
        if (first or {}).get("intent") == "rest":
            taken = main_now  # evcc on "smart" runs by itself: what it draws now is taken
        base_grid = (f.get("grid") - main_now - cars_now) if f.get("grid") is not None else None
        out = {}
        # One charger at a time (#150): a charger waits while one before it draws - or wants to and may yet start
        # (5 minutes; then it is taken for full and the next may go). The cars before it come first.
        one, draw_before, want_before = bool(st.get("chargers_one")), main_now, taken > 0
        waited = self.__dict__.setdefault("_one_wait", {})
        for part, c, now_c, plan in zip(self.car_parts(), more, f.get("cars") or [{}] * len(more), res.get("cars") or [{}] * len(more)):
            kw = float(c.get("charger_kw") or 7.4)
            slot = int((plan or {}).get("slot_min") or 60)
            hour = now.replace(minute=now.minute // slot * slot if slot < 60 else 0, second=0, microsecond=0)
            planned = hour in {datetime.fromisoformat(t) for t in ((plan or {}).get("hours") or [])}
            own = max(0.0, now_c.get("power") or 0.0)
            # This car sees the house as using what the chargers before it want - sun and fuse alike.
            g = None if base_grid is None else base_grid + taken + own
            flow = {"pv": f.get("pv"), "house": None if f.get("house") is None else f["house"] + taken,
                    "battery": f.get("battery"), "plug": now_c.get("plug"), "ev": own, "grid": g}
            cs = {**st, "charger_kw": kw, "charger_phases": c.get("phases"),
                  "peak_kw": (self.engine.power_tariff() or {}).get("limit_kw") if getattr(self, "engine", None) else None,
                  "ev_follow_sun": c.get("follow_sun", st.get("ev_follow_sun", bool(self.ov.role("pv_power")))), "onoff": self.onoff(part),
                  "min_a": self.min_amps(part)}
            from .chargers import car_max_kw

            cs["car_max_kw"] = car_max_kw(st, part, c)  # the car can't take more than this (#248)
            cs["ev_mode"] = c.get("mode")  # each charger's own Cheapest/Sun choice
            cs["sun_held_w"] = self._sun_held_w()  # (what charger 1 took is in the house it sees already)
            if reserve is not None:
                cs["batt_sun_w"] = reserve  # the same sun kept for the house battery as for charger 1
            cs.update(self._phase_settings(part, cs))
            need = float((plan or {}).get("need_kwh") if (plan or {}).get("need_kwh") is not None else 1.0)
            d = self._dwell(part, cs["onoff"], decide(flow, cs, planned, bool(c.get("now")), need, self._sun_on_more.get(part, False) and self._short_ok(part)))
            self._sun_on_more[part], self.more_why[part] = d["sun"], d["why"]
            self._short_seen(part, d)
            self._phase_seen(part, cs, d.get("phases"))
            want = {"intent": "charge" if d["charge"] else "stop", "ctx": {"current": d["current"], **({"phases": d["phases"]} if d.get("phases") else {})}}
            if one:
                if draw_before > self.ONE_DRAW_W:
                    blocked = True
                    waited.pop(part, None)
                elif want_before:
                    blocked = time.time() - waited.setdefault(part, time.time()) < self.ONE_WAIT_S
                else:
                    blocked = False
                    waited.pop(part, None)
                if blocked and want["intent"] == "charge":
                    want = {"intent": "stop", "ctx": want["ctx"]}
                    self.more_why[part] = "one_at_a_time"
                draw_before += own
                want_before = want_before or want["intent"] == "charge"
            out[part] = want
            taken += watts(want, kw, d.get("phases") or c.get("phases"))
        return out

    # A charger told to stop (#447): many (Easee without authorisation, most others) start by themselves the moment a
    # car is plugged in, and a pause sent while no car was in is forgotten. So the stop is sent again at plug-in, when
    # the owner presses stop, and when power still flows after it - and the owner is told when it goes on charging.
    CAR_STILL_W = 500.0  # drawing more than this after a stop: still charging
    CAR_VERIFY_S = 75.0  # this long after the stop was sent (longer for slow kit, react.py): sent once more, then told
    CAR_STILL_AGAIN_S = 600.0  # while it goes on charging regardless: the stop again at most this often
    PLUG_SETTLE_S = 3.0  # a plug sensor changed: the car's round this soon after (not at the next minute)

    def _car_now(self, part: str, f: dict[str, Any]) -> tuple[bool | None, float | None]:
        """A charger's plug and its measured power now (power None: not measured - a guessed power proves nothing)."""
        cars = list(f.get("cars") or [])
        if part == "car":
            ev = f.get("ev")
            if f.get("ev_est") or ev is None or not getattr(self.ov, "role", lambda _r: None)("ev_power"):
                return f.get("plug"), None
            return f.get("plug"), max(0.0, float(ev) - sum(float(c.get("power") or 0.0) for c in cars))
        try:
            c = cars[self.car_parts().index(part)] or {}
        except (ValueError, IndexError):
            return None, None
        p = c.get("power")
        return c.get("plug"), None if p is None else float(p)

    def _car_watch(self, part: str, prev: dict[str, Any] | None, want: dict[str, Any], mode: str, f: dict[str, Any],
                   now_t: float) -> str | None:
        """Why a charger's stop is sent again now: "plugged" (a car just came in), "pressed" (the owner's stop),
        "still_on" (power still flows after the stop). None: nothing to send again. Any charger, not only Easee."""
        plug, power = self._car_now(part, f)
        seen = self.__dict__.setdefault("_plug_seen", {})
        was, seen[part] = seen.get(part), plug
        still = self.__dict__.setdefault("car_still", {})
        pressed = self.__dict__.setdefault("_car_pressed", set())
        if (mode != "control" or self.blocked(part) or not prev or "result" not in prev or prev.get("intent") != "stop"
                or want.get("intent") != "stop" or (part == "car" and getattr(self, "car_timer", None))):
            still.pop(part, None)
            pressed.discard(part)
            return None
        if part in pressed:
            pressed.discard(part)
            return "pressed"
        if plug is True and was is False:
            still.pop(part, None)
            return "plugged"
        if plug is False or power is None or power < self.CAR_STILL_W:
            if still.pop(part, None) is not None:
                _LOGGER.info("%s stopped charging after the stop was sent again", part)
            return None
        wait = react.wait(self.CAR_VERIFY_S, self.ov.settings if isinstance(getattr(self.ov, "settings", None), dict) else {},
                          react.key("car", (getattr(self, "platforms", {}) or {}).get(part)))
        if now_t - float(prev.get("t") or 0) < wait:
            return None
        s = still.get(part)
        if s is None:
            still[part] = {"since": round(now_t), "tries": 1, "w": round(power), "warn": False}
            _LOGGER.info("%s still charges (%d W) although told to stop - sending the stop again", part, power)
            return "still_on"
        s["w"] = round(power)
        if not s["warn"]:
            s["warn"] = True
            _LOGGER.warning("%s keeps charging (%d W) although told to stop twice - the owner is told", part, power)
        if now_t - float(prev.get("t") or 0) >= self.CAR_STILL_AGAIN_S:
            s["tries"] += 1
            return "still_on"
        return None

    def car_still_on(self) -> dict[str, dict[str, Any]]:
        """The chargers that go on charging although told to stop twice (for Styring and the message)."""
        return {p: dict(s) for p, s in (self.__dict__.get("car_still") or {}).items() if s.get("warn")}

    def stop_pressed(self, part: str = "car") -> None:
        """The owner pressed stop: the next round sends the stop again even when it was already the order."""
        self.__dict__.setdefault("_car_pressed", set()).add(part)

    def _plug_entities(self) -> set[str]:
        from . import chargers

        st = self.ov.settings if isinstance(getattr(self.ov, "settings", None), dict) else {}
        out = {getattr(self.ov, "role", lambda _r: None)("ev_plug")}
        out |= {c.get("plug") for c in chargers.extras(st) if isinstance(c, dict)}
        out |= {c.get("plug") for c in st.get("cars") or [] if isinstance(c, dict)}
        return {e for e in out if isinstance(e, str) and e}

    def watch_plugs(self) -> None:
        """Listen to the chargers' plug sensors: a car plugged in gets its round within seconds (#447)."""
        if not getattr(self, "_plug_listening", False) and hasattr(self.ha, "on_state"):
            self.ha.on_state.append(self._on_plug)
            self._plug_listening = True

    def _on_plug(self, entity_id: str, old: dict | None, new: dict | None) -> None:
        if entity_id not in (self.__dict__.get("_plug_ents") or ()) or self.__dict__.get("_plug_pending"):
            return
        if old is None or new is None or old.get("state") == new.get("state"):
            return
        try:
            if not any(self.mode(p) == "control" for p in ["car", *self.car_parts()]):
                return
            loop = asyncio.get_running_loop()
        except Exception:  # noqa: BLE001 - only a quicker round; the minute's round comes anyway
            return
        self._plug_pending = True
        loop.call_later(self.PLUG_SETTLE_S, lambda: loop.create_task(self._plug_tick()))

    async def _plug_tick(self) -> None:
        self._plug_pending = False
        try:
            await self.tick(("car",))
        except Exception:  # noqa: BLE001 - the minute's round does it then
            _LOGGER.debug("Car round after plug-in failed", exc_info=True)

    ONE_DRAW_W = 300  # one charger at a time: a charger drawing more than this keeps the next from starting
    ONE_WAIT_S = 300  # a charger before it that wants to but draws nothing for this long is full: the next may go
    PHASE_HOLD_S = 600  # at most one change between 1 and 3 phases per 10 minutes (the car pauses at each)

    def _sun_held_w(self) -> float:
        """What of the sun held back (selling stopped, the export at its limit) the car may count on - 0 without a
        light sensor, before it is learned, and whenever the sun runs free (sunpot.py)."""
        sp = getattr(getattr(self, "engine", None), "sun_pot", None)
        try:
            return float(sp.usable_w(time.time())) if sp is not None else 0.0
        except Exception:  # noqa: BLE001 - never worth the car's round
            return 0.0

    def phase_picked(self, part: str) -> str | None:
        """The 1/3-phase control picked for this charger in the settings (#233)."""
        from . import chargers

        st = getattr(getattr(self, "ov", None), "settings", None)
        st = st if isinstance(st, dict) else {}
        if part == "car":
            e = st.get("ev_phase_ctl")
        else:
            e = dict(zip(self.car_parts(), chargers.extras(st))).get(part, {}).get("phase_ctl")
        return e if isinstance(e, str) and e in self.ha.states else None

    def phase_ctl(self, part: str) -> dict[str, Any] | None:
        """This charger's 1/3-phase control: the one picked, else found among its own controls."""
        if e := self.phase_picked(part):
            return adapters.phase_control([e], self.ha.states, picked=True)
        return adapters.phase_control((getattr(self, "entities", None) or {}).get(part) or [], self.ha.states)

    def _phase_settings(self, part: str, st: dict[str, Any]) -> dict[str, Any]:
        """What decide() needs to switch phases - only with the setting on and a phase choice on the charger."""
        if not st.get("ev_phase_switch"):
            return {}
        pc = self.phase_ctl(part)
        if not pc:
            return {}
        held = time.time() - self._phase_at.get(part, 0) < self.PHASE_HOLD_S or self._phase_refused_now(part)
        return {"phase_switch": True, "phase_now": pc["now"], "phase_lock": held and pc["now"] is not None}

    PHASE_REFUSED_S = 6 * 3600  # a charger that refused a phase change (NexBlue: 6 per session, #378): none for 6 hours

    def _phase_refused_now(self, part: str) -> bool:
        return time.time() - (getattr(self, "_phase_refused", None) or {}).get(part, 0) < self.PHASE_REFUSED_S

    def _phase_seen(self, part: str, st: dict[str, Any], phases: int | None) -> None:
        if phases and st.get("phase_switch") and st.get("phase_now") and phases != st["phase_now"]:
            self._phase_at[part] = time.time()

    def _phase_call(self, part: str, want: dict[str, Any]) -> list[dict[str, Any]]:
        ph = (want.get("ctx") or {}).get("phases")
        if want.get("intent") != "charge" or ph not in (1, 3):
            return []
        pc = self.phase_ctl(part)
        if not pc:
            return []
        # Already on those phases: nothing sent - each write counted as a switch on a NexBlue (6 per session), and once
        # they were used up the refused phase write stopped the whole start: the car didn't charge (#378, #377)
        if pc.get("now") == ph or self._phase_refused_now(part):
            return []
        if pc.get("switch"):
            return [{"domain": "switch", "service": f"turn_{pc[str(ph)]}", "data": {"entity_id": pc["entity"]}, "phase": part}]
        return [{"domain": "select", "service": "select_option", "data": {"entity_id": pc["entity"], "option": pc[str(ph)]}, "phase": part}]

    def calls(self, part: str, want: dict[str, Any]) -> list[dict[str, Any]]:
        out = self._calls(part, want)
        relay = (getattr(self, "relays", None) or {}).get(part) if part.startswith("car") else None
        if not relay:
            return out
        dom = relay.split(".")[0]
        if want.get("intent") in ("charge", "sun"):
            # Power first: the charger behind it comes online, then is set and started (_send waits for it)
            return [{"domain": dom, "service": "turn_on", "data": {"entity_id": relay}}] + out
        if want.get("intent") == "stop":
            # The charger stopped while it is still there, then its power off; a charger already gone (no power)
            # can't be written - the relay off is all it takes
            live = [c for c in out if (self.ha.states.get(str((c.get("data") or {}).get("entity_id"))) or {}).get("state")
                    not in ("unavailable",)]
            return live + [{"domain": dom, "service": "turn_off", "data": {"entity_id": relay}}]
        return out

    def _dark(self, now: float | None = None) -> bool:
        """No sun to spare now: the sun over the house under DARK_W for DARK_S, until it is over LIGHT_W again (a margin,
        so it doesn't flip). The spare, not the sun: 300 W of sun under a 900 W house charges nothing either (#434)."""
        now = time.time() if now is None else now
        f = self.ov.flow() or {}
        pv = f.get("pv")
        if pv is None:
            return False  # no solar measured: the soft hold, as before
        if f.get("house") is not None:
            pv = float(pv) - max(0.0, float(f["house"]))
        if pv >= LIGHT_W:
            self._dark_since, self._is_dark = None, False
        elif pv < DARK_W:
            if getattr(self, "_dark_since", None) is None:
                self._dark_since = now
            if now - self._dark_since >= DARK_S:
                self._is_dark = True
        else:
            self._dark_since = None
        return bool(getattr(self, "_is_dark", False))

    def _car_on_sun(self) -> bool:
        """A car charging on the sun now (the first charger or any other)."""
        return bool(getattr(self, "_sun_on", False)) or any((getattr(self, "_sun_on_more", None) or {}).values())

    def _calls(self, part: str, want: dict[str, Any]) -> list[dict[str, Any]]:
        if part == "generator":
            e = self.ov.role("generator_switch")
            if not e:
                return []
            return [{"domain": e.split(".")[0], "service": "turn_on" if want["intent"] == "run" else "turn_off", "data": {"entity_id": e}}]
        if self.is_battery(part):
            steps = self.profile_steps(part) or {}
            # A profile without a way to sell runs normally instead (the plan doesn't sell then anyway). Holding while
            # the sun is sold: the profile's own hold for that, when it has one (Kostal's Block Charge).
            key = want["intent"]
            if key == "hold" and want["ctx"].get("sell_sun") and steps.get("hold_sun"):
                key = "hold_sun"
            if key == "hold" and steps.get("hold_sun") and (adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("hold_dark") \
                    and self._dark():
                # No sun to take in (night): the profile's stiff hold - Sungrow's self-consumption with a 10 W limit
                # still let the level slide overnight (#434); back to the soft hold when the sun is up again
                key = "hold_sun"
            if key == "hold" and steps.get("hold_car_sun") and self._car_on_sun():
                # Held while a car charges on the sun: the profile's own hold that leaves the sun to the car (GoodWe's
                # "conserve" fills the battery from the sun first and the car took from the grid - report 371)
                key = "hold_car_sun"
            # Normal without charging (the other battery is emptying, _share): the profile's own way where its normal
            # has no charge limit to set to 0 (SolarEdge's self-consumption, #106).
            if key == "charge" and part == "battery" and not self.emma_mode_ok():
                key = "normal"  # a Huawei EMMA in another mode than maximum self-consumption: no forcible charge
            if key == "normal" and want["ctx"].get("no_charge") and steps.get("normal_nocharge"):
                key = "normal_nocharge"
            if key == "normal" and want["ctx"].get("house_rate") and steps.get("normal_house"):
                key = "normal_house"
            if key == "normal" and self.follow_wanted(part):
                # Energy Pilot covers the house itself (follow.py): a forced discharge, its power set by follow_tick -
                # while it already follows, the power it has is left alone (a 30-minute re-send would zero it)
                prof = adapters.PROFILES.get(self.profile_key(part) or "") or {}
                start = [s for s in prof["follow_start"] if not ((getattr(self, "_follow", None) or {}).get(part) and s[1] in ("number", "service"))]
                return self._clamp(adapters.resolve(start, self._pool(part), want["ctx"], self.regs_for(part)))
            calls = self._clamp(adapters.resolve(steps.get(key) or steps.get("normal", []), self._pool(part), want["ctx"], self.regs_for(part)))
            if part != "battery" and self._zendure_shared():
                # Battery 1 and this one in the same Zendure cluster: battery 1 steers the cluster, and with it both -
                # a second order to the same select would undo the first (#146)
                calls = [c for c in calls if not (c.get("service") == "select_option" and self._zendure_group((c.get("data") or {}).get("entity_id")))]
            return self._floor_from(part, self._fixed(part, want["intent"], calls))
        if part.startswith("car") and part != "car":
            return self._phase_call(part, want) + self._clamp(adapters.charger_calls(
                want["intent"], self.entities.get(part, []), self.platforms.get(part), want["ctx"]["current"],
                self.car_devices.get(part), self.ha.states, switch=self.auto_switch(part), chosen=self.chosen.get(part),
                shared_circuit=self._shared_circuit(part), current_entity=(getattr(self, "currents", None) or {}).get(part)))
        if part == "car" and getattr(self, "car_timer", None) and want["intent"] != "timer":
            return []  # a car on its own timer is never started or stopped by a switch: its timer switch off charges it
        if want["intent"] == "timer":  # the car's own timer (cartimer.py)
            from . import cartimer

            tm = getattr(self, "car_timer", None)
            if not tm:
                return []
            return cartimer.calls(tm, datetime.fromisoformat(want["ctx"]["from"]), datetime.fromisoformat(want["ctx"]["to"]), self.ha.states)
        if want["intent"] == "rest":  # its own sun-following mode (evcc "smart")
            return self._clamp(adapters.charger_rest(self.platforms.get("car"), self.entities.get("car", [])))
        if want["intent"] == "sun":  # "Sun only": its own surplus mode (a Zappi's Eco+)
            return self._clamp(adapters.charger_sun(self.platforms.get("car"), self.entities.get("car", [])))
        calls = self._clamp(adapters.charger_calls(
            want["intent"], self.entities["car"], self.platforms["car"], want["ctx"]["current"],
            getattr(self, "car_device", None), self.ha.states, switch=self.auto_switch("car"), chosen=self.chosen.get("car"),
            shared_circuit=self._shared_circuit("car"), current_entity=(getattr(self, "currents", None) or {}).get("car")))
        # The charger test's steps are "start"/"stop" (selftest.py): an option it - or 3 other installations with the
        # same charger - found works is used instead.
        return self._phase_call("car", want) + self._fixed("car", "start" if want["intent"] == "charge" else "stop", calls)

    def _floor_from(self, part: str, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A value never below another of the inverter's own settings (the profile's "floor_from"): Luxpower's on-grid
        cut-off not under its off-grid one - Luxpower asks for that, and a 10 % under a 20 % didn't take (#166)."""
        rules = (adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("floor_from") or {}
        if not rules:
            return calls
        pool = self._pool(part)
        for c in calls:
            e, v = (c.get("data") or {}).get("entity_id"), (c.get("data") or {}).get("value")
            if c.get("service") != "set_value" or not isinstance(e, str) or not isinstance(v, (int, float)):
                continue
            for target, source in rules.items():
                if re.search(target, e) and (src := next((x for x in pool if re.search(source, x)), None)):
                    try:
                        floor = float((self.ha.states.get(src) or {}).get("state"))
                    except (TypeError, ValueError):
                        continue
                    if 0 < floor <= 100 and v < floor:
                        c["data"]["value"] = int(floor) if floor.is_integer() else floor
        return calls

    def _zendure_group(self, entity: Any) -> bool:
        """A Zendure RestAPI cluster's own Operation mode select (its modes: the battery's, less manual)."""
        o = ((self.ha.states.get(entity) or {}).get("attributes") or {}).get("options") or [] if isinstance(entity, str) else []
        return entity.startswith("select.") and "quick_charge" in o and "manual" not in o and "follow_source" not in o if o else False

    def _zendure_shared(self) -> bool:
        """Battery 1 is a Zendure RestAPI battery steered by its cluster."""
        return any(e.startswith("select.") and e.endswith("operation_mode")
                   and ((self.ha.states.get(e) or {}).get("attributes") or {}).get("options") == ["coordinated"]
                   for e in self._pool("battery"))

    def _zendure_cluster(self, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Zendure RestAPI (#312): a battery in a cluster only shows "coordinated" on its Operation mode and refuses
        any other - the cluster's own select steers it. The mode goes there instead; the cluster has no manual mode,
        so a manual charge or sale is its quick one, and the battery's own manual power is left alone."""
        opts = lambda e: ((self.ha.states.get(e) or {}).get("attributes") or {}).get("options") or []
        member = {(c.get("data") or {}).get("entity_id") for c in calls if c.get("service") == "select_option"
                  and opts((c.get("data") or {}).get("entity_id")) == ["coordinated"]}
        if not member:
            return calls
        group = next((e for e in sorted(self.ha.states) if e.startswith("select.") and e.endswith("operation_mode")
                      and "quick_charge" in (o := opts(e)) and "manual" not in o and "follow_source" not in o), None)
        if group is None:
            return calls
        power = next((d.get("value") for c in calls if c.get("service") == "set_value"
                      and str((d := c.get("data") or {}).get("entity_id", "")).endswith("manual_power")), None)
        out, done = [], False
        for c in calls:
            d = c.get("data") or {}
            if c.get("service") == "set_value" and str(d.get("entity_id", "")).endswith("manual_power"):
                continue
            if c.get("service") == "select_option" and d.get("entity_id") in member:
                opt = d.get("option")
                if opt == "coordinated":
                    continue  # its own setting handed back: the cluster already has it
                if opt == "manual":
                    try:
                        opt = "quick_charge" if float(power) > 0 else "quick_discharge" if float(power) < 0 else "standby"
                    except (TypeError, ValueError):
                        opt = "standby"
                if done:
                    continue
                c, done = {**c, "data": {**d, "entity_id": group, "option": opt}}, True
            out.append(c)
        return out

    def _clamp(self, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Numbers within the control's own min/max - Home Assistant refuses a value outside them. A select value
        written "re:<pattern>" is the control's own option that matches (SolarAssistant names a mode its own way); any
        other option not in the control's list is matched to it ignoring case, spaces and underscores."""
        calls = self._zendure_cluster(calls)
        out = []
        for c in calls:
            d = c["data"]
            if c.get("service") == "select_option" and str(d.get("option", "")).startswith("re:"):
                a = (self.ha.states.get(d.get("entity_id")) or {}).get("attributes") or {}
                opt = adapters.pick_option(str(d["option"])[3:], a.get("options") or [])
                if opt is None:
                    _LOGGER.warning("No option like %s on %s", d["option"][3:], d.get("entity_id"))
                    continue
                d["option"] = opt
            elif c.get("service") == "select_option" and d.get("option") is not None:
                # A profile's option written as the label ("Maximise self consumption") where the integration has
                # the value ("maximise_self_consumption"), or the other way round: the control's own one is used.
                opts = ((self.ha.states.get(d.get("entity_id")) or {}).get("attributes") or {}).get("options") or []
                if opts and d["option"] not in opts:
                    key = re.sub(r"[^a-z0-9]", "", str(d["option"]).lower())
                    hit = next((o for o in opts if re.sub(r"[^a-z0-9]", "", str(o).lower()) == key), None)
                    if hit is None:
                        # Short names (a Sungrow integration's "stop"/"charge"/"discharge" for "Stop (default)"/
                        # "Forced charge"/"Forced discharge", #244 reports): the longest option inside the profile's one.
                        inside = [o for o in opts if len(k := re.sub(r"[^a-z0-9]", "", str(o).lower())) >= 4 and k in key]
                        hit = max(inside, key=lambda o: len(re.sub(r"[^a-z0-9]", "", str(o).lower())), default=None)
                    d["option"] = hit if hit is not None else d["option"]
            out.append(c)
        calls = out
        for c in calls:
            d = c["data"]
            if c.get("service") == "set_value" and isinstance(d.get("value"), (int, float)):
                a = (self.ha.states.get(d.get("entity_id")) or {}).get("attributes") or {}
                try:
                    lo, hi = float(a.get("min", "-inf")), float(a.get("max", "inf"))
                except (TypeError, ValueError):
                    continue
                want = d["value"]
                v = min(hi, max(lo, want))
                bound = max(abs(lo), abs(hi)) if math.isfinite(lo) and math.isfinite(hi) else math.inf
                if math.isfinite(bound) and bound > 0 and abs(want) >= 3 * bound:
                    # Far outside what the control takes (3152 W asked of one that goes to 200): another unit (0.1 kW,
                    # %), not a value to cut to the limit - written as the limit it could mean full power (#92)
                    self.__dict__.setdefault("unit_off", {})[d.get("entity_id")] = {"want": want, "lo": lo, "hi": hi, "t": time.time()}
                d["value"] = int(v) if float(v).is_integer() else v
        return calls

    def axle_hold(self, part: str) -> bool:
        """Axle runs the batteries in its grid event (axle.py): no order is sent, kept alive or set back until it
        ends. Not a block: letting go (shadow, a stop) still works - it is put off until the event ends."""
        return self.is_battery(part) and bool(getattr(self, "axle_off", False))

    def _axle(self) -> None:
        """An Axle grid event running: let go of the batteries; when it ends, everything is written again at once."""
        from . import axle

        w = self.__dict__.setdefault("axle_watch", axle.Watch())
        try:
            off = w.hands_off(self.ha.states, datetime.now().astimezone(), self.ov.flow())
        except Exception:  # noqa: BLE001 - never in the way of the round
            _LOGGER.debug("Axle check failed", exc_info=True)
            off = False
        if w.was and not off:
            _LOGGER.info("The Axle event is over - Energy Pilot takes the battery again")
            for p in ["battery", *self.bat_parts()]:
                self.last.pop(p, None)
        elif off and not w.was:
            _LOGGER.info("Axle grid event - Energy Pilot lets go of the battery until it ends")
            self._axle_start = True  # its own order (often a charge before the event) is put back to normal first
        w.was = self.axle_off = off

    async def _axle_begin(self) -> None:
        """An Axle event has begun: Energy Pilot's last order is put back to normal once, so a forced charge or sale
        isn't left fighting Axle - then nothing is sent until the event ends."""
        if not self.__dict__.pop("_axle_start", False):
            return
        wants = self.intents(letting_go=True)
        async with self._lock():
            for part in ["battery", *self.bat_parts()]:
                prev = self.last.get(part) or {}
                if (self.mode(part) != "control" or self.blocked(part) or prev.get("intent") in (None, "normal")
                        or part in getattr(self, "testing", set()) or not (want := wants.get(part))):
                    continue
                res = await self._send(self.calls(part, {**want, "intent": "normal"}) + self._restore(part, "normal"), part=part)
                if res == "ok":
                    self.last.pop(part, None)
                else:
                    self._axle_start = True  # not taken: tried again next minute

    RESYNC_WAIT_S = 600  # after Home Assistant is back: waited this long at most for a battery's controls to be there

    def _note_reconnect(self) -> None:
        """A new connection to Home Assistant (it restarted, or the link dropped): every battery Energy Pilot controls is
        written again in full (tick). The first connection after Energy Pilot's own start needs nothing - nothing was
        sent yet."""
        n = getattr(self.ha, "connects", None)
        if not isinstance(n, int):
            return
        seen = self.__dict__.get("_conn_seen")
        self._conn_seen = n
        if seen is None or n == seen:
            return
        parts = {p for p in ("battery", *self.bat_parts()) if p in self.last and self.mode(p) == "control"}
        if parts:
            _LOGGER.info("Home Assistant is back - the batteries are told again what they do: %s", ", ".join(sorted(parts)))
        self._resync = parts
        self._resync_at = time.time()

    def _resync_ready(self, part: str, want: dict[str, Any], calls: list[dict[str, Any]]) -> bool:
        """Is this battery waiting to be written again after a reconnect, and are its controls back? A select still
        unavailable would be left out of the calls (its options unknown) - waited for, up to RESYNC_WAIT_S."""
        if part not in self.__dict__.get("_resync", set()) or not calls:
            return False
        if time.time() - float(self.__dict__.get("_resync_at") or 0) > self.RESYNC_WAIT_S:
            return True  # waited long enough: what can be written is written
        steps = self.profile_steps(part) or {}
        pats = list(steps.get(want.get("intent")) or steps.get("normal") or [])
        if want.get("intent") == "normal" and self.follow_on(part):
            pats = list((adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("follow_start") or [])
        pool = self._pool(part)
        ents = {adapters._find(p, pool) for p, kind, _v in pats if kind != "service"}
        return all((self.ha.states.get(e) or {}).get("state") not in (None, "unavailable") for e in ents if e)

    async def resync(self) -> None:
        """Every minute: a battery waiting to be written again after Home Assistant came back gets its round now - not
        up to 5 minutes later."""
        self._note_reconnect()
        pending = self.__dict__.get("_resync") or set()
        for p in [p for p in pending if self.mode(p) != "control"]:
            pending.discard(p)  # (shadow or off meanwhile: nothing of ours to write again)
        if pending and time.time() - float(self.__dict__.get("_resync_at") or 0) > 2 * self.RESYNC_WAIT_S:
            pending.clear()  # no order for it all this time (no plan): the next order is written as usual
        if pending:
            await self.tick(tuple(sorted(pending)))

    async def tick(self, parts: tuple[str, ...] | None = None) -> None:
        from .timing import measure

        # One round at a time: the minute's round, a new plan and a power peak each start one - two at once both read
        # the last order before either kept its own, so the small-change band was passed and a near-same power was
        # written twice within seconds; the inverter's late reading then looked like something else steering (#328)
        lock = self.__dict__.setdefault("_tick_lock", asyncio.Lock())
        with measure("control_tick"):
            async with lock:
                await self._tick(parts)
                if parts is not None and "battery" not in parts:
                    await self._battery_for_car()

    async def _battery_for_car(self) -> None:
        """Right after the chargers' round: a car started or stopped - the battery's order now, not at its own round."""
        try:
            if self.mode("battery") != "control" or not self.car_changed(self.ov.flow() or {}):
                return
        except Exception:  # noqa: BLE001 - the battery's own round does it then
            _LOGGER.debug("car check failed", exc_info=True)
            return
        await self._tick(("battery", *self.bat_parts()))

    async def _tick(self, parts: tuple[str, ...] | None = None) -> None:
        self._note_reconnect()
        testing = getattr(self, "testing", set())
        self._axle()
        await self._axle_begin()
        await self._supplier_car_back()
        await self._car_limit()
        car_flow: dict[str, Any] | None = None  # the flow for the chargers' check, read once a round
        try:
            self._plug_ents = self._plug_entities()  # the plug sensors listened to (watch_plugs)
        except Exception:  # noqa: BLE001
            pass
        wants = self.intents()
        if parts is None or "battery" in parts:
            try:
                self._car_told = self._foreign_car(self.ov.flow() or {})  # what the battery's order knows of the cars
            except Exception:  # noqa: BLE001
                self._car_told = bool(getattr(self, "car_hold", False))
        for part, want in wants.items():
            if part in testing or (part.startswith("car") and "car" in testing):
                continue  # the test drives it now (selftest.py)
            if time.time() < getattr(self, "safe_until", {}).get(part, 0) and want.get("intent") not in (None, "normal"):
                want = {**want, "intent": "normal"}  # it did the opposite of what it was told: safe until checked
            if parts is not None and part not in parts and not (part.startswith("car") and "car" in parts):
                continue
            mode = self.mode(part)
            if mode != "control" and self.is_battery(part):
                try:
                    self.note_own_limits(part)
                except Exception:  # noqa: BLE001 - only a note
                    _LOGGER.debug("own limits not noted", exc_info=True)
            if mode == "off":
                continue
            if mode == "control" and part in (self.ov.settings.get("owner_pending") or []) and not self.axle_hold(part):
                await self._owner_snapshot(part)
            prev = self.last.get(part)
            if self.is_battery(part):
                want = self._guard(part, steady(prev, want, self._eeprom_floor(part)))
            calls = self.calls(part, want)
            off = self.__dict__.get("unit_off") or {}
            if self.is_battery(part) and want.get("intent") in ("charge", "export") and any(
                    (c.get("data") or {}).get("entity_id") in off and time.time() - off[c["data"]["entity_id"]]["t"] < 5 for c in calls):
                # a power that doesn't fit the control: the battery runs as normal (the inverter's own way) instead
                # of being given the control's limit - and the self-check says why
                if (prev or {}).get("intent") != "normal" or not getattr(self, "_unit_logged", False):
                    _LOGGER.warning("%s: the power doesn't fit %s (another unit?) - the battery runs as normal", part,
                                    ", ".join(off))
                    self._unit_logged = True
                want = {**want, "intent": "normal"}
                calls = self.calls(part, want)
            prof = self._prof(part)
            # Changed when something else would be written: the level or a clock in the context that no call uses
            # (the battery's level while it charges) is no reason to write the same values again. An inverter that
            # forgets (Victron) gets everything again on any change, as before.
            changed = prev is None or prev["intent"] != want["intent"] or (prev["ctx"] != want["ctx"] and (
                (self._forced(prof) and self.is_battery(part)) or self.calls(part, prev) != calls))
            again = prof.get("reassert_s", REASSERT_S) if self.is_battery(part) else REASSERT_S
            due = prev is None or time.time() - prev["t"] > again  # Solis' remote control times out after 30 min
            # A write that failed (Home Assistant restarting, a Modbus link down) is tried again after 5 minutes - not
            # only at the next half-hour reassert: a Marstek was left on its forced discharge for 20 minutes (#119)
            if (not due and prev is not None and mode == "control" and self.is_battery(part)
                    and prev.get("result") not in (None, "ok", "stopped") and time.time() - prev["t"] > RETRY_FAILED_S):
                due = True
            # Home Assistant came back (a restart, a lost connection): what the battery was told is written again in
            # full once its controls are there - it may have been reset meanwhile, while the states look as before (#119)
            resync = mode == "control" and self.is_battery(part) and self._resync_ready(part, want, calls)
            # A charger told to stop: again at plug-in, at the owner's stop, and while power still flows (#447)
            again_why = None
            if not self.is_battery(part) and part.startswith("car"):
                if car_flow is None:
                    try:
                        car_flow = self.ov.flow() or {}
                    except Exception:  # noqa: BLE001 - only the check after a stop
                        car_flow = {}
                again_why = self._car_watch(part, prev, want, mode, car_flow, time.time())
                if again_why:
                    due = True
            # A value that held and then changed by itself is set again at once (at most once a minute) - the
            # inverter put back its default, or something else changed it.
            if not (changed or due or resync) and mode == "control" and prev.get("result") == "ok" and not prev.get("backoff") and time.time() - prev["t"] > 60:
                # (a control that is unavailable or unknown - Home Assistant restarting, the GX reconnecting - hasn't
                # been changed by anyone: it comes back with the value it had, #145)
                moved = [c["data"]["entity_id"] for c in calls if self._matches(c) is False and not self._cur_waits(c)
                         and str((self.ha.states.get(c["data"].get("entity_id")) or {}).get("state")) not in ("unavailable", "unknown", "None", "")]
                # The controls that showed what was written since the write: only a value that held and then changed
                # can be another system's doing - one the inverter never took (rounded, refused, its own limit) isn't (#243)
                held = set(prev.get("held") or [])
                held |= {c["data"]["entity_id"] for c in calls if (c.get("data") or {}).get("entity_id") and self._matches(c) is True}
                prev["held"] = sorted(held)
                if moved:
                    now_t = time.time()
                    _LOGGER.info("%s changed back by itself - set again: %s", part, ", ".join(moved))
                    # Back at a value Energy Pilot wrote itself not long ago: a cloud reading lagging behind (Teslemetry's
                    # backup reserve following the level, #164) - not another system steering
                    moved = [e for e in moved if not self._own_old(part, e, now_t)]
                    # what was seen against what was written, for the diagnostics (the last 10): "set back" or a late reading
                    seen = self.__dict__.setdefault("_drift_seen", {}).setdefault(part, deque(maxlen=10))
                    for c in calls:
                        if (c.get("data") or {}).get("entity_id") in moved:
                            seen.appendleft({"t": round(now_t), "entity": c["data"]["entity_id"], "wrote": c["data"].get("option", c["data"].get("value")),
                                             "seen": (self.ha.states.get(c["data"]["entity_id"]) or {}).get("state"), "since_s": round(now_t - prev["t"])})
                    self._undo_fix(part, want.get("intent"), moved)
                    if moved and not ((adapters.PROFILES.get(self.profile_key(part) or "") or {}).get("resets_itself") and self.is_battery(part)):
                        # (Victron puts its own defaults back - that isn't another system steering)
                        self.drift[part] = [d for d in self.drift.get(part, []) if now_t - d[0] < 3600] + [(now_t, e) for e in moved]
                        other = [e for e in moved if e in held]
                        if other and self.is_battery(part) and self._outside_listens(part, now_t) and self._outside_w().changed(part, now_t):
                            self._outside_hits[part] = "settings"  # stepped aside by the next minute's watch (outside_watch)
                            # what was changed, for the report: the control, what Energy Pilot wrote, what it showed
                            self.__dict__.setdefault("_outside_what", {})[part] = [
                                {"e": e, "set": next((str((c.get("data") or {}).get("option", (c.get("data") or {}).get("value"))) for c in calls
                                                      if (c.get("data") or {}).get("entity_id") == e), None),
                                 "now": str((self.ha.states.get(e) or {}).get("state"))} for e in other]
                    # Set back over and over (an inverter that won't keep it): not written again every minute any more -
                    # only with the next change or the usual reassert (#161, a Modbus write a minute for hours)
                    many = [e for e in moved if sum(1 for _t, x in self.drift.get(part, []) if x == e) >= self.BACKOFF]
                    if many and len(many) == len(moved):
                        if not prev.get("backoff"):
                            _LOGGER.warning("%s: %s keeps being set back - not written again every minute", part, ", ".join(many))
                        prev["backoff"] = True
                    else:
                        due = True
            if not (changed or due or resync):
                if prev is not None and mode == "control" and not self.axle_hold(part):
                    prev["planned"] = time.time()  # the round still wants this order: keep() may keep it alive
                continue
            entry = {"t": time.time(), "intent": want["intent"], "ctx": want["ctx"], "calls": calls, "mode": mode}
            if part == "car" and getattr(self, "car_why", None):
                entry["why"] = self.car_why  # why the car started or stopped - the 5-minute timeline misses a quick one
            if mode == "control" and not self.blocked(part) and not self.axle_hold(part):
                entry["planned"] = entry["t"]
                restored = self._restore(part, want["intent"])
                calls = calls + restored
                entry["calls"] = calls
                # An inverter that forgets what it was told (Victron) or whose timer only starts over on a write (Solis,
                # SolarEdge) gets every value written each time - not only the changed ones, or an unchanged one (the
                # maximum charge power while the power follows the slot) is never written again and goes stale.
                force = (self._forced(prof) or resync) and self.is_battery(part)
                if self.is_battery(part):
                    async with self._lock():
                        if self._leaves(part):
                            continue  # shadow was chosen while this round waited: the hand-back has the last word
                        if await self._ensure_on(part, prof, want["intent"]):
                            force = True  # what was written while it was off may not have counted
                        entry["result"] = await self._send_kept(prof, calls, force, part)
                else:
                    if self._leaves(part):
                        continue
                    entry["result"] = await self._send(calls, force=bool(again_why), part=part)
                # Not taken several rounds in a row: the user is told (the self-check), not only the developer's view.
                fails = self.__dict__.setdefault("fails", {})
                if entry["result"] != "stopped":
                    fails[part] = 0 if entry["result"] == "ok" else fails.get(part, 0) + 1
                if entry["result"] == "ok" and getattr(self, "last_confirm", None):
                    entry["confirm"] = self.last_confirm  # (seen: read back with its value; unseen: can't be read)
                if entry["result"] not in ("ok", "stopped"):  # what failed, for the developer's view of the brand (setupinfo.py)
                    errs = getattr(self, "part_errors", None)
                    if errs is None:
                        errs = self.part_errors = {}
                    entry["error"] = getattr(self, "last_send_error", None)
                    msg = f"{want['intent']}: {getattr(self, 'last_send_error', None) or entry['result']}"[:200]
                    if msg not in errs.setdefault(part, []):
                        errs[part] = (errs[part] + [msg])[-3:]
                if resync:
                    self._resync.discard(part)  # once: a failed write is tried again like any other (RETRY_FAILED_S)
                if not changed:
                    self._note_resent(part, "reconnect" if resync else again_why or "due")
                if entry["result"] == "ok" and want["intent"] != "export" and self.is_battery(part):
                    back = {c["data"].get("entity_id") for c in calls[len(calls) - len(restored):]} if restored else set()
                    left = {e: v for e, v in (self.ov.settings.get("restore_values") or {}).items() if e not in back}
                    if left != (self.ov.settings.get("restore_values") or {}):
                        self.ov.save({"restore_values": left})
            elif mode == "control":
                entry["blocked"] = self.blocked(part) or ("grid_event" if self.axle_hold(part) else None)
                self.__dict__.get("_resync", set()).discard(part)  # blocked: its own way, nothing of ours to write again
            if part.startswith("car"):
                go = self.__dict__.setdefault("_car_go", {})
                if want["intent"] != "charge":
                    go.pop(part, None)
                elif prev is not None and prev["intent"] != "charge":
                    go[part] = entry["t"]  # just told to start
            self.last[part] = entry
            if changed:
                self.log.setdefault(part, deque(maxlen=60)).appendleft(entry)
        try:
            self._observe()
        except Exception:  # noqa: BLE001 - only watching, never in the way
            _LOGGER.debug("Observing failed", exc_info=True)

    def _observe(self) -> None:
        """Daily control as a test: when the battery has done what it was told for a while (the same checks as the
        self-test), that order counts as working for this profile - once a day each. Only watches; sends nothing."""
        from .selftest import _expect

        part = "battery"
        entry = self.last.get(part) or {}
        if self.mode(part) != "control" or self.blocked(part) or entry.get("result") != "ok" or part in getattr(self, "testing", set()):
            self._obs = {}
            return
        intent, f = entry.get("intent"), self.ov.flow() or {}
        ctx = entry.get("ctx") or {}
        if intent == "charge" and (f.get("soc") or 0) >= float(ctx.get("target") or 100) - 2:
            return  # full enough: charging can't be seen
        obs = getattr(self, "_obs", {}) or {}
        if obs.get("intent") != intent:
            obs = {"intent": intent, "since": time.time(), "ok": 0}
        if time.time() - obs["since"] < 180:
            self._obs = obs
            return  # give it time to react
        good = _expect(intent, f, {})
        obs["ok"] = obs["ok"] + 1 if good else 0 if good is False else obs["ok"]
        self._obs = obs
        if obs["ok"] < 3:
            return
        today = time.strftime("%Y-%m-%d")
        seen = dict(self.ov.settings.get("observed") or {})
        if seen.get(intent) == today:
            return
        seen[intent] = today
        self.ov.save({"observed": seen})
        tel = getattr(self.ov, "telemetry", None)
        if tel:
            tel.event("observed", {"profile": self.profile_key(part), "model": getattr(self, "model", None), "intent": intent})

    def _battery_volt(self) -> float:
        """The battery's voltage: the BMS voltage on the battery level sensor, a battery voltage sensor, else 52 V."""
        states = self.ha.states
        try:
            soc = self.ov.roles().get("battery_soc")
        except Exception:  # noqa: BLE001
            soc = None
        for k in ("BMS Voltage", "bms_voltage", "voltage"):
            v = _num(((states.get(soc) or {}).get("attributes") or {}).get(k)) if soc else None
            if v and 40 <= v <= 1000:
                return v
        pre = soc.split(".", 1)[1].rsplit("_battery", 1)[0] if soc and "_battery" in soc else ""
        for e in sorted(states, key=lambda e: (pre not in e, e)):
            if re.fullmatch(r"sensor\..*battery_voltage", e):
                v = _num((states[e] or {}).get("state"))
                if v and 40 <= v <= 1000:
                    return v
        return 52.0

    def _restore(self, part: str, intent: str) -> list[dict[str, Any]]:
        """Settings that are the owner's own (Victron's grid setpoint, Deye's work mode when selling, Deye's grid charge
        current when charging): remembered before EP changes them, put back when that stops - kept on disk, so a
        restart in between doesn't lose them."""
        prof = (adapters.PROFILES.get(self.profile_key(part) or "") or {}) if self.is_battery(part) else {}
        by_intent = {"export": prof.get("restore") or [], "charge": prof.get("restore_charge") or []}
        if self.is_battery(part) and part == "battery" and self.behind_emma():
            return []  # behind an EMMA nothing but the forcible charge is written: nothing to put back
        pats = by_intent["export"] + by_intent["charge"]
        if not pats:
            return []
        pool = self._pool(part)
        saved = dict(self.ov.settings.get("restore_values") or {})
        keep = set()  # what EP sets now: remembered (once), not put back
        for p in by_intent.get(intent) or []:
            e = adapters._find(p, pool)
            if not e:
                continue
            keep.add(e)
            st = (self.ha.states.get(e) or {}).get("state")
            if e not in saved and st not in (None, "unknown", "unavailable"):
                saved[e] = "0" if _negative(e, st) else st  # a setpoint already selling is ours, not the owner's
        if saved != (self.ov.settings.get("restore_values") or {}):
            self.ov.save({"restore_values": saved})
        if intent == "export":
            return []
        mine = {e: v for e, v in saved.items() if e in pool and e not in keep}  # each inverter remembers its own
        pats = by_intent["export"]
        out = []
        # Not selling any more: a grid setpoint still below 0 keeps the inverter selling (Victron does exactly what it
        # is told) - back to 0, also when nothing was remembered (an older version kept a selling value as the owner's).
        for p in pats:
            e = adapters._find(p, pool)
            if e and e not in mine and _negative(e, (self.ha.states.get(e) or {}).get("state")):
                mine[e] = "0"
        for e, v in mine.items():
            if _negative(e, v):
                v = "0"
            if e.startswith("select."):
                out.append({"domain": "select", "service": "select_option", "data": {"entity_id": e, "option": v}})
            elif e.startswith("switch."):
                if v in ("on", "off"):
                    out.append({"domain": "switch", "service": f"turn_{v}", "data": {"entity_id": e}})
            else:
                try:
                    num = float(v)
                except ValueError:
                    continue
                out.append({"domain": e.split(".")[0], "service": "set_value", "data": {"entity_id": e, "value": int(num) if num.is_integer() else num}})
        return out

    def _lock(self) -> asyncio.Lock:
        if getattr(self, "_bat_lock", None) is None:
            self._bat_lock = asyncio.Lock()
        return self._bat_lock

    def _fixed(self, part: str, intent: str, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """An option the test found works on this installation is used instead of the profile's (see selftest.py);
        else one that 3 other installations with the same profile found (telemetry.py) - only when this inverter
        offers it, and never one the user undid."""
        fx = (((self.ov.settings.get("profile_fixes") or {}).get(part) or {}).get(intent)) or {}
        # Only a fix for the option the profile sends now, and never the other way: a fix found for an older profile
        # (hold was "Feed-in First") made hold "Force Charge" and normal "Force Discharge" on a Fox (#84).
        fx = {e: v for e, v in fx.items() if safe_shared_fix(intent, str(v.get("from")), str(v.get("to")))}
        key = self.profile_key(part) if self.is_battery(part) else f"car:{self.platforms.get(part) or ''}"
        shared = [f for f in ((self.ov.settings.get("community") or {}).get("fixes") or [])
                  if f.get("profile") == key and f.get("intent") == intent
                  and f"{intent}|{f.get('from')}|{f.get('to')}" not in (self.ov.settings.get("community_ignore") or [])]
        if not fx and not shared:
            return calls
        out = []
        for c in calls:
            e = c["data"].get("entity_id")
            # An own fix only when it is safe too: one stored before the checks (#173: Sungrow normal -> "External EMS",
            # the battery then sold at the last forced power) is never used again
            if c.get("service") == "select_option" and e in fx and str(fx[e].get("from")) == str(c["data"].get("option")) \
                    and safe_shared_fix(intent, str(fx[e].get("from")), str(fx[e].get("to"))):
                c = {**c, "data": {**c["data"], "option": fx[e]["to"]}}
            elif c.get("service") == "select_option":
                opts = ((self.ha.states.get(e) or {}).get("attributes") or {}).get("options") or []
                hit = next((f for f in shared if f.get("from") == c["data"].get("option") and f.get("to") in opts
                            and safe_shared_fix(intent, str(f.get("from")), str(f.get("to")))), None)
                if hit:
                    c = {**c, "data": {**c["data"], "option": hit["to"]}}
                    self.__dict__.setdefault("community_used", {})[f"{intent}|{hit['from']}|{hit['to']}"] = {"intent": intent, "from": hit["from"], "to": hit["to"]}
            out.append(c)
        return out

    @staticmethod
    def _forced(prof: dict[str, Any]) -> bool:
        """Written again on time even when Home Assistant shows the value: the inverter forgets it (Victron) or a
        remote-control timer only starts over on a write (Solis, SolarEdge)."""
        return bool(prof.get("resets_itself") or prof.get("keepalive"))

    def _schedule_sensor(self) -> str | None:
        """SolPlanet's schedule sensor (calvinbui's integration): the battery's own first, else any."""
        reg = getattr(self, "_ent_reg", None) or {}
        dev = getattr(self, "battery_device", None)
        cands = sorted(e for e in self.ha.states if re.match(r"binary_sensor\..*schedule_configured$", e))
        own = [e for e in cands if dev and (reg.get(e) or {}).get("device_id") == dev]
        return (own or cands or [None])[0]

    @staticmethod
    def _charge_run(steps: list[dict[str, Any]]) -> tuple[float, float] | None:
        """The charge from the grid starting now: the level at its end and its hours, while the steps charge in a row."""
        if not steps or steps[0].get("action") != "charge_grid":
            return None
        n, end = 0, None
        for s in steps:
            if s.get("action") != "charge_grid":
                break
            n, end = n + 1, s.get("soc")
        try:
            t0 = datetime.fromisoformat(steps[0]["t"])
            t1 = datetime.fromisoformat(steps[n]["t"]) if n < len(steps) else None
        except (KeyError, TypeError, ValueError):
            return None
        if end is None or t1 is None:
            return None
        return float(end), (t1 - t0).total_seconds() / 3600

    def _may_refuse(self, c: dict[str, Any], err: Any = None) -> str | None:
        """The battery profile's pattern for a control it may do without when the inverter refuses it. An action (no
        entity) only when its error says it can never work here (SERVICE_GONE) and it was sent to a device."""
        d = c.get("data") or {}
        e = str(d.get("entity_id") or "")
        if not e:
            if not (d.get("device_id") and err is not None and SERVICE_GONE.search(str(err))):
                return None
            e = f"{c.get('domain')}.{c.get('service')}"
        try:
            pats = (adapters.PROFILES.get(self.profile_key("battery") or "") or {}).get("may_refuse") or []
        except (KeyError, AttributeError):
            return None  # no battery found (a charger only)
        return next((pt for pt in pats if adapters.hit(pt, e)), None)

    def _prof(self, part: str) -> dict[str, Any]:
        p = (adapters.PROFILES.get(self.profile_key(part) or "") or {}) if self.is_battery(part) else {}
        if part == "battery" and p.get("behind_emma") and self.behind_emma() and self.ov.settings.get("emma_force"):
            return {**p, "reassert_s": p["behind_emma"]["force"]["reassert_s"]}  # the timed charge renewed before it ends
        return p

    def _note_resent(self, part: str, why: str) -> None:
        """The log lists changes only; a value sent again is counted on the change it repeats (seen in diagnostics)."""
        log = self.log.get(part)
        if log:
            log[0]["resent"] = int(log[0].get("resent", 0)) + 1
            log[0]["resent_last"] = {"t": time.time(), "why": why}

    async def keep(self) -> None:
        """Every minute, for inverters that forget what they were told (Victron, EcoFlow): the last values are sent
        again on time - not up to a round later - and at once when a control is back after being unavailable."""
        now_t = time.time()
        for part in ["battery", *self.bat_parts()]:
            if part in getattr(self, "testing", set()):
                continue
            prof = self._prof(part)
            prev = self.last.get(part)
            if (not prof.get("reassert_s") or not prev or prev.get("mode") != "control" or "result" not in prev
                    or self.mode(part) != "control" or self.blocked(part) or self.axle_hold(part) or self._lock().locked()):
                continue
            if prev.get("intent") not in (None, "normal") and now_t - float(prev.get("planned") or prev["t"]) > 900:
                continue  # an order the round hasn't confirmed for 15 minutes isn't kept alive: the round decides again
            if prev.get("intent") not in (None, "normal") and hasattr(self.ov, "gone_roles") and self.ov.gone_roles():
                continue  # a chosen sensor is gone: the round puts the battery to normal (_guard), the old order isn't kept
            ids = {c["data"].get("entity_id") for c in prev["calls"] if isinstance(c["data"].get("entity_id"), str)}
            state = {e: (self.ha.states.get(e) or {}).get("state") for e in ids}
            down = {e for e, v in state.items() if v == "unavailable"}
            # "unknown" isn't gone: Victron's integration shows it when the GX hasn't repeated the value for 5
            # minutes - writing it now brings it back.
            blank = {e for e, v in state.items() if v == "unknown"}
            back = self._gone.get(part, set()) - down
            self._gone[part] = (self._gone.get(part, set()) & ids) | down
            if down:
                continue  # nothing can be written while it's away
            why = "back" if back else "unknown" if blank else "due" if now_t - prev["t"] > prof["reassert_s"] else None
            if prev.get("intent") != "normal" and self._needs_on(part, prof):
                why = why if why in ("back", "unknown") else "off"  # its main switch went off: on, and all of it again
            if not why:
                continue
            self._gone[part] = set()
            if why == "back":
                _LOGGER.info("%s controls are back (%s) - set again", part, ", ".join(sorted(back)))
            async with self._lock():
                if self._leaves(part):
                    continue
                if why == "due":
                    prev["result"] = await self._send_kept(prof, prev["calls"], self._forced(prof), part)
                else:
                    await self._ensure_on(part, prof, prev.get("intent"))
                    prev["result"] = await self._send(prev["calls"], force=True, part=part)
                if prev["result"] == "ok" and getattr(self, "last_confirm", None):
                    prev["confirm"] = self.last_confirm
                else:
                    prev.pop("confirm", None)  # (a send that failed now never shows an older "confirmed")
            prev["t"] = time.time()
            self._note_resent(part, why)

    def _sp_steady(self, ctx: dict[str, Any]) -> None:
        """SolPlanet's charge power kept in its 2-hour block unless it moved a lot (#399) - see wants()."""
        blk, pw, last = (ctx.get("sp_day"), ctx.get("sp_h")), int(ctx.get("power_w") or 0), getattr(self, "_sp_charge", None)
        if last and last[0] == blk and abs(pw - last[1]) < max(SP_STEP_W, SP_STEP_SHARE * last[1]):
            pw = last[1]
        else:
            self._sp_charge = (blk, pw)
        ctx.update(power_w=pw, power_kw=round(pw / 1000, 2))

    ON_GAP_S, ON_TRIES, ON_REST_S = 600, 3, 24 * 3600  # (EEPROM: three tries, then once a day until it is seen on)

    def _needs_on(self, part: str, prof: dict[str, Any]) -> str | None:
        """The profile's main switch (Growatt's "VPP Status", #455) when it isn't on and may be written now."""
        need = prof.get("needs_on")
        if not need:
            return None
        model = (getattr(self, "bat_info", None) or {}).get(part, {}).get("model") if part != "battery" else self.model
        if re.search(need["not_models"], str(model or ""), re.I):
            return None
        e = adapters._find(need["control"], self._pool(part))
        st = (self.ha.states.get(e) or {}).get("state") if e else None
        tries = self.__dict__.setdefault("_on_tries", {})
        if st == need["option"]:
            if part in tries:
                tries[part] = (tries[part][0], 0)  # seen on: the count starts over, the pause stays
            return None
        if st in (None, "", "unavailable"):
            return None
        at, n = tries.get(part, (0.0, 0))
        return e if time.time() - at >= (self.ON_GAP_S if n < self.ON_TRIES else self.ON_REST_S) else None

    async def _ensure_on(self, part: str, prof: dict[str, Any], intent: str | None) -> bool:
        """Turn the main switch on before a command, only when it isn't. Never holds the command back: one that can't
        be read (still "unknown") or is refused is tried again later. An owner's "Disabled" is put back on letting go."""
        e = self._needs_on(part, prof) if intent not in (None, "normal") and not self._leaves(part) else None
        if not e:
            return False
        was = str((self.ha.states.get(e) or {}).get("state"))
        self._on_tries[part] = (time.time(), self._on_tries.get(part, (0.0, 0))[1] + 1)
        snaps = dict(self.ov.settings.get("owner_settings") or {})
        snap = snaps.get(part)
        if was != "unknown" and snap and e not in (snap.get("values") or {}):
            values = {**(snap.get("values") or {}), e: was}
            order = [*(snap.get("order") or [k for k in values if k != e] + [f"reg:{a}" for a in snap.get("regs") or {}]), e]
            snaps[part] = {**snap, "values": values, "order": order}
            self.ov.save({"owner_settings": snaps})
        try:
            await self.ha.call_service("select", "select_option", {"entity_id": e, "option": prof["needs_on"]["option"]})
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("%s (%s) could not be turned on: %s", e, was, err)
            return False
        _LOGGER.info("%s was %s - turned on", e, was)
        await asyncio.sleep(1.5)  # inverters take one change at a time
        return True

    async def _send_kept(self, prof: dict[str, Any], calls: list[dict[str, Any]], force: bool, part: str | None = None) -> str:
        """Forced writes limited to the profile's "keepalive_only" (SolarEdge: the timer and the command) - the rest sits
        in the inverter's flash and is written only when it changed."""
        only = prof.get("keepalive_only")
        if not force or not only:
            return await self._send(calls, force=force, part=part)
        hit = lambda c: any(re.search(r, str((c.get("data") or {}).get("entity_id") or "")) for r in only)  # noqa: E731
        rest = await self._send([c for c in calls if not hit(c)], part=part)
        if rest != "ok":
            return rest  # a prerequisite didn't take: the command after it isn't sent (it would run on the old setting)
        return await self._send([c for c in calls if hit(c)], force=True, part=part)

    async def _send(self, calls: list[dict[str, Any]], force: bool = False, part: str | None = None) -> str:
        """Send the calls - only those whose value isn't already set (some links, like Solarman, drop writes now
        and then, so fewer writes is safer), or all of them when forced. A value that didn't stick is sent once more."""
        # Forced: everything again - but never a switch already as wanted: turning an OCPP charger's "charge control"
        # on while it charges is a remote start the charger refuses (#88), and an on/off already there changes nothing
        # (Wallbox's pause_resume is "on" while it waits for the car too: its resume is sent when forced)
        todo = [c for c in calls if not (c.get("service") in ("turn_on", "turn_off") and self._matches(c) is True
                                         and not (c["service"] == "turn_on" and str(c["data"].get("entity_id")).endswith("_pause_resume"))
                                         # (Fox's scheduler: writing its times may turn it on before it shows, #461)
                                         and not str(c["data"].get("entity_id")).endswith("_mode_scheduler"))] if force \
            else [c for c in calls if not self._matches(c)]
        # A charger's current that may not be changed yet (refused a moment ago, or a cloud that takes few changes -
        # Zaptec, #162): left as it is, the rest (start, stop) still sent
        if any(self._cur_waits(c) for c in todo):
            todo = [c for c in todo if not self._cur_waits(c)]
            calls = [c for c in calls if not self._cur_waits(c)]
            if not todo:
                return "ok"  # only a current that may not change yet: nothing to send now
        orig = list(todo)
        todo = await self._fresh_bits(orig)
        dropped = len(orig) - len(todo)  # a shared register that couldn't be read first: not written, and not "ok"
        replaced = [c for c in orig if c not in todo]
        calls = [c for c in calls if c not in replaced] + [c for c in todo if c not in calls]
        self.last_send_error = None
        self.last_split = False
        self.last_confirm = None
        sent: list[dict[str, Any]] = []
        was_off = {r: (self.ha.states.get(r) or {}).get("state") != "on" for r in (getattr(self, "relays", None) or {}).values()}
        for attempt in range(2):
            raised = []
            for c in list(todo):
                if part and self._leaves(part):
                    return "stopped"  # shadow chosen meanwhile: nothing more of this round is written (the hand-back has the last word)
                singles = self._split(c) if not attempt else []
                one_by_one = bool(singles) and (c["data"].get("device") in (self.ov.settings.get("reg_single") or {}))
                if self._cur_waits(c):
                    todo.remove(c)  # (the second round: a current that went through or was refused meanwhile)
                    continue
                try:
                    if one_by_one:
                        raise _OneByOne  # this inverter is known to refuse the block: straight to single writes
                    await self.ha.call_service(c["domain"], c["service"], dict(c["data"]))
                    sent.append(c)
                    if (every := self._cur_every(c)):
                        self.__dict__.setdefault("_cur_wait", {})[c["data"]["entity_id"]] = time.time() + every
                    await asyncio.sleep(1.5)  # inverters take one change at a time
                    if c.get("service") == "select_option" and any(re.search(p, str(c["data"].get("entity_id"))) for p in SETTLE_S):
                        await asyncio.sleep(max(s for p, s in SETTLE_S.items() if re.search(p, str(c["data"].get("entity_id")))))
                    if c.get("service") == "select_option" and UNLOCK_SELECT.search(str(c["data"].get("entity_id"))):
                        await self._wait_unlocked(todo[todo.index(c) + 1:])
                    if c.get("service") == "turn_on":
                        if c["data"].get("entity_id") in (getattr(self, "relays", None) or {}).values() and was_off.get(c["data"]["entity_id"]):
                            await asyncio.sleep(self.RELAY_BOOT_S)  # the charger behind it starts up and connects (#274)
                        await self._wait_unlocked(todo[todo.index(c) + 1:])
                except Exception as err:  # noqa: BLE001
                    if singles:
                        if not await self._send_singles(singles):
                            return f"failed: {c['domain']}.{c['service']}"  # (never the refused block again: left in Auto)
                        # Refused in one write, taken register by register (kept that way for this inverter). Read
                        # back as what was meant - the passing Auto at the start is not a setting.
                        mode = singles[-1]
                        meant = [s for s in singles[:-1] if s["data"] != {**mode["data"], "values": [0]}] + [mode]
                        todo[todo.index(c):todo.index(c) + 1] = meant
                        calls = [y for x in calls for y in (meant if x == c else [x])]
                        sent.extend(meant)
                        continue
                    if adapters.soft_press(c):
                        # (Zaptec's "Authorize charging" when it wasn't waiting for it, #416)
                        _LOGGER.debug("%s refused - not needed now", c["data"].get("entity_id"))
                        todo.remove(c)
                        calls = [x for x in calls if x is not c]
                        continue
                    _LOGGER.warning("Control call %s.%s failed: %s", c["domain"], c["service"], err)
                    self.last_send_error = f"{c['domain']}.{c['service']}: {err}"[:300]
                    if (pat := self._may_refuse(c, err)):
                        # A control the profile may do without, refused by this inverter (#282): left out from now
                        # on, and the rest of the command still goes
                        _LOGGER.warning("%s was refused - left out from now on", c["data"].get("entity_id") or pat)
                        self.ov.save({"refused_steps": sorted({*(self.ov.settings.get("refused_steps") or []), pat})})
                        # why, for the self-test (an action can't be read back: its step would only show "no reaction")
                        self.__dict__.setdefault("refused_why", {})[pat] = self.last_send_error
                        todo.remove(c)
                        calls = [x for x in calls if x is not c]
                        self.last_send_error = None
                        continue
                    if c.get("domain") == "huawei_solar" and c.get("service") == "set_tou_periods" and self.behind_emma() \
                            and not self.ov.settings.get("emma_force"):
                        # This integration won't set the EMMA's TOU: a timed charge from now on (ended by the inverter)
                        _LOGGER.warning("The EMMA's TOU periods were refused - charging by a timed charge instead")
                        self.ov.save({"emma_force": True})
                    if c.get("phase"):
                        # The charger refused the phase change: charged on the phases it has, the rest still goes,
                        # and no phase change for a while (#378)
                        _LOGGER.warning("%s refused the phase change - charging on the phases it has", c["data"].get("entity_id"))
                        self.__dict__.setdefault("_phase_refused", {})[c["phase"]] = time.time()
                        todo.remove(c)
                        calls = [x for x in calls if x is not c]
                        self.last_send_error = None
                        continue
                    raised.append(c)
                    if self._car_current(c):
                        # A charger refusing its current limit (Zaptec, #162): tried again in 15 minutes - started and
                        # stopped meanwhile, at the current it has (the calls after it still go)
                        e = c["data"]["entity_id"]
                        _LOGGER.warning("%s refused the charging current - tried again in 15 minutes", e)
                        self.__dict__.setdefault("_cur_wait", {})[e] = time.time() + CUR_REFUSED_S
                        self.last_cur_refused = e
                        last = c is todo[-1]
                        todo.remove(c)
                        calls = [x for x in calls if x is not c]
                        if last and not sent:
                            return f"failed: {c['domain']}.{c['service']}"
                        continue
                    if attempt:
                        return f"failed: {c['domain']}.{c['service']}"
                    # The rest of this round waits: a mode switched on after a limit that didn't take would run with
                    # the old limit. All of it goes again in the second round, in order.
                    break
            if not todo:
                return "failed: a register couldn't be read before writing" if dropped else "ok"
            await asyncio.sleep(15)
            if part and self._leaves(part):
                return "stopped"
            # A call that raised is tried once more - a service can't be read back, so it would otherwise count as done.
            # A register written straight to the inverter is read back: one it quietly ignored is written again too.
            off = await self._registers_off([c for c in todo if c not in raised])
            todo = [c for c in calls if self._matches(c) is False or c in raised or c in off
                    or (c in todo and c not in sent)]  # (one not sent at all after a failure: sent now)
            before = list(todo)
            todo = await self._fresh_bits(todo)  # a shared register read again before it is written again
            if len(todo) < len(before):
                # a register that couldn't be read again: not written - and nothing after it either (a mode on the old
                # value), and never "ok"
                return "failed: a register couldn't be read before writing"
            if not todo:
                if dropped:
                    return "failed: a register couldn't be read before writing"
                # Sent is not the same as seen: what could be read back and holds the value, and what can't be read
                # (a script, a button, a service) - shown apart, so "ok" never claims more than was seen.
                self.last_confirm = {"confirmed": sum(1 for c in calls if self._matches(c) is True),
                                     "unseen": sum(1 for c in calls if self._matches(c) is None)}
                return "ok"
            if not attempt:
                _LOGGER.info("Not taken, sending again: %s", ", ".join(c["data"].get("entity_id", "") for c in todo))
        return "not_confirmed"

    @staticmethod
    def _split(c: dict[str, Any]) -> list[dict[str, Any]]:  # (the block is still merged: written apart in _send)
        """A block written to the inverter's registers in one go, as single writes: the first register (the mode) last,
        so the inverter only switches once the settings under it are in place. [] when it isn't such a block."""
        if c.get("whole"):
            return []  # registers that only exist as one block (Sofar's passive powers, #298)
        d = c.get("data") or {}
        vals = d.get("values") or []
        if c.get("domain") != "solarman" or c.get("service") != "write_multiple_registers" or len(vals) < 2:
            return []
        field = "address" if "address" in d else "register"
        one = lambda i, v=None: {**c, "data": {**d, field: int(d[field]) + i, "values": [vals[i] if v is None else v]}}  # noqa: E731
        # Auto (0) first: the inverter is never left running half-set windows should a write in between fail
        return ([one(0, 0)] if vals[0] != 0 else []) + [one(i) for i in range(1, len(vals))] + [one(0)]

    async def _send_singles(self, singles: list[dict[str, Any]]) -> bool:
        """The single writes, in order; True when the inverter took every one (then it is remembered for this inverter)."""
        try:
            for x in singles:
                await self.ha.call_service(x["domain"], x["service"], dict(x["data"]))
                await asyncio.sleep(1.5)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("The inverter refused its registers one by one too: %s", err)
            self.last_send_error = f"solarman.write_multiple_registers: {err}"[:300]
            first = singles[-1]  # the mode register: back to Auto, whatever was written before
            try:
                await self.ha.call_service(first["domain"], first["service"], {**first["data"], "values": [0]})
            except Exception:  # noqa: BLE001 - the next round tries again
                pass
            return False
        dev = (singles[0].get("data") or {}).get("device")
        one = dict(self.ov.settings.get("reg_single") or {})
        if dev and dev not in one:
            one[dev] = time.time()
            self.ov.save({"reg_single": one})
            _LOGGER.info("The inverter refused its registers in one write but took them one by one - written that way from now on")
        self.last_split = True
        return True

    def _matches(self, c: dict[str, Any]) -> bool | None:
        """Has this control the wanted value already? None: it can't be read back (a switch, a service)."""
        data = c["data"]
        e = data.get("entity_id")
        if c.get("service") in ("turn_on", "turn_off") and isinstance(e, str) and e.split(".")[0] in ("switch", "input_boolean"):
            state = (self.ha.states.get(e) or {}).get("state")
            return None if state not in ("on", "off") else state == c["service"][5:]  # a switch already on/off: not sent again
        want = data.get("option", data.get("value"))
        if want is None and "time" in data and isinstance(e, str) and e in self.ha.states:
            return str(self.ha.states[e].get("state"))[:5] == str(data["time"])[:5]  # a time window: "02:00" is "02:00:00"
        if not isinstance(e, str) or want is None or e not in self.ha.states:
            return None
        state = self.ha.states[e].get("state")
        try:
            # Within half a step of the control: a % or W value rounded by the inverter is the same - but a kW power
            # (Fox ESS: 1.5 → 1.0) is a real change, not skipped as if it were (it was "same" within 0.6 before).
            step = _num(self.ha.states[e].get("attributes", {}).get("step")) or 0.0
            tol = step * 0.51 if step > 0 else (0.6 if abs(float(want)) >= 20 else 0.05)
            return abs(float(state) - float(want)) <= max(tol, 1e-6)
        except (TypeError, ValueError):
            return str(state) == str(want)

    UNLOCK_WAIT_S = 60
    RELAY_BOOT_S = 10  # a charger powered by a relay: online in Home Assistant about 10 s after (#274's go-e)

    async def _wait_unlocked(self, rest: list[dict[str, Any]]) -> None:
        """A switch just turned on that makes the controls after it appear (Sigenergy's Remote EMS: its control mode is
        unavailable until then, #189): wait, up to a minute, until they are there - a write to them before would fail."""
        ents = [c["data"]["entity_id"] for c in rest if isinstance((c.get("data") or {}).get("entity_id"), str)
                and c.get("domain") in ("select", "number") and (self.ha.states.get(c["data"]["entity_id"]) or {}).get("state") == "unavailable"]
        if not ents:
            return
        end = time.time() + self.UNLOCK_WAIT_S
        while time.time() < end and any((self.ha.states.get(e) or {}).get("state") == "unavailable" for e in ents):
            await asyncio.sleep(2)

    async def wait_back(self, calls: list[dict[str, Any]]) -> None:
        """Controls about to be written that are unavailable right now: wait, up to a minute, for them to come back -
        Sigenergy's Remote EMS switch drops away for a moment after a mode change, and the self-test's next step called
        it "offline" (#239). Gone for good: on after the minute, and judged as before."""
        if any(c.get("service") == "turn_on" and (c.get("data") or {}).get("entity_id") in (getattr(self, "relays", None) or {}).values()
               for c in calls):
            return  # a charger behind a relay is away until the relay powers it: that is waited for after it (_send)
        # Controls a mode select among these calls makes appear (Anker, #211) come with it: waited for after it (_send)
        unlock = next((i for i, c in enumerate(calls) if c.get("service") == "select_option"
                       and UNLOCK_SELECT.search(str((c.get("data") or {}).get("entity_id")))), None)
        ents = [c["data"]["entity_id"] for i, c in enumerate(calls) if isinstance((c.get("data") or {}).get("entity_id"), str)
                and (unlock is None or i <= unlock)
                and (self.ha.states.get(c["data"]["entity_id"]) or {}).get("state") == "unavailable"]
        end = time.time() + self.UNLOCK_WAIT_S
        while ents and time.time() < end and any((self.ha.states.get(e) or {}).get("state") == "unavailable" for e in ents):
            await asyncio.sleep(2)

    def _undo_fix(self, part: str, intent: str | None, moved: list[str]) -> None:
        """A fix the self-test found, set back by the inverter to the profile's own option: the inverter won't keep it
        (Sungrow's "External EMS" for normal, #161) - dropped, the profile's option is used again."""
        fx = dict(self.ov.settings.get("profile_fixes") or {})
        mine = dict((fx.get(part) or {}).get(intent or "") or {})
        gone = [e for e in moved if e in mine and str((self.ha.states.get(e) or {}).get("state")) == str(mine[e].get("from"))]
        if not gone:
            return
        for e in gone:
            mine.pop(e)
        fx[part] = {**(fx.get(part) or {}), intent: mine}
        self.ov.save({"profile_fixes": fx})
        _LOGGER.warning("%s: the fix for %s was set back by the inverter - the profile's option is used again", part, ", ".join(gone))

    def _own_old(self, part: str, e: str, now_t: float) -> bool:
        """Does this control show a value Energy Pilot itself wrote to it within the last hour?"""
        for entry in self.log.get(part) or []:
            if now_t - entry.get("t", 0) > 3600:
                break
            for c in entry.get("calls") or []:
                d = c.get("data") or {}
                if d.get("entity_id") == e and d.get("option", d.get("value")) is not None and self._matches(c) is True:
                    return True
        return False

    OTHER = 3  # changed back this many times in an hour: something else is steering too
    BACKOFF = 6  # set back this many times in an hour: not set again at once any more
    WRONG_S = 15 * 60  # the battery doing the opposite this long: back to normal …
    SAFE_S = 3600  # … for an hour, with a warning
    CAR_IDLE_S = 10 * 60  # told to charge, plugged in, nothing flows this long: stop and start once

    @staticmethod
    def _opposite(intent: str, f: dict[str, Any]) -> bool:
        """Clearly the opposite of what it was told - not just slower (a full battery, a taper, the house's use)."""
        b = f.get("battery")
        if b is None:
            return False
        if intent == "charge":
            return b < -300
        if intent == "export":
            return b > 300 and (f.get("grid") or 0) > 300
        if intent == "hold":
            return b < -800
        return False

    async def guard(self) -> None:
        """Every minute while Energy Pilot controls: a battery doing the opposite of what it was told goes back to
        normal (the safe way) and the user is told; a charger that doesn't start is stopped and started once."""
        now_t = time.time()
        f = self.ov.flow()
        prev = self.last.get("battery")
        if (self.mode("battery") == "control" and "battery" not in self.testing and prev and prev.get("result") == "ok"
                and not self.blocked("battery") and not self.axle_hold("battery") and not self.bat_parts() and now_t >= self.safe_until.get("battery", 0)):
            self._watch_sun_hold(prev, f)
            if self._opposite(prev["intent"], f):
                since = self._wrong.setdefault("battery", now_t)
                if now_t - since >= self.WRONG_S and now_t - prev["t"] >= self.WRONG_S:
                    _LOGGER.warning("The battery did the opposite of %s for %d min - back to normal for an hour", prev["intent"], self.WRONG_S // 60)
                    self.safe_until["battery"] = now_t + self.SAFE_S
                    self.safe_why = prev["intent"]
                    self._wrong.pop("battery", None)
                    self.last.pop("battery", None)
                    await self.tick(("battery",))
            else:
                self._wrong.pop("battery", None)
        else:
            self._wrong.pop("battery", None)
        # The charger: told to charge, the car in, nothing flowing.
        prev = self.last.get("car")
        if not f.get("plug"):
            self._car_idle.pop("car", None)
            self._kicked.pop("car", None)
            self.car_stuck.pop("car", None)
            return
        if (self.mode("car") != "control" or "car" in self.testing or not prev or prev.get("intent") != "charge"
                or prev.get("result") != "ok" or (f.get("ev") or 0) >= 100):
            self._start_seen(prev, f, now_t)
            self._car_idle.pop("car", None)
            if (f.get("ev") or 0) >= 100:
                self.car_stuck.pop("car", None)
            return
        if "car" not in self._car_idle and now_t - prev["t"] <= 120:
            self._start_t = prev["t"]  # told to start just now and nothing flows yet: timed until it does (react.py)
        since = self._car_idle.setdefault("car", now_t)
        idle_s = react.wait(self.CAR_IDLE_S, self.ov.settings, react.key("car", self.platforms.get("car")))  # slow kit: longer
        if now_t - since < idle_s or now_t - prev["t"] < idle_s:
            return
        if not self._kicked.get("car"):
            _LOGGER.info("The car is in and told to charge, but nothing flows - stopping and starting the charger once")
            self._kicked["car"] = True
            await self._send(self.calls("car", {"intent": "stop", "ctx": prev.get("ctx") or {"current": 6}}), force=True)
            await asyncio.sleep(30)
            self.last.pop("car", None)
            self._car_idle.pop("car", None)
            await self.tick(("car",))
        else:
            self.car_stuck["car"] = True  # shown as a note: the car may be full or wait for its own timer

    SUNIN_W = 250  # sent out this much …
    SUNIN_S = 5 * 60  # … for this long while holding, the battery standing still: the sun is let into it
    SUNIN_BACK_W = 300  # the battery giving this much …
    SUNIN_BACK_S = 60  # … for this long: holding again

    def _sun_in_ok(self) -> bool:
        """Only where the profile asks for it (its hold keeps the sun out), Energy Pilot in control of one battery, not
        testing or blocked, and not with "Car first" (that hold is for the car)."""
        try:
            prof = adapters.PROFILES.get(self.profile_key("battery") or "") or {}
            ok = (bool(prof.get("sun_in_hold")) and self.mode("battery") == "control" and "battery" not in self.testing
                  and not self.blocked("battery") and not self.bat_parts() and self.ov.settings.get("style") != "car_first")
        except (AttributeError, TypeError):
            ok = False
        if not ok:
            getattr(self, "_sunin", {}).clear()
        return ok

    SUNIN_REST_S = 10 * 60  # after holding again, this long before the sun is let in again

    def _sun_short(self, f: dict[str, Any], steps: list[dict[str, Any]]) -> bool:
        """A "charge from the sun" hour with too little sun: the battery giving the house power the plan keeps for a
        dearer hour later (before any grid charge). On measured power only."""
        st = self.__dict__.setdefault("_sunshort", {})
        step = steps[0] if steps else {}
        grid, b = f.get("grid"), f.get("battery")
        if step.get("action") != "charge_sun" or grid is None or b is None or f.get("grid_measured") is False:
            st.clear()
            return False
        price, later = step.get("price"), None
        for s in steps[1:]:
            if s.get("action") == "charge_grid":
                break
            if s.get("action") in ("discharge", "export"):
                later = s.get("price")
                break
        if price is None or later is None or later <= price + 0.005:
            st.clear()
            return False
        if st.get("on"):
            if grid < -self.SUNIN_W:  # the sun came after all, more than the house takes: normal, so it fills the battery
                st.clear()
                return False
            return True
        if b < -self.SUNIN_BACK_W:
            st["on"] = True
            return True
        return False

    def _sun_into_hold(self, f: dict[str, Any], bat: Any) -> bool:
        """A hold that keeps the sun out (Solinteg's EMS BattCtrl at 0 kW, #92) while sun the plan didn't foresee goes
        out to the grid for little: normal instead, so the sun fills the battery - until the battery starts to cover
        the house (the sun gone), then the hold again. Not near full, and only on measured power."""
        st = self.__dict__.setdefault("_sunin", {})
        now = time.time()
        grid, b, soc = f.get("grid"), f.get("battery"), f.get("soc")
        if grid is None or b is None or soc is None or f.get("grid_measured") is False:
            st.pop("exp", None)
            if st.get("on"):
                st.clear()
                st["rest"] = now
            return False
        full = soc is not None and soc >= bat.max_soc - 2
        if st.get("on"):
            if full:
                st.clear()
                st["rest"] = now
                return False
            if b < -150:  # giving power (any amount for a minute; a lot at once)
                st.setdefault("dis", now)
                if b < -self.SUNIN_BACK_W and now - st["dis"] >= self.SUNIN_BACK_S or now - st["dis"] >= 3 * self.SUNIN_BACK_S:
                    st.clear()
                    st["rest"] = now
                    return False
            else:
                st.pop("dis", None)
            return True
        if st.get("rest") and now - st["rest"] < self.SUNIN_REST_S:
            return False
        if grid < -self.SUNIN_W and abs(b) < self.SUNIN_BACK_W and not full:
            st.setdefault("exp", now)
            if now - st["exp"] >= self.SUNIN_S:
                st.clear()
                st["on"] = True
                _LOGGER.info("Holding, but sun nobody foresaw goes out to the grid - let into the battery")
                return True
        else:
            st.pop("exp", None)
        return False

    def sun_in(self) -> bool:
        st = getattr(self, "_sunin", {})
        return bool(st.get("on") or st.get("exp"))

    SUN_HOLD_MIN = 15  # minutes seen: a hold that still takes the sun, or that keeps it out

    def _watch_sun_hold(self, prev: dict[str, Any], f: dict[str, Any]) -> None:
        """Does this inverter's hold keep the sun out of the battery? Looked at once a minute while the plan holds and
        sells the sun's surplus: the battery charging from it, or resting. Once one side is seen SUN_HOLD_MIN minutes
        the plan counts on it (engine.Battery.sun_blockable) - an inverter whose hold still stores the sun is then
        planned as charging from the sun, not as selling it (#85). New inverter profile: looked at afresh."""
        eng = getattr(self, "engine", None)
        if (eng is None or getattr(eng, "learning", None) is None or prev.get("intent") != "hold"
                or (prev.get("ctx") or {}).get("sun_car")):
            return  # (a hold for the car - "Car first" - is another command)
        steps = self._live_steps((eng.result or {}).get("battery") or {})
        pv, house, bat, grid = f.get("pv"), f.get("house"), f.get("battery"), f.get("grid")
        if not steps or float(steps[0].get("grid") or 0) > -0.1 or None in (pv, house, bat, grid) or pv - house - max(0.0, f.get("ev") or 0.0) < 500:
            return
        soc = f.get("soc")
        if soc is not None and soc >= eng.settings().max_soc - 2:
            return  # full: it can't take the sun anyway
        st = eng.learning.state.setdefault("sun_hold", {})
        prof = self.profile_key("battery")
        if st.get("profile") != prof:
            st.clear()
            st["profile"] = prof
        side = "takes" if bat > 300 else "keeps" if abs(bat) < 150 and grid < -300 else None  # (kept out: it goes out on the grid)
        if side:
            st[side] = int(st.get(side, 0)) + 1

    def sun_hold(self) -> bool | None:
        """What was seen of the hold and the sun: False = it still takes the sun, True = it keeps it out, None = not
        seen enough yet."""
        eng = getattr(self, "engine", None)
        st = (getattr(getattr(eng, "learning", None), "state", None) or {}).get("sun_hold") or {}
        if st.get("profile") != self.profile_key("battery"):
            return None
        takes, keeps = int(st.get("takes", 0)), int(st.get("keeps", 0))
        if takes >= self.SUN_HOLD_MIN and takes > 2 * keeps:
            return False
        if keeps >= self.SUN_HOLD_MIN and keeps > 2 * takes:
            return True
        return None

    def _start_seen(self, prev: dict[str, Any] | None, f: dict[str, Any], now_t: float) -> None:
        """The car told to start (in control, a write that went through) began to draw: how long that took. Only for
        the same command that was timed - a newer one, a test or another charger starting say nothing."""
        t0, self._start_t = getattr(self, "_start_t", None), None
        own = (f.get("ev") or 0) - sum((c.get("power") or 0) for c in f.get("cars") or [])
        if (t0 is None or not prev or prev.get("t") != t0 or prev.get("intent") != "charge" or prev.get("result") != "ok"
                or self.mode("car") != "control" or "car" in self.testing or own < 100):
            return
        if self.engine is not None and getattr(self.engine, "learning", None) is not None:
            react.seen(self.engine.learning.state, "car", now_t - t0, self.platforms.get("car"))

    async def recheck(self) -> None:
        """Every minute: a battery value that held and then changed by itself (the inverter left its slot) is found
        within a minute, not at the next round - the round then sets it again (see tick). An Axle event that just
        ended gives the battery back within the minute too."""
        was = getattr(self, "axle_off", False)
        self._axle()
        await self._axle_begin()
        if was and not self.axle_off and self.mode("battery") == "control":
            await self.tick(("battery", *self.bat_parts()))
            return
        prev = self.last.get("battery")
        if (not prev or prev.get("result") != "ok" or self.mode("battery") != "control" or self.blocked("battery") or self.axle_hold("battery")
                or "battery" in getattr(self, "testing", set()) or time.time() - prev["t"] < 60 or self._lock().locked()):
            return
        if any(self._matches(c) is False for c in prev.get("calls") or []):
            await self.tick(("battery",))

    def _dst_note(self) -> dict[str, Any] | None:
        """A week after the clocks change, where they do: an inverter steered by time slots keeps its own clock, and
        many don't move it by themselves - the slots are then an hour off. Only shown where summer time exists."""
        prof = adapters.PROFILES.get(self.profile_key("battery") or "") or {}
        if not any("{lease_" in str(v) or "{now_from}" in str(v) for i in ("charge", "export") for v in prof.get(i, [])):
            return None
        try:
            tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
        except Exception:  # noqa: BLE001
            return None
        now = datetime.now(tz)
        for days in range(0, 8):
            d = now - timedelta(days=days)
            before = (d - timedelta(days=1)).utcoffset()
            if before is not None and d.utcoffset() != before:
                return {"key": "clock_dst", "level": "info", "vals": {"date": d.date().isoformat()}, "goto": "battery"}
        return None

    # ---------- something else steering a battery (outside.py) ----------

    def _outside_w(self) -> outside.Watch:
        if "_outside" not in self.__dict__:
            self._outside = outside.Watch()
            self._outside_hits: dict[str, str] = {}
        return self._outside

    def _bat_name(self, part: str) -> str:
        """The battery's name for a message: as named, else its number."""
        from . import batteries

        if part == "battery":
            return str(self.ov.settings.get("battery_name") or "") or "1"
        i = int(part[3:]) - 2
        more = batteries.extras(self.ov.settings)
        return str((more[i] if i < len(more) else {}).get("name") or "") or str(i + 2)

    def _grid_sign_known(self) -> bool:
        """Is it known which way the grid meter counts? (while it is still being learned, buying may read as selling)"""
        if self.ov.settings.get("grid_sign") in (1, -1):
            return True
        try:
            return bool(self.ov.grid_pair()) or self.ov.grid_sign_found() is not None
        except Exception:  # noqa: BLE001 - can't tell: not sure
            return False

    def _outside_listens(self, part: str, now_t: float) -> bool:
        """Are the signs listened to for this battery now? Only while Energy Pilot controls it, and never while
        something of its own explains them: the self-test, following the house, a storm, Axle, Octopus steering it."""
        if self.mode(part) != "control" or self.blocked(part) not in (None, "outside") or self.axle_hold(part):
            return False
        if part in getattr(self, "testing", set()) or outside.ignored(self.ov.settings, part, now_t):
            return False
        sel = getattr(self.ov, "selftest", None)
        try:
            if sel is not None and (sel.status() or {}).get("running"):
                return False
        except Exception:  # noqa: BLE001
            return False
        if self.follow_on(part) or (self.ov.settings.get("storm") and getattr(self.engine, "storm", None)):
            return False
        return True

    async def outside_watch(self) -> None:
        """Every minute: a battery steered by something else (outside.py) is left to it - and taken back when the
        signs have stopped for 48 hours, or the user taps to take it back."""
        w, now_t = self._outside_w(), time.time()
        f: dict[str, Any] | None = None
        for i, part in enumerate(["battery", *self.bat_parts()]):
            d = outside.active(self.ov.settings, part)
            if d is not None and (self.mode(part) != "control" or outside.ignored(self.ov.settings, part, now_t) or outside.over(d, now_t)):
                self._outside_end(part)
                continue
            if not self._outside_listens(part, now_t):
                w.runs.pop(part, None)
                self._outside_hits.pop(part, None)
                continue
            if (why := self._outside_hits.pop(part, None)) is not None:
                await self._outside_found(part, why, now_t)
                continue
            if f is None:
                f = self.ov.flow() or {}
            if not f.get("grid_measured") or not self._grid_sign_known():
                w.runs.pop(part, None)  # the grid's direction isn't sure yet: buying could read as selling
                continue
            packs = f.get("batteries") or []
            row = packs[i] if i < len(packs) else ({"soc": f.get("soc"), "power": f.get("battery")} if i == 0 else {})
            intent = (self.last.get(part) or {}).get("intent")
            run = w.runs.get(part)
            if w.acts(part, intent, row.get("power"), f.get("grid"), f.get("sun", f.get("pv")), row.get("soc"), now_t):
                # what it did, for the warning: charged or sold, how much, from when to now
                self.__dict__.setdefault("_outside_act", {})[part] = {
                    "kind": (run or {}).get("kind"), "kw": round(float(row.get("power") or 0.0) / 1000, 1),
                    "a": round(float((run or {}).get("since") or now_t)), "b": round(now_t)}
                await self._outside_found(part, "behaviour", now_t)

    async def _outside_found(self, part: str, why: str, now_t: float) -> None:
        cur = dict(self.ov.settings.get("outside_control") or {})
        d = cur.get(part)
        if isinstance(d, dict):
            if now_t - float(d.get("last") or 0) >= 600:  # still at it: the 48 hours start again (written at most every 10 min)
                cur[part] = {**d, "last": now_t}
                self.ov.save({"outside_control": cur})
            return
        # Energy Pilot keeps control (#215: it stepped aside before, and a wrong sign cost a night's charge): only told,
        # with what was seen - in the app's warnings and as a message (alerts.py)
        _LOGGER.warning("%s: something else seems to steer it too (%s) - Energy Pilot keeps control and warns", part, why)
        cur = dict(self.ov.settings.get("outside_control") or {})
        cur[part] = {"since": now_t, "last": now_t, "why": why}
        if what := (self.__dict__.get("_outside_what") or {}).pop(part, None):
            cur[part]["what"] = what  # which setting changed, from what to what
        if act := (self.__dict__.get("_outside_act") or {}).pop(part, None):
            cur[part]["act"] = act  # charged or sold on its own: how much, from when to when
        self.ov.save({"outside_control": cur})

    def outside_why(self, d: dict[str, Any] | None, lang: str | None = None) -> str:
        """What was seen, in the owner's language (outside.describe)."""
        from zoneinfo import ZoneInfo

        cfg = getattr(self.ha, "config", None) or {}
        code = str(lang or self.ov.settings.get("language") or cfg.get("language") or "en")[:2].lower()
        code = "nb" if code in ("no", "nn") else code
        names = {e: str(((self.ha.states.get(e) or {}).get("attributes") or {}).get("friendly_name") or e)
                 for x in (d or {}).get("what") or [] if isinstance(x, dict) and (e := x.get("e"))}
        return outside.describe(d, code, ZoneInfo(cfg.get("time_zone") or "UTC"), names)

    def _outside_end(self, part: str) -> None:
        """Energy Pilot controls the battery again: its owner's settings written down afresh before the first write."""
        cur = dict(self.ov.settings.get("outside_control") or {})
        cur.pop(part, None)
        changes: dict[str, Any] = {"outside_control": cur}
        self.ov.save(changes)
        self._outside_w().forget(part)
        self.last.pop(part, None)

    def watch_checks(self) -> list[dict[str, Any]]:
        """Warnings for the self-check: another system steers the battery too (Predbat, an automation, the inverter's
        own schedule) - they work against each other."""
        out = []
        now_t = time.time()
        st = self.ov.settings if isinstance(getattr(self.ov, "settings", None), dict) else {}
        for part in ["battery", *self.bat_parts()]:
            if (d := outside.active(st, part)) and self.mode(part) == "control":
                # one tap: seen - the signs are ignored for a week
                ok = {**(st.get("outside_ok") or {}), part: round(now_t + outside.IGNORE_S)}
                out.append({"key": "outside_control", "level": "warn", "vals": {"name": self._bat_name(part), "why": self.outside_why(d)},
                            "fix": {"outside_ok": ok}, "label": "got_it"})
        for part, seen in self.drift.items():
            recent = [e for t, e in seen if now_t - t < 3600]
            if self.mode(part) == "control" and len(recent) >= self.OTHER:
                names = ", ".join(sorted({e.split(".", 1)[1] for e in recent}))
                out.append({"key": "other_control", "level": "warn", "vals": {"list": names}, "goto": "battery"})
        if now_t < getattr(self, "safe_until", {}).get("battery", 0):
            out.append({"key": "acting_wrong", "level": "warn", "vals": {"intent": getattr(self, "safe_why", "")}, "goto": "battery"})
        for part, n in (getattr(self, "fails", None) or {}).items():
            if n >= NOT_TAKEN and self.mode(part) == "control" and self.is_battery(part):
                out.append({"key": "not_taken", "level": "warn", "vals": {}, "goto": "battery"})
                break
        due = (self.ov.settings.get("hand_back_due") or {}) if isinstance(getattr(self.ov, "settings", None), dict) else {}
        if any(isinstance(d, dict) and int(d.get("tries") or 0) >= 2 for d in due.values()):
            out.append({"key": "hand_back_open", "level": "warn", "vals": {}, "goto": "battery"})
        gone = getattr(self.ov, "gone_roles", lambda: {})() if hasattr(self.ov, "gone_roles") else {}
        if gone and any(self.mode(p) == "control" for p in ["battery", *self.bat_parts()]):
            out.append({"key": "sensor_gone", "level": "warn", "goto": "battery",
                        "vals": {"list": ", ".join(e for ids in gone.values() for e in ids)}})
        if getattr(self, "car_stuck", {}).get("car"):
            out.append({"key": "charger_stuck", "level": "info", "vals": {}, "goto": "car"})
        for e, u in (self.__dict__.get("unit_off") or {}).items():
            if now_t - u["t"] < 3600:
                out.append({"key": "unit_off", "level": "warn", "goto": "battery",
                            "vals": {"e": e, "want": round(u["want"]), "lo": round(u["lo"]), "hi": round(u["hi"])}})
        pm = str((self.ha.states.get("select.predbat_mode") or {}).get("state") or "")
        # Also while only watching (shadow): before Energy Pilot takes over, not after the two have fought (#212)
        if getattr(self, "floor_fill", False) and self.mode("battery") == "control":
            fs = self.ov.flow().get("soc")
            out.append({"key": "below_min", "level": "warn", "goto": "battery",
                        "vals": {"soc": round(fs) if fs is not None else "?", "min": round(self.engine.settings().min_soc) if self.engine else "?"}})
        if self.mode("battery") in ("control", "shadow") and predbat_steers(self.ha.states):
            out.append({"key": "predbat_on", "level": "warn", "vals": {"mode": pm}, "goto": "battery"})
        if self.mode("battery") == "control" and (note := self._dst_note()):
            out.append(note)
        return out

    def _zero_rule(self) -> dict[str, Any] | None:
        """The no-import rule of the owner's deal, when its hours are now (zerohero.py, #208)."""
        from . import zerohero

        try:
            return zerohero.now_rule(self.engine, datetime.now(self.engine.tz))
        except Exception:  # noqa: BLE001 - never in the way of the battery's round
            return None

    def _zero_margin(self) -> Any:
        from . import zerohero

        if "_zm" not in self.__dict__:
            self._zm = zerohero.Margin(self.ov)
        return self._zm

    def _took(self, calls: list[dict[str, Any]]) -> bool:
        """Did the controls take the values? (Selects and numbers that can be read back.)"""
        return all(self._matches(c) is not False for c in calls)

    async def let_go(self, budget_s: float = 12.0) -> None:
        """Energy Pilot is stopping (an update, a restart, the app turned off): every battery it controls is put back
        to normal, so no order is left standing while it's away. The modes are kept - it takes over again when it's
        back. Quick: no read-back, at most `budget_s` seconds (the Supervisor kills the app soon after asking)."""
        parts = [p for p in ["battery", *self.bat_parts()] if self.mode(p) == "control"]
        self._leaving_parts().update(parts)  # a round sending right now gives way: it can't put its order back after this
        try:  # and a write already on its way is waited for (briefly), so "normal" is the last word
            await asyncio.wait_for(self._lock().acquire(), timeout=min(5.0, budget_s / 2))
            self._lock().release()
        except (asyncio.TimeoutError, RuntimeError):
            pass
        wants = self.intents(letting_go=True)
        calls = []
        for part in parts:
            if not self.blocked(part) and not self.axle_hold(part) and (want := wants.get(part)):
                calls += self.calls(part, {**want, "intent": "normal"}) + self._restore(part, "normal")
        todo = [c for c in calls if not self._matches(c)]
        end = time.time() + budget_s
        for c in todo:
            if time.time() > end:
                _LOGGER.warning("Stopping: not every control was put back to normal in time")
                return
            try:
                await asyncio.wait_for(self.ha.call_service(c["domain"], c["service"], dict(c["data"])), timeout=max(0.5, end - time.time()))
            except Exception as err:  # noqa: BLE001 - try the rest
                _LOGGER.info("Stopping: %s.%s not sent: %s", c["domain"], c["service"], err)
        if todo:
            _LOGGER.info("Stopping: the battery is back to normal (%d changes)", len(todo))

    async def release(self) -> None:
        """Back to shadow: the battery is put back to normal first. A charger is left as it is - unless it has its own
        planning (evcc), which it gets back."""
        leaving = {p for p in self.parts() if self.mode(p) == "control"}
        self._leaving_parts().update(leaving)  # a round writing now gives way (see hand_back)
        async with self._lock():
            wants = self.intents(letting_go=True)
            for part in ["battery", *self.bat_parts()]:
                if part in leaving and not self.blocked(part) and (want := wants.get(part)):
                    calls = self._with_owner(part, self.calls(part, {**want, "intent": "normal"}) + self._restore(part, "normal"))
                    await self._hand_back_or_later(part, calls, self.__dict__.pop("_owner_calls", None))
        for part in ["car", *self.car_parts()]:
            if part in leaving and not self.blocked(part):
                calls = self._clamp(self._with_owner(part, self._charger_hand_back(part))) + (self.__dict__.pop("_owner_calls", None) or [])
                if not calls or await self._send(calls, force=True) == "ok":
                    self._owner_done(part)
        modes = {p: "shadow" for p in self.parts()}
        self.ov.save({"control": modes, "owner_pending": []})
        self._leaving_parts().clear()
        self.last.clear()

    def fallback(self, part: str, want: dict[str, Any] | None) -> list[dict[str, Any]] | None:
        """The guard's way back (the Energy Pilot integration in Home Assistant): the calls that put a battery back to
        normal, while Energy Pilot holds it in another mode. Many inverters keep a forced mode until told otherwise
        (a Powerwall's reserve, Enphase's grid charging) - should Energy Pilot stop answering, Home Assistant sends
        these by itself. None: nothing to guard (not controlling, or already normal)."""
        if not self.is_battery(part) or self.mode(part) != "control" or self.blocked(part) or not want:
            return None
        if not self.guardable(part) or self.axle_hold(part):
            return None  # (in an Axle event Axle runs it: never set back behind its back)
        sent = (getattr(self, "last", None) or {}).get(part) or {}
        if want.get("intent") == "normal" and (not sent or (sent.get("intent") == "normal" and sent.get("result") == "ok")):
            return None  # normal, and normal was what was sent last - and taken
        try:
            # (a grid setpoint left selling goes back to 0 too - Victron; never a sale or a charge limit of 0)
            calls = self._safe_back(self.calls(part, {**want, "intent": "normal"}) + self._restore(part, "normal"))
        except Exception:  # noqa: BLE001 - no way back worked out: nothing to send
            return None
        plain = {("number", "set_value"), ("select", "select_option"), ("switch", "turn_on"), ("switch", "turn_off")}
        if any((c.get("domain"), c.get("service")) not in plain for c in calls):
            return None  # a register or a service: not sent blind
        return [{"domain": c["domain"], "service": c["service"], "data": c.get("data") or {}} for c in calls] or None

    def proven(self, key: str | None) -> dict[str, Any] | None:
        """How the profile does in other homes (their newest self-test, shared anonymously): only tests made with
        the profile as it is now. Proven: passed in PROVEN_HOMES homes, with at most one in four failing."""
        t = ((self.ov.settings.get("community") or {}).get("tested") or {}).get(key or "")
        if not t:
            return None
        runs = t.get("runs")
        if not isinstance(runs, list):
            return t  # an older server: its totals as before
        since = _ver((adapters.PROFILES.get(key or "") or {}).get("changed") or TESTS_FROM)
        now = [r for r in runs if isinstance(r, list) and len(r) == 2 and _ver(r[0]) >= since]
        ok = sum(1 for r in now if r[1])
        bad = len(now) - ok
        return {**{k: v for k, v in t.items() if k != "runs"}, "ok": ok, "n": len(now),
                "proven": ok >= PROVEN_HOMES and bad * 3 <= ok}  # (at most one in four failing)

    def min_amps(self, part: str) -> int | None:
        """The lowest current this charger and car keep charging at: the charger's own minimum, or what the self-test
        found (a car that stops at 6 A, and the charger then won't start again until it is plugged in anew - #89)."""
        own = adapters.lowest_amps(getattr(self, "entities", {}).get(part, []), getattr(getattr(self, "ha", None), "states", {}),
                                   (getattr(self, "currents", None) or {}).get(part))
        learned = (self.ov.settings.get("car_min_a") or {}).get(part) if isinstance(self.ov.settings.get("car_min_a"), dict) else None
        plat = (adapters.CHARGER_SERVICES.get((getattr(self, "platforms", {}) or {}).get(part) or "") or {}).get("min_a")
        vals = [int(v) for v in (own, learned, plat) if isinstance(v, (int, float))]
        return max(vals) if vals else None

    def guardable(self, part: str) -> bool:
        """Home Assistant may put this battery back to normal by itself if Energy Pilot stops answering (the
        integration's guard): every inverter whose "normal" is a few plain settings - not one written by register,
        through a service, or with a power that follows the house (sent blind later it could be wrong). A profile
        can say no with "guard": False."""
        prof = adapters.PROFILES.get(self.profile_key(part) or "") or {}
        if prof.get("guard") is not None:
            return bool(prof["guard"])
        normal = prof.get("normal") or []
        if not normal or "{house_w}" in str(normal) or self.regs_for(part):
            return False
        return all(kind in ("number", "select", "on", "off", "grid") for _pat, kind, _v in normal)

    def guarded(self) -> bool:
        """The integration asked in with the guard on within the last two minutes."""
        return time.time() - float(getattr(self, "guard_seen", 0) or 0) < 120

    def _car_obeys(self, part: str, last: dict[str, Any]) -> bool:
        """A charger told through an action (Easee's pause/resume) has nothing to read back - but the car's own power
        shows that it did as told (#463)."""
        if last.get("result") != "ok" or not (last.get("confirm") or {}).get("unseen"):
            return False
        try:
            f = self.ov.flow()
            cars = f.get("cars") or []
            w = f.get("ev_main", f.get("ev")) if part == "car" else cars[int(part[3:]) - 2].get("power")
            if w is None or f.get("ev_est"):
                return False
        except Exception:  # noqa: BLE001 - only what is shown
            return False
        return float(w) >= 300 if last.get("intent") == "charge" else float(w) < 100

    def status(self) -> dict[str, Any]:
        wants = self.intents()
        out = {}
        from . import chargers

        names = {p: c.get("name") or "" for p, c in zip(self.car_parts(), chargers.extras(self.ov.settings))}
        for part in self.parts():
            want = wants.get(part)
            out[part] = {
                "mode": self.mode(part), "blocked": self.blocked(part), "now": want,
                "calls": self.calls(part, want) if want else [], "log": list(self.log.get(part, []))[:20],
                "entities": self.entities.get(part, []),
            }
            if (cur := self.last.get(part)) and "result" in cur:
                # the command as it stands now - its latest send, also a repeated one (the log only keeps changes)
                out[part]["last"] = {k: cur.get(k) for k in ("t", "result", "confirm", "intent")}
                if not self.is_battery(part) and self._car_obeys(part, out[part]["last"]):
                    c = out[part]["last"]["confirm"]
                    out[part]["last"]["confirm"] = {"confirmed": c.get("confirmed", 0) + c["unseen"], "unseen": 0}
            if (snap := (self.ov.settings.get("owner_settings") or {}).get(part)):
                # What is put back when Energy Pilot lets go (shown under the part, folded)
                out[part]["owner"] = {"at": snap.get("at"), "values": snap.get("values") or {},
                                      "regs": len(snap.get("regs") or {})}
            if part in names:
                out[part].update(name=names[part], why=self.more_why.get(part, ""))
            if (still := self.car_still_on().get(part)):
                out[part]["still_on"] = still  # told to stop twice and still charging (#447)
            if (fb := self.fallback(part, want)) is not None:
                out[part]["fallback"] = fb
            if self.is_battery(part):
                out[part]["guardable"] = self.guardable(part)
                if (ds := (self.__dict__.get("_drift_seen") or {}).get(part)):
                    out[part]["set_back"] = list(ds)
            if part.startswith("bat"):
                key = self.profile_key(part)
                prof = adapters.PROFILES.get(key or "") or {}
                out[part].update(name=self._extra_battery(part).get("name") or "", profile={
                    "key": key, "name": prof.get("name"), "model": (self.bat_info.get(part) or {}).get("model"),
                    "tested": bool(prof.get("tested")) if key else None, "check": self.check(part),
                    # which device its controls come from - the owner can pick another (#442)
                    "devices": (self.__dict__.get("bat_devices") or {}).get(part) or [],
                    "device": (self.bat_info.get(part) or {}).get("device") or "",
                    "device_chosen": self._extra_battery(part).get("control_device") or None})
        out["guard"] = self.guarded()
        out["car_parts"] = self.car_parts()
        out["bat_parts"] = self.bat_parts()
        key = self.profile_key()
        prof = adapters.PROFILES.get(key or "") or {}
        out["profile"] = {"key": key, "name": prof.get("name") or ("custom" if key == "custom" else None),
                          "choices": {k: p["name"] for k, p in sorted(adapters.PROFILES.items(), key=lambda kv: kv[1]["name"].lower())},
                          "tested_keys": [k for k, p in adapters.PROFILES.items() if p.get("tested")],
                          "model": self.model, "tested": bool(prof.get("tested")) if key != "custom" else None, "check": self.check(),
                          "help": self.missing_help(), "registers": (self.regs_for() or {}).get("definition"),
                          # several inverters with controls: which one Energy Pilot steers (the owner picks)
                          "devices": getattr(self, "control_devices", []), "device_chosen": self.ov.settings.get("battery_control_device"),
                          "hints": self.hints(),
                          # how many other installations with this profile have run the self-test (telemetry.py)
                          "community": self.proven(key)}
        if key != "custom" and not out["profile"]["tested"] and (out["profile"]["community"] or {}).get("proven"):
            out["profile"]["tested"] = True  # passed in enough homes with the profile as it is now
        # For "Chosen by you": every control in Home Assistant - the inverter's own first - not only the device
        # the battery level was found on (that could be the wrong one, e.g. a car).
        own = set(self.entities["battery"])
        everything = [e for e in self.ha.states if e.split(".")[0] in ("select", "number", "switch", "button", "time", "script")]
        out["profile"]["all_controls"] = sorted(own) + sorted(e for e in everything if e not in own)
        return out


# Tests count from this version on (the control rework): earlier failures, fixed since, don't count against a brand.
# A profile changed later counts from its own version (adapters' "changed").
TESTS_FROM = "0.134.0"
PROVEN_HOMES = 3


def _ver(v: Any) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except ValueError:
        return (0,)


def charger_anchor(by_id: dict[str, Any], ents: list[str | None]) -> str | None:
    """Of a charger's sensors (power, plug, session), the one whose device has its controls: one from a charger's own
    integration first (the power from a Shelly EM beside an Ohme's plug - #200), then any on a device, else the first."""
    from .detect import CHARGER_INTEGRATIONS

    ents = [e for e in ents if e]
    on_dev = [e for e in ents if (by_id.get(e) or {}).get("device_id")]
    own = [e for e in on_dev if (by_id.get(e) or {}).get("platform") in CHARGER_INTEGRATIONS]
    return (own or on_dev or ents or [None])[0]


def out_w(house: Any, power_w: Any, cap_w: Any = None) -> int:
    """The inverter's whole output for a sale of power_w with the house using house: rounded up to 500 W, at most
    cap_w (#287)."""
    w = math.ceil((max(float(house or 0), 0.0) + max(float(power_w or 0), 0.0)) / 500) * 500
    return int(min(w, float(cap_w)) if cap_w else w)


def predbat_steers(states: dict[str, Any]) -> bool:
    """Predbat set to steer the battery (any mode but "Monitor") - it writes the inverter's controls back (#212)."""
    pm = str((states.get("select.predbat_mode") or {}).get("state") or "")
    return bool(pm) and pm.lower() not in ("monitor", "unavailable", "unknown")


def other_car_in(settings: dict[str, Any], states: dict[str, Any]) -> bool:
    """Intelligent Octopus Go knows one car (its level comes from the Octopus Energy integration). Another car of the
    list surely in the charger - picked, or its own plug sensor on - is not Octopus' to charge: Energy Pilot charges it
    itself, as before IOG was left alone (#252: the second car stopped charging at night)."""
    from . import carlist

    lst = carlist.cars(settings) or []

    def octopus(c: dict[str, Any]) -> bool:
        return str(c.get("soc") or "").startswith("sensor.octopus_energy_")

    if len(lst) < 2 or not any(octopus(c) for c in lst):
        return False  # one car, or no telling which is Octopus': all left to Octopus as before
    car = carlist.car_in(settings, "car")
    if car is None or octopus(car):
        return False
    if (settings.get("car_in_manual") or {}).get("car") or not (settings.get("car_in_unsure") or {}).get("car"):
        return True
    plug = car.get("plug")
    return bool(plug) and (states.get(plug) or {}).get("state") == "on"


def supplier_runs_car(states: dict[str, Any]) -> bool:
    """Intelligent Octopus Go on the import meter (its tariff code has "INTELLI", not "INTELLI-FLUX", in the Octopus
    Energy integration): Octopus and the charger plan the car's charging in their own slots - and give the whole house
    the cheap rate in them. Pausing or forcing the charger would lose those slots (#193): Energy Pilot leaves the car
    alone, and the battery holds while the car charges. Newer codes call it "IOG" (#194)."""
    for e, st in states.items():
        if not e.startswith(("sensor.octopus_energy_electricity_", "event.octopus_energy_electricity_")):
            continue
        if (st or {}).get("state") in (None, "unavailable", "unknown"):
            continue
        a = (st or {}).get("attributes") or {}
        if a.get("is_export") is True or "export" in e:
            continue
        for k in ("tariff", "tariff_code"):
            code = str(a.get(k) or "").upper()
            # older codes say "INTELLI-…", newer ones "E-1R-IOG-SMB-…" (#194)
            if "INTELLI" in code and "INTELLI-FLUX" not in code or re.search(r"(?:^|-)IOG(?:-|$)", code):
                return True
    return False


def supplier_runs_battery(states: dict[str, Any]) -> bool:
    """A supplier that steers the home battery by itself is on the tariff: Octopus Intelligent Flux (its tariff code,
    "INTELLI-FLUX", in the Octopus Energy integration). Then Energy Pilot plans and shows, but never writes the
    battery - as with another system planning it."""
    for e, st in states.items():
        if not e.startswith(("sensor.octopus_energy_", "event.octopus_energy_")):
            continue
        if (st or {}).get("state") in (None, "unavailable", "unknown"):
            continue  # an old meter's entity keeps its tariff: only a live one counts
        a = (st or {}).get("attributes") or {}
        for k in ("tariff", "tariff_code"):
            if "INTELLI-FLUX" in str(a.get(k) or "").upper():
                return True
    return False


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _negative(entity: str, value: Any) -> bool:
    """A grid setpoint below 0: the inverter sells to the grid."""
    if not entity.startswith("number.") or not re.search(r"grid_set_?point|acpowersetpoint|ac_power_set_?point", entity):
        return False
    try:
        return float(value) < 0
    except (TypeError, ValueError):
        return False
