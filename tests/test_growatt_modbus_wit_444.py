"""#444: a Growatt WIT 4-15kW Hybrid through 0xAHA's Growatt Modbus (HACS, growatt_modbus 2.0.11) via a Shine dongle
had no profile and Energy Pilot steered nothing. Charging and selling go through the integration's own action
growatt_modbus.set_battery_mode, "release" hands control back to the inverter's own mode, and holding is its on-grid
discharge floor raised to the level (not the integration's 2-hour +1 % schedule)."""

import asyncio
from datetime import datetime

from energy_pilot import adapters
from energy_pilot.control import Controller
from energy_pilot.overview import GRID_SELL_PLUS
from energy_pilot.selftest import SLOW

from test_huawei_device_225 import HA
from test_powerwall_teslemetry import OV

SVC = "growatt_modbus.set_battery_mode"
# The tester's controls (diagnostics 20261230-108faf), on the integration's devices Growatt / Growatt Battery / Grid
_MAIN = (["number.growatt_active_power_rate_vpp", "number.growatt_charge_cutoff_soc", "number.growatt_on_grid_discharge_cutoff_soc",
          "number.growatt_tou_active_periods", "number.growatt_vpp_power_rate", "select.growatt_mode_vpp",
          "select.growatt_tou_default_mode", "select.growatt_work_mode"]
         + [f"number.growatt_tou_period_{n}_power" for n in range(1, 11)])
_BAT = [f"time.growatt_battery_tou_period_{n}_{x}" for n in range(1, 11) for x in ("start", "end")]
_GRID = ["number.growatt_grid_vpp_export_limit_power_rate", "select.growatt_grid_vpp_export_limit_enable"]
ENTS = _MAIN + _BAT + _GRID
SENSORS = {"sensor.growatt_battery_battery_soc": "gwbat", "sensor.growatt_battery_battery_power": "gwbat",
           "sensor.growatt_grid_grid_power": "gwgrid", "sensor.growatt_load_power_to_load": "gwload",
           "sensor.growatt_solar_solar_total_power": "gwsolar"}
REG = ([{"entity_id": e, "platform": "growatt_modbus", "device_id": "gw"} for e in _MAIN]
       + [{"entity_id": e, "platform": "growatt_modbus", "device_id": "gwbat"} for e in _BAT]
       + [{"entity_id": e, "platform": "growatt_modbus", "device_id": "gwgrid"} for e in _GRID]
       + [{"entity_id": e, "platform": "growatt_modbus", "device_id": d} for e, d in SENSORS.items()])
SERVICES = {"growatt_modbus": {"set_battery_mode": {"fields": {}}}, "number": {"set_value": {}}, "select": {"select_option": {}}}


class OV2(OV):
    def save(self, changes, source=None):
        self.settings.update(changes)


class WitHA(HA):
    async def command(self, msg):
        if msg["type"] == "get_services":
            return SERVICES
        if msg["type"] == "config/device_registry/list":
            return [{"id": "gw", "name": "Growatt", "model": "WIT 4-15kW Hybrid"},
                    {"id": "gwbat", "name": "Growatt Battery", "via_device_id": "gw"},
                    {"id": "gwgrid", "name": "Growatt Grid", "via_device_id": "gw"},
                    {"id": "gwload", "name": "Growatt Load", "via_device_id": "gw"},
                    {"id": "gwsolar", "name": "Growatt Solar", "via_device_id": "gw"}]
        return await super().command(msg)


def ctl(settings=None, reg=REG):
    states = {e["entity_id"]: {"state": "50", "attributes": {"min": 10, "max": 100}} for e in reg}
    if "number.growatt_remote_power_control_charging_time" in states:  # its own range: minutes, 0 = no end
        states["number.growatt_remote_power_control_charging_time"]["attributes"] = {"min": 0, "max": 1440}
    c = Controller(WitHA(states, reg),
                   OV2({"battery_soc": "sensor.growatt_battery_battery_soc", "battery_power": "sensor.growatt_battery_battery_power"},
                       settings if settings is not None else {"inverter_profile": "growatt_modbus"}), None)
    asyncio.run(c.discover())
    return c


def ctx(c, **kw):
    lease = adapters.alpha_windows(datetime(2026, 12, 30, 2, 10), None, datetime(2026, 12, 30, 4, 0))
    return {"min_soc": 10, "soc": 55, "soc_hold": 53, "target": 90, "rate": 80, "device_id": c.battery_device, **lease, **kw}


def svc(calls):
    return [x["data"] for x in calls if f"{x['domain']}.{x['service']}" == SVC]


def values(calls):
    return {x["data"]["entity_id"]: x["data"]["value"] for x in calls if x["service"] == "set_value"}


def test_picked_for_the_testers_entities_by_itself():
    assert adapters.guess_profile(ENTS, {"growatt_modbus"}, "WIT 4-15kW Hybrid") == "growatt_modbus"
    assert adapters.guess_profile(ENTS, {"growatt_modbus"}, None) == "growatt_modbus"
    assert adapters.guess_profile(ENTS, set(), None) == "growatt_modbus", "by the names alone too"


def test_other_growatt_installs_keep_their_profiles():
    import test_growatt_vpp_266 as vpp
    assert adapters.guess_profile(vpp.ENTS, {"solax_modbus"}, "growatt2 Inverter") == "solax_modbus_growatt_tou"
    sph = ["select.growatt_work_mode_priority", "number.growatt_load_first_stop_discharge", "select.growatt_battery_first_grid_charge",
           "number.growatt_battery_first_charge_rate", "number.growatt_battery_first_stop_charge", "switch.growatt_battery_first_slot_1_enabled",
           "select.growatt_battery_first_slot_1_start", "select.growatt_battery_first_slot_1_end"]
    assert adapters.guess_profile(sph, {"solar_assistant"}, "SPH 6000") == "growatt"
    cloud = ["number.min_battery_discharge_soc_limit_on_grid", "number.min_battery_charge_soc_limit", "switch.min_charge_from_grid",
             "number.min_battery_discharge_power_limit", "number.min_battery_charge_power_limit"]
    assert adapters.guess_profile(cloud, {"growatt_server"}, "MIN") == "growatt_server"


def test_the_controller_picks_it_and_finds_every_control():
    c = ctl(settings={})
    assert c.profile_key("battery") == "growatt_modbus"
    assert not adapters.missing(c.check()), "only the optional duration (disabled by default) may be absent"
    assert c.battery_device in ("gw", "gwbat"), "a device of the integration: the action finds its config entry from it"


def test_charge_sets_the_stop_then_the_action():
    c = ctl()
    charge = c.calls("battery", {"intent": "charge", "ctx": ctx(c)})
    assert svc(charge) == [{"device_id": c.battery_device, "mode": "charge", "power_percent": 80}]
    assert charge[-1]["domain"] == "growatt_modbus", "the stop level first, the action last"
    assert values(charge) == {"number.growatt_charge_cutoff_soc": 90}, "never the discharge floor"


def test_export_sets_the_floor_then_discharges():
    c = ctl()
    sell = c.calls("battery", {"intent": "export", "ctx": ctx(c, target=30, rate=45.6)})
    assert svc(sell) == [{"device_id": c.battery_device, "mode": "discharge", "power_percent": 46}]
    assert values(sell) == {"number.growatt_on_grid_discharge_cutoff_soc": 30}


def test_normal_releases_control_back_to_the_inverter():
    c = ctl()
    normal = c.calls("battery", {"intent": "normal", "ctx": ctx(c)})
    assert svc(normal) == [{"device_id": c.battery_device, "mode": "release"}]
    assert values(normal) == {"number.growatt_on_grid_discharge_cutoff_soc": 10, "number.growatt_charge_cutoff_soc": 100}
    assert not any(x["service"] == "select_option" for x in normal), "Mode (VPP) has no 'off': never written"


def test_hold_is_the_floor_at_the_level_released():
    c = ctl()
    hold = c.calls("battery", {"intent": "hold", "ctx": ctx(c)})
    assert svc(hold) == [{"device_id": c.battery_device, "mode": "release"}], "not the integration's 2-hour +1 % hold"
    assert values(hold) == {"number.growatt_on_grid_discharge_cutoff_soc": 53, "number.growatt_charge_cutoff_soc": 100}
    assert adapters.PROFILES["growatt_modbus"]["eeprom_floor"], "the floor is EEPROM: rewritten in steps only"


def test_low_floor_and_power_are_kept_in_range():
    c = ctl()
    normal = values(c.calls("battery", {"intent": "normal", "ctx": ctx(c, min_soc=5)}))
    assert normal["number.growatt_on_grid_discharge_cutoff_soc"] == 10, "its control takes 10-100"
    tiny = svc(c.calls("battery", {"intent": "charge", "ctx": ctx(c, rate=0.2)}))
    assert tiny[0]["power_percent"] == 1, "the action takes 1-100"


def test_the_duration_is_set_to_no_end_when_its_control_is_on():
    reg = REG + [{"entity_id": "number.growatt_remote_power_control_charging_time", "platform": "growatt_modbus", "device_id": "gw"}]
    c = ctl(reg=reg)
    assert values(c.calls("battery", {"intent": "charge", "ctx": ctx(c)}))["number.growatt_remote_power_control_charging_time"] == 0


def test_signs_and_pace():
    assert "growatt_modbus" in GRID_SELL_PLUS, "its grid power is plus when exporting"
    assert adapters.PROFILES["growatt_modbus"].get("battery_sign") in (None, 1), "its battery power is plus when charging"
    assert "growatt_modbus" in SLOW
    assert adapters.PROFILES["growatt_modbus"]["reassert_s"] > 1800, "EEPROM: not every 30 minutes"
