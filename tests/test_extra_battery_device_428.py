"""#428: an extra battery on Growatt Server (an SPH with no controls of its own) took the controls of another Growatt
inverter on the same account - steering it would have steered the wrong inverter. Only its own device (and devices
under it) count; same-integration controls without any device still do."""

import asyncio

from energy_pilot.control import Controller

from test_powerwall_teslemetry import OV


class HA:
    def __init__(self, reg, devices):
        self.reg, self.devices, self.config = reg, devices, {}
        self.states = {e["entity_id"]: {"state": "1"} for e in reg}

    async def command(self, msg):
        if msg["type"] == "config/entity_registry/list":
            return self.reg
        if msg["type"] == "config/device_registry/list":
            return self.devices
        return []


MAIN = [{"entity_id": "sensor.main_soc", "platform": "solax_modbus", "device_id": "main"},
        {"entity_id": "select.main_charger_use_mode", "platform": "solax_modbus", "device_id": "main"},
        {"entity_id": "number.main_selfuse_discharge_min_soc", "platform": "solax_modbus", "device_id": "main"}]
SOC = {"entity_id": "sensor.sph_state_of_charge", "platform": "growatt_server", "device_id": "sph"}
OTHER = [{"entity_id": "number.min_battery_charge_soc_limit", "platform": "growatt_server", "device_id": "min"},
         {"entity_id": "switch.min_charge_from_grid", "platform": "growatt_server", "device_id": "min"}]
DEVS = [{"id": "main", "name": "Main"}, {"id": "sph", "name": "SPH", "serial_number": "SPH1"},
        {"id": "min", "name": "MIN", "serial_number": "MIN1"}]


def _run(reg, devs=DEVS):
    c = Controller(HA(reg, devs), OV({"battery_soc": "sensor.main_soc"},
                                     {"batteries": [{"soc": "sensor.sph_state_of_charge"}]}), None)
    asyncio.run(c.discover())
    return c


def test_another_inverters_controls_are_never_taken():
    c = _run(MAIN + [SOC] + OTHER)
    assert c.entities["bat2"] == []
    assert c.bat_info["bat2"]["serial"] == "SPH1"


def test_controls_on_its_own_device_are_found():
    own = [{"entity_id": "switch.sph_charge_from_grid", "platform": "growatt_server", "device_id": "sph"}]
    c = _run(MAIN + [SOC] + OTHER + own)
    assert c.entities["bat2"] == ["switch.sph_charge_from_grid"]


def test_controls_on_a_device_under_it_are_found():
    child = [{"entity_id": "number.sph_batt_charge_limit", "platform": "growatt_server", "device_id": "sph_batt"}]
    devs = DEVS + [{"id": "sph_batt", "name": "SPH battery", "via_device_id": "sph"}]
    c = _run(MAIN + [SOC] + OTHER + child, devs)
    assert c.entities["bat2"] == ["number.sph_batt_charge_limit"]


def test_same_integration_controls_without_a_device_still_count():
    loose = [{"entity_id": "number.sph_loose_limit", "platform": "growatt_server", "device_id": None}]
    c = _run(MAIN + [SOC] + OTHER + loose)
    assert c.entities["bat2"] == ["number.sph_loose_limit"]


def test_a_level_without_a_device_keeps_the_integration_fallback():
    c = _run(MAIN + [dict(SOC, device_id=None)] + OTHER)
    assert sorted(c.entities["bat2"]) == sorted(e["entity_id"] for e in OTHER)
