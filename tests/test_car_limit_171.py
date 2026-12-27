"""#171: a Škoda Enyaq stops at its own 80 % - Energy Pilot raises the car's limit to its target while plugged in and
puts the owner's own back after."""
from energy_pilot import carlimit

REG = [{"entity_id": "sensor.skoda_enyaq_batterij", "device_id": "car"},
       {"entity_id": "number.skoda_enyaq_laadlimiet", "device_id": "car"},
       {"entity_id": "number.skoda_enyaq_max_laadstroom", "device_id": "car"},
       {"entity_id": "number.other_charge_limit", "device_id": "other"}]


def st(limit=80.0):
    return {"number.skoda_enyaq_laadlimiet": {"state": str(limit), "attributes": {"unit_of_measurement": "%", "min": 50, "max": 100, "step": 10}},
            "number.skoda_enyaq_max_laadstroom": {"state": "16", "attributes": {"unit_of_measurement": "A"}},
            "number.other_charge_limit": {"state": "90", "attributes": {"unit_of_measurement": "%"}}}


def test_found_on_the_cars_own_device():
    assert carlimit.find(st(), REG, "sensor.skoda_enyaq_batterij") == "number.skoda_enyaq_laadlimiet"
    assert carlimit.find(st(), REG, None) is None


def test_raised_while_plugged_and_put_back_after():
    e, mem = "number.skoda_enyaq_laadlimiet", {}
    c = carlimit.calls(e, st(80), True, 100, mem)
    assert c[0]["data"]["value"] == 100 and mem == {"entity": e, "own": 80.0}
    assert carlimit.calls(e, st(100), True, 100, mem) == []  # already there
    assert carlimit.calls(e, st(100), False, 100, mem)[0]["data"]["value"] == 80.0  # unplugged: the owner's own
    assert carlimit.calls(e, st(80), False, 100, mem) == [] and mem == {}


def test_never_lowered():
    assert carlimit.calls("number.skoda_enyaq_laadlimiet", st(80), True, 60, {}) == []


def test_solax_gen3_holds_under_the_level():
    # #214: the minimum over the level left a G3 under its own minimum - idle; #384: at the level it went idle too
    # (it reached it) and only woke with the sun - now 2 under the level
    from energy_pilot.adapters import PROFILES

    hold = dict((p, v) for p, _k, v in PROFILES["solax_modbus_gen3"]["hold"])
    assert hold[r"number\..*battery_minimum_capacity$"] == "{soc_hold}"
