"""Report 397: a Hypervolt that didn't start while Octopus Intelligent's smart charge ran it - said as that."""
from energy_pilot.selftest import _supplier_runs_car


def test_octopus_smart_charge_on_is_the_reason():
    on = {"switch.octopus_energy_00000000_intelligent_smart_charge": {"state": "on"}}
    assert _supplier_runs_car(on)
    assert not _supplier_runs_car({"switch.octopus_energy_00000000_intelligent_smart_charge": {"state": "off"}})
    assert not _supplier_runs_car({"switch.something_else": {"state": "on"}})
