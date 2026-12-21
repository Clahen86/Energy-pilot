"""#282: a Growatt TL-XH (SolaX Modbus) refuses "charge stop SOC from grid" (Modbus exception 0x01 on register 3312) -
left out from then on, and the rest of the charge still goes. Its "Allow Grid Charge" is select.*_charger_switch."""

import asyncio

from energy_pilot import adapters
from energy_pilot.control import Controller

from test_growatt_vpp_266 import ENTS
from test_huawei_device_225 import HA
from test_powerwall_teslemetry import OV

REG = [{"entity_id": e, "platform": "solax_modbus", "device_id": "gw"} for e in ENTS] + [
    {"entity_id": "sensor.growatt2_battery_soc", "platform": "solax_modbus", "device_id": "gw"},
    {"entity_id": "sensor.growatt2_battery_combined_power", "platform": "solax_modbus", "device_id": "gw"}]
STOP = "number.growatt2_inverter_charge_stop_soc_from_grid"
CTX = {"target": 80, "power_kw": 4, "device_id": "gw"}


class OV2(OV):
    def save(self, changes, source=None):
        self.settings.update(changes)


class HA3(HA):
    def __init__(self, *a):
        super().__init__(*a)
        self.sent = []

    async def call_service(self, domain, service, data):
        if data.get("entity_id") == STOP:
            raise RuntimeError("growatt2: single-register write failed: write_register(3312, 80): Modbus Exception 0x01")
        self.sent.append(data.get("entity_id"))


def ctl():
    c = Controller(HA3({e["entity_id"]: {"state": "1"} for e in REG}, REG),
                   OV2({"battery_soc": "sensor.growatt2_battery_soc", "battery_power": "sensor.growatt2_battery_combined_power"},
                       {"inverter_profile": "solax_modbus_growatt_tou"}), None)
    asyncio.run(c.discover())
    return c


def test_charge_uses_the_charger_switch():
    c = ctl()
    ids = [x["data"].get("entity_id") for x in c.calls("battery", {"intent": "charge", "ctx": CTX})]
    assert "select.growatt2_charger_switch" in ids and STOP in ids


def test_a_refused_stop_soc_is_left_out_and_the_rest_still_goes(monkeypatch):
    async def nap(_s):
        return None
    monkeypatch.setattr("energy_pilot.control.asyncio.sleep", nap)
    c = ctl()
    calls = c.calls("battery", {"intent": "charge", "ctx": CTX})
    asyncio.run(c._send(calls, force=True))
    assert "select.growatt2_charger_switch" in c.ha.sent and "button.growatt2_time_1_update" in c.ha.sent
    assert c.ov.settings["refused_steps"] == [r"number\..*charge_stop_soc_from_grid$"]
    ids = [x["data"].get("entity_id") for x in c.calls("battery", {"intent": "charge", "ctx": CTX})]
    assert STOP not in ids and "select.growatt2_charger_switch" in ids


def test_only_a_control_the_profile_may_lose():
    c = ctl()
    assert c._may_refuse({"data": {"entity_id": "select.growatt2_charger_switch"}}) is None
    assert adapters.PROFILES["solax_modbus_growatt_tou"]["may_refuse"]
