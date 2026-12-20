"""#269/#271/#273: a Huawei battery behind an EMMA - only "charge to a level" and "stop" are sent. The inverter's own
working mode, limits and grid-charge settings written beside the EMMA left it stuck in a forcible charge."""

import asyncio

from energy_pilot import adapters
from energy_pilot.control import Controller

from test_huawei_device_225 import HA, REG
from test_powerwall_teslemetry import OV

EMMA = REG + [{"entity_id": "select.emma_ess_control_mode", "platform": "huawei_solar", "device_id": "emma"},
              {"entity_id": "switch.batteries_charge_from_grid", "platform": "huawei_solar", "device_id": "bat"},
              {"entity_id": "number.batteries_grid_charge_cutoff_soc", "platform": "huawei_solar", "device_id": "bat"}]


def ctl(mode="maximum_self_consumption", reg=EMMA):
    states = {e["entity_id"]: {"state": "1"} for e in reg}
    if any(e["entity_id"] == "select.emma_ess_control_mode" for e in reg):
        states["select.emma_ess_control_mode"] = {"state": mode}
    c = Controller(HA(states, reg), OV({"battery_soc": "sensor.batteries_state_of_capacity",
                                        "battery_power": "sensor.batteries_charge_discharge_power"},
                                       {"inverter_profile": "huawei_solar"}), None)
    asyncio.run(c.discover())
    return c


CTX = {"device_id": "bat", "target": 60, "power_w": 1000, "max_power_w": 5000, "max_charge_w": 5000}


def services(calls):
    return [(c["domain"], c["service"]) for c in calls]


def test_behind_an_emma_only_charge_and_stop():
    c = ctl()
    assert c.behind_emma() == "select.emma_ess_control_mode"
    assert services(c.calls("battery", {"intent": "charge", "ctx": CTX})) == [("huawei_solar", "forcible_charge_soc")]
    for intent in ("normal", "hold", "export"):
        assert services(c.calls("battery", {"intent": intent, "ctx": CTX})) == [("huawei_solar", "stop_forcible_charge")]
    assert "export" not in c.profile_steps()
    assert c._restore("battery", "charge") == []


def test_the_emmas_own_word_for_self_consumption():
    """#273: the integration's option is "maximum_self_consumption" - not the inverter's "maximise_…"."""
    assert ctl(mode="maximum_self_consumption").emma_mode_ok()
    assert ctl(mode="Maximum self consumption").emma_mode_ok()


def test_emma_in_another_mode_gets_no_charge():
    c = ctl(mode="time_of_use_luna2000")
    assert not c.emma_mode_ok()
    assert services(c.calls("battery", {"intent": "charge", "ctx": CTX})) == [("huawei_solar", "stop_forcible_charge")]


def test_without_an_emma_the_full_profile():
    c = ctl(reg=REG)
    assert c.behind_emma() is None and c.emma_mode_ok()
    calls = c.calls("battery", {"intent": "hold", "ctx": CTX})
    assert ("number", "set_value") in services(calls)
    assert adapters.PROFILES["huawei_solar"]["behind_emma"]["detect"]
