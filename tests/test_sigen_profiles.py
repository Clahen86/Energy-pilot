"""Sigenergy: the local Modbus integration and sigenergy2mqtt are told apart; the right Remote EMS switch is used."""
import re

from energy_pilot import adapters

TYPQXQ = ["switch.sigen_plant_remote_ems_controlled_by_home_assistant", "switch.sigen_plant_remote_ems_power_limit_global_enable",
          "select.sigen_plant_remote_ems_control_mode", "number.sigen_plant_ess_maximum_charging_power_limit",
          "number.sigen_plant_ess_maximum_discharging_power_limit"]
MQTT = ["switch.sigen_0_plant_remote_ems", "select.sigen_0_plant_remote_ems_control_mode",
        "number.sigen_0_plant_max_charging_limit", "number.sigen_0_plant_max_discharging_limit"]


def test_local_modbus_is_sigen():
    assert adapters.guess_profile(TYPQXQ, {"sigen"}) == "sigen"


def test_mqtt_is_its_own_profile():
    assert adapters.guess_profile(MQTT, {"mqtt"}) == "sigen_mqtt"


def test_remote_ems_switch_not_the_global_limit():
    pat = adapters._SIG_EMS
    assert re.search(pat, "switch.sigen_plant_remote_ems_controlled_by_home_assistant")
    assert re.search(pat, "switch.sigen_plant_remote_ems_enable")
    assert not re.search(pat, "switch.sigen_plant_remote_ems_power_limit_global_enable")


def test_mqtt_mode_before_its_limit():
    for step in ("hold", "charge", "export"):
        kinds = [k for _p, k, _v in adapters.PROFILES["sigen_mqtt"][step]]
        assert kinds.index("select") < kinds.index("number")
