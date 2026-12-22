"""Zendure RestAPI (#312): its own profile, and a battery in a cluster steered through the cluster's select."""

from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot.control import Controller

BAT = ["select.garage_zendure_operation_mode", "number.garage_zendure_manual_power", "number.garage_zendure_max_charge_power",
       "switch.garage_zendure_take_part"]
CTX = {"power_w": 1200, "soc": 40, "min_soc": 10, "target": 90}
MODES = ["standby", "manual", "smart_matching", "smart_discharge_only", "smart_charge_only", "quick_charge", "quick_discharge"]


def _ctl(states):
    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(states=states)
    return c


def _calls(intent):
    return adapters.resolve(adapters.PROFILES["zendure_restapi"][intent], BAT, CTX)


def test_found_by_its_integration():
    assert adapters.guess_profile(BAT, {"zendure_restapi"}) == "zendure_restapi"
    assert adapters.guess_profile(["select.boiler_operation_mode"], {"econet"}) != "zendure_restapi"


def test_one_battery_manual_power():
    c = _ctl({"select.garage_zendure_operation_mode": {"state": "smart_matching", "attributes": {"options": MODES}},
              "number.garage_zendure_manual_power": {"state": "0", "attributes": {"min": -5000, "max": 5000}}})
    charge = c._clamp(_calls("charge"))
    assert [x["data"] for x in charge] == [{"entity_id": "number.garage_zendure_manual_power", "value": 1200},
                                           {"entity_id": "select.garage_zendure_operation_mode", "option": "manual"}]
    assert c._clamp(_calls("export"))[0]["data"]["value"] == -1200  # minus discharges
    assert c._clamp(_calls("hold"))[0]["data"]["option"] == "standby"
    assert c._clamp(_calls("normal"))[0]["data"]["option"] == "smart_matching"


def test_in_a_cluster_the_cluster_select():
    cluster = ["standby", "smart_matching", "smart_discharge_only", "smart_charge_only", "quick_charge", "quick_discharge"]
    c = _ctl({"select.garage_zendure_operation_mode": {"state": "coordinated", "attributes": {"options": ["coordinated"]}},
              "select.home_battery_cluster_operation_mode": {"state": "smart_matching", "attributes": {"options": cluster}},
              "select.virtual_cluster_operation_mode": {"state": "follow_source", "attributes": {"options": cluster + ["follow_source"]}},
              "number.garage_zendure_manual_power": {"state": "0", "attributes": {"min": -5000, "max": 5000}}})
    pick = lambda intent: [(x["data"]["entity_id"], x["data"].get("option")) for x in c._clamp(_calls(intent))]
    assert pick("charge") == [("select.home_battery_cluster_operation_mode", "quick_charge")]
    assert pick("export") == [("select.home_battery_cluster_operation_mode", "quick_discharge")]
    assert pick("hold") == [("select.home_battery_cluster_operation_mode", "standby")]
    assert pick("normal") == [("select.home_battery_cluster_operation_mode", "smart_matching")]


def test_two_batteries_in_one_cluster_steered_once():
    cluster = ["standby", "smart_matching", "smart_discharge_only", "smart_charge_only", "quick_charge", "quick_discharge"]
    c = _ctl({"select.garage_zendure_operation_mode": {"state": "coordinated", "attributes": {"options": ["coordinated"]}},
              "select.home_battery_cluster_operation_mode": {"state": "smart_matching", "attributes": {"options": cluster}}})
    c._pool = lambda part="battery": BAT
    assert c._zendure_shared() and c._zendure_group("select.home_battery_cluster_operation_mode")
    assert not c._zendure_group("select.garage_zendure_operation_mode")
    # the member's own "coordinated" handed back: nothing to send
    back = [{"domain": "select", "service": "select_option", "data": {"entity_id": "select.garage_zendure_operation_mode", "option": "coordinated"}}]
    assert c._zendure_cluster(back) == []
