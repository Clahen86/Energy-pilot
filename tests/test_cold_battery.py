"""A cold battery charges slower: learned from its own temperature - an indoor one never changes."""

from types import SimpleNamespace

from energy_pilot.blend import BatteryLearner
from energy_pilot.engine import Engine


def test_learns_how_much_slower_it_charges_when_cold():
    bl = BatteryLearner({})
    for _ in range(20):
        bl.see_temp(5000, 50, 20.0, full=True)
        bl.see_temp(2500, 50, 2.0, full=True)
    assert bl.cold_share(2.0) == 0.5
    assert bl.cold_share(20.0) == 1.0 and bl.cold_share(None) == 1.0
    assert bl.cold_share(10.0) == 1.0  # cool: not seen yet


def test_indoor_or_unseen_battery_stays_at_full_power():
    bl = BatteryLearner({})
    for _ in range(40):
        bl.see_temp(5000, 50, 21.0, full=True)  # always warm
    assert bl.cold_share(21.0) == 1.0
    bl.see_temp(5000, 90, 2.0, full=True)  # near full: the taper's, not the cold's
    assert (bl.s.get("temp_w2") or {}).get("cold") is None


def test_finds_the_battery_temperature_not_the_inverters():
    reg = [{"entity_id": "sensor.inv_soc", "device_id": "d"},
           {"entity_id": "sensor.inv_inverter_temperature", "device_id": "d"},
           {"entity_id": "sensor.inv_battery_temperature", "device_id": "d"},
           {"entity_id": "sensor.other_battery_temperature", "device_id": "x"}]
    t = {"attributes": {"device_class": "temperature"}}
    states = {"sensor.inv_inverter_temperature": {**t, "state": "45"}, "sensor.inv_battery_temperature": {**t, "state": "7.5"},
              "sensor.other_battery_temperature": {**t, "state": "30"}}
    eng = Engine.__new__(Engine)
    eng.ha = SimpleNamespace(states=states)
    eng.ov = SimpleNamespace(controller=SimpleNamespace(registry=reg, battery_device=None), role=lambda r: "sensor.inv_soc")
    assert eng.battery_temp() == 7.5


def test_its_own_slow_charging_is_not_learned_as_a_cold_battery():
    """#452: a cool battery charged slowly because Energy Pilot asked so (or the sun was weak) - that was learned back
    as a battery that can't, and the plan dropped to a fifth of its power. Only full-power charging counts."""
    from energy_pilot.blend import full_ask

    bl = BatteryLearner({})
    for _ in range(40):
        bl.see_temp(5000, 50, 20.0, full=True)
        # asked for 1 kW of a 5 kW battery: not the battery's limit
        free = full_ask("charge", {"power_kw": 1.0, "max_charge_w": 1000}, 5.0, "control", 0, 500)
        assert free is False
        bl.see_temp(1000, 50, 12.0, full=free)
        # a little winter sun, nothing asked
        free = full_ask("normal", {"max_charge_w": 5000}, 5.0, "control", 1500, 500)
        assert free is False
        bl.see_temp(1000, 50, 12.0, full=free)
    assert bl.cold_share(12.0) == 1.0
    assert bl.temp_info()["cool"] == {"n": 0, "why": "few"}
    # asked for the whole power and it still took only 2 kW: a battery that really is slower when cool
    for _ in range(20):
        free = full_ask("charge", {"power_kw": 5.0, "max_charge_w": 5000}, 5.0, "control", 0, 500)
        assert free is True
        bl.see_temp(2000, 50, 12.0, full=free)
    assert bl.cold_share(12.0) == 0.4
    assert bl.temp_info()["cool"]["why"] == "learned"


def test_full_ask_rules():
    from energy_pilot.blend import full_ask

    assert full_ask("charge", {"power_kw": 4.6, "max_charge_w": 5000}, 5.0, "control", 0, 0)
    assert not full_ask("charge", {"power_kw": 4.6, "max_charge_w": 2000}, 5.0, "control", 0, 0)  # our limit
    assert not full_ask("charge", {"power_kw": 5.0}, 5.0, "shadow", 0, 0)  # not ours to say what it was asked
    assert full_ask("normal", {"max_charge_w": 5000}, 5.0, "control", 7000, 1000)  # sun well over its power
    assert full_ask(None, None, 5.0, "shadow", 7000, 1000)
    assert not full_ask("hold", {"max_charge_w": 5000}, 5.0, "control", 7000, 1000)
    assert not full_ask("normal", {"max_charge_w": 0, "sell_sun": True}, 5.0, "control", 7000, 1000)
    assert not full_ask("charge", {"power_kw": 5.0}, None, "control", 0, 0)


def test_old_polluted_samples_are_dropped_and_old_ones_let_go():
    st = {"battery_learned": {"temp_w": {"warm": [5000] * 30, "cool": [1000] * 30}}}
    bl = BatteryLearner(st)
    assert "temp_w" not in st["battery_learned"]
    assert bl.cold_share(12.0) == 1.0
    for _ in range(20):
        bl.see_temp(5000, 50, 20.0, full=True, now=1_000_000)
        bl.see_temp(2500, 50, 12.0, full=True, now=1_000_000)
    assert bl.cold_share(12.0, now=1_000_000) == 0.5
    assert bl.cold_share(12.0, now=1_000_000 + 31 * 86400) == 1.0  # a month on: looked at again at full power
    # and it survives a restart under its new key
    assert BatteryLearner(st).cold_share(12.0, now=1_000_000) == 0.5
