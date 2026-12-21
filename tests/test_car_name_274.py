"""#274: the first car's card is named after the device its level comes from, when no car is picked."""
from types import SimpleNamespace

from energy_pilot.overview import Overview


def test_device_name_of_the_level():
    ov = Overview.__new__(Overview)
    ov.controller = SimpleNamespace(_ent_reg={"sensor.polestar_soc": {"device_id": "d1"}},
                                    _devices={"d1": {"name": "Polestar 4 SUV", "name_by_user": "Polestar 4"}})
    assert ov._device_name("sensor.polestar_soc") == "Polestar 4"
    assert ov._device_name(None) == ""
    assert ov._device_name("sensor.other") == ""
