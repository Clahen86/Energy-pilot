"""A charger without a "ready at" helper or a list of cars (#Kia EV6 + Wallbox): the page hid the field until a time
was saved - and a time could only be saved in that field. Now it is always there; Energy Pilot keeps the time."""

from energy_pilot.overview import Overview


class HA:
    states = {"binary_sensor.keba_p30_plug": {"state": "on", "attributes": {"device_class": "plug"}}}
    config = {"time_zone": "Europe/Copenhagen"}


def test_ready_field_shows_without_a_helper(tmp_path):
    o = Overview(HA(), tmp_path)
    assert o.ev()["ready"] == ""  # shown, empty
    o.save({"ev_ready": "07:00"})
    assert o.ev()["ready"] == "07:00"
