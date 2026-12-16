"""#189: Sigenergy's control mode is unavailable until Remote EMS is on - the writes after the switch wait for it."""
import asyncio

from energy_pilot import control as C


class HA:
    def __init__(self):
        self.states = {"switch.sigen_plant_remote_ems_controlled_by_home_assistant": {"state": "off"},
                       "select.sigen_plant_remote_ems_control_mode": {"state": "unavailable"}}
        self.sent, self.polls = [], 0

    async def call_service(self, domain, service, data):
        e = data["entity_id"]
        if self.states.get(e, {}).get("state") == "unavailable":
            raise RuntimeError("unavailable")
        self.sent.append(e)
        self.states[e] = {"state": "on" if service == "turn_on" else str(data.get("option"))}


def test_the_mode_waits_for_remote_ems(monkeypatch):
    ha = HA()

    async def sleep(_s):
        ha.polls += 1
        if ha.polls >= 3:  # the integration's next poll shows the control
            ha.states["select.sigen_plant_remote_ems_control_mode"] = {"state": "Maximum Self Consumption"}
    monkeypatch.setattr(C.asyncio, "sleep", sleep)
    c = C.Controller.__new__(C.Controller)
    c.ha = ha
    c.ov = type("O", (), {"settings": {}})()
    calls = [{"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.sigen_plant_remote_ems_controlled_by_home_assistant"}},
             {"domain": "select", "service": "select_option",
              "data": {"entity_id": "select.sigen_plant_remote_ems_control_mode", "option": "Command Charging (Grid First)"}}]
    asyncio.run(c._wait_unlocked(calls[1:]))  # nothing on yet: still unavailable, it waits until the poll shows it
    assert ha.states["select.sigen_plant_remote_ems_control_mode"]["state"] != "unavailable"
