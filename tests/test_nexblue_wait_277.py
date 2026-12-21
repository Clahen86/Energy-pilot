"""#277: NexBlue's switch chosen by hand under Control has no charger profile - its integration still gets the long wait."""
from energy_pilot import selftest


def test_nexblue_both_integrations_are_slow():
    assert {"nexblue", "nexblue_hass"} <= selftest.SLOW_CHARGERS


def test_the_hand_chosen_switch_is_looked_up():
    import inspect

    src = inspect.getsource(selftest.SelfTest._car) if hasattr(selftest, "SelfTest") else inspect.getsource(selftest)
    assert "sw_plat in SLOW_CHARGERS" in src
