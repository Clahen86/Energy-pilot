"""#265: the keys the newer code saves are really kept by Overview.save - own_limits was dropped (not on its list), so
a Sungrow's own 10600 W was never remembered and "back to normal" wrote the 3 kW guess again."""
import json

from energy_pilot.overview import Overview

from test_change_log import HA


def test_new_keys_are_kept(tmp_path):
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": {}}))
    o = Overview(HA(), tmp_path)
    o.save({"own_limits": {"number.battery_max_charge_power": 10600.0}, "profile_switched": {"to": "x"},
            "car_soc0": {"car": {"a": 50.0}}}, "energy_pilot")
    assert o.settings["own_limits"] == {"number.battery_max_charge_power": 10600.0}
    assert o.settings["profile_switched"] == {"to": "x"} and o.settings["car_soc0"] == {"car": {"a": 50.0}}


def test_the_self_test_puts_the_inverters_own_limits_back():
    from types import SimpleNamespace

    from energy_pilot import selftest

    noted = {}
    ctl = SimpleNamespace(_limit_numbers=lambda part: [("number.battery_max_discharge_power", "discharge", False),
                                                       ("number.battery_max_charge_power", "charge", False)],
                          note_own_limits_from=noted.update)
    me = SimpleNamespace(_mem={"number.battery_max_discharge_power": "10600.0", "number.battery_max_charge_power": "10"},
                         state={}, ctl=ctl)
    ctx = selftest.SelfTest._own_limits_ctx(me)
    assert ctx == {"max_power_w": 10600}  # the charge limit at a hold's 10 W isn't the battery's power
    assert noted == {"number.battery_max_discharge_power": 10600.0}
