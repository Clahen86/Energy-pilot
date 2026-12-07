"""The battery's level read through evcc: the inverter's controls aren't on evcc's device (no_controls@evcc_intg)."""
from types import SimpleNamespace

from energy_pilot.control import Controller

REG = {"sensor.evcc_battery_soc": {"platform": "evcc_intg", "device_id": "evcc"},
       "sensor.sungrow_battery_power": {"platform": "modbus", "device_id": None},
       "sensor.inverter_battery_level": {"platform": "huawei_solar", "device_id": "inv"}}


def _ctl(roles):
    c = Controller.__new__(Controller)
    c.ov = SimpleNamespace(role=lambda r: roles.get(r))
    return c


def test_the_level_through_evcc_takes_the_power_sensor():
    assert _ctl({"battery_soc": "sensor.evcc_battery_soc", "battery_power": "sensor.sungrow_battery_power"})._battery_anchor(REG) == "sensor.sungrow_battery_power"


def test_both_through_evcc_is_none():
    assert _ctl({"battery_soc": "sensor.evcc_battery_soc", "battery_power": "sensor.evcc_battery_soc"})._battery_anchor(REG) is None


def test_the_inverters_own_level_as_before():
    assert _ctl({"battery_soc": "sensor.inverter_battery_level"})._battery_anchor(REG) == "sensor.inverter_battery_level"
