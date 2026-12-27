"""#225: Huawei's battery numbers on the Inverter device - the forcible services want the Batteries device (where the
level and the "stop forcible charge" button are); sent to the Inverter they failed ("Could not retrieve ... device")."""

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
            return [{"id": "bat", "name": "Batteries"}, {"id": "inv", "name": "Inverter", "model": "SUN2000"}]
        return []


REG = [{"entity_id": "sensor.batteries_state_of_capacity", "platform": "huawei_solar", "device_id": "bat"},
       {"entity_id": "sensor.batteries_charge_discharge_power", "platform": "huawei_solar", "device_id": "bat"},
       {"entity_id": "button.batteries_stop_forcible_charge", "platform": "huawei_solar", "device_id": "bat"},
       {"entity_id": "select.batteries_working_mode", "platform": "huawei_solar", "device_id": "bat"},
       {"entity_id": "number.batteries_maximum_discharging_power", "platform": "huawei_solar", "device_id": "inv"},
       {"entity_id": "number.batteries_maximum_charging_power", "platform": "huawei_solar", "device_id": "inv"}]


def test_forcible_services_go_to_the_batteries_device():
    c = Controller(HA({e["entity_id"]: {"state": "1"} for e in REG}, REG),
                   OV({"battery_soc": "sensor.batteries_state_of_capacity",
                       "battery_power": "sensor.batteries_charge_discharge_power"}, {"inverter_profile": "huawei_solar"}), None)
    asyncio.run(c.discover())
    assert "number.batteries_maximum_discharging_power" in c.entities["battery"]
    assert c.battery_device == "bat"


def test_selected_batteries_device_wins_without_stop_button():
    reg = [e for e in REG if not e["entity_id"].startswith("button.")]

    class SplitHuawei(HA):
        async def command(self, msg):
            if msg["type"] == "config/device_registry/list":
                return [{"id": "bat", "model": "Batteries", "via_device_id": "inv"},
                        {"id": "inv", "model": "SUN2000"}]
            return await super().command(msg)

    c = Controller(SplitHuawei({e["entity_id"]: {"state": "1"} for e in reg}, reg),
                   OV({"battery_soc": "sensor.batteries_state_of_capacity"},
                      {"inverter_profile": "huawei_solar", "battery_control_device": "bat"}), None)
    asyncio.run(c.discover())
    assert c.battery_device == "bat"


def test_the_emma_picked_by_hand_still_sends_to_the_batteries_device():
    """#270: the EMMA chosen as the control device - Huawei refused "stop forcible charge" sent to it."""
    reg = REG + [{"entity_id": "select.emma_working_mode", "platform": "huawei_solar", "device_id": "emma"}]

    class HA2(HA):
        async def command(self, msg):
            if msg["type"] == "config/device_registry/list":
                return [{"id": "bat", "name": "Batteries", "via_device_id": "emma"}, {"id": "inv", "name": "Inverter", "via_device_id": "emma"},
                        {"id": "emma", "name": "EMMA"}]
            return await super().command(msg)

    c = Controller(HA2({e["entity_id"]: {"state": "1"} for e in reg}, reg),
                   OV({"battery_soc": "sensor.batteries_state_of_capacity",
                       "battery_power": "sensor.batteries_charge_discharge_power"},
                      {"inverter_profile": "huawei_solar", "battery_control_device": "emma"}), None)
    asyncio.run(c.discover())
    assert c.battery_device == "bat"
