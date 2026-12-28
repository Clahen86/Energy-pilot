"""#232: a Deye on ESPHome set to the Sunsynk add-on's profile is told which profile fits; Deye Cloud only reads."""
from types import SimpleNamespace

from energy_pilot import control as C

ESP = (["switch.deye_time_of_use", "switch.deye_grid_charge", "number.deye_maximum_battery_grid_charge_current"]
       + [f"number.deye_time_point_{n}_capacity" for n in range(1, 7)]
       + [f"switch.deye_time_point_{n}_charge_enable" for n in range(1, 7)] + ["sensor.deye_battery_power"])


def _ctl(entities, plat, profile):
    c = C.Controller.__new__(C.Controller)
    c.ha = SimpleNamespace(states={})
    c.ov = SimpleNamespace(settings={"inverter_profile": profile}, save=lambda d, who=None: None)
    c.entities = {"battery": entities, "car": []}
    c.platforms = {"battery": plat, "car": None}
    c.model, c.battery_device, c.services, c.service_fields, c.bat_info, c.regs = None, None, set(), {}, {}, {}
    return c


def test_esphome_deye_on_the_sunsynk_profile_is_told_the_deye_esphome_profile():
    h = _ctl(ESP, "esphome", "sunsynk").missing_help()
    assert h["missing"] and h["better"]["key"] == "deye_esphome" and "read_only" not in h


def test_deye_cloud_with_nothing_to_set_is_read_only():
    h = _ctl(["sensor.deye_cloud_soc", "sensor.deye_cloud_battery_power"], "deyecloud", "sunsynk").missing_help()
    assert h["read_only"] and "better" not in h


def test_the_profile_that_fits_gives_no_help():
    assert _ctl(ESP, "esphome", "deye_esphome").missing_help() is None
