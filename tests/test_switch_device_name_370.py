"""Report 370: a Monta "Ratio Solar Mid" - its start/stop switch was left out of the list for the word "solar"."""
from energy_pilot import chargers as C

REG = [{"entity_id": "switch.monta_ratio_solar_mid_start_stop", "device_id": "m", "platform": "monta"},
       {"entity_id": "binary_sensor.monta_ratio_solar_mid_cable_plugged_in", "device_id": "m", "platform": "monta"},
       {"entity_id": "switch.monta_ratio_solar_mid_child_lock", "device_id": "m", "platform": "monta"},
       {"entity_id": "switch.growatt_solar_export", "device_id": "g", "platform": "growatt"}]
DEV = {"m": {"name": "Monta Ratio Solar Mid", "manufacturer": "Monta"}, "g": {"name": "Growatt"}}


def test_the_chargers_own_name_doesnt_hide_its_switch():
    got = C.switch_options(REG, DEV, {e["entity_id"]: {"attributes": {}} for e in REG},
                           ["binary_sensor.monta_ratio_solar_mid_cable_plugged_in"], set())
    assert [o["entity_id"] for o in got] == ["switch.monta_ratio_solar_mid_start_stop"]  # child lock and solar export still out
