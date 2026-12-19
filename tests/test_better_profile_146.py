"""#146: a profile Energy Pilot picked itself that misses some controls, while another has them all: switched (and
said so). A person's own choice is left - the app suggests the better one instead."""
from types import SimpleNamespace

from energy_pilot import control as C
from energy_pilot import checks

Z4 = ["select.zendure_solarflow_4000_force_mode", "switch.zendure_solarflow_4000_battery_manual_mode",
      "number.zendure_solarflow_4000_set_charge_power", "number.zendure_solarflow_4000_set_discharge_power"]


def ctl(by):
    c = C.Controller.__new__(C.Controller)
    st = {"inverter_profile": "marstek_venus",
          "change_log": [{"key": "inverter_profile", "from": None, "to": "marstek_venus", "by": by}]}
    c.ov = SimpleNamespace(settings=st, save=lambda d, who: st.update(d))
    c.entities = {"battery": Z4, "car": []}
    c.platforms = {"battery": "omni", "car": None}
    c.model = "solarFlow4000MixPro Zendure SolarFlow 4000"
    c.regs = {}
    return c


def test_picked_by_energy_pilot_switches_and_says_so():
    c = ctl("energy_pilot")
    c._mend_wrong_profile()
    assert c.ov.settings["inverter_profile"] == "zendure_local"
    assert c.ov.settings["profile_switched"]["from"] == "marstek_venus"


def test_a_persons_choice_is_left_and_suggested():
    c = ctl("app")
    c._mend_wrong_profile()
    assert c.ov.settings["inverter_profile"] == "marstek_venus"
    eng = SimpleNamespace(ov=SimpleNamespace(controller=c))
    lines = checks.custom_fits(eng, c.ov.settings)
    assert lines and lines[0]["fix"] == {"inverter_profile": "zendure_local"}


def test_a_whole_profile_is_never_changed():
    c = ctl("energy_pilot")
    c.ov.settings["inverter_profile"] = "zendure_local"
    c._mend_wrong_profile()
    assert c.ov.settings["inverter_profile"] == "zendure_local" and "profile_switched" not in c.ov.settings
