"""#350: a Huawei in a "charge from the sun" hour with almost no sun (119 W of 0.69 kWh foreseen): "normal" gave the
house 824 W from the battery at 0.27 €, the battery the plan kept for 0.29 € at 17:00. It holds instead."""
from energy_pilot import control as C

F = {"pv": 119, "house": 914, "battery": -824, "grid": -29 + 853, "soc": 85, "grid_measured": True}
STEPS = [{"action": "charge_sun", "price": 0.271}, {"action": "hold", "price": 0.275}, {"action": "discharge", "price": 0.289}]


def _ctl():
    return C.Controller.__new__(C.Controller)


def test_holds_when_the_sun_falls_short_and_the_battery_is_worth_more_later():
    c = _ctl()
    assert c._sun_short(F, STEPS)
    assert c._sun_short({**F, "battery": 0}, STEPS)  # holding now: stays on
    assert not c._sun_short({**F, "battery": 300, "grid": -400}, STEPS)  # the sun came: normal, it fills the battery


def test_not_when_nothing_dearer_is_planned():
    c = _ctl()
    assert not c._sun_short(F, [STEPS[0], {"action": "discharge", "price": 0.272}])  # hardly dearer
    assert not c._sun_short(F, [STEPS[0], {"action": "charge_grid", "price": 0.2}, STEPS[2]])  # filled again first
    assert not c._sun_short(F, [{"action": "hold", "price": 0.27}] + STEPS[1:])  # not a sun hour
    assert not c._sun_short({**F, "battery": -100}, STEPS)  # hardly giving
