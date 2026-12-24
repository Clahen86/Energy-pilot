"""#333: a Growatt TL-XH also refuses "max charge power from grid" (Modbus exception 0x01 on register 3311) - left out
from then on, and grid charging is still allowed."""

import asyncio

import test_growatt_refused_282 as t

POW = "number.growatt2_inverter_max_charge_power_from_grid"


class HA4(t.HA3):
    async def call_service(self, domain, service, data):
        if data.get("entity_id") in (t.STOP, POW):
            raise RuntimeError("growatt2: single-register write failed: write_register(3311, 10): Modbus Exception 0x01")
        self.sent.append(data.get("entity_id"))


def test_a_refused_charge_power_is_left_out(monkeypatch):
    async def nap(_s):
        return None
    monkeypatch.setattr("energy_pilot.control.asyncio.sleep", nap)
    monkeypatch.setattr(t, "HA3", HA4)
    c = t.ctl()
    ids = [x["data"].get("entity_id") for x in c.calls("battery", {"intent": "charge", "ctx": t.CTX})]
    assert POW in ids
    asyncio.run(c._send(c.calls("battery", {"intent": "charge", "ctx": t.CTX}), force=True))
    assert "select.growatt2_charger_switch" in c.ha.sent and "button.growatt2_time_1_update" in c.ha.sent
    assert r"number\..*max_charge_power_from_grid$" in c.ov.settings["refused_steps"]
    ids = [x["data"].get("entity_id") for x in c.calls("battery", {"intent": "charge", "ctx": t.CTX})]
    assert POW not in ids and t.STOP not in ids and "select.growatt2_charger_switch" in ids
