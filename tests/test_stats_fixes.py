"""Fixes from the shared setups: myenergi's lock setting isn't the plug, MG's "0A (Ignore)" isn't a current,
a saved pick with the wrong unit is passed over, Octopus' import rate is found by itself."""
from energy_pilot import adapters, detect


def test_myenergi_lock_setting_and_grid_ct_arent_the_car():
    assert detect.CHARGER_NOT_PLUG.search("binary_sensor.myenergi_zappi_123_lock_when_plugged_in")
    assert detect.CHARGER_NOT_POWER.search("sensor.myenergi_zappi_internal_load_ct1")
    assert detect.CHARGER_NOT_POWER.search("sensor.myenergi_home_power_grid")
    assert not detect.CHARGER_NOT_POWER.search("sensor.myenergi_zappi_123_charge_power")
    assert not detect.fits_role("ev_plug", "binary_sensor.myenergi_zappi_123_lock_when_plugged_in", {}, "myenergi")


def test_mg_ignore_option_isnt_a_current():
    opts = ["0A (Ignore)", "6A", "8A", "16A", "Max"]
    assert adapters._amp_option(opts, 4) == "6A"
    assert adapters._amp_option(opts, 10) == "8A"


def test_wrong_units_and_health_arent_the_role():
    assert not detect.fits_role("sell_price", "sensor.grid_power_export", {"unit_of_measurement": "W"}, None)
    assert not detect.fits_role("ev_power", "sensor.charger_session", {"unit_of_measurement": "kWh"}, None)
    assert not detect.fits_role("battery_soc", "sensor.solis_battery_state_of_health", {"unit_of_measurement": "%"}, "solis")
    assert not detect.fits_role("battery_power", "sensor.sonnen_consumption_w", {"unit_of_measurement": "W"}, "sonnenbatterie")


def test_new_chargers_resolve():
    calls = adapters.resolve(adapters.CHARGER_SERVICES["defa_power"]["charge"],
                             ["number.defa_current_limit", "button.defa_start_charging", "button.defa_stop_charging"], {"current": 10})
    assert [c["service"] for c in calls] == ["set_value", "press"]
    calls = adapters.resolve(adapters.CHARGER_SERVICES["tuya_ev_charger"]["stop"], ["switch.ev_charging_session"], {})
    assert calls and calls[0]["service"] == "turn_off"
