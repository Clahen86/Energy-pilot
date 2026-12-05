"""How long the kit takes to react, shared; and a car's size from the same model in other homes."""
from types import SimpleNamespace

from energy_pilot import react
from energy_pilot.evsoc import DEFAULT_KWH, CarSize


def test_reaction_times_are_kept_and_the_middle_goes_out():
    st = {}
    for s in (40, 70, 55, 5000, -1):
        react.seen(st, "car", s)
    assert st["react"]["car"] == [40, 70, 55]  # the impossible ones left out
    assert react.mine(st) == {"car": 55}
    react.seen(st, "battery", 30)
    assert "battery" not in react.mine(st)  # one time says nothing yet


def test_the_wait_follows_slow_kit_but_never_shorter_or_endless():
    s = {"community": {"common": {"react": {"car|ocpp": {"p90": 300}, "car|easee": {"p90": 20}, "battery|x": {"p90": 4000}}}}}
    assert react.wait(180, s, "car|ocpp") == 450
    assert react.wait(180, s, "car|easee") == 180  # fast kit: never shorter than before
    assert react.wait(120, s, "battery|x") == react.MAX_WAIT_S
    assert react.wait(120, {}, "battery|x") == 120 and react.wait(120, s, None) == 120


def test_a_new_car_starts_from_the_same_model_elsewhere():
    cs = CarSize({})
    s = {"community": {"common": {"cars": {"Renault Megane E-Tech": {"kwh": 60.0, "n": 4}}}}}
    assert cs.kwh(s) == (DEFAULT_KWH, "guess")  # no model known
    cs.model = "Renault Megane E-Tech"
    assert cs.kwh(s) == (60.0, "peers")
    cs.state["ev_kwh_seen"] = [52.0, 53.0]
    assert cs.kwh(s) == (52.5, "learned")  # its own learning wins
    assert cs.kwh({**s, "ev_battery_kwh": 40}) == (40.0, "set")


def test_the_car_model_is_make_and_model_never_its_name():
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    c.ov = SimpleNamespace(role=lambda r: "sensor.tesly_battery")
    c._ent_reg = {"sensor.tesly_battery": {"device_id": "d1"}}
    c._devices = {"d1": {"manufacturer": "Tesla", "model": "Model 3", "name": "Tesly"}}
    assert c.car_model() == "Tesla Model 3"
    c._devices["d1"] = {"manufacturer": "Renault", "model": "Renault Megane E-Tech"}
    assert c.car_model() == "Renault Megane E-Tech"
    c._devices["d1"] = {"manufacturer": "Renault", "name": "Megane"}
    assert c.car_model() is None


def test_new_kit_starts_the_times_afresh():
    st = {}
    for s in (40, 50, 60):
        react.seen(st, "car", s, "easee")
    react.seen(st, "car", 300, "ocpp")
    assert st["react"]["car"] == [300] and st["react_kind"]["car"] == "ocpp"


def test_a_car_start_is_timed_only_for_the_same_command_in_control():
    from energy_pilot.control import Controller
    c = Controller.__new__(Controller)
    c.engine = SimpleNamespace(learning=SimpleNamespace(state={}))
    c.platforms, c.testing = {"car": "ocpp"}, set()
    c.mode = lambda p: "control"
    prev = {"t": 1000.0, "intent": "charge", "result": "ok"}
    c._start_t = 1000.0
    c._start_seen(prev, {"ev": 4000, "cars": []}, 1090.0)
    assert c.engine.learning.state["react"]["car"] == [90]
    c._start_t = 900.0  # a newer command replaced the one timed
    c._start_seen(prev, {"ev": 4000}, 1200.0)
    c._start_t = 1000.0  # only the second charger draws
    c._start_seen(prev, {"ev": 4000, "cars": [{"power": 3950}]}, 1200.0)
    assert c.engine.learning.state["react"]["car"] == [90]
