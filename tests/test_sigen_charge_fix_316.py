from energy_pilot.control import safe_shared_fix


def test_forced_charge_not_fixed_into_self_consumption():
    # #316: "passed" only because the sun charged the battery - never grid charged again
    assert not safe_shared_fix("charge", "Command Charging (Consume power from the grid first)", "Maximum Self-consumption (Default)")
    assert safe_shared_fix("charge", "Command Charging (Consume power from the grid first)", "Command Charging (Consume power from the PV first)")


def test_forced_sale_not_fixed_into_plain_mode():
    assert not safe_shared_fix("export", "Command Discharging (Output power from the battery first)", "Maximum Self-consumption (Default)")
    assert safe_shared_fix("export", "Command Discharging (Output power from the battery first)", "Command Discharging (Output power from PV first)")
