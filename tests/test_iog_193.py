"""#193: Intelligent Octopus Go - Octopus and the charger (Ohme) charge the car in their own slots. Energy Pilot leaves
the car alone (gives a paused Ohme back to smart charging once), and the battery holds while the car charges."""
import asyncio
from types import SimpleNamespace

from energy_pilot import control as C
from test_foreign_car_hold import _ctl

IOG = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {
    "state": "0.36", "attributes": {"tariff": "E-1R-INTELLI-VAR-24-10-29-J", "is_export": False}}}
FLUX = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {
    "state": "0.30", "attributes": {"tariff": "E-1R-INTELLI-FLUX-IMPORT-23-07-14-J"}}}
GO = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {"state": "0.30", "attributes": {"tariff": "E-1R-GO-VAR-22-10-14-J"}}}
OLD = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {"state": "unavailable", "attributes": {"tariff": "E-1R-INTELLI-VAR-22-10-14-J"}}}


def test_finds_intelligent_go():
    assert C.supplier_runs_car(IOG)
    assert not C.supplier_runs_car(FLUX)  # Intelligent Flux runs the battery, not the car
    assert not C.supplier_runs_car(GO)
    assert not C.supplier_runs_car(OLD)  # an old meter's entity: only a live one counts
    assert not C.supplier_runs_car({})


def test_finds_newer_iog_code_194():
    new = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {
        "state": "0.066", "attributes": {"tariff": "E-1R-IOG-SMB-VAR-24-10-29-L", "is_export": False}}}
    assert C.supplier_runs_car(new)
    biog = {"sensor.octopus_energy_electricity_19l3_2200_current_rate": {"state": "0.2", "attributes": {"tariff": "E-1R-BIOGAS-L"}}}
    assert not C.supplier_runs_car(biog)


def _ctl_iog(states, ev=4500, settings=None):
    c = _ctl(ev, car_mode="control", role="sensor.ohme_home_pro_power")
    c.ha.states = states
    c.ov.settings.update(settings or {})
    c._can_drive = lambda part: True
    return c


def test_car_left_to_octopus_and_battery_holds():
    c = _ctl_iog(IOG)
    assert c.blocked("car") == "supplier_car"
    # The car is Octopus': it isn't Energy Pilot's own any more - the battery holds while it charges
    assert c.intents()["battery"]["intent"] == "hold"


def test_owner_can_take_the_car_back_on_purpose():
    c = _ctl_iog(IOG, settings={"supplier_car_ok": True})
    assert c.blocked("car") is None


def test_not_on_iog_as_before():
    c = _ctl_iog(GO)
    assert c.blocked("car") is None


def test_paused_ohme_given_back_once():
    c = _ctl_iog(IOG)
    sent, saved = [], {}
    c._charger_hand_back = lambda part: [{"domain": "select", "service": "select_option",
                                          "data": {"entity_id": "select.ohme_home_pro_charge_mode", "option": "smart_charge"}}]
    c._clamp = lambda calls: calls

    async def send(calls, force=False, part=None):
        sent.append(calls)
        return "ok"
    c._send = send
    c.ov.save = lambda d: (saved.update(d), c.ov.settings.update(d))
    asyncio.run(c._supplier_car_back())
    asyncio.run(c._supplier_car_back())
    assert len(sent) == 1 and sent[0][0]["data"]["option"] == "smart_charge"
    assert c.ov.settings["supplier_car_back"] is True
    # Off IOG: ready to give it back again next time
    c.ha.states = GO
    asyncio.run(c._supplier_car_back())
    assert c.ov.settings["supplier_car_back"] is False
