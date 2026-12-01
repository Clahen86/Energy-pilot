"""Guard for every plain-setting inverter, messages only when something needs the owner, stepping aside for
Intelligent Flux, and "tested" counted only with the profile as it is now."""
import asyncio
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from energy_pilot import alerts
from energy_pilot.control import Controller, supplier_runs_battery


def _ctl(profile):
    c = Controller.__new__(Controller)
    c.profile_key = lambda part: profile
    c.regs_for = lambda part: None
    return c


def test_plain_inverters_are_guarded_registers_and_services_not():
    assert _ctl("growatt").guardable("battery") and _ctl("victron").guardable("battery")
    assert not _ctl("huawei_solar").guardable("battery")
    c = _ctl("sofar_me")
    c.regs_for = lambda part: {"device": "d"}
    assert not c.guardable("battery")


def test_intelligent_flux_steps_aside():
    st = {"sensor.octopus_energy_electricity_x_current_rate": {"state": "0.24", "attributes": {"tariff": "E-1R-INTELLI-FLUX-IMPORT-23-07-14-C"}}}
    assert supplier_runs_battery(st) and not supplier_runs_battery({"sensor.octopus_energy_x": {"attributes": {"tariff": "E-1R-AGILE-24-10-01-C"}}})


def test_tested_counts_only_the_profile_as_it_is_now():
    c = _ctl("foxess_modbus")
    runs = [["0.91.0", 0], ["0.92.0", 0], ["0.134.0", 1], ["0.135.0", 1], ["0.138.3", 1]]
    c.ov = SimpleNamespace(settings={"community": {"tested": {"foxess_modbus": {"ok": 3, "n": 5, "runs": runs}}}})
    p = c.proven("foxess_modbus")
    assert p["ok"] == 3 and p["n"] == 3 and p["proven"]
    runs[2] = ["0.134.0", 0]
    assert not c.proven("foxess_modbus")["proven"]


class _HA:
    def __init__(self):
        self.calls, self.config = [], {"language": "da"}

    async def call_service(self, d, s, data):
        self.calls.append((d, s, data.get("message", "")))


def test_a_hand_back_not_taken_is_told_once_to_the_chosen_phone():
    ha = _HA()
    ctl = SimpleNamespace(services={"notify.mobile_app_claus"}, mode=lambda p: "shadow", parts=lambda: ["battery"],
                          is_battery=lambda p: True, safe_until={})
    ov = SimpleNamespace(settings={"alerts_to": ["mobile_app_claus"], "hand_back_due": {"battery": {"since": time.time() - 1000}}},
                         ha=ha, controller=ctl, engine=None, price_info={}, flow=lambda: {})
    a = alerts.Alerts(ov)
    asyncio.run(a.tick(datetime.now(timezone.utc)))
    asyncio.run(a.tick(datetime.now(timezone.utc)))
    assert [c[:2] for c in ha.calls] == [("persistent_notification", "create"), ("notify", "mobile_app_claus")]
    assert "Batteriet blev ikke givet tilbage" in ha.calls[1][2]


def test_nothing_is_said_when_all_is_well():
    ha = _HA()
    ctl = SimpleNamespace(services=set(), mode=lambda p: "control", parts=lambda: ["battery"], is_battery=lambda p: True, safe_until={},
                          blocked=lambda p: None)
    ov = SimpleNamespace(settings={}, ha=ha, controller=ctl, engine=None, price_info={}, flow=lambda: {})
    asyncio.run(alerts.Alerts(ov).tick(datetime.now(timezone.utc)))
    assert ha.calls == []


def test_a_learned_lowest_current_is_kept():
    """#89 (OCPP): the car stopped at 6 A - learned 7 A is never gone below."""
    c = Controller.__new__(Controller)
    c.entities = {"car": ["number.charger_maximum_current"]}
    c.ha = SimpleNamespace(states={"number.charger_maximum_current": {"state": "16", "attributes": {"min": 6}}})
    c.ov = SimpleNamespace(settings={"car_min_a": {"car": 7}})
    assert c.min_amps("car") == 7
    c.ov.settings = {}
    assert c.min_amps("car") == 6


def test_a_power_far_outside_the_control_runs_normal():
    """#92 (Solinteg): 3152 W written to a control that goes -200..200 was cut to -200 = full power."""
    c = Controller.__new__(Controller)
    c.ha = SimpleNamespace(states={"number.x_power_target": {"state": "0", "attributes": {"min": -200, "max": 200}}})
    calls = [{"domain": "number", "service": "set_value", "data": {"entity_id": "number.x_power_target", "value": -3152}}]
    c._clamp(calls)
    assert "number.x_power_target" in c.unit_off and c.unit_off["number.x_power_target"]["want"] == -3152
    ok = Controller.__new__(Controller)
    ok.ha = SimpleNamespace(states={"number.y": {"state": "0", "attributes": {"min": -12000, "max": 12000}}})
    ok._clamp([{"domain": "number", "service": "set_value", "data": {"entity_id": "number.y", "value": -3152}}])
    assert not getattr(ok, "unit_off", None)
