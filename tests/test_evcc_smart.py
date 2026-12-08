"""evcc follows the sun by itself on "smart": Energy Pilot leaves it there between its own charging, starts the planned
hours and "charge now" with "now", and sets "off" only while the sun sells for more than a later car hour costs."""

from datetime import datetime, timedelta, timezone

from energy_pilot import adapters
from energy_pilot.engine import Hour, car_sun_off
from test_import_limit_live import _ctl

MODE = "select.evcc_garage_mode"
T0 = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)


def _h(i, price, sell, sun=0.0, house=0.5):
    return Hour(start=T0 + timedelta(hours=i), price=price, sell=sell, sun=sun, house=house)


def test_sun_kept_from_the_car_when_selling_beats_a_later_hour():
    hours = [_h(0, 2.0, 1.5, sun=5), _h(1, 2.0, 1.4, sun=5), _h(12, 0.8, 0.2)]
    assert car_sun_off(hours, {hours[2].start}, T0 + timedelta(minutes=5))


def test_sun_to_the_car_when_it_is_worth_more_than_a_later_hour():
    hours = [_h(0, 1.0, 0.3, sun=5), _h(12, 0.8, 0.2)]
    assert not car_sun_off(hours, {hours[1].start}, T0)


def test_nothing_held_without_a_surplus_a_later_hour_or_when_the_plan_picked_now():
    night = _h(12, 0.8, 0.2)
    assert not car_sun_off([_h(0, 2.0, 1.5, sun=0.5), night], {night.start}, T0)  # no surplus: evcc's plans may run
    assert not car_sun_off([_h(0, 2.0, 1.5, sun=5), night], set(), T0)  # the car is full: nothing to buy later
    now = _h(0, 2.0, 1.5, sun=5)
    assert not car_sun_off([now, night], {now.start, night.start}, T0)  # the plan charges now


def test_evcc_rests_on_smart_and_others_have_no_rest():
    assert adapters.charger_rest("evcc_intg", [MODE]) == [
        {"domain": "select", "service": "select_option", "data": {"entity_id": MODE, "option": "re:^(smart|pv)$"}}]
    assert adapters.charger_rest("easee", ["switch.easee_x"]) == []


def _car(sun_off=False, hours=(), manual=False, platform="evcc_intg"):
    c = _ctl(500, limit=None)
    c.ov.flow = lambda: {"soc": 50, "house": 500, "pv": 6000, "ev": 0.0, "plug": True, "grid": -5500.0, "battery": 0.0}
    c.ov.ev = lambda: {"manual": manual, "target": 80}
    c.ov.role = lambda r: "sensor.pv" if r == "pv_power" else None
    c.engine.power_tariff = lambda: None
    c.engine.result["car"] = {"hours": list(hours), "slot_min": 60, "need_kwh": 20, "sun_off": sun_off}
    c.platforms = {"car": platform}
    c.entities = {"car": [MODE]}
    c.onoff = lambda part: True
    c._sun_on = False
    return c


def _intent(c):
    return c.intents()["car"]["intent"]


def test_evcc_stays_on_smart_and_follows_the_sun_itself():
    c = _car()
    assert _intent(c) == "rest"  # 6 kW of sun: evcc's own job, not Energy Pilot's "now"
    assert c.car_why == "own_plan"


def test_evcc_off_while_the_sun_sells_for_more():
    c = _car(sun_off=True)
    assert _intent(c) == "stop"
    assert c.car_why == "sun_sold"


def test_evcc_now_in_planned_hours_and_for_charge_now():
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    assert _intent(_car(hours=[now.isoformat()])) == "charge"
    assert _intent(_car(manual=True, sun_off=True)) == "charge"


def test_other_chargers_still_follow_the_sun_through_energy_pilot():
    c = _car(platform="easee")
    c.onoff = lambda part: False
    assert _intent(c) == "charge"  # 6 kW surplus: Energy Pilot starts it on the sun itself


def test_rest_sends_smart():
    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    c.platforms = {"car": "evcc_intg"}
    c.entities = {"car": [MODE]}
    c.ha = type("HA", (), {"states": {MODE: {"state": "off", "attributes": {"options": ["off", "smart", "now"]}}}})()
    assert c.calls("car", {"intent": "rest", "ctx": {"current": 16}}) == [
        {"domain": "select", "service": "select_option", "data": {"entity_id": MODE, "option": "smart"}}]
