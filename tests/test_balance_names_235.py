"""The 'meters don't add up' warning names the sensors it means, and says when one isn't chosen (#235)."""

from types import SimpleNamespace

from energy_pilot import checks
from energy_pilot.engine import Battery


def test_balance_warning_lists_the_meters():
    roles = {"pv_power": "sensor.foxess_pv_power", "grid_power": "sensor.foxess_grid_consumption_power", "house_power": "sensor.foxess_load_power"}
    ov = SimpleNamespace(settings={}, flow=lambda: {"soc": 50}, role=lambda r: roles.get(r),
                         ha=SimpleNamespace(states={}, config={}), controller=SimpleNamespace(registry=[], mode=lambda p: "shadow"),
                         autofix=SimpleNamespace(balance_state={"ok": False, "off": 0.9}))
    eng = SimpleNamespace(ov=ov, ha=ov.ha, batt_learn=SimpleNamespace(capacity=lambda: None), ev_detected=None,
                          grid_peak=SimpleNamespace(kw=lambda: None))
    w = next(c for c in checks.run(eng, [], Battery(), None, 0.0) if c["key"] == "balance_off")
    assert w["vals"]["p"] == 90
    assert w["meters"]["grid_power"] and w["meters"]["battery_power"] is None
