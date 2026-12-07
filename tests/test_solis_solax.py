"""Solis before FB00 on SolaX Modbus (#113): picked by itself, and its battery override is used."""
from energy_pilot import adapters

ENTS = ["button.solax_sync_rtc", "button.solax_update_charge_discharge_times", "button.solax_update_charge_discharge_times_2",
        "number.solax_backup_mode_soc", "number.solax_battery_control_override_charge_power",
        "number.solax_battery_control_override_discharge_power", "number.solax_timed_charge_start_hours",
        "number.solax_timed_charge_current", "select.solax_energy_storage_control_switch",
        "select.soliscostthishour_solax_battery_control_override", "sensor.solax_battery_soc"]
FB00 = ["select.solis_energy_storage_control_switch", "switch.solis_timed_charge_slot_1_enable",
        "switch.solis_timed_discharge_slot_1_enable", "number.solis_backup_mode_soc", "button.solis_update_charge_times",
        "button.solis_update_discharge_times", "number.solis_timed_charge_start_hours", "select.solis_battery_control_override",
        "number.solis_battery_control_override_charge_power"]


def test_picked_by_itself():
    assert adapters.guess_profile(ENTS, {"solax_modbus"}) == "solis_solax"


def test_fb00_keeps_its_own():
    assert adapters.guess_profile(FB00, {"solax_modbus"}) == "solis_solax_fb00"


def test_every_control_found():
    p = adapters.PROFILES["solis_solax"]
    for step in ("normal", "hold", "charge", "export"):
        for pat, _k, _v in p[step]:
            assert any(adapters.hit(pat, e) for e in ENTS), (step, pat)


def test_power_set_before_override_on():
    for step in ("charge", "export"):
        pats = [x[0] for x in adapters.PROFILES["solis_solax"][step]]
        assert pats.index(adapters._SOLIS_OVR) == len(pats) - 1
