"""#442: a Growatt SPH through SolaX Modbus has no battery power of its own - only "Battery Charge Power" and
"Battery Discharge Power", both 0 or more. They can be picked as two sensors: for battery 1 (two roles) and for an
extra battery (power_in / power_out). Charge less discharge, never turned by the learned or chosen sign."""

from types import SimpleNamespace

from energy_pilot import batteries
from energy_pilot.overview import ROLES, Overview


def w(v):
    return {"state": str(v), "attributes": {"unit_of_measurement": "W"}}


ST = {"sensor.sph_battery_charge_power": w(0), "sensor.sph_battery_discharge_power": w(300),
      "sensor.sph_battery_soc": {"state": "55"}}


def ov(roles, states=ST, settings=None):
    o = Overview.__new__(Overview)
    o.settings, o.engine = {"roles": roles, "battery_sign": -1, **(settings or {})}, None
    o.ha = SimpleNamespace(states=states)
    o.detected = {}
    return o


def test_roles_exist_and_are_only_used_when_chosen():
    assert "battery_charge_power" in ROLES and "battery_discharge_power" in ROLES
    o = ov({})
    assert o.role("battery_charge_power") is None and o.role("battery_discharge_power") is None


def test_main_battery_from_two_picked_sensors():
    o = ov({"battery_charge_power": "sensor.sph_battery_charge_power", "battery_discharge_power": "sensor.sph_battery_discharge_power"})
    assert o.battery_pair() == ("sensor.sph_battery_charge_power", "sensor.sph_battery_discharge_power")
    assert o.role("battery_power") == "sensor.sph_battery_charge_power"  # stands for both where one is wanted
    assert o.battery_sign() == 1  # a chosen -1 doesn't flip it
    assert o.source("battery_power") == "chosen"
    assert not o._battery_unmeasured()


def test_a_chosen_battery_power_wins():
    st = {**ST, "sensor.x_battery_power": w(100)}
    o = ov({"battery_power": "sensor.x_battery_power", "battery_charge_power": "sensor.sph_battery_charge_power",
            "battery_discharge_power": "sensor.sph_battery_discharge_power"}, st)
    assert o.role("battery_power") == "sensor.x_battery_power"
    assert o.battery_pair() is None


def test_only_one_of_the_two_is_no_pair():
    o = ov({"battery_charge_power": "sensor.sph_battery_charge_power"})
    assert o._chosen_battery_pair() is None
    assert o.role("battery_power") != "sensor.sph_battery_charge_power" or o.battery_pair() is not None


def test_extra_battery_from_two_sensors():
    b = {"soc": "sensor.sph_battery_soc", "power_in": "sensor.sph_battery_charge_power",
         "power_out": "sensor.sph_battery_discharge_power", "kwh": 10}
    assert batteries.read(ST, b)["power"] == -300
    assert batteries.read(ST, {**b, "sign": -1}, found=-1)["power"] == -300  # never turned
    st = {**ST, "sensor.sph_battery_charge_power": w(1200), "sensor.sph_battery_discharge_power": w(0)}
    assert batteries.read(st, b)["power"] == 1200
    assert batteries.read({}, b)["power"] is None
    # a power of its own picked: that one is used
    st["sensor.p"] = w(-50)
    assert batteries.read(st, {**b, "power": "sensor.p"})["power"] == -50


def test_watched_battery_with_two_sensors():
    s = {"batteries": [{"watch": True, "power_in": "sensor.a", "power_out": "sensor.b"}]}
    assert batteries.watched(s) == s["batteries"]
    assert batteries.read({"sensor.a": w(0), "sensor.b": w(80)}, s["batteries"][0])["power"] == -80


def test_found_battery_with_only_one_way_sensors_gets_both():
    st = {"sensor.inverter3_battery_soc": {"state": "55", "attributes": {"unit_of_measurement": "%", "device_class": "battery"}},
          "sensor.inverter3_battery_charge_power": w(0), "sensor.inverter3_battery_discharge_power": w(300)}
    found = batteries.find(st, "sensor.main_soc", [], [])
    assert found and found[0]["power"] is None
    assert (found[0]["power_in"], found[0]["power_out"]) == ("sensor.inverter3_battery_charge_power", "sensor.inverter3_battery_discharge_power")
    st["sensor.inverter3_battery_power"] = w(-300)  # one that shows both ways: that one
    found = batteries.find(st, "sensor.main_soc", [], [])
    assert found[0]["power"] == "sensor.inverter3_battery_power" and "power_in" not in found[0]
