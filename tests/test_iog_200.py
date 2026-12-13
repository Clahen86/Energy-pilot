"""#200: Intelligent Octopus Go (UK, Victron, Ohme). The car is Octopus': Energy Pilot made a car plan of its own anyway
(peak hours, to be ready in time), and with "the car never from the battery" the battery held through those hours while
the car drew nothing - idle all evening at the peak price. Also: the car's power from a Shelly EM (in W) beside the
Ohme's plug - the Shelly's device was taken for the charger's, so the Ohme's controls weren't found."""
import pathlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import control as C
from energy_pilot.detect import fits_role
from energy_pilot.engine import Battery, Engine
from energy_pilot.overview import _watts

IOG = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {
    "state": "0.36", "attributes": {"tariff": "E-1R-IOG-SMB-VAR-24-10-29-L", "is_export": False}}}


def _engine(tmp: pathlib.Path, blocked, ev_w=0.0):
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = [{"t": (now + timedelta(hours=i)).isoformat(), "price": 0.36 if i < 5 else 0.066, "sun": 0, "house": 0.6}
             for i in range(14)]
    ov = SimpleNamespace(
        settings={"charger_kw": 7.0, "car_not_battery": True, "ev_need_kwh": 20}, file=tmp / "s.json",
        plan=lambda: {"hours": hours}, role=lambda r: "sensor.ohme_home_pro_power" if r == "ev_power" else None,
        role_all=lambda r: [], ev=lambda: {"cap": 30, "target": 80, "ready": (now + timedelta(hours=2)).strftime("%H:%M")},
        flow=lambda: {"soc": 76, "plug": True, "ev": ev_w, "pv": 0, "house": 400, "grid": 400 + ev_w, "battery": 0},
        sun_source=None, fine_prices={}, sell_sun=lambda: False, other_decision=lambda lang: None)
    ov.controller = SimpleNamespace(mode=lambda p: "control", blocked=lambda p: blocked if p == "car" else None,
                                    entities={"car": []}, platforms={"car": "ohme"}, profile_key=lambda part="battery": None,
                                    registry=[], _ent_reg={})
    e = Engine(SimpleNamespace(states=IOG, config={"time_zone": "UTC"}), ov)
    e.settings = lambda: Battery(capacity_kwh=16, max_charge_kw=2.4, max_discharge_kw=2.4, min_soc=10)
    return e


def test_octopus_car_makes_no_plan_and_the_battery_covers_the_peak(tmp_path):
    r = _engine(tmp_path, "supplier_car").run()
    assert r["battery"]["steps"][0]["action"] == "discharge"  # not held for a car that draws nothing
    assert "car" not in r  # no car charging of Energy Pilot's own shown (Octopus picks the slots)


def test_own_car_still_planned_and_held_for(tmp_path):
    # Taken back on purpose (supplier_car_ok) or no IOG: Energy Pilot's own plan, the battery kept from the car (#145)
    r = _engine(tmp_path, None).run()
    assert r["battery"]["steps"][0]["action"] == "hold"
    assert r["car"]["hours"]


def test_octopus_car_charging_now_still_holds_the_battery(tmp_path):
    r = _engine(tmp_path, "supplier_car", ev_w=7000.0).run()
    assert r["battery"]["steps"][0]["action"] == "hold"  # what it really draws is still kept off the battery


def test_shelly_em_in_watts_is_a_car_power():
    a = {"unit_of_measurement": "W", "device_class": "power", "friendly_name": "Shelly EM Channel 1 power"}
    assert fits_role("ev_power", "sensor.shellyem_c45bbe_channel_1_power", a, "shelly")
    assert _watts({"entity_id": "sensor.shellyem_c45bbe_channel_1_power", "state": "7200", "attributes": a}) == 7200.0
    assert _watts({"entity_id": "sensor.ohme_home_pro_power", "state": "7.2", "attributes": {"unit_of_measurement": "kW"}}) == 7200.0


def test_charger_controls_from_the_ohme_not_the_shelly():
    by_id = {"sensor.shellyem_c45bbe_channel_1_power": {"platform": "shelly", "device_id": "shelly"},
             "sensor.ohme_home_pro_status": {"platform": "ohme", "device_id": "ohme"}}
    assert C.charger_anchor(by_id, ["sensor.shellyem_c45bbe_channel_1_power", "sensor.ohme_home_pro_status", None]) \
        == "sensor.ohme_home_pro_status"
    # as before: the power's own device when it is the charger's, or the plug's when the power has none (a group)
    by_id["sensor.ohme_home_pro_power"] = {"platform": "ohme", "device_id": "ohme"}
    assert C.charger_anchor(by_id, ["sensor.ohme_home_pro_power", "sensor.ohme_home_pro_status"]) == "sensor.ohme_home_pro_power"
    assert C.charger_anchor(by_id, ["sensor.all_ev_power", "sensor.ohme_home_pro_status"]) == "sensor.ohme_home_pro_status"
    assert C.charger_anchor({}, ["sensor.template_power", "binary_sensor.plug"]) == "sensor.template_power"
    assert C.charger_anchor({}, [None, None]) is None
