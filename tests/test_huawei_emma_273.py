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
        states["select.emma_ess_control_mode"] = {"state": mode, "attributes": {"options": [
            "fully_fed_to_grid", "maximum_self_consumption", "third_party_dispatch", "time_of_use"]}}
    c = Controller(HA(states, reg), OV({"battery_soc": "sensor.batteries_state_of_capacity",
                                        "battery_power": "sensor.batteries_charge_discharge_power"},
                                       {"inverter_profile": "huawei_solar"}), None)
    asyncio.run(c.discover())
    return c


CTX = {"device_id": "bat", "target": 60, "power_w": 1000, "max_power_w": 5000, "max_charge_w": 5000, "emma_min": 20, "emma_device": "emma"}


def services(calls):
    return [(c["domain"], c["service"]) for c in calls]


def test_behind_an_emma_by_its_tou_plan():
    """#278: the EMMA's own TOU - charge over the plan's block, hold with no period now, normal back to self-consumption."""
    c = ctl()
    assert c.behind_emma() == "select.emma_ess_control_mode"
    ctx = {**CTX, "lease_from": "01:45", "lease_to": "05:30"}
    charge = c.calls("battery", {"intent": "charge", "ctx": ctx})
    assert services(charge)[0] == ("huawei_solar", "set_tou_periods")
    assert charge[0]["data"]["device_id"] == "emma" and charge[0]["data"]["periods"].startswith("01:45-05:30/")
    assert charge[0]["data"]["periods"].endswith("/+") and len(charge[0]["data"]["periods"].split("/")[1]) == 1  # today only
    hold = c.calls("battery", {"intent": "hold", "ctx": ctx})
    assert hold[0]["data"]["periods"].startswith("00:00-00:01/")
    normal = c.calls("battery", {"intent": "normal", "ctx": ctx})
    # (#278 again: its charge period cleared first - one left behind ran each week once the EMMA was back on TOU)
    assert services(normal) == [("huawei_solar", "set_tou_periods"), ("select", "select_option")]
    assert normal[0]["data"]["periods"].startswith("00:00-00:01/") and normal[-1]["data"]["option"] == "maximum_self_consumption"
    assert charge[-1]["data"]["option"] == "time_of_use"
    assert "export" not in c.profile_steps()
    assert c._restore("battery", "charge") == []


def test_tou_refused_goes_to_a_timed_charge():
    c = ctl()
    c.ov.settings["emma_force"] = True
    charge = c.calls("battery", {"intent": "charge", "ctx": CTX})
    assert services(charge) == [("huawei_solar", "forcible_charge")]
    assert charge[0]["data"] == {"device_id": "bat", "duration": 20, "power": 1000}
    assert c._prof("battery")["reassert_s"] == 600


def test_the_emmas_own_word_for_self_consumption():
    """#273: the integration's option is "maximum_self_consumption" - not the inverter's "maximise_…"."""
    assert ctl(mode="maximum_self_consumption").emma_mode_ok()
    assert ctl(mode="Maximum self consumption").emma_mode_ok()


def test_emma_in_another_mode_charges_by_tou_anyway():
    c = ctl(mode="time_of_use_luna2000")
    assert c.emma_mode_ok()  # by TOU Energy Pilot sets the mode itself
    c.ov.settings["emma_force"] = True
    assert not c.emma_mode_ok()


def test_without_an_emma_the_full_profile():
    c = ctl(reg=REG)
    assert c.behind_emma() is None and c.emma_mode_ok()
    calls = c.calls("battery", {"intent": "hold", "ctx": CTX})
    assert ("number", "set_value") in services(calls)
    assert adapters.PROFILES["huawei_solar"]["behind_emma"]["detect"]


def test_the_self_test_never_tries_other_emma_modes():
    """#278: a failed step tried the EMMA's "third_party_dispatch" - the battery was cut off."""
    from energy_pilot.selftest import UNSAFE, SelfTest

    assert UNSAFE.search("third_party_dispatch") and UNSAFE.search("fully_fed_to_grid")
    t = SelfTest.__new__(SelfTest)
    t.ctl = ctl()
    calls = [{"domain": "select", "service": "select_option", "data": {"entity_id": "select.emma_ess_control_mode", "option": "time_of_use"}}]
    assert t._alternatives(calls, "hold") == []


def test_a_stored_fix_to_fully_fed_is_never_used():
    """#280: the self-test "fixed" normal into "fully_fed_to_grid" and stored it - never used to steer."""
    from energy_pilot.control import safe_shared_fix

    assert not safe_shared_fix("normal", "maximum_self_consumption", "fully_fed_to_grid")
    assert not safe_shared_fix("hold", "time_of_use", "third_party_dispatch")


def test_the_self_test_never_puts_the_emma_back_on_tou(tmp_path):
    """#278: the owner's EMMA on TOU before the test - put back on TOU it ran the test's charge period (its own periods
    written over), charging from the grid through restarts. Left on self-consumption, and the owner told."""
    from energy_pilot.selftest import SelfTest

    t = SelfTest.__new__(SelfTest)
    sent = []
    class Ov:
        settings = {"selftest": {"saved": {"select.emma_ess_control_mode": "time_of_use", "number.batteries_grid_charge_cutoff_soc": "95"}}}

        def save(self, d):
            self.settings.update(d)

    t.ov = Ov()

    async def put_back(calls):
        sent.extend(calls)
        return "ok"

    t._put_back = put_back
    t.ctl = type("C", (), {"_matches": lambda self, c: True, "ha": type("H", (), {"states": {}})()})()
    t._followed = lambda: set()
    asyncio.run(t._restore())
    assert [c["data"]["entity_id"] for c in sent] == ["number.batteries_grid_charge_cutoff_soc"]  # not the EMMA's mode
    assert t.state["restored"]["emma_tou"] is True
