"""#442: an SPH5000 through SolaX Modbus as the extra battery - its VPP controls sit on a device "connected via" the
inverter, not on the device of its level sensor. The parent (and its other devices) count too, unless the parent is
shared by more than one inverter (#428 still holds). The owner can also pick the device by hand."""

import asyncio

from energy_pilot import batteries
from energy_pilot.control import Controller

from test_extra_battery_device_428 import DEVS, MAIN, OTHER, SOC, HA, _run
from test_powerwall_teslemetry import OV

LEVEL = {"entity_id": "sensor.inverter3_battery_soc", "platform": "solax_modbus", "device_id": "sph_bat"}
VPP = [{"entity_id": "select.inverter3_vpp_remote_control", "platform": "solax_modbus", "device_id": "sph_vpp"},
       {"entity_id": "number.inverter3_vpp_power", "platform": "solax_modbus", "device_id": "sph_vpp"},
       {"entity_id": "number.inverter3_vpp_time", "platform": "solax_modbus", "device_id": "sph_vpp"},
       {"entity_id": "select.inverter3_vpp_allow_ac_charging", "platform": "solax_modbus", "device_id": "sph_vpp"}]
SPH_DEVS = [{"id": "main", "name": "MIN3000"}, {"id": "sph", "name": "SPH5000 Inverter3", "serial_number": "SPH3"},
            {"id": "sph_bat", "name": "SPH5000 battery", "via_device_id": "sph"},
            {"id": "sph_vpp", "name": "SPH5000 VPP", "via_device_id": "sph"}]


def _go(reg, devs, bat=None):
    c = Controller(HA(reg, devs), OV({"battery_soc": "sensor.main_soc"},
                                     {"batteries": [bat or {"soc": LEVEL["entity_id"]}]}), None)
    asyncio.run(c.discover())
    return c


def test_controls_on_a_sibling_under_the_same_inverter_are_found():
    c = _go(MAIN + [LEVEL] + VPP, SPH_DEVS)
    assert c.entities["bat2"] == sorted(e["entity_id"] for e in VPP)


def test_controls_on_the_parent_are_found():
    reg = MAIN + [LEVEL] + [dict(e, device_id="sph") for e in VPP]
    c = _go(reg, SPH_DEVS)
    assert c.entities["bat2"] == sorted(e["entity_id"] for e in VPP)


def test_a_parent_shared_with_another_battery_is_not_widened():
    # a hub with two inverters, the other one with a battery level of its own: its controls are never taken
    devs = [{"id": "main", "name": "Main"}, {"id": "hub", "name": "Hub"},
            {"id": "sph_bat", "name": "SPH battery", "via_device_id": "hub"},
            {"id": "other", "name": "Other inverter", "via_device_id": "hub"}]
    reg = MAIN + [LEVEL, {"entity_id": "sensor.other_battery_soc", "platform": "solax_modbus", "device_id": "other"},
                  {"entity_id": "number.other_vpp_power", "platform": "solax_modbus", "device_id": "other"}]
    c = _go(reg, devs)
    assert c.entities["bat2"] == []


def test_a_parent_with_two_inverters_of_its_own_is_not_widened():
    devs = [{"id": "main", "name": "Main"}, {"id": "hub", "name": "Hub"},
            {"id": "sph_bat", "name": "SPH battery", "via_device_id": "hub"},
            {"id": "a", "name": "A", "via_device_id": "hub"}, {"id": "b", "name": "B", "via_device_id": "hub"}]
    reg = MAIN + [LEVEL]
    for d in ("a", "b"):
        reg += [{"entity_id": f"number.{d}_vpp_power", "platform": "solax_modbus", "device_id": d},
                {"entity_id": f"sensor.{d}_ac_power", "platform": "solax_modbus", "device_id": d}]
    assert _go(reg, devs).entities["bat2"] == []


def test_battery_1s_hub_is_never_widened_to():
    devs = [{"id": "hub", "name": "Hub"}, {"id": "main", "name": "Main", "via_device_id": "hub"},
            {"id": "sph_bat", "name": "SPH battery", "via_device_id": "hub"}]
    c = _go(MAIN + [LEVEL], devs)
    assert c.entities["bat2"] == []


def test_428_still_holds():
    c = _run(MAIN + [SOC] + OTHER)
    assert c.entities["bat2"] == []
    # and the same with both Growatt inverters under one account device
    devs = [{"id": "main", "name": "Main"}, {"id": "acct", "name": "Growatt account"},
            {"id": "sph", "name": "SPH", "serial_number": "SPH1", "via_device_id": "acct"},
            {"id": "min", "name": "MIN", "serial_number": "MIN1", "via_device_id": "acct"}]
    reg = MAIN + [SOC] + OTHER + [{"entity_id": "sensor.min_state_of_charge", "platform": "growatt_server", "device_id": "min"}]
    assert _run(reg, devs).entities["bat2"] == []


def test_the_device_picked_by_the_owner_is_used():
    devs = SPH_DEVS + [{"id": "elsewhere", "name": "SPH controls", "serial_number": "X9"}]
    reg = MAIN + [LEVEL] + [dict(e, device_id="elsewhere") for e in VPP]
    assert _go(reg, devs).entities["bat2"] == []  # not found by itself …
    c = _go(reg, devs, {"soc": LEVEL["entity_id"], "control_device": "elsewhere"})
    assert c.entities["bat2"] == sorted(e["entity_id"] for e in VPP)  # … but picked
    assert c.bat_info["bat2"]["device"] == "elsewhere"
    assert any(d["id"] == "elsewhere" for d in c.bat_devices["bat2"])


def test_devices_offered_are_those_with_controls_of_its_integration():
    c = _go(MAIN + [LEVEL] + VPP, SPH_DEVS)
    ids = [d["id"] for d in c.bat_devices["bat2"]]
    assert "sph_vpp" in ids and "sph_bat" not in ids  # (no controls on the level's own device)
    # and the SPH's controls are no longer battery 1's too
    assert not any("inverter3" in e for e in c.entities["battery"])
    assert "select.main_charger_use_mode" in c.entities["battery"]


def test_control_near_alone():
    devs = {d["id"]: d for d in SPH_DEVS}
    assert batteries.control_near(devs, [LEVEL] + VPP, "sph_bat") == {"sph", "sph_bat", "sph_vpp"}
    assert batteries.control_near(devs, [LEVEL] + VPP, "sph_bat", pick="sph_vpp") == {"sph_vpp"}
    assert batteries.control_near(devs, [LEVEL] + VPP, None) == set()
    assert batteries.control_near({d["id"]: d for d in DEVS}, [], "sph") == {"sph"}
