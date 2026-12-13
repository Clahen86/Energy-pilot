"""#197: the battery read through Predbat's sensors (no device), steered by GivEnergy Local - its timed charge wants
the inverter's device, and was sent with an empty device_id, so the test's charge step never charged."""

import asyncio

from energy_pilot.control import Controller

from test_powerwall_teslemetry import OV


class HA:
    def __init__(self, states, reg):
        self.states, self.reg, self.config = states, reg, {}

    async def command(self, msg):
        if msg["type"] == "config/entity_registry/list":
            return self.reg
        if msg["type"] == "config/device_registry/list":
            return [{"id": "inv", "name": "Solar Inverter", "model": "GIV-HY"}]
        if msg["type"] == "get_services":
            return {"givenergy_local": {"enable_timed_charge": {}, "activate_mode_eco": {}, "disable_timed_charge": {}}}
        return []


REG = [{"entity_id": "sensor.predbat_givtcp_0_soc_percent", "platform": "template"},
       {"entity_id": "sensor.predbat_givtcp_0_battery_power", "platform": "template"},
       {"entity_id": "select.solar_inverter_battery_pause_mode", "platform": "givenergy_local", "device_id": "inv"},
       {"entity_id": "number.solar_inverter_battery_charge_power_limit", "platform": "givenergy_local", "device_id": "inv"},
       {"entity_id": "number.solar_inverter_battery_discharge_power_limit", "platform": "givenergy_local", "device_id": "inv"}]


def test_givenergy_services_get_the_inverters_device():
    c = Controller(HA({e["entity_id"]: {"state": "1"} for e in REG}, REG),
                   OV({"battery_soc": "sensor.predbat_givtcp_0_soc_percent",
                       "battery_power": "sensor.predbat_givtcp_0_battery_power"}, {"inverter_profile": "givenergy_local"}), None)
    asyncio.run(c.discover())
    assert "select.solar_inverter_battery_pause_mode" in c.entities["battery"]
    assert c.battery_device == "inv"
