"""#287: SolPlanet's Schedule Output Power is the inverter's whole output - the house is added to the sale."""
from energy_pilot import adapters
from energy_pilot.control import out_w


def test_out_w_adds_the_house_and_rounds_up():
    assert out_w(794, 1000) == 2000
    assert out_w(0, 1000) == 1000
    assert out_w(None, 1000) == 1000


def test_out_w_never_over_the_battery():
    assert out_w(3000, 4000, 5000) == 5000


def test_solplanet_export_sets_the_whole_output():
    steps = adapters.PROFILES["solplanet"]["export"]
    assert any("schedule_output_power" in str(s[0]) and s[2] == "{out_w}" for s in steps)
