"""#413: a Zappi's grid meter (myenergi) was learnt the wrong way round and kept - buying 7 kW for the car showed as
selling, the car looked sun-charged. Its meter is known to count buying as plus, and a busy battery now votes too."""

from types import SimpleNamespace

from energy_pilot.overview import Overview

ZAPPI = "sensor.zappi_power_ct_grid"


def ov(settings=None, platform="myenergi"):
    o = Overview.__new__(Overview)
    o.settings, o.engine = settings or {}, SimpleNamespace(ev_in_house=lambda: False)
    o.role = lambda r: ZAPPI if r == "grid_power" else ("sensor.batt_soc" if r == "battery_soc" else ("sensor.batt_w" if r == "battery_power" else None))
    o.battery_pair = lambda: None
    o.ha, o.grid_pair = SimpleNamespace(), (lambda: None)
    o.controller = SimpleNamespace(_ent_reg={ZAPPI: {"platform": platform}})
    o.saved = {}
    o.save = lambda d: (o.saved.update(d), o.settings.update(d))
    return o


def test_zappi_meter_is_buying_plus_and_a_wrong_kept_sign_is_mended():
    o = ov({"grid_sign_kept": {"entity": ZAPPI, "sign": -1}})
    assert o.grid_sign_found() == 1 and o.grid_sign() == 1
    assert o.saved["grid_sign_kept"] == {"entity": ZAPPI, "sign": 1}
    assert ov({"grid_sign": -1}).grid_sign() == -1  # the user's own choice still wins


def test_busy_battery_votes_with_the_balance():
    """The report's own numbers: sun 3224, house 2155, car 7039, battery charging 1027 -> the grid gives 7111."""
    o = ov(platform="other")
    for _ in range(10):
        o._watch_grid(7111, 2155, 3224, 1027, 7039)
    assert o.grid_sign_found() == 1
    o2 = ov(platform="other")
    for _ in range(10):
        o2._watch_grid(-7111, 2155, 3224, 1027, 7039)  # a meter that counts buying as minus
    assert o2.grid_sign_found() == -1


def test_busy_battery_that_does_not_add_up_gives_no_vote():
    o = ov(platform="other")
    for _ in range(10):
        o._watch_grid(2000, 1000, 100, 3000, 0)  # expected 3900: neither way within 20 %
    assert not getattr(o, "_grid_votes", None)
