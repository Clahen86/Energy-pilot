"""#321: an Emaldo box (no plug sensor of its own) with a Tesla and an Opel. The charger's "plugged in" was found as
the Tesla's own cable - with the Opel in, it said "not plugged", and the Tesla's cable couldn't be picked for the Tesla."""

import json

from energy_pilot.overview import Overview


def _ov(tmp_path, tesla, opel, cars=True):
    b = lambda v: {"state": v, "attributes": {"device_class": "plug"}}  # noqa: E731

    class HA:
        states = {"binary_sensor.rocinante_charge_cable": b(tesla), "binary_sensor.den_lille_opel_tilsluttet": b(opel),
                  "sensor.ev": {"state": "0", "attributes": {"unit_of_measurement": "W", "device_class": "power"}}}
        config = {"time_zone": "Europe/Copenhagen"}

    st = {"roles": {"ev_plug": "binary_sensor.rocinante_charge_cable", "ev_power": "sensor.ev"}}
    if cars:
        st["cars"] = [{"id": "a", "name": "Tesla", "plug": "binary_sensor.rocinante_charge_cable"},
                      {"id": "b", "name": "Opel", "plug": "binary_sensor.den_lille_opel_tilsluttet"}]
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps(st))
    return Overview(HA(), tmp_path)


def test_the_opel_in_is_plugged_in(tmp_path):
    assert _ov(tmp_path, "off", "on").flow()["plug"] is True
    assert _ov(tmp_path, "on", "off").flow()["plug"] is True
    assert _ov(tmp_path, "off", "off").flow()["plug"] is False


def test_one_car_as_before(tmp_path):
    assert _ov(tmp_path, "off", "on", cars=False).flow()["plug"] is False
