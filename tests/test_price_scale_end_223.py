"""#223 reports: price history kept in cents before the scale was put right, and an end value lifted above refilling."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.blend import PriceModel

TZ = ZoneInfo("Europe/Amsterdam")
T0 = datetime(2026, 12, 8, tzinfo=TZ)


def test_cent_hours_from_before_the_scale_are_dropped(tmp_path):
    m = PriceModel(tmp_path)
    m.remember({T0 + timedelta(hours=i): 30.0 for i in range(10)}, T0)  # read as euros: cents
    m.remember({T0 + timedelta(hours=10 + i): 0.30 for i in range(200)}, T0 + timedelta(days=9))
    m.made = {"x": {"simple": 30.0}}
    assert m.remember({T0 + timedelta(days=9): 0.3}, T0 + timedelta(days=9), 1.0) is True
    assert max(m.hist.values()) < 1 and m.made == {}
    assert PriceModel(tmp_path).scale == 1.0


def test_a_new_scale_starts_the_history_again(tmp_path):
    m = PriceModel(tmp_path)
    m.remember({T0: 30.0}, T0, 1.0)
    assert m.remember({T0 + timedelta(hours=1): 0.3}, T0 + timedelta(hours=1), 0.01) is True
    assert m.hist == {"2026-12-08T01": 0.3}
    assert m.remember({T0 + timedelta(hours=2): 0.3}, T0 + timedelta(hours=2), 0.01) is False


def test_end_value_is_never_lifted_above_refilling():
    from energy_pilot.engine import Battery, Hour, end_price, plan_battery

    hours = [Hour(T0 + timedelta(hours=i), 0.29 if 3 <= i % 24 < 6 else 0.33, 0.13, 0.6, 0.0) for i in range(30)]
    b = Battery(capacity_kwh=13.8, max_charge_kw=3, max_discharge_kw=3, efficiency=0.805, grid_charge=True, wear=0.004)
    ep = end_price(hours, b)
    lifted = plan_battery(hours, 49, b, end_value=ep * 1.06)
    capped = plan_battery(hours, 49, b, end_value=min(ep * 1.06, ep))
    assert capped.steps[-1].soc_end <= lifted.steps[-1].soc_end
