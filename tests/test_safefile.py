"""Settings and savings survive a power cut in the middle of a write (28 November)."""

import json

from energy_pilot import safefile


def test_a_broken_file_is_read_from_the_copy_before(tmp_path):
    f = tmp_path / "energy_pilot_settings.json"
    safefile.write_json(f, {"roles": {"battery_soc": "sensor.a"}}, backup=True)
    safefile.write_json(f, {"roles": {"battery_soc": "sensor.b"}}, backup=True)
    assert json.loads((tmp_path / "energy_pilot_settings.json.bak").read_text())["roles"]["battery_soc"] == "sensor.a"
    f.write_text('{"roles": {"batt')  # half written when the power went
    assert safefile.read_json(f)["roles"]["battery_soc"] == "sensor.a"
    assert not list(tmp_path.glob(".*.tmp"))


def test_a_broken_file_never_becomes_the_copy(tmp_path):
    f = tmp_path / "x.json"
    safefile.write_json(f, {"n": 1}, backup=True)
    safefile.write_json(f, {"n": 2}, backup=True)  # .bak = 1
    f.write_text("{broken")
    safefile.write_json(f, {"n": 3}, backup=True)  # the broken one is not kept as the copy
    assert json.loads((tmp_path / "x.json.bak").read_text())["n"] == 1 and safefile.read_json(f)["n"] == 3


def test_overview_keeps_the_settings_when_the_file_breaks(tmp_path):
    from energy_pilot.overview import Overview

    ov = Overview.__new__(Overview)
    ov.file = tmp_path / "energy_pilot_settings.json"
    safefile.write_json(ov.file, {"roles": {"battery_soc": "sensor.mine"}, "battery_kwh": 13}, backup=True)
    safefile.write_json(ov.file, {"roles": {"battery_soc": "sensor.mine"}, "battery_kwh": 13}, backup=True)
    ov.file.write_text("")  # emptied by a power cut
    assert ov._load()["battery_kwh"] == 13
