"""#286: Hanchu ESS (hanchuess) - staged writes confirmed last, User-defined with slot 1 from now."""
from datetime import datetime

from energy_pilot import adapters

SN = "hc_l1153e6260312"
ENTS = ([f"button.{SN}_confirm_write", f"button.{SN}_discard_changes", f"number.{SN}_charge_power_limit",
         f"number.{SN}_discharge_power_limit", f"number.{SN}_grid_to_battery_charge_maximum", f"number.{SN}_maximum_charge_soc",
         f"number.{SN}_minimum_discharge_soc", f"select.{SN}_work_mode", f"switch.{SN}_inverter_power"]
        + [f"time.{SN}_{k}_slot_{n}_{e}" for k in ("charge", "discharge") for n in (1, 2, 3) for e in ("start", "end")])
CTX = {"min_soc": 10, "soc_floor": 81, "target": 90, "power_w": 3000, **adapters.alpha_windows(datetime(2026, 12, 21, 15, 10))}


def _calls(intent):
    return adapters.resolve(adapters.PROFILES["hanchu"][intent], ENTS, CTX)


def test_found_for_hanchu():
    assert adapters.guess_profile(ENTS, {"hanchuess"}, "") == "hanchu"


def test_every_step_is_confirmed_last():
    for intent in ("normal", "hold", "charge", "export"):
        c = _calls(intent)
        assert c[-1]["service"] == "press" and c[-1]["data"]["entity_id"].endswith("confirm_write")
        assert c[-2]["service"] == "select_option"


def test_charge_uses_charge_slot_1_from_now_and_parks_the_rest():
    c = {x["data"]["entity_id"].replace(SN + "_", ""): x["data"] for x in _calls("charge")}
    assert c["time.charge_slot_1_start"]["time"] == "13:00:00" and c["time.charge_slot_1_end"]["time"] == "16:15:00"
    assert c["time.discharge_slot_1_start"]["time"] == c["time.discharge_slot_2_start"]["time"]
    assert c["number.grid_to_battery_charge_maximum"]["value"] == 90 and c["number.charge_power_limit"]["value"] == 3000
    assert "number.discharge_power_limit" not in c


def test_export_uses_discharge_slot_1_down_to_the_target():
    c = {x["data"]["entity_id"].replace(SN + "_", ""): x["data"] for x in _calls("export")}
    assert c["time.discharge_slot_1_start"]["time"] == "13:00:00"
    assert c["number.minimum_discharge_soc"]["value"] == 90 and c["number.discharge_power_limit"]["value"] == 3000
    assert "number.charge_power_limit" not in c


def test_hold_raises_the_lowest_level_to_now():
    c = {x["data"]["entity_id"].replace(SN + "_", ""): x["data"] for x in _calls("hold")}
    assert c["number.minimum_discharge_soc"]["value"] == 81


def test_sigenergy_starts_with_charging_as_minus():
    # #290: three homes found it by themselves
    assert adapters.PROFILES["sigen"]["battery_sign"] == -1
    assert "battery_sign" not in adapters.PROFILES["sigen_mqtt"]
