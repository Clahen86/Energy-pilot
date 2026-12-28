"""#402: a NexBlue on Modbus has start and stop buttons but no switch - Settings said "none found", so the owner built a
helper switch. The buttons are what steers it: they are named in Settings."""
from energy_pilot import adapters

ENTS = ["number.nexblue_nb1620b_current_limit", "select.nexblue_nb1620b_phase_mode",
        "button.nexblue_nb1620b_start_charging", "button.nexblue_nb1620b_stop_charging"]


def test_buttons_found_and_pressed():
    assert adapters.charger_buttons(ENTS) == ("button.nexblue_nb1620b_start_charging", "button.nexblue_nb1620b_stop_charging")
    assert adapters.charger_switch(ENTS) is None
