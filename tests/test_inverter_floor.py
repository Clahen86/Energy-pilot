from types import SimpleNamespace

from energy_pilot.checks import FollowWatch, inverter_floor, inverter_floors

STATES = {
    "number.deye_inverter_battery_low_soc": {"state": "15", "attributes": {"unit_of_measurement": "%"}},
    "number.deye_inverter_battery_shutdown_soc": {"state": "10", "attributes": {"unit_of_measurement": "%"}},
    "number.deye_inverter_battery_restart_soc": {"state": "30", "attributes": {"unit_of_measurement": "%"}},
    "number.deye_inverter_program_1_soc": {"state": "50", "attributes": {"unit_of_measurement": "%"}},
    "number.deye_inverter_battery_low_voltage": {"state": "47", "attributes": {"unit_of_measurement": "V"}},
}
ENTS = list(STATES)


def test_floors_found_without_restart_and_program():
    assert sorted(inverter_floors(STATES, ENTS)) == [("deye_inverter_battery_low_soc", 15.0), ("deye_inverter_battery_shutdown_soc", 10.0)]
    assert ("deye_inverter_battery_restart_soc", 30.0) in inverter_floors(STATES, ENTS, restart=True)


def test_kostal_minimum_soc_limit_is_a_floor():
    st = {"number.plenticore_l_g3_battery_minimum_soc_limit": {"state": "30", "attributes": {"unit_of_measurement": "%"}},
          "number.plenticore_l_g3_battery_maximum_soc_limit": {"state": "90", "attributes": {"unit_of_measurement": "%"}}}
    assert inverter_floors(st, list(st)) == [("plenticore_l_g3_battery_minimum_soc_limit", 30.0)]


def _engine(mode="control"):
    ctl = SimpleNamespace(mode=lambda part: mode, entities={"battery": ENTS})
    return SimpleNamespace(ov=SimpleNamespace(controller=ctl, ha=SimpleNamespace(states=STATES)))


def test_check_offers_inverter_level():
    out = inverter_floor(_engine(), SimpleNamespace(min_soc=10))
    assert out[0]["key"] == "inv_floor" and out[0]["vals"]["inv"] == 15 and out[0]["fix"] == {"battery_min_soc": 15}
    assert inverter_floor(_engine(), SimpleNamespace(min_soc=15)) == []
    assert inverter_floor(_engine("shadow"), SimpleNamespace(min_soc=10)) == []


def test_follow_watch_names_the_floor():
    s = FollowWatch.suspects("discharge", STATES, ENTS, soc=15)
    assert "deye_inverter_battery_low_soc = 15 %" in s and "deye_inverter_battery_restart_soc = 30 %" in s
    assert not any("shutdown" in x for x in s)


def test_solinteg_charge_cutoff_is_not_a_floor():
    st = {"number.solinteg_inverter_charge_cutoff_soc": {"state": "98", "attributes": {"unit_of_measurement": "%"}},
          "number.solinteg_inverter_discharge_cutoff_soc": {"state": "10", "attributes": {"unit_of_measurement": "%"}},
          "number.solinteg_inverter_min_soc_on_grid": {"state": "15", "attributes": {"unit_of_measurement": "%"}}}
    assert sorted(inverter_floors(st, list(st))) == [("solinteg_inverter_discharge_cutoff_soc", 10.0),
                                                     ("solinteg_inverter_min_soc_on_grid", 15.0)]


def test_a_level_the_profile_writes_is_never_offered():
    """#369: after a restart SolPlanet's SOC min stood at 97 % - Energy Pilot's own charge target - and was offered as the
    inverter's minimum. A control the profile writes a planned value to is Energy Pilot's own, never the owner's."""
    from energy_pilot import adapters

    st = {"number.ai_hb_g2_series_soc_min": {"state": "97", "attributes": {"unit_of_measurement": "%"}},
          "number.ai_hb_g2_series_soc_max": {"state": "100", "attributes": {"unit_of_measurement": "%"}}}
    p = adapters.PROFILES["solplanet"]
    ctl = SimpleNamespace(mode=lambda part: "control", entities={"battery": list(st)}, last={},
                          profile_steps=lambda part="battery": {i: p[i] for i in ("normal", "hold", "charge")})
    eng = SimpleNamespace(ov=SimpleNamespace(controller=ctl, ha=SimpleNamespace(states=st)))
    assert inverter_floor(eng, SimpleNamespace(min_soc=10)) == []
    # a floor the profile doesn't touch (Deye's low SOC) is still offered
    ctl2 = SimpleNamespace(mode=lambda part: "control", entities={"battery": ENTS}, last={}, profile_steps=lambda part="battery": {})
    eng2 = SimpleNamespace(ov=SimpleNamespace(controller=ctl2, ha=SimpleNamespace(states=STATES)))
    assert inverter_floor(eng2, SimpleNamespace(min_soc=10))[0]["vals"]["inv"] == 15
