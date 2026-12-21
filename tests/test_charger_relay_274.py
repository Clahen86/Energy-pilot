"""#274: a go-e behind a contactor driven by a Shelly - the relay on first, the go-e (online ~10 s after) set and
started; stopped while it is there, then the relay off. A go-e already without power: only the relay off."""

import asyncio

from energy_pilot.control import Controller

from test_huawei_device_225 import HA
from test_powerwall_teslemetry import OV

REG = [{"entity_id": "sensor.goe_318993_nrg", "platform": "goecharger_mqtt", "device_id": "goe"},
       {"entity_id": "sensor.goe_318993_car", "platform": "goecharger_mqtt", "device_id": "goe"},
       {"entity_id": "number.goe_318993_amp", "platform": "goecharger_mqtt", "device_id": "goe"},
       {"entity_id": "select.goe_318993_frc", "platform": "goecharger_mqtt", "device_id": "goe"},
       {"entity_id": "switch.garage_garage_billader_polestar", "platform": "shelly", "device_id": "shelly"}]
RELAY = "switch.garage_garage_billader_polestar"


class HA2(HA):
    def __init__(self, *a):
        super().__init__(*a)
        self.sent = []

    async def call_service(self, domain, service, data):
        self.sent.append((service, data.get("entity_id")))
        if data.get("entity_id") == RELAY:
            on = service == "turn_on"
            self.states[RELAY] = {"state": "on" if on else "off"}
            for e in ("number.goe_318993_amp", "select.goe_318993_frc"):
                self.states[e] = {"state": "6" if on else "unavailable"}


def ctl(goe="unavailable", relay="off"):
    states = {e["entity_id"]: {"state": goe} for e in REG}
    states[RELAY] = {"state": relay}
    c = Controller(HA2(states, REG), OV({"ev_power": "sensor.goe_318993_nrg", "ev_plug": "sensor.goe_318993_car"},
                                        {"ev_relay": RELAY}), None)
    asyncio.run(c.discover())
    return c


def ids(calls):
    return [(c["service"], c["data"].get("entity_id")) for c in calls]


def test_relay_first_then_the_charger():
    c = ctl()
    assert c.relays == {"car": RELAY}
    got = ids(c.calls("car", {"intent": "charge", "ctx": {"current": 6}}))
    assert got[0] == ("turn_on", RELAY)
    assert ("set_value", "number.goe_318993_amp") in got and ("select_option", "select.goe_318993_frc") in got


def test_stop_without_power_is_only_the_relay():
    c = ctl()
    assert ids(c.calls("car", {"intent": "stop", "ctx": {"current": 6}})) == [("turn_off", RELAY)]


def test_stop_while_there_then_the_relay():
    c = ctl(goe="6", relay="on")
    got = ids(c.calls("car", {"intent": "stop", "ctx": {"current": 6}}))
    assert got[-1] == ("turn_off", RELAY) and ("select_option", "select.goe_318993_frc") in got[:-1]


def test_send_waits_for_the_charger_after_power(monkeypatch):
    naps = []

    async def nap(s):
        naps.append(s)
    monkeypatch.setattr("energy_pilot.control.asyncio.sleep", nap)
    c = ctl()
    asyncio.run(c._send(c.calls("car", {"intent": "charge", "ctx": {"current": 6}}), force=True))
    assert c.ha.sent[0] == ("turn_on", RELAY) and c.RELAY_BOOT_S in naps
    assert ("set_value", "number.goe_318993_amp") in c.ha.sent


def test_no_relay_nothing_changes():
    c = ctl()
    c.ov.settings["ev_relay"] = None
    asyncio.run(c.discover())
    assert RELAY not in [x[1] for x in ids(c.calls("car", {"intent": "charge", "ctx": {"current": 6}}))]
