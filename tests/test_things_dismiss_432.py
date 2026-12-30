"""#432: a telestat was offered as a machine ("vaskehus" read as a washing machine), and a removed thing came back;
#431: Home Assistant's own power supply was taken as the house's consumption."""
from energy_pilot import detect, things


def test_telestat_and_thermostats_are_never_offered():
    for name in ("vaskehus_telestat_vaskehus", "telestat_ny_gang", "stue_termostat", "floor_heating_valve", "gulvvarme_aktuator"):
        assert things.NOT_THING.search(name)
    assert things.ROOM_WORDS.search("vaskehus")
    assert not things.NOT_THING.search("vaskemaskine")


def test_a_removed_thing_is_dismissed():
    reg = {"switch.plug_a": {"device_id": "devA"}, "sensor.plug_a_power": {"device_id": "devA"}, "switch.plug_b": {"device_id": "devB"}}
    old = [{"id": "1", "switch": "switch.plug_a", "power": "sensor.plug_a_power"}, {"id": "2", "switch": "switch.plug_b"}]
    assert things.dismissed_after(old, [old[1]], reg, ["devX"]) == ["devX", "devA"]
    assert things.dismissed_after(old, old, reg, []) == []
    assert things.dismissed_after(old, [], reg, ["devA"]) == ["devA", "devB"]


def test_home_assistants_own_power_supply_is_not_the_house():
    assert detect.NOT_HOUSE.search("sensor.home_assistant_psu_current_consumption")
    assert not detect.NOT_HOUSE.search("sensor.house_power")
    assert not detect.NOT_HOUSE.search("sensor.home_load_power")
