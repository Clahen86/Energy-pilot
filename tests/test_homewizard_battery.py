"""HomeWizard Plug-In Battery through HA's homewizard integration: the one battery-group select steers it."""
from energy_pilot import adapters

ENTS = ["select.p1_meter_battery_group_charging_strategy", "button.p1_meter_identify",
        "number.p1_meter_status_light_brightness", "switch.p1_meter_cloud_connection"]
OPTS = ["standby", "to_full", "zero", "zero_charge_only", "zero_discharge_only", "predictive"]


def test_homewizard_picked_by_platform():
    assert adapters.guess_profile(ENTS, {"homewizard"}) == "homewizard"
    assert adapters.guess_profile(ENTS[1:], {"homewizard"}) != "homewizard"  # a meter without batteries


def test_homewizard_modes():
    p = adapters.PROFILES["homewizard"]
    want = {"normal": "zero", "hold": "zero_charge_only", "charge": "to_full"}
    for intent, opt in want.items():
        calls = adapters.resolve(p[intent], ENTS, {})
        assert calls[0]["data"]["entity_id"] == ENTS[0]
        assert adapters.pick_option(calls[0]["data"]["option"][3:], OPTS) == opt
    assert adapters.pick_option(p["hold"][0][2][3:], ["standby", "to_full", "zero"]) == "standby"  # older firmware


def test_homewizard_translated_name():
    assert adapters.hit(adapters.PROFILES["homewizard"]["normal"][0][0], "select.p1_meter_laadstrategie_batterijgroep")
