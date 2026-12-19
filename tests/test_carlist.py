"""More cars than chargers: which car is in the charger - its own sensor, picked by hand, or the same as last time."""

from energy_pilot import carlist, chargers

CARS = [{"id": "a", "name": "ID.3", "soc": "sensor.id3_soc", "plug": "binary_sensor.id3_plug", "car_kwh": 58, "target": 80},
        {"id": "b", "name": "Passat GTE", "plug": "binary_sensor.gte_plug", "car_kwh": 13, "need_kwh": 10},
        {"id": "c", "name": "Old Zoe", "car_kwh": 40, "need_kwh": 25}]


def st(**kw):
    return {"cars": CARS, **kw}


def on(*ids):
    return {e: {"state": "on"} for e in ids}


def test_no_list_changes_nothing():
    assert carlist.assign({}, {}, {"car": True}) is None
    assert carlist.car_in({}, "car") is None
    conf = {"power": "x", "need_kwh": 20}
    assert carlist.merged({}, "car2", conf) is conf


def test_the_car_that_says_plugged_in():
    states = {**on("binary_sensor.gte_plug"), "binary_sensor.id3_plug": {"state": "off"}}
    assert carlist.assign(st(), states, {"car": True})["car_in"] == {"car": "b"}


def test_car_saying_unplugged_is_not_it():
    states = {"binary_sensor.id3_plug": {"state": "off"}, "binary_sensor.gte_plug": {"state": "off"}}
    assert carlist.assign(st(car_in={"car": "a"}), states, {"car": True})["car_in"] == {"car": "c"}  # the one without sensor


def test_same_as_last_when_it_cant_tell():
    states = {"binary_sensor.id3_plug": {"state": "unavailable"}, "binary_sensor.gte_plug": {"state": "unavailable"}}
    out = carlist.assign(st(car_in={"car": "b"}), states, {"car": True})  # the same car as last - and the card asks
    assert out["car_in"] == {"car": "b"} and out["car_in_unsure"] == {"car": True}


def test_picked_by_hand_stays_until_unplugged():
    s = st(**carlist.pick(st(), "car", "c"))
    assert s["car_in"] == {"car": "c"} and s["car_in_manual"] == {"car": True}
    assert carlist.assign(s, on("binary_sensor.id3_plug"), {"car": True}) is None  # the hand-picked car stays
    s.update(carlist.assign(s, {}, {"car": False}))
    assert s["car_in_manual"] == {}
    assert carlist.assign(s, on("binary_sensor.id3_plug"), {"car": True})["car_in"] == {"car": "a"}


def test_two_chargers_two_cars():
    states = on("binary_sensor.id3_plug", "binary_sensor.gte_plug")
    s = st(car_in={"car": "a"})
    got = carlist.assign(s, states, {"car": True, "car2": True})
    assert got is None or got["car_in"]["car"] != got["car_in"]["car2"]
    s.update(got or {})
    assert s["car_in"]["car"] != s["car_in"].get("car2", "x")


def test_extra_charger_takes_the_cars_settings():
    s = st(car_in={"car2": "b"})
    m = carlist.merged(s, "car2", {"power": "x", "need_kwh": 40, "soc": "sensor.other"})
    assert m["need_kwh"] == 10 and m["soc"] is None and m["car_name"] == "Passat GTE"
    assert chargers.need(m, {"session_kwh": 4}) == 6.0
    s2 = st(car_in={"car2": "a"})
    m2 = carlist.merged(s2, "car2", {"power": "x"})
    assert round(chargers.need(m2, {"soc": 62.0}), 1) == 11.6  # 18 % of 58 kWh / 0.9


def test_view_and_update():
    s = st(car_in={"car": "b"})
    v = carlist.view(s, "car")
    assert v["name"] == "Passat GTE" and not v["manual"] and len(v["choices"]) == 3
    assert carlist.update_car(s, "a", {"trip": True})["cars"][0]["trip"] is True


def test_charger_one_shows_the_car_in_it(tmp_path):
    import json

    from energy_pilot.overview import Overview

    class HA:
        states = {"sensor.p": {"state": "0", "attributes": {"unit_of_measurement": "W"}}, "binary_sensor.plug": {"state": "on"},
                  "sensor.id3_soc": {"state": "40"}, "binary_sensor.id3_plug": {"state": "on"}}
        config = {"time_zone": "UTC"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps(
        {"roles": {"ev_power": "sensor.p", "ev_plug": "binary_sensor.plug"}, "ev_target": 90, "ev_need_kwh": 33,
         "cars": CARS, "car_in": {"car": "a"}}))
    ev = Overview(HA(), tmp_path).ev()
    assert ev["soc"] == 40 and ev["soc_known"] and ev["target"] == 80 and ev["car_kwh"] == 58 and ev["car"]["name"] == "ID.3"
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps(
        {"roles": {"ev_power": "sensor.p", "ev_plug": "binary_sensor.plug"}, "cars": CARS, "car_in": {"car": "b"}}))
    ev = Overview(HA(), tmp_path).ev()
    assert ev["soc"] is None and not ev["soc_known"] and ev["cap"] == 10 and ev["car"]["name"] == "Passat GTE"
    # a car without a ready time still shows the field, so one can be set (DK user, 2026-11-27: it was gone)
    assert ev["ready"] == ""


LEARNED = [{"id": "e", "name": "EV", "kw_seen": [10.8, 11.0, 10.9]}, {"id": "h", "name": "PHEV", "kw_seen": [3.6, 3.7, 3.6]}]


def test_power_tells_the_cars_apart():
    assert carlist.by_power(LEARNED, ["e", "h"], 3.65) == "h"
    assert carlist.by_power(LEARNED, ["e", "h"], 10.5) == "e"
    assert carlist.by_power(LEARNED, ["e", "h"], 7.0) is None  # neither


def test_no_guess_before_three_charges_or_when_close():
    few = [LEARNED[0], {"id": "h", "kw_seen": [3.6, 3.7]}]
    assert carlist.by_power(few, ["e", "h"], 3.65) is None
    close = [LEARNED[0], {"id": "x", "kw_seen": [10.0, 10.1, 10.0]}]
    assert carlist.by_power(close, ["e", "x"], 10.9) is None


def test_assign_by_power_when_no_sensor():
    s = {"cars": LEARNED, "car_in": {"car": "e"}}
    assert carlist.assign(s, {}, {"car": True}, {"car": 3.7})["car_in"] == {"car": "h"}
    assert carlist.assign(s, {}, {"car": True}, {"car": None}) is None  # not charging yet: the same as last


def test_power_watch_and_learning():
    w = carlist.PowerWatch()
    for _ in range(12):
        w.see({"car": True}, {"car": 3700})
    assert w.now_kw("car") == 3.7
    done = w.see({"car": False}, {"car": 0})
    assert done == {"car": 3.7}
    s = {"cars": [{"id": "h", "kw_seen": []}, {"id": "e"}], "car_in": {"car": "h"}}
    assert carlist.learn(s, done) is None  # not sure which car it was: nothing learned
    s["car_in_manual"] = {"car": True}
    assert carlist.learn(s, done)["cars"][0]["kw_seen"] == [3.7]


def test_sensor_makes_it_sure():
    got = carlist.assign(st(), on("binary_sensor.gte_plug"), {"car": True})
    assert got["car_in_sure"] == {"car": True}
    s = st(**got)
    assert carlist.assign(s, on("binary_sensor.gte_plug"), {"car": False})["car_in_sure"] == {}


def test_a_guess_between_cars_asks_which_one_119():
    # two cars, neither's own sensor says plugged in (one asleep: unknown): the card asks instead of quietly guessing
    cars = [{"id": "a", "name": "Atto 3", "plug": "binary_sensor.atto"}, {"id": "b", "name": "Box", "plug": "binary_sensor.box"}]
    s = {"cars": cars}
    out = carlist.assign(s, {"binary_sensor.atto": {"state": "unknown"}, "binary_sensor.box": {"state": "unknown"}}, {"car": True})
    assert out["car_in_unsure"] == {"car": True}
    assert carlist.view({**s, **out}, "car")["unsure"] is True
    # the Box wakes and says it: sure, no question
    out2 = carlist.assign({**s, **out}, {"binary_sensor.atto": {"state": "off"}, "binary_sensor.box": {"state": "on"}}, {"car": True})
    assert out2["car_in"] == {"car": "b"} and out2["car_in_unsure"] == {}
    # one sensor off, the other asleep: only one car can be in it - no question either
    out3 = carlist.assign(s, {"binary_sensor.atto": {"state": "off"}, "binary_sensor.box": {"state": "unknown"}}, {"car": True})
    assert out3["car_in"] == {"car": "b"} and not out3.get("car_in_unsure")


def test_two_cars_alike_told_apart_by_the_level_that_rises():
    """Two cars that charge alike and have no plug sensor: the one whose own level rises since the plug-in is it."""
    two = [{"id": "x", "name": "Kia", "soc": "sensor.kia_soc", "car_kwh": 64},
           {"id": "y", "name": "Niro", "soc": "sensor.niro_soc", "car_kwh": 64}]
    s = {"cars": two, "car_in": {"car": "x"}}
    lvl = lambda a, b: {"sensor.kia_soc": {"state": str(a)}, "sensor.niro_soc": {"state": str(b)}}  # noqa: E731
    first = carlist.assign(s, lvl(50, 30), {"car": True})
    assert first["car_soc0"] == {"car": {"x": 50.0, "y": 30.0}}
    s = {**s, **first}
    later = carlist.assign(s, lvl(50, 33), {"car": True})  # Niro rose 3 %, Kia stayed
    assert later["car_in"] == {"car": "y"} and later["car_in_sure"] == {"car": True}
    s = {**s, **later}
    gone = carlist.assign(s, lvl(50, 40), {"car": False})  # unplugged: forgotten, found again next time
    assert gone["car_soc0"] == {} and "car" not in gone["car_in_sure"]


def test_a_plug_sensor_still_wins_over_the_level():
    states = {**on("binary_sensor.gte_plug"), "binary_sensor.id3_plug": {"state": "off"}, "sensor.id3_soc": {"state": "60"}}
    assert carlist.assign(st(), states, {"car": True})["car_in"] == {"car": "b"}


TWO = [{"id": "x", "name": "Kia", "soc": "sensor.kia_soc", "car_kwh": 64},
       {"id": "y", "name": "Niro", "soc": "sensor.niro_soc", "car_kwh": 64}]


def _lvl(a, b):
    return {"sensor.kia_soc": {"state": str(a)}, "sensor.niro_soc": {"state": str(b)}}


def test_a_rise_bigger_than_what_the_charger_gave_is_not_it():
    carlist._SEEN.clear()
    s = {"cars": TWO, "car_in": {"car": "x"}}
    s = {**s, **carlist.assign(s, _lvl(50, 30), {"car": True}, at=1000)}
    # Niro up 10 % (6.4 kWh) while the charger gave 1 kWh: it charged somewhere else
    out = carlist.assign(s, _lvl(50, 40), {"car": True}, kwh_now={"car": 1.0}, at=2000)
    assert not out or out.get("car_in", {}).get("car") != "y" or not out.get("car_in_sure")


def test_a_car_already_rising_before_the_plug_in_is_left_out():
    carlist._SEEN.clear()
    s = {"cars": TWO, "car_in": {"car": "x"}}
    carlist.assign(s, _lvl(50, 30), {"car": False}, at=0)      # Niro charging at work
    carlist.assign(s, _lvl(50, 35), {"car": False}, at=900)
    s = {**s, **carlist.assign(s, _lvl(50, 36), {"car": True}, at=1000)}  # Kia plugged in at home
    assert s["car_soc0"]["car"]["y"] == "x"
    out = carlist.assign(s, _lvl(50, 40), {"car": True}, kwh_now={"car": 3.0}, at=2000)
    assert not (out and out.get("car_in", {}).get("car") == "y" and out.get("car_in_sure", {}).get("car"))


def test_levels_are_asked_for_at_5_and_15_minutes_while_unsure():
    import asyncio
    from types import SimpleNamespace

    calls = []

    async def call_service(d, s, data, response=False):
        calls.append((d, s, data))

    ha, holder, st = SimpleNamespace(call_service=call_service), SimpleNamespace(), {"cars": TWO}
    run = lambda t, plug=True: asyncio.run(carlist.refresh_levels(ha, st, {"car": plug}, holder, now=t))  # noqa: E731
    assert run(0) == [] and run(200) == []
    assert run(310) == ["sensor.kia_soc", "sensor.niro_soc"] and run(400) == []
    assert run(910) and len(calls) == 2 and calls[0][:2] == ("homeassistant", "update_entity")
    st["car_in_sure"] = {"car": True}
    run(0, False)
    run(1)
    assert run(400) == []  # sure which car: nothing asked
