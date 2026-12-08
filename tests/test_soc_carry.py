"""#128: a Zoe whose level stands still while charging - the charged kWh are added on, so it stops at its target."""
from energy_pilot.evsoc import SocCarry


def test_level_standing_still_is_carried_by_the_kwh():
    c = SocCarry()
    assert c.soc("sensor.zoe", 54, 0.0, 52) == 54
    assert c.soc("sensor.zoe", 54, 5.0, 52) == 62.7  # 5 kWh x 0.9 / 52 kWh
    assert c.soc("sensor.zoe", 54, 9.3, 52) >= 70


def test_a_new_level_from_the_car_starts_again():
    c = SocCarry()
    c.soc("sensor.zoe", 54, 0.0, 52)
    c.soc("sensor.zoe", 54, 5.0, 52)
    assert c.soc("sensor.zoe", 61, 5.0, 52) == 61  # the car's own number wins
    assert c.soc("sensor.zoe", 61, 6.0, 52) == 62.7


def test_unplugged_or_unknown_is_left_alone():
    c = SocCarry()
    c.soc("sensor.zoe", 54, 0.0, 52)
    assert c.soc("sensor.zoe", 54, None, 52) == 54
    assert c.soc("sensor.zoe", 54, 5.0, 52) == 54  # after the unplug: a fresh start
    assert c.soc("sensor.zoe", None, 5.0, 52) is None


def test_a_new_session_restarts():
    c = SocCarry()
    c.soc("sensor.zoe", 54, 10.0, 52)
    assert c.soc("sensor.zoe", 54, 0.2, 52) == 54
