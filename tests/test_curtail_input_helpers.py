"""#416: mkaiser's older Sungrow package keeps the export limit as input_number/input_select helpers - found and set."""

import asyncio
from types import SimpleNamespace

from energy_pilot.control import YAML_CONTROLS
from energy_pilot.curtail import Curtail, candidates


class HA:
    def __init__(self):
        self.states = {"input_number.set_sg_export_power_limit": {"state": "10000", "attributes": {"unit_of_measurement": "W"}},
                       "input_select.set_sg_export_power_limit_mode": {"state": "Disabled", "attributes": {"options": ["Enabled", "Disabled"]}}}
        self.calls = []

    async def call_service(self, dom, svc, data):
        self.calls.append((dom, svc, data))
        self.states[data["entity_id"]]["state"] = str(data.get("value", data.get("option")))


def test_helpers_are_found():
    found = [x["entity_id"] for x in candidates(HA().states)]
    assert found == ["input_number.set_sg_export_power_limit", "input_select.set_sg_export_power_limit_mode"]
    assert YAML_CONTROLS.match("input_number.set_sg_export_power_limit")
    assert YAML_CONTROLS.match("input_select.set_sg_export_power_limit_mode")


def test_helpers_are_set_with_their_own_services():
    ha = HA()
    c = Curtail(ha, SimpleNamespace(), SimpleNamespace())
    assert asyncio.run(c._set("input_number.set_sg_export_power_limit", "0"))
    assert asyncio.run(c._set("input_select.set_sg_export_power_limit_mode", "Enabled"))
    assert [(d, s) for d, s, _ in ha.calls] == [("input_number", "set_value"), ("input_select", "select_option")]
    assert ha.states["input_number.set_sg_export_power_limit"]["state"] == "0"
