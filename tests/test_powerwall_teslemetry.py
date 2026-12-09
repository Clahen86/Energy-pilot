"""#149: a Powerwall read through the local Powerwall integration (only an "off grid" switch on its device) and steered
through Teslemetry on a device of its own - the Teslemetry controls are found, not "6 controls missing"."""

import asyncio

from energy_pilot.control import Controller


class HA:
    def __init__(self, states, reg):
        self.states, self.reg, self.config = states, reg, {}

    async def command(self, msg):
        if msg["type"] == "config/entity_registry/list":
            return self.reg
        if msg["type"] == "config/device_registry/list":
            return [{"id": "pw", "name": "My Home", "model": "PowerWall 2"}, {"id": "site", "name": "My Home"}]
        if msg["type"] == "get_services":
            return {}
        return []


class OV:
    def __init__(self, roles, settings):
        self.r, self.settings = roles, settings

    def role(self, k):
        return self.r.get(k)


REG = [{"entity_id": "sensor.my_home_charge", "platform": "powerwall", "device_id": "pw"},
       {"entity_id": "sensor.my_home_battery_power", "platform": "powerwall", "device_id": "pw"},
       {"entity_id": "switch.my_home_off_grid_operation", "platform": "powerwall", "device_id": "pw"},
       {"entity_id": "number.my_home_backup_reserve", "platform": "teslemetry", "device_id": "site"},
       {"entity_id": "select.my_home_operation_mode", "platform": "teslemetry", "device_id": "site"},
       {"entity_id": "switch.my_home_allow_charging_from_grid", "platform": "teslemetry", "device_id": "site"},
       {"entity_id": "switch.my_home_storm_watch", "platform": "teslemetry", "device_id": "site"}]


def test_teslemetry_controls_for_a_locally_read_powerwall():
    c = Controller(HA({e["entity_id"]: {"state": "1"} for e in REG}, REG),
                   OV({"battery_soc": "sensor.my_home_charge", "battery_power": "sensor.my_home_battery_power"}, {}), None)
    asyncio.run(c.discover())
    assert "number.my_home_backup_reserve" in c.entities["battery"]
    assert "switch.my_home_allow_charging_from_grid" in c.entities["battery"]
    assert c.profile_key() == "tesla"
