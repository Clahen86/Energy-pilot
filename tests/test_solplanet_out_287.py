"""#287: SolPlanet's Schedule Output Power is the inverter's whole output - the house is added to the sale."""
from energy_pilot import adapters
from energy_pilot.control import out_w


def test_out_w_adds_the_house_and_rounds_up():
    assert out_w(794, 1000) == 2000
    assert out_w(0, 1000) == 1000
    assert out_w(None, 1000) == 1000


def test_out_w_never_over_the_battery():
    assert out_w(3000, 4000, 5000) == 5000


def test_solplanet_export_sets_the_whole_output():
    steps = adapters.PROFILES["solplanet"]["export"]
    assert any("schedule_output_power" in str(s[0]) and s[2] == "{out_w}" for s in steps)


def test_selling_on_solplanet_tries_no_other_modes():
    # #289: the other modes never sell (one charges) and each takes 5 minutes
    import asyncio

    from energy_pilot.selftest import SelfTest
    from test_selftest_offline import Ctl, Ov

    ctl, ov = Ctl({"select.sp_work_mode": {"state": "Custom mode"}}), Ov()
    ov.battery_sign = lambda: 1
    ctl.profile_key = lambda part: "solplanet"
    t = SelfTest(ctl, ov)
    out, tried = [], []
    t._result = lambda *a, **k: out.append((a, k))
    t._save = lambda **k: None
    t._alternatives = lambda calls, intent="": tried.append(1) or [(calls[0], "Reserve power mode")]
    t._offline = lambda e: False

    async def watch(check, wait_s, base):
        return False, {"battery": 0, "grid": 700, "pv": 100, "house": 800}
    t._watch = watch
    calls = [{"domain": "select", "service": "select_option", "data": {"entity_id": "select.sp_work_mode", "option": "Custom mode"}}]
    asyncio.run(t._step("battery", "export", calls, None, 1, {}))
    assert not tried and out[-1][0][2] == "failed"


def test_the_sale_counts_the_house_as_it_is_when_selling_starts():
    # #283: 430 W at the test's start, 2.6 kW when selling began - the output is worked out right before the sale
    import asyncio

    from energy_pilot.selftest import SelfTest
    from test_selftest_offline import Ctl, Ov

    ctl, ov = Ctl({}), Ov()
    ov.settings["battery_export"] = True
    houses = iter([430] + [2600] * 50)
    ov.flow = lambda: {"house": next(houses), "soc": 60, "battery": 0, "grid": 0}
    ctl.profile_key = lambda part: "solplanet"
    ctl.profile_steps = lambda part="battery": {"hold": [1], "charge": [1], "export": [1], "normal": [1]}
    seen = {}
    t = SelfTest(ctl, ov)
    t._result = lambda *a, **k: None
    t._save = lambda **k: None

    async def step(part, intent, calls, check, wait_s, base, **k):
        return None
    t._step = step
    def calls(part, want):
        seen[want["intent"]] = want["ctx"].get("out_w")
        return []
    ctl.calls = calls
    try:
        asyncio.run(t._battery())
    except Exception:  # noqa: BLE001 - the fake controller stops it somewhere after
        pass
    assert seen.get("export") == 4000  # 2600 + 1000, up to whole 500 W
