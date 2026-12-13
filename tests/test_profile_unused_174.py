"""#174: homes with a profiled integration and no profile in use. A HomeWizard P1 meter's and Energy Sockets' switches
were taken for the battery's controls (HomeWizard has a profile since 1.9.8); a Plug-In Battery's mode select that
Home Assistant added switched off, and Sigenergy's newer limit names, were never told."""
import asyncio

from energy_pilot import checks
from energy_pilot.control import Controller
from energy_pilot.engine import Battery

from test_from_setups import _engine
from test_solax_two_integrations import HA, OV


def _discover(reg, roles, settings=None):
    c = Controller(HA({e["entity_id"]: {"state": "1"} for e in reg}, reg), OV(roles, settings or {}), None)
    asyncio.run(c.discover())
    return c


def test_a_p1_meters_and_sockets_switches_are_no_battery_controls():
    reg = [{"entity_id": "sensor.battery_soc_tpl", "platform": "template"},
           {"entity_id": "switch.p1_meter_cloud_connection", "platform": "homewizard", "device_id": "p1"},
           {"entity_id": "switch.energy_socket_washer", "platform": "homewizard", "device_id": "sock"}]
    c = _discover(reg, {"battery_soc": "sensor.battery_soc_tpl"})
    assert c.entities["battery"] == [] and c.platforms["battery"] != "homewizard"


def test_the_one_integration_that_fits_is_still_found_beside_a_p1_meter():
    reg = [{"entity_id": "sensor.solax_battery_soc", "platform": "solax", "device_id": "g4"},
           {"entity_id": "select.inv_charger_use_mode", "platform": "solax_modbus", "device_id": "mb"},
           {"entity_id": "select.inv_manual_mode_select", "platform": "solax_modbus", "device_id": "mb"},
           {"entity_id": "switch.energy_socket_washer", "platform": "homewizard", "device_id": "sock"}]
    c = _discover(reg, {"battery_soc": "sensor.solax_battery_soc"})
    assert c.platforms["battery"] == "solax_modbus" and c.profile_key() == "solax_modbus"
    assert "switch.energy_socket_washer" not in c.entities["battery"]


def test_a_homewizard_battery_with_its_mode_select_switched_off_is_told():
    reg = [{"entity_id": "sensor.plug_in_battery_state_of_charge", "platform": "homewizard"},
           {"entity_id": "select.p1_meter_battery_group_mode", "platform": "homewizard", "translation_key": "battery_group_mode",
            "disabled_by": "integration", "original_name": "Battery group mode"}]
    e = _engine({"battery_soc": "sensor.plug_in_battery_state_of_charge"}, reg)
    e.ov.controller.profile_key = lambda p: None
    got = [c for c in checks.run(e, [], Battery(), None, 0.0) if c["key"] == "homewizard_no_mode"]
    assert got and got[0]["vals"]["list"] == "Battery group mode"
    reg[1] = {**reg[1], "disabled_by": None}
    e = _engine({"battery_soc": "sensor.plug_in_battery_state_of_charge"}, reg)
    e.ov.controller.profile_key = lambda p: None
    assert "homewizard_no_mode" not in [c["key"] for c in checks.run(e, [], Battery(), None, 0.0)]


def test_sigen_newer_limit_names_are_listed_too():
    reg = [{"entity_id": "sensor.sigen_soc", "platform": "sigen"},
           {"entity_id": "number.sigen_plant_ess_maximum_discharging_power_limit", "platform": "sigen", "disabled_by": "integration",
            "original_name": "ESS maximum discharging power limit"}]
    e = _engine({"battery_soc": "sensor.sigen_soc"}, reg)
    e.ov.controller.profile_key = lambda p: None
    got = [c for c in checks.run(e, [], Battery(), None, 0.0) if c["key"] == "sigen_no_ems"]
    assert got and "ESS maximum discharging power limit" in got[0]["vals"]["list"]
