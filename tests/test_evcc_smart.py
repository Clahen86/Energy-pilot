"""evcc follows the sun by itself on "smart": Energy Pilot leaves it there between its own charging, starts the planned
hours and "charge now" with "now", and sets "off" only while the sun sells for more than a later car hour costs."""

from datetime import datetime, timedelta, timezone

from energy_pilot import adapters
from energy_pilot import evccsun
from energy_pilot.engine import Hour
from energy_pilot.evccsun import held
from test_import_limit_live import _ctl

MODE = "select.evcc_garage_mode"
T0 = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)


def _h(i, price, sell, sun=0.0, house=0.5):
    return Hour(start=T0 + timedelta(hours=i), price=price, sell=sell, sun=sun, house=house)


EV = {"min_kw": 1.38, "max_kw": 3.68, "priority_soc": 15.0}


def test_sun_kept_from_the_car_when_selling_beats_a_later_hour():
    hours = [_h(0, 2.0, 1.5, sun=5), _h(1, 2.0, 1.4, sun=5), _h(12, 0.8, 0.2)]
    assert held(hours, {hours[2].start}, hours[0], EV)


def test_sun_to_the_car_when_it_is_worth_more_than_a_later_hour():
    hours = [_h(0, 1.0, 0.3, sun=5), _h(12, 0.8, 0.2)]
    assert not held(hours, {hours[1].start}, hours[0], EV)


def test_a_later_sun_slot_costs_what_its_sun_sells_for():
    hours = [_h(0, 2.0, 1.0, sun=5), _h(1, 3.0, 0.5, sun=5)]  # bought at 3.0, but its sun only sells for 0.5
    assert held(hours, {hours[1].start}, hours[0], EV)


def test_nothing_held_without_a_surplus_a_later_hour_or_when_the_plan_picked_now():
    night = _h(12, 0.8, 0.2)
    assert not held([_h(0, 2.0, 1.5, sun=0.5), night], {night.start}, _h(0, 2.0, 1.5, sun=0.5), EV)  # no surplus
    now = _h(0, 2.0, 1.5, sun=5)
    assert not held([now, night], set(), now, EV)  # the car is full: nothing to buy later
    assert not held([now, night], {now.start, night.start}, now, EV)  # the plan charges now


def test_settings_from_evccs_own_entities():
    states = {"select.evcc_garage_min_current": {"state": "6"}, "select.evcc_garage_max_current": {"state": "16"},
              "select.evcc_garage_phases_configured": {"state": "1"}, "select.evcc_priority_soc": {"state": "15"},
              "select.evcc_garage_mode": {"state": "smart"}}
    ents = ["select.evcc_garage_min_current", "select.evcc_garage_max_current", "select.evcc_garage_phases_configured", MODE]
    ev = evccsun.settings(states, ents, "evcc_intg")
    assert (round(ev["min_kw"], 2), round(ev["max_kw"], 2), ev["priority_soc"]) == (1.38, 3.68, 15.0)
    states["select.evcc_garage_phases_configured"]["state"] = "0"  # automatic: 1 phase low, 3 high
    ev = evccsun.settings(states, ents, "evcc_intg")
    assert (round(ev["min_kw"], 2), round(ev["max_kw"], 2)) == (1.38, 11.04)
    assert evccsun.settings(states, ents, "easee") is None


def test_load_counts_evccs_share_of_the_sun():
    hours = [_h(0, 2.0, 0.5, sun=3.0), _h(1, 2.0, 0.5, sun=5.0), _h(2, 2.0, 0.5, sun=1.0), _h(12, 0.8, 0.2)]
    got = evccsun.load(hours, {hours[3].start}, EV, 20, 3.68, 50, 48, 10)
    assert got[hours[0].start] == 2.5  # the whole surplus (over the 1.38 kW it starts at)
    assert got[hours[1].start] == 3.68  # capped at evcc's top power
    assert hours[2].start not in got  # 0.5 kW spare: evcc doesn't start
    assert round(got[hours[3].start], 2) == 3.68  # the planned grid hour: "now" at the charger's power


def test_load_stops_when_the_car_is_full_and_skips_held_slots():
    hours = [_h(0, 2.0, 1.5, sun=5.0), _h(1, 2.0, 0.5, sun=5.0), _h(12, 0.8, 0.2)]
    got = evccsun.load(hours, {hours[2].start}, EV, 2.0, 3.68, 50, 48, 10)
    assert hours[0].start not in got  # held: sells for more than the night costs
    assert got == {hours[1].start: 2.0}  # 2 kWh lacking: in after the next sun slot


def test_below_the_priority_soc_the_house_battery_gets_the_sun_first():
    hours = [_h(0, 2.0, 0.5, sun=5.5), _h(1, 2.0, 0.5, sun=5.5)]
    got = evccsun.load(hours, set(), EV, 20, 3.68, 10, 48, 5)  # 5 % short of 15 % = 2.4 kWh to the battery first
    assert round(got[hours[0].start], 2) == 2.6
    assert got[hours[1].start] == 3.68


def test_smart_now_only_with_sun_enough_and_the_battery_past_its_priority():
    assert evccsun.smart_now(_h(0, 2.0, 0.5, sun=3.0), EV, 50)
    assert not evccsun.smart_now(_h(0, 2.0, 0.5, sun=1.0), EV, 50)  # too little sun: "now" as planned
    assert not evccsun.smart_now(_h(0, 2.0, 0.5, sun=3.0), EV, 10)  # the battery takes the sun first


def test_evcc_rests_on_smart_and_others_have_no_rest():
    assert adapters.charger_rest("evcc_intg", [MODE]) == [
        {"domain": "select", "service": "select_option", "data": {"entity_id": MODE, "option": "re:^(smart|pv)$"}}]
    assert adapters.charger_rest("easee", ["switch.easee_x"]) == []


def _car(sun_off=False, hours=(), manual=False, platform="evcc_intg", smart_now=False):
    c = _ctl(500, limit=None)
    c.ov.flow = lambda: {"soc": 50, "house": 500, "pv": 6000, "ev": 0.0, "plug": True, "grid": -5500.0, "battery": 0.0}
    c.ov.ev = lambda: {"manual": manual, "target": 80}
    c.ov.role = lambda r: "sensor.pv" if r == "pv_power" else None
    c.engine.power_tariff = lambda: None
    c.engine.result["car"] = {"hours": list(hours), "slot_min": 60, "need_kwh": 20, "sun_off": sun_off, "smart_now": smart_now}
    c.platforms = {"car": platform}
    c.entities = {"car": [MODE]}
    c.onoff = lambda part: True
    c._sun_on = False
    c.ov.settings["evcc_smart"] = True  # "Let evcc follow the sun itself" (off by default)
    return c


def test_without_the_choice_evcc_is_switched_as_before():
    c = _car()
    c.ov.settings["evcc_smart"] = False
    assert _intent(c) != "rest"  # not left on "smart": on/off as before (the choice is off by default)


def _intent(c):
    return c.intents()["car"]["intent"]


def test_evcc_stays_on_smart_and_follows_the_sun_itself():
    c = _car()
    assert _intent(c) == "rest"  # 6 kW of sun: evcc's own job, not Energy Pilot's "now"
    assert c.car_why == "waiting"  # the real reason is kept for the log


def test_evcc_off_while_the_sun_sells_for_more():
    c = _car(sun_off=True)
    assert _intent(c) == "stop"
    assert c.car_why == "sun_sold"


def test_evcc_now_in_planned_hours_and_for_charge_now():
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    assert _intent(_car(hours=[now.isoformat()])) == "charge"
    assert _intent(_car(manual=True, sun_off=True)) == "charge"


def test_a_planned_sun_hour_stays_on_smart():
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    c = _car(hours=[now.isoformat()], smart_now=True)
    assert _intent(c) == "rest"
    assert c.car_why == "own_plan_sun"
    assert _intent(_car(manual=True, smart_now=True)) == "charge"  # "charge now" is full power still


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


def test_load_stops_when_the_car_leaves():
    hours = [_h(0, 2.0, 0.5, sun=3.0), _h(1, 2.0, 0.5, sun=3.0), _h(20, 2.0, 0.5, sun=3.0)]
    got = evccsun.load(hours, set(), EV, 20, 3.68, 50, 48, 10, until=T0 + timedelta(hours=2))
    assert hours[2].start not in got  # tomorrow's sun: the car is gone by then


def test_a_planned_sun_slot_below_the_priority_soc_counts_full_power():
    hours = [_h(0, 0.5, 0.1, sun=3.0)]
    got = evccsun.load(hours, {hours[0].start}, EV, 20, 3.68, 10, 48, 5)  # the control sends "now" here
    assert got[hours[0].start] == 3.68


def test_no_phases_control_tops_out_at_the_chargers_power():
    states = {"select.evcc_garage_min_current": {"state": "6"}, "select.evcc_garage_max_current": {"state": "16"}}
    ev = evccsun.settings(states, ["select.evcc_garage_min_current", "select.evcc_garage_max_current", MODE],
                          "evcc_intg", 7.4)
    assert (round(ev["min_kw"], 2), ev["max_kw"], ev["priority_soc"]) == (1.38, 7.4, None)


def test_the_car_plan_counts_only_evccs_share_of_a_sun_slot():
    from energy_pilot.engine import plan_car

    hours = [_h(0, 0.5, 0.2, sun=2.5), _h(1, 0.6, 0.2, sun=2.5), _h(12, 0.8, 0.2), _h(13, 0.9, 0.2)]
    kw_of = lambda h: evccsun.slot_kw(h, EV, 3.68)  # noqa: E731
    plain = plan_car(hours, 7.0, 3.68, T0 + timedelta(hours=14), T0)
    smart = plan_car(hours, 7.0, 3.68, T0 + timedelta(hours=14), T0, kw_of=kw_of)
    assert len(plain) == 2  # 2 x 3.68 kWh counted in the sun hours
    assert len(smart) == 3  # only 2 kWh each there on "smart": one more slot to get the car full


def test_the_fuse_still_stops_evcc():
    c = _car(hours=[datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat()])
    from energy_pilot import carspeed

    real = carspeed.decide
    carspeed.decide = lambda *a, **k: {"charge": False, "current": 16, "sun": False, "why": "fuse", "phases": None}
    try:
        assert _intent(c) == "stop"
    finally:
        carspeed.decide = real


def test_rest_counts_what_evcc_draws_for_the_next_charger():
    """evcc on "smart" draws 11 kW by itself; the second charger must see it, or it goes over the 17 kW fuse."""
    from types import SimpleNamespace

    from energy_pilot.control import Controller

    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(config={"time_zone": "Europe/Berlin"})
    st = {"import_limit_kw": 17, "charger_kw": 11, "chargers": [{"power": "x", "charger_kw": 11, "now": True}]}
    c.ov = SimpleNamespace(settings=st, role=lambda r: None)
    c._sun_on_more, c.more_why = {}, {}
    flow = {"pv": 0, "house": 5000, "battery": 0, "grid": 16000, "ev": 11000, "cars": [{"plug": True, "power": 0}]}
    out = c._more_intents(flow, {"cars": [{"hours": [], "need_kwh": 10}]}, {"intent": "rest", "ctx": {"current": 16}})
    assert out["car2"]["intent"] == "stop"


def _engine(states, mode="control", manual=False, tmp=None):
    from types import SimpleNamespace

    from energy_pilot.engine import Engine

    ov = SimpleNamespace(settings={"charger_kw": 3.68, "evcc_smart": True}, file=(tmp or __import__("pathlib").Path(".")) / "s.json",
                         ev=lambda: {"manual": manual}, role=lambda r: None)
    ov.controller = SimpleNamespace(mode=lambda part: mode, entities={"car": [MODE, "select.evcc_garage_min_current",
                                    "select.evcc_garage_max_current", "select.evcc_garage_phases_configured"]},
                                    platforms={"car": "evcc_intg"}, profile_key=lambda part="battery": None)
    e = Engine(SimpleNamespace(states=states, config={}), ov)
    from energy_pilot.engine import Battery

    e.settings = lambda: Battery(capacity_kwh=48, max_charge_kw=10)  # (the installation's own needs Home Assistant)
    return e


STATES = {"select.evcc_garage_min_current": {"state": "6"}, "select.evcc_garage_max_current": {"state": "16"},
          "select.evcc_garage_phases_configured": {"state": "1"}, "select.evcc_priority_soc": {"state": "15"},
          MODE: {"state": "smart"}}


def test_engine_reads_evcc_and_counts_its_sun_share(tmp_path):
    e = _engine(STATES, tmp=tmp_path)
    ev = e._evcc_ours()
    assert round(ev["max_kw"], 2) == 3.68 and ev["priority_soc"] == 15.0
    hours = [_h(0, 2.0, 0.5, sun=3.0), _h(12, 0.8, 0.2)]
    plan = {"set": {hours[1].start}, "until": T0 + timedelta(hours=14)}
    got = e._evcc_car_load(hours, plan, 20, {"soc": 50, "ev": 0.0}, T0, ev)
    assert got[hours[0].start] == 2.5 and round(got[hours[1].start], 2) == 3.68
    assert _engine(STATES, mode="shadow", tmp=tmp_path)._evcc_ours() is None  # in shadow evcc runs as it will


def test_engine_counts_what_the_car_draws_now_and_charge_now(tmp_path):
    e = _engine(STATES, tmp=tmp_path)
    ev = e._evcc_ours()
    hours = [_h(0, 2.0, 0.5, sun=0.5), _h(1, 2.0, 0.5, sun=0.5), _h(12, 0.8, 0.2)]
    plan = {"set": {hours[2].start}, "until": T0 + timedelta(hours=14)}
    got = e._evcc_car_load(hours, plan, 20, {"soc": 50, "ev": 3500.0}, T0, ev)
    assert got[hours[0].start] == 3.5  # evcc charges by itself now: counted, the battery won't empty into it
    manual = _engine(STATES, manual=True, tmp=tmp_path)
    got = manual._evcc_car_load(hours, plan, 20, {"soc": 50, "ev": 0.0}, T0, ev)
    assert hours[0].start in got and hours[1].start in got  # "charge now": from now on, whatever the sun


def test_engine_tells_the_control_about_the_slot_now():
    from energy_pilot.engine import Engine

    hours = [_h(0, 2.0, 1.5, sun=5), _h(12, 0.8, 0.2)]
    got = Engine._evcc_now(hours, {"set": {hours[1].start}}, EV, 50, T0 + timedelta(minutes=10))
    assert got == {"sun_off": True, "smart_now": True}
    assert Engine._evcc_now(hours, {"set": set()}, None, 50, T0) == {"sun_off": False, "smart_now": False}


def test_evccs_share_never_beats_what_the_car_takes():
    ev3 = {"min_kw": 1.38, "max_kw": 11.04, "priority_soc": None}  # 16 A on 3 phases, a car seen at 7.4 kW
    big = _h(0, 2.0, 0.5, sun=9.5)
    assert evccsun.slot_kw(big, ev3, 7.4) == 7.4
    assert evccsun.load([big], set(), ev3, 20, 7.4, 50, 48, 10)[big.start] == 7.4


def test_the_house_battery_fills_at_its_own_pace_below_the_priority_soc():
    # 30 % short of 50 % = 14.4 kWh, the battery takes 3 kW: a 2.5 kW surplus all goes to it, slot after slot
    ev = {"min_kw": 1.38, "max_kw": 3.68, "priority_soc": 50.0}
    hours = [_h(i, 2.0, 0.5, sun=3.0) for i in range(4)] + [_h(4, 2.0, 0.5, sun=8.0)]
    got = evccsun.load(hours, set(), ev, 20, 3.68, 20, 48, 3)
    assert not any(h.start in got for h in hours[:4])  # 4 x 2.5 = 10 kWh in, still 4.4 short of the priority
    assert round(got[hours[4].start], 2) == 3.68  # 7.5 spare: 3 to the battery, the car its 3.68


def test_charge_now_counts_full_power_before_the_car_draws_and_only_the_main_charger(tmp_path):
    e = _engine(STATES, manual=True, tmp=tmp_path)
    ev = e._evcc_ours()
    hours = [_h(i, 2.0, 0.5) for i in range(3)]
    got = e._evcc_car_load(hours, {"set": set()}, 20, {"soc": 50, "ev": 0.0}, T0, ev)
    assert round(got[hours[0].start], 2) == 3.68  # the charger's power, not 1 kW
    auto = _engine(STATES, tmp=tmp_path)
    got = auto._evcc_car_load(hours, {"set": set()}, 20, {"soc": 50, "ev": 7000.0, "cars": [{"power": 7000.0}]}, T0, ev)
    assert hours[0].start not in got  # the 7 kW is the second charger's, not evcc's


API = {"prioritySoc": 15, "loadpoints": [
    {"title": "Carport", "connected": False, "effectiveMinCurrent": 6, "effectiveMaxCurrent": 32, "phasesConfigured": 3},
    {"title": "Garage", "connected": True, "charging": False, "minCurrent": 6, "maxCurrent": 32,
     "effectiveMinCurrent": 6, "effectiveMaxCurrent": 16, "phasesConfigured": 1, "phasesActive": 1}]}


def test_the_api_gives_the_connected_cars_own_limits():
    ev = evccsun.settings({}, [MODE], "evcc_intg", 11.0, API)
    assert ev["source"] == "api"
    assert (round(ev["min_kw"], 2), round(ev["max_kw"], 2), ev["priority_soc"]) == (1.38, 3.68, 15.0)  # 16 A, not 32


def test_the_api_loadpoint_by_its_title_or_the_connected_one():
    assert evccsun.loadpoint(API, MODE)["title"] == "Garage"
    assert evccsun.loadpoint(API, "select.evcc_hjemme_mode")["title"] == "Garage"  # the one with a car in
    assert evccsun.loadpoint({"loadpoints": []}, MODE) is None


def test_the_api_phases_automatic_and_a_one_phase_car_on_three():
    lp = {"title": "Garage", "connected": True, "effectiveMinCurrent": 6, "effectiveMaxCurrent": 16}
    ev = evccsun.settings({}, [MODE], "evcc_intg", None, {"loadpoints": [{**lp, "phasesConfigured": 0, "phasesActive": 1}]})
    assert round(ev["max_kw"], 2) == 11.04  # automatic: evcc drops to 1 phase on a small surplus, the top is still 3
    ev = evccsun.settings({}, [MODE], "evcc_intg", None,
                          {"loadpoints": [{**lp, "charging": True, "phasesConfigured": 3, "phasesActive": 1}]})
    assert round(ev["max_kw"], 2) == 3.68  # set to 3 but charging on 1: the car's own limit


def test_no_api_falls_back_to_the_integration():
    ev = evccsun.settings(STATES, ["select.evcc_garage_min_current", "select.evcc_garage_max_current",
                                   "select.evcc_garage_phases_configured", MODE], "evcc_intg", None, None)
    assert ev["source"] == "integration" and round(ev["max_kw"], 2) == 3.68


def test_the_integration_sees_a_one_phase_car_while_it_charges():
    st = {**STATES, "select.evcc_garage_phases_configured": {"state": "3"}, "sensor.evcc_garage_phases_active": {"state": "1"},
          "sensor.evcc_garage_charge_current": {"state": "16"}}
    ents = ["select.evcc_garage_min_current", "select.evcc_garage_max_current", "select.evcc_garage_phases_configured",
            "sensor.evcc_garage_phases_active", "sensor.evcc_garage_charge_current", MODE]
    assert round(evccsun.settings(st, ents, "evcc_intg")["max_kw"], 2) == 3.68
    st["select.evcc_garage_phases_configured"] = {"state": "0"}  # automatic: 1 phase in use says nothing of the car
    assert round(evccsun.settings(st, ents, "evcc_intg")["max_kw"], 2) == 11.04


class _Resp:
    def __init__(self, status, data):
        self.status, self._data = status, data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def json(self, content_type=None):
        return self._data


class _Session:
    def __init__(self, status=200, data=None, boom=False):
        self.status, self.data, self.boom, self.urls = status, data, boom, []

    def get(self, url, timeout=None):
        self.urls.append(url)
        if self.boom:
            raise OSError("evcc is down")
        return _Resp(self.status, self.data)


def test_fetch_reads_the_state_also_wrapped_and_survives_errors():
    import asyncio

    s = _Session(data={"result": API})
    assert asyncio.run(evccsun.fetch(s, "http://evcc:7070/"))["prioritySoc"] == 15
    assert s.urls == ["http://evcc:7070/api/state"]
    assert asyncio.run(evccsun.fetch(_Session(data=API), "http://evcc:7070"))["loadpoints"]
    assert asyncio.run(evccsun.fetch(_Session(status=401), "http://evcc:7070")) is None
    assert asyncio.run(evccsun.fetch(_Session(boom=True), "http://evcc:7070")) is None


def test_the_engine_reads_the_api_when_the_address_is_set(tmp_path):
    import asyncio

    e = _engine(STATES, tmp=tmp_path)
    e.ha.session = _Session(data=API)
    asyncio.run(e.refresh_evcc())
    assert e.evcc_state is None  # no address: the integration only
    e.ov.settings["evcc_url"] = "192.168.1.10:7070"
    asyncio.run(e.refresh_evcc())
    assert e.ha.session.urls == ["http://192.168.1.10:7070/api/state"]
    assert e._evcc_ours()["source"] == "api"


def test_the_cars_own_phases_from_evccs_vehicle_list():
    lp = {"title": "Garage", "connected": True, "charging": False, "effectiveMinCurrent": 6, "effectiveMaxCurrent": 16,
          "phasesConfigured": 3, "phasesActive": 3, "vehicleName": "db:3"}
    api = {"loadpoints": [lp], "vehicles": {"db:3": {"title": "VW Passat GTE", "phases": 1, "maxCurrent": 16}}}
    ev = evccsun.settings({}, [MODE], "evcc_intg", None, api)
    assert (round(ev["min_kw"], 2), round(ev["max_kw"], 2)) == (1.38, 3.68)  # plugged in, not charging yet: 1 phase
    auto = {**api, "loadpoints": [{**lp, "phasesConfigured": 0}]}
    assert round(evccsun.settings({}, [MODE], "evcc_intg", None, auto)["max_kw"], 2) == 3.68
    away = {**api, "loadpoints": [{**lp, "connected": False}]}
    assert round(evccsun.settings({}, [MODE], "evcc_intg", None, away)["max_kw"], 2) == 11.04  # no car in: the charger's
    three = {**api, "vehicles": {"db:3": {"phases": 3}}}
    assert round(evccsun.settings({}, [MODE], "evcc_intg", None, three)["max_kw"], 2) == 11.04
