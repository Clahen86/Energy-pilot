"""#212: Sigen, Predbat steering too - the self-test's "sell from the battery" was set back, shown as a plain failure."""
from energy_pilot.control import predbat_steers


def test_predbat_steers_unless_monitor():
    assert predbat_steers({"select.predbat_mode": {"state": "Control charge & discharge"}})
    assert not predbat_steers({"select.predbat_mode": {"state": "Monitor"}})
    assert not predbat_steers({"select.predbat_mode": {"state": "unavailable"}})
    assert not predbat_steers({})
