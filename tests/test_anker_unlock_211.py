"""#211: Anker's official integration shows its direction and power setpoint only in "third party control" - until
the new mode is read back they are unavailable, and Home Assistant drops a write to them. The charge did nothing in
the self-test. Now the writes after the mode wait for the controls to appear."""
import asyncio

from energy_pilot import control as C

MODE = "select.anker_solix_solarbank_4_e5000_pro_667_operating_mode_device_runs_by_command_in_third_party_controlled"
FLOW = "select.anker_solix_solarbank_4_e5000_pro_667_grid_flow"
POWER = "number.anker_solix_solarbank_4_e5000_pro_667_power_control"


class HA:
    def __init__(self):
        self.states = {MODE: {"state": "self_consumption"}, FLOW: {"state": "unavailable"}, POWER: {"state": "unavailable"}}
        self.sent, self.polls = [], 0

    async def call_service(self, domain, service, data):
        e = data["entity_id"]
        if self.states.get(e, {}).get("state") == "unavailable":
            return  # Home Assistant skips an unavailable entity without a word
        self.sent.append(e)
        self.states[e] = {"state": str(data.get("option", data.get("value")))}


def _ctl(monkeypatch):
    ha = HA()

    async def sleep(_s):
        ha.polls += 1
        if ha.states[MODE]["state"] == "third_party_control" and ha.polls >= 3:  # the next poll shows the controls
            ha.states[FLOW] = {"state": "discharge"}
            ha.states[POWER] = {"state": "0"}
    monkeypatch.setattr(C.asyncio, "sleep", sleep)
    c = C.Controller.__new__(C.Controller)
    c.ha = ha
    c.ov = type("O", (), {"settings": {}})()
    return c, ha


CALLS = [{"domain": "select", "service": "select_option", "data": {"entity_id": MODE, "option": "third_party_control"}},
         {"domain": "select", "service": "select_option", "data": {"entity_id": FLOW, "option": "charge"}},
         {"domain": "number", "service": "set_value", "data": {"entity_id": POWER, "value": 1500}}]


def test_the_mode_select_is_known():
    assert C.UNLOCK_SELECT.search(MODE) and C.UNLOCK_SELECT.search("select.anker_solix_e5000_operating_mode")
    assert not C.UNLOCK_SELECT.search("select.sofar_storage_control_mode")


def test_waits_for_the_controls_after_the_mode(monkeypatch):
    c, ha = _ctl(monkeypatch)
    ha.states[MODE] = {"state": "third_party_control"}
    asyncio.run(c._wait_unlocked(CALLS[1:]))
    assert ha.states[FLOW]["state"] != "unavailable" and ha.states[POWER]["state"] != "unavailable"


def test_wait_back_does_not_wait_for_what_the_mode_brings(monkeypatch):
    c, ha = _ctl(monkeypatch)
    asyncio.run(c.wait_back(CALLS))
    assert ha.polls == 0  # the direction and power come with the mode: no minute's wait before the step
