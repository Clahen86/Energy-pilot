"""Ferroamp EnergyHub (HACS ha-ferroamp): sensors only, steered by ferroamp.charge / discharge / autocharge."""

import asyncio

from energy_pilot import adapters
from energy_pilot.adapters import PROFILES, check, missing, resolve
from energy_pilot.control import Controller

from test_powerwall_teslemetry import OV


class HA:
    def __init__(self, states, reg):
        self.states, self.reg, self.config = states, reg, {}

    async def command(self, msg):
        if msg["type"] == "config/entity_registry/list":
            return self.reg
        if msg["type"] == "config/device_registry/list":
            return [{"id": "hub", "name": "Ferroamp EnergyHub"}]
        if msg["type"] == "get_services":
            return {"ferroamp": {"charge": {}, "discharge": {}, "autocharge": {}}}
        return []


REG = [{"entity_id": "sensor.ferroamp_system_state_of_charge", "platform": "ferroamp", "device_id": "hub"},
       {"entity_id": "sensor.ferroamp_battery_power", "platform": "ferroamp", "device_id": "hub"},
       {"entity_id": "sensor.ferroamp_grid_power", "platform": "ferroamp", "device_id": "hub"},
       {"entity_id": "sensor.ferroamp_eso_20030049_state_of_charge", "platform": "ferroamp", "device_id": "hub"}]


def test_ferroamp_found_and_steered():
    c = Controller(HA({e["entity_id"]: {"state": "1"} for e in REG}, REG),
                   OV({"battery_soc": "sensor.ferroamp_system_state_of_charge", "battery_power": "sensor.ferroamp_battery_power"}, {}), None)
    try:
        asyncio.run(c.discover())
        assert c.profile_key() == "ferroamp"
        p = PROFILES["ferroamp"]
        ents = c.entities["battery"]
        assert not missing(check({k: p[k] for k in ("normal", "hold", "charge", "export")}, ents, [],
                                 {"ferroamp.charge", "ferroamp.discharge", "ferroamp.autocharge"}))
        ctx = {"power_w": 2500, "soc": 50, "target": 80, "min_soc": 10}
        assert resolve(p["normal"], ents, ctx) == [{"domain": "ferroamp", "service": "autocharge", "data": {}}]
        assert resolve(p["hold"], ents, ctx) == [{"domain": "ferroamp", "service": "charge", "data": {"power": 0}}]
        assert resolve(p["charge"], ents, ctx) == [{"domain": "ferroamp", "service": "charge", "data": {"power": 2500}}]
        assert resolve(p["export"], ents, ctx) == [{"domain": "ferroamp", "service": "discharge", "data": {"power": 2500}}]
    finally:
        adapters.ALIASES = {}


def test_the_systems_level_is_known_not_one_esos():
    from energy_pilot.overview import ROLES

    assert "sensor.ferroamp_system_state_of_charge" in ROLES["battery_soc"]["known"]
