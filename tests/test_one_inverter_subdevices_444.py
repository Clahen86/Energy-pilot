"""#444: Growatt Modbus splits one WIT into "Growatt", "Growatt Battery" and "Growatt Grid" (sub-devices via_device
the inverter, one config entry). Styring asked which of the three to steer - they are one inverter. Only real separate
inverters are asked about; set_battery_mode gets the inverter's main device."""

import asyncio

from energy_pilot import batteries as B
from energy_pilot import control as C


def devs():
    return {
        "inv": {"id": "inv", "name": "Growatt", "config_entries": ["e1"], "serial_number": "SN-A1", "via_device_id": None},
        "bat": {"id": "bat", "name": "Growatt Battery", "config_entries": ["e1"], "via_device_id": "inv"},
        "grid": {"id": "grid", "name": "Growatt Grid", "config_entries": ["e1"], "via_device_id": "inv"},
    }


def test_subdevices_are_one_inverter():
    d = devs()
    assert set(B.inverters(d, ["inv", "bat", "grid"]).values()) == {"inv"}
    assert B.inverter_of(d, "bat") == "inv"


def test_new_core_single_config_entry_field():
    d = devs()
    for x in d.values():
        x["config_entry_id"] = x.pop("config_entries")[0]
    assert set(B.inverters(d, list(d)).values()) == {"inv"}


def test_same_entry_without_via_device_but_one_serial():
    d = devs()
    for k in ("bat", "grid"):
        d[k]["via_device_id"] = None
    assert set(B.inverters(d, list(d)).values()) == {"inv"}


def test_real_inverters_stay_apart():
    d = {  # a cascade: the second inverter hangs under the first, with its own serial
        "m": {"name": "Inverter 1", "config_entries": ["e1"], "serial_number": "S1"},
        "s": {"name": "Inverter 2", "config_entries": ["e1"], "serial_number": "S2", "via_device_id": "m"},
        "x": {"name": "Other brand", "config_entries": ["e9"]},
        "y": {"name": "Modbus slave 1", "config_entries": ["e5"]},
        "z": {"name": "Modbus slave 2", "config_entries": ["e5"]},
        "c1": {"name": "Cloud A", "config_entries": ["e7"], "serial_number": "A"},
        "c2": {"name": "Cloud B", "config_entries": ["e7"], "serial_number": "B"},
    }
    k = B.inverters(d, list(d))
    assert len(set(k.values())) == len(d)
    d["s"]["config_entries"] = ["e2"]  # another entry above it: not the same inverter either
    d["s"].pop("serial_number")
    assert B.inverter_of(d, "s") == "s"


class FakeHA:
    def __init__(self, entities, devices):
        self.entities, self.devices = entities, devices
        self.states = {e["entity_id"]: {"state": "1"} for e in entities}
        self.config = {}

    async def command(self, msg, timeout=60):
        t = msg["type"]
        if t == "config/entity_registry/list":
            return self.entities
        if t == "config/device_registry/list":
            return list(self.devices.values())
        if t == "get_services":
            return {"growatt_modbus": {"set_battery_mode": {"fields": {"device_id": {}, "mode": {}}}}}
        return []


def growatt_ctl(pick=None):
    d = {k: dict(v, id=k) for k, v in devs().items()}
    ents = [{"entity_id": "sensor.growatt_battery_soc", "device_id": "bat", "platform": "growatt_modbus"}]
    ents += [{"entity_id": f"number.growatt_battery_c{i}", "device_id": "bat", "platform": "growatt_modbus"} for i in range(20)]
    ents += [{"entity_id": f"switch.growatt_grid_s{i}", "device_id": "grid", "platform": "growatt_modbus"} for i in range(2)]
    ents += [{"entity_id": "select.growatt_mode_vpp", "device_id": "inv", "platform": "growatt_modbus"}]
    ents += [{"entity_id": f"number.growatt_x{i}", "device_id": "inv", "platform": "growatt_modbus"} for i in range(17)]
    ha = FakeHA(ents, d)
    c = C.Controller(ha, None, None)
    settings = {"battery_control_device": pick} if pick else {}
    roles = {"battery_soc": "sensor.growatt_battery_soc"}
    c.ov = type("O", (), {"settings": settings, "role": lambda self, r: roles.get(r), "save": lambda self, x: settings.update(x),
                          "flow": lambda self: {}})()
    return c


def test_growatt_wit_is_not_asked_about_and_gets_the_inverter_device():
    c = growatt_ctl()
    asyncio.run(c.discover())
    assert c.control_devices == []  # one inverter: nothing to choose
    assert len(c.entities["battery"]) == 40  # all of its controls, from all three sub-devices
    assert c.battery_device == "bat"  # its own sensors are still found on the battery's device
    assert c.service_device == "inv"  # set_battery_mode goes to the inverter


def test_old_pick_of_a_subdevice_narrows_nothing():
    c = growatt_ctl(pick="grid")
    asyncio.run(c.discover())
    assert c.control_devices == [] and len(c.entities["battery"]) == 40
