"""#146: Zendure SolarFlow 4000 Mix Pro and 2400 AC with Marstek-like local controls (no RS485 switch) get a profile
of their own; a Marstek Venus and Zendure-HA stay as they were."""
from energy_pilot import adapters as a

Z4 = ["select.zendure_solarflow_4000_force_mode", "switch.zendure_solarflow_4000_battery_manual_mode",
      "number.zendure_solarflow_4000_set_charge_power", "number.zendure_solarflow_4000_set_discharge_power"]


def test_zendure_with_force_mode_gets_its_own_profile():
    assert a.guess_profile(Z4, set(), "solarFlow4000MixPro Zendure SolarFlow 4000") == "zendure_local"
    z1 = [e.replace("4000", "1") for e in Z4]
    assert a.guess_profile(z1, set(), "Zendure SolarFlow 2400 solarFlow2400AC") == "zendure_local"
    assert a.guess_profile(Z4, set(), None) == "zendure_local"


def test_marstek_and_zendure_ha_unchanged():
    m = ["select.marstek_venus_force_mode", "switch.marstek_venus_rs485_control_mode", "switch.marstek_venus_manual_mode",
         "number.marstek_venus_set_charge_power", "number.marstek_venus_set_discharge_power"]
    assert a.guess_profile(m, set(), "Venus E") == "marstek_venus"
    z = ["select.solarflow_800_operation", "number.solarflow_800_manual_power", "sensor.zendure_manager_x"]
    assert a.guess_profile(z, {"zendure_ha"}, "SolarFlow 800 Pro") == "zendure_ha"


def test_every_step_resolves_on_the_4000():
    p = a.PROFILES["zendure_local"]
    for step in ("normal", "hold", "charge", "export"):
        assert all(any(a.hit(pat, e) for e in Z4) for pat, _k, _v in p[step]), step
