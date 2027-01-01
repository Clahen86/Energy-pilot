"""#456: Off-grid was on in a house with a grid. There was no plan for the battery, so the test's commands had no device,
the integration refused every one ("Device not found") - and hold and charge passed anyway, on the sun."""
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from energy_pilot import checks
from energy_pilot import selftest as S
from energy_pilot.engine import Battery
from test_selftest import OPTS, SEL, STEPS, make, run

WORKS = {"Self Use": 0, "Battery Hold": 0, "Force Charge": 900, "Force Discharge": -800}
HTML = (Path(__file__).parent.parent / "energy_pilot" / "energy_pilot" / "frontend" / "index.html").read_text(encoding="utf-8")


def _results(store):
    return {r["step"]: (r["result"], r.get("why")) for r in store["selftest"]["results"]}


def _refuse(t, inv, err):
    async def call(domain, service, data):
        inv.states[SEL]["state"] = "Force Charge"  # the battery happens to charge by itself
        raise RuntimeError(err)
    t.ctl.ha.call_service = call


def test_a_refused_command_never_passes():
    t, inv, store = make({**WORKS, "Self Use": 900}, OPTS, STEPS)
    _refuse(t, inv, "Device  not found")
    run(t)
    assert all(r[0] == "failed" for r in _results(store).values()), _results(store)
    assert _results(store)["charge"] == ("failed", "rejected")


def test_no_answer_in_time_is_still_judged_by_the_battery():
    t, inv, store = make(WORKS, OPTS, STEPS)
    _refuse(t, inv, "Timeout waiting for response")
    run(t)
    assert _results(store)["charge"][0] == "ok"


def test_off_grid_is_not_tested_and_says_why():
    t, _inv, store = make(WORKS, OPTS, STEPS)
    assert t.can()["battery"] is None
    store["offgrid"] = True
    assert t.can()["battery"] == "offgrid" and t.start(["battery"]) is False


def test_without_a_plan_the_device_and_real_power_are_known():
    t, _inv, _store = make(WORKS, OPTS, STEPS)
    t.ctl.service_device, t.ctl.battery_serial = "wit", "sn"
    t.ctl.engine = SimpleNamespace(settings=lambda: SimpleNamespace(max_charge_kw=15, max_discharge_kw=15, min_soc=10))
    ctx = S._limit({**S._ctx_defaults(), **t._no_plan_ctx()}, 50)
    assert ctx["device_id"] == "wit" and ctx["serial"] == "sn"
    assert ctx["power_w"] == 1000 and ctx["rate"] == 7  # 1 kW of 15, not 100 %


def test_the_texts_are_there_in_every_language():
    assert len(re.findall(r'cant: \{[^}]*offgrid: "', HTML)) == 9
    assert len(re.findall(r'"?offgrid_grid"?: "', HTML)) == 9
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = max(re.findall(r"<script[^>]*>(.*?)</script>", HTML, re.S), key=len)
    r = subprocess.run(["node", "--check", "--input-type=module", "-"], input=js, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:500]
    assert json.dumps("offgrid_grid") in Path(S.__file__).with_name("checks.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("settings, grid, said", [
    ({"offgrid": True}, 3500, True), ({"offgrid": True}, 0, False), ({"offgrid": True}, None, False), ({}, 3500, False),
    ({"offgrid": True, "offgrid_ok": True}, 3500, False),
    ({"offgrid": True, "roles": {"generator_switch": "switch.gen"}}, 3500, False)])
def test_off_grid_in_a_house_with_a_grid_is_said(settings, grid, said):
    ov = SimpleNamespace(settings=settings, flow=lambda: {"soc": 76, "grid": grid}, role=lambda r: None,
                         ha=SimpleNamespace(states={}, config={}), controller=SimpleNamespace(registry=[], mode=lambda p: "shadow"),
                         autofix=SimpleNamespace(balance_state=None))
    eng = SimpleNamespace(ov=ov, ha=ov.ha, batt_learn=SimpleNamespace(capacity=lambda: None), ev_detected=None,
                          grid_peak=SimpleNamespace(kw=lambda: None))
    hit = [c for c in checks.run(eng, [], Battery(), None, 0.0) if c["key"] == "offgrid_grid"]
    assert bool(hit) is said and (not said or hit[0]["fix"] == {"offgrid": False})
