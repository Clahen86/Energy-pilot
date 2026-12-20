"""Sigenergy's AC and DC chargers (sigen): start/stop buttons, whatever the device is called."""
from energy_pilot import adapters


def test_dc_charger_buttons():
    ents = ["button.garage_dc_charger_start", "button.garage_dc_charger_stop"]
    assert [c["data"]["entity_id"] for c in adapters.charger_calls("charge", ents, "sigen", 16)] == ["button.garage_dc_charger_start"]
    assert [c["data"]["entity_id"] for c in adapters.charger_calls("stop", ents, "sigen", 0)] == ["button.garage_dc_charger_stop"]


def test_ac_charger_any_name():
    ents = ["button.tk_ac_charger_start", "button.tk_ac_charger_stop"]
    assert [c["data"]["entity_id"] for c in adapters.charger_calls("charge", ents, "sigen", 16)] == ["button.tk_ac_charger_start"]
    ents = ["button.sigen_ac_charger_start", "button.sigen_ac_charger_stop"]
    assert [c["data"]["entity_id"] for c in adapters.charger_calls("stop", ents, "sigen", 0)] == ["button.sigen_ac_charger_stop"]


def test_dc_charger_power_can_be_the_cars():
    from energy_pilot.detect import fits_role

    a = {"unit_of_measurement": "kW", "device_class": "power"}
    assert fits_role("ev_power", "sensor.sigen_inverter_dc_charger_output_power", a, "sigen")
    assert not fits_role("ev_power", "sensor.sigen_inverter_pv_power", a, "sigen")
