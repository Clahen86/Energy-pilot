"""From the weekly stats: stopping export with a setting that can't take 0, a mode switch picked to start a charger,
and the car test calling a slow confirmation a refusal."""

import asyncio
from types import SimpleNamespace

from energy_pilot import adapters
from energy_pilot.curtail import Curtail


def _curtail(attrs, state="5000"):
    ha = SimpleNamespace(states={"number.export_limit": {"state": state, "attributes": attrs}}, calls=[])

    async def call_service(d, s, data):
        ha.calls.append(data)

    ha.call_service = call_service
    return Curtail(ha, SimpleNamespace(settings={}), None)


def test_a_value_is_fitted_to_the_setting():
    c = _curtail({"min": 0, "max": 10000, "step": 100})
    assert c._fit("number.export_limit", "0") == ("0", True)
    assert c._fit("number.export_limit", "5040") == ("5000", False)
    assert c._fit("number.export_limit", "20000") == ("10000", False)


def test_a_limit_that_cant_go_to_zero_is_not_written_over_and_over():
    c = _curtail({"min": 100, "max": 10000})
    assert c._fit("number.export_limit", "0") == ("100", False)  # not exact: export can't be stopped with it


def test_put_back_sends_the_owners_value_as_it_was():
    c = _curtail({"min": 0, "max": 6000, "step": 1})
    asyncio.run(c._set("number.export_limit", "5040"))
    assert c.ha.calls[-1]["value"] == 5040


def test_an_option_it_doesnt_have():
    c = _curtail({})
    c.ha.states["select.mode"] = {"state": "a", "attributes": {"options": ["a", "b"]}}
    assert c._fit("select.mode", "zero_export") == (None, False)
    assert c._fit("select.mode", "b") == ("b", True)


def test_a_mode_switch_never_starts_the_charger():
    ents = ["switch.charger_operation_mode", "switch.charger_enabled"]
    assert adapters.charger_switch(ents) == "switch.charger_enabled"
    assert adapters.charger_switch(["switch.charger_operation_mode"]) is None
    assert adapters.charger_switch(["switch.easee_smart_charging", "switch.easee_is_enabled"]) == "switch.easee_is_enabled"
    assert adapters.charger_switch(["switch.wallbox_pause_resume"]) == "switch.wallbox_pause_resume"
    assert adapters.charger_switch(["switch.shelly_plug"], lone_ok=True) == "switch.shelly_plug"
    assert adapters.charger_switch(["switch.charger_led"], lone_ok=True) is None


def test_the_device_name_in_front_doesnt_hide_the_start_switch():
    assert adapters.charger_switch(["switch.smart_charger_enabled"]) == "switch.smart_charger_enabled"
    adapters.ALIASES["switch.lader_tilstand"] = "switch.tk_charger_operation_mode"
    try:
        assert adapters.charger_switch(["switch.lader_tilstand"], lone_ok=True) is None
    finally:
        adapters.ALIASES.pop("switch.lader_tilstand")


def test_a_stop_it_cant_take_is_not_shown_as_stopped():
    c = _curtail({"min": 100, "max": 10000})
    c.ov.settings = {"curtail": {"on": True, "entity": "number.export_limit", "value": "0", "below": 0}}
    c.ov.save = lambda d: c.ov.settings.update(d)
    c.ov.engine = None
    c.sell_now = lambda: -1.0
    c.ctl = SimpleNamespace(mode=lambda p: "control", last={}, testing=set())
    asyncio.run(c.tick())
    assert c.last.get("unsupported") == "number.export_limit" and "curtail_saved" not in c.ov.settings and not c.ha.calls
