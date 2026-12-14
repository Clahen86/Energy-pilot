"""#207: Solinteg keeps its power target in 100 W steps - -2.88 kW read back as -2.9 was taken for another system."""
from energy_pilot.adapters import PROFILES, fill


def test_power_target_in_tenths_of_a_kilowatt():
    assert fill("-{power_kw1}", {"power_kw": 2.88}) == -2.9
    assert fill("{power_kw1}", {"power_kw": 3.15}) == 3.1 or fill("{power_kw1}", {"power_kw": 3.15}) == 3.2
    assert fill("{power_kw1}", {"power_kw": 3.18}) == 3.2


def test_solinteg_profile_uses_it():
    p = PROFILES["solinteg_solax"]
    assert p["charge"][1][2] == "-{power_kw1}" and p["export"][1][2] == "{power_kw1}"
