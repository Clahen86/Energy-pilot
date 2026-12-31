"""#352: a guest plugged in - a car not on the list. Energy Pilot took it for car 1 (its level already high), so nothing
charged, not even "Charge now". A guest: found by itself when every car on the list is surely elsewhere, or picked by
hand; no level, the charger's own "at most" (else until full), counted as "Gæst", forgotten when unplugged."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import carfull, carlist, chargers
from energy_pilot.engine import Engine, Hour
from energy_pilot.uselog import UseLog

CARS = [{"id": "a", "name": "ID.3", "soc": "sensor.id3_soc", "plug": "binary_sensor.id3_plug", "car_kwh": 58, "target": 80},
        {"id": "b", "name": "Tesla", "soc": "sensor.tesla_soc", "home": "device_tracker.tesla", "car_kwh": 75, "target": 80}]
OFF = {"binary_sensor.id3_plug": {"state": "off"}, "device_tracker.tesla": {"state": "home"}}


def st(**kw):
    return {"cars": CARS, **kw}


def test_every_car_surely_elsewhere_is_a_guest():
    # the ID.3 says unplugged, the Tesla is away: the car in the charger is no car of the list
    got = carlist.assign(st(car_in={"car": "a"}), OFF, {"car": True}, home={"a": None, "b": False})
    assert got["car_in"] == {"car": "guest"} and not got["car_in_unsure"].get("car")
    s = st(**got)
    car = carlist.car_in(s, "car")
    assert carlist.is_guest(car) and car["soc"] is None and car["name"] == "Gæst"
    assert carlist.view(s, "car")["guest"] is True and all(c["id"] != "guest" for c in carlist.view(s, "car")["choices"])


def test_no_guest_while_a_car_could_be_it():
    # the Tesla is home (could be in the charger): as before, a car of the list
    got = carlist.assign(st(car_in={"car": "a"}), OFF, {"car": True}, home={"b": True})
    assert (got or {}).get("car_in", {"car": "a"})["car"] != "guest"
    # a car without any signal of its own: no guessing a guest
    lst = [*CARS, {"id": "c", "name": "Old Zoe", "car_kwh": 40}]
    got = carlist.assign({"cars": lst}, OFF, {"car": True}, home={"b": False})
    assert got["car_in"]["car"] != "guest"  # a car of the list, as before


def test_a_car_in_another_charger_counts_as_elsewhere():
    states = {"binary_sensor.id3_plug": {"state": "on"}}
    got = carlist.assign(st(), states, {"car": True, "car2": True}, home={"b": False})
    assert got["car_in"] == {"car": "a", "car2": "guest"}


def test_guest_picked_by_hand_stays_and_resets_on_unplug():
    s = st(**carlist.pick(st(car_in={"car": "a"}), "car", "guest"))
    assert s["car_in"]["car"] == "guest" and s["car_in_manual"]["car"]
    # the ID.3 says plugged in: the hand-picked guest stays for this charge
    assert carlist.assign(s, {"binary_sensor.id3_plug": {"state": "on"}}, {"car": True}) is None
    s.update(carlist.assign(s, {}, {"car": False}))
    assert "car" not in s["car_in"] and not s["car_in_manual"]
    assert carlist.assign(s, {"binary_sensor.id3_plug": {"state": "on"}}, {"car": True})["car_in"] == {"car": "a"}


def test_auto_guest_resets_on_unplug_and_on_a_known_car():
    s = st(car_in={"car": "guest"})
    s.update(carlist.assign(s, OFF, {"car": False}, home={"b": False}))
    assert "car" not in s["car_in"]
    s = st(car_in={"car": "guest"})
    got = carlist.assign(s, {"binary_sensor.id3_plug": {"state": "on"}}, {"car": True}, home={"b": False})
    assert got["car_in"] == {"car": "a"}  # its own sensor woke up: that car after all


def test_extra_charger_guest_takes_the_chargers_settings():
    s = st(chargers=[{"power": "sensor.p2", "need_kwh": 15, "ready": "07:00", "name": "Carport"}], car_in={"car2": "guest"})
    m = chargers.live(s)[0]
    assert m["soc"] is None and m["need_kwh"] == 15 and m["ready"] == "07:00" and m["car_name"] == "Gæst"
    assert not m["need_full"] and chargers.need(m, {"session_kwh": 5}) == 10
    # no "at most" on the charger: until the car is full
    s2 = st(chargers=[{"power": "sensor.p2"}], car_in={"car2": "guest"})
    assert carfull.wanted(s2, "car2", chargers.live(s2)[0])
    assert carlist.learn(s2 | {"car_in_manual": {"car2": True}}, {"car2": 11.0}) is None  # a guest's power isn't learned


def _ov(tmp_path, settings, plug_on=True):
    from energy_pilot.overview import Overview

    class HA:
        states = {"sensor.p": {"state": "0", "attributes": {"unit_of_measurement": "W"}},
                  "binary_sensor.plug": {"state": "on" if plug_on else "off"}, "sensor.id3_soc": {"state": "95"},
                  "binary_sensor.id3_plug": {"state": "off"}}
        config = {"time_zone": "UTC"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps(
        {"roles": {"ev_power": "sensor.p", "ev_plug": "binary_sensor.plug"}, "cars": CARS, **settings}))
    return Overview(HA(), tmp_path)


def test_charge_now_charges_a_guest(tmp_path):
    tz = ZoneInfo("Europe/Copenhagen")
    now = datetime(2026, 12, 30, 20, 0, tzinfo=tz)
    hours = [Hour(now + timedelta(hours=i), 0.30 + 0.01 * i, 0.0, 0.4, 0.0) for i in range(14)]

    def plan(settings):
        ov = _ov(tmp_path, {"ev_now": True, **settings})
        ev = ov.ev()
        e = Engine.__new__(Engine)
        e.ov = SimpleNamespace(ev=lambda: ev, settings=ov.settings, role=lambda r: None)
        e.habits = SimpleNamespace(need=lambda d: d, leave=lambda wd: None)
        e.quiet_hours = lambda part: set()
        e._evcc_ours = lambda: None
        e.power_tariff = lambda: None
        return ev, e._car(hours, now, {"plug": True}, set())

    ev, out = plan({"car_in": {"car": "guest"}, "car_in_manual": {"car": True}, "ev_need_kwh": 20})
    assert ev["soc"] is None and not ev["soc_known"] and ev["cap"] == 20 and ev["car"]["guest"] and ev["name"] == "Gæst"
    assert ev["manual"] and out and out["need"] > 0 and out["hours"], "charge now charges the guest"
    # the same charge taken for car 1 at 95 %: nothing to charge - what #352 saw
    _, car1 = plan({"car_in": {"car": "a"}})
    assert not car1 or not car1.get("need")


def test_guest_counted_on_its_own(tmp_path):
    u = UseLog(tmp_path)
    t0 = datetime(2026, 12, 30, 20, 0, tzinfo=ZoneInfo("UTC"))
    for name, start in (("ID.3", 0), ("Gæst", 3)):
        for m in range(0, 70, 5):
            u.tick_all(t0 + timedelta(hours=start, minutes=m), {"ev": 7000}, 1.0, 0.5, [("car", name, 7000, True)])
        u.tick_all(t0 + timedelta(hours=start, minutes=75), {"ev": 0}, 1.0, 0.5, [("car", name, 0, False)])
    by = u.summary(now=t0 + timedelta(hours=6))["car_month"]["by"]
    assert set(by) == {"ID.3", "Gæst"} and by["Gæst"]["kwh"] > 5


def test_car_in_api_takes_guest():
    s = carlist.pick(st(car_in={"car": "a", "car2": "guest"}), "car", "guest")
    assert s["car_in"] == {"car": "guest", "car2": "guest"}  # each charger its own guest


def test_panel_picker_and_garage_show_the_guest():
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    if not shutil.which("node"):
        pytest.skip("node not installed")
    here = Path(__file__).parent
    html = here.parent / "energy_pilot" / "energy_pilot" / "frontend" / "index.html"
    out = subprocess.run(["node", str(here / "guest_car_352.cjs"), str(html)], capture_output=True, text=True, timeout=60)
    seen = json.loads(out.stdout.strip().splitlines()[-1])
    assert seen["guestOpt"] and not seen["carsSelected"]
    assert seen["bays"] == [{"bay": 0, "name": "Gæst", "colour": None}, {"bay": 1, "name": "Gæst", "colour": None}]
    assert seen["parked"] == ["ID.3", "Tesla"]
