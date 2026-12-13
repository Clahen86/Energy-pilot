"""#176: Indevolt (HA core's indevolt) - found by its platform and its controls in the user's language (Dutch ids,
matched through the translation keys); its charge and discharge actions get the battery's device."""

import asyncio

from energy_pilot import adapters
from energy_pilot.adapters import PROFILES, check, guess_profile, missing, resolve
from energy_pilot.control import Controller

from test_powerwall_teslemetry import OV


class HA:
    def __init__(self, states, reg):
        self.states, self.reg, self.config = states, reg, {}

    async def command(self, msg):
        if msg["type"] == "config/entity_registry/list":
            return self.reg
        if msg["type"] == "config/device_registry/list":
            return [{"id": "ind", "name": "SolidFlex 2000", "model": "SFA-2000"}]
        if msg["type"] == "get_services":
            return {"indevolt": {"charge": {}, "discharge": {}}}
        return []


REG = [{"entity_id": "sensor.solidflex_2000_batterij_soc", "platform": "indevolt", "device_id": "ind"},
       {"entity_id": "sensor.solidflex_2000_batterijvermogen", "platform": "indevolt", "device_id": "ind"},
       {"entity_id": "select.solidflex_2000_energiemodus", "platform": "indevolt", "device_id": "ind", "translation_key": "energy_mode"},
       {"entity_id": "button.solidflex_2000_standby_modus_in", "platform": "indevolt", "device_id": "ind", "translation_key": "stop"},
       {"entity_id": "switch.solidflex_2000_netopladen_toestaan", "platform": "indevolt", "device_id": "ind", "translation_key": "grid_charging"},
       {"entity_id": "switch.solidflex_2000_led_indicator", "platform": "indevolt", "device_id": "ind", "translation_key": "light"},
       {"entity_id": "number.solidflex_2000_ontlaadlimiet", "platform": "indevolt", "device_id": "ind", "translation_key": "discharge_limit"}]

CTX = {"soc": 46, "min_soc": 10, "target": 80, "power_w": 1200, "device_id": "ind"}


def test_indevolt_found_and_steered_with_its_device():
    c = Controller(HA({e["entity_id"]: {"state": "1"} for e in REG}, REG),
                   OV({"battery_soc": "sensor.solidflex_2000_batterij_soc",
                       "battery_power": "sensor.solidflex_2000_batterijvermogen"}, {}), None)
    try:
        asyncio.run(c.discover())
        ents = c.entities["battery"]
        assert c.profile_key() == "indevolt" and c.battery_device == "ind"
        p = PROFILES["indevolt"]
        assert not missing(check({k: p[k] for k in ("normal", "hold", "charge", "export")}, ents, p["optional"], {"indevolt.charge", "indevolt.discharge"}))
        ctx = dict(CTX, device_id=c.battery_device)
        assert resolve(p["normal"], ents, ctx) == [{"domain": "select", "service": "select_option",
                                                    "data": {"entity_id": "select.solidflex_2000_energiemodus", "option": "self_consumed_prioritized"}}]
        assert resolve(p["hold"], ents, ctx) == [{"domain": "button", "service": "press", "data": {"entity_id": "button.solidflex_2000_standby_modus_in"}}]
        assert resolve(p["charge"], ents, ctx) == [
            {"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.solidflex_2000_netopladen_toestaan"}},
            {"domain": "indevolt", "service": "charge", "data": {"device_id": "ind", "power": 1200, "target_soc": 80}}]
        assert resolve(p["export"], ents, ctx) == [
            {"domain": "indevolt", "service": "discharge", "data": {"device_id": "ind", "power": 1200, "target_soc": 10}}]
    finally:
        adapters.ALIASES = {}


def test_indevolt_gen1_without_grid_charging_switch_still_charges():
    ents = ["select.indevolt_energy_mode", "button.indevolt_enable_standby_mode"]
    assert guess_profile(ents, {"indevolt"}) == "indevolt"
    p = PROFILES["indevolt"]
    assert not missing(check({k: p[k] for k in ("normal", "hold", "charge")}, ents, p["optional"]))
    assert [c["domain"] for c in resolve(p["charge"], ents, CTX)] == ["indevolt"]
