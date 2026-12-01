"""Extra use on top of the house (a heat pump with its own forecast) - extraload.py."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.extraload import hourly, total, usable

TZ = ZoneInfo("Europe/Copenhagen")
NOW = datetime(2026, 12, 1, 9, 45, tzinfo=TZ)
H = [datetime(2026, 12, 1, 9, tzinfo=TZ) + timedelta(hours=i) for i in range(4)]


def predbat(points):
    """Predbat's format: kWh so far, every half hour."""
    return {"attributes": {"external": [{"last_updated": t.isoformat(), "energy": v} for t, v in points]}}


def test_cumulative_halves_add_up_per_hour():
    t0 = datetime(2026, 12, 1, 10, tzinfo=TZ)
    s = predbat([(t0 + timedelta(minutes=30 * i), 0.5 * i) for i in range(5)])  # 1 kWh an hour from 10:00 to 12:00
    out = hourly(s, H, NOW)
    assert H[0] not in out  # before the curve starts: nothing known
    assert out[H[1]] == 1.0 and out[H[2]] == 1.0
    assert H[3] not in out  # after it ends


def test_curve_starting_mid_hour_stands_for_the_whole_hour():
    # Predbat's curve starts at "now" (09:45): the plan takes 09:00 whole, so 15 minutes of 0.4 kWh is 1.6 kWh an hour.
    t0 = datetime(2026, 12, 1, 9, 45, tzinfo=TZ)
    s = predbat([(t0, 0.0), (t0 + timedelta(minutes=15), 0.4), (t0 + timedelta(minutes=45), 1.0)])
    out = hourly(s, H, NOW)
    assert out[H[0]] == 1.6
    assert out[H[1]] == 0.6


def test_restart_at_midnight_keeps_the_hour():
    # 23:30 = 20 kWh so far, 00:00 = 0.3 (a new day): the half hour before midnight is 0.3, not lost.
    t = datetime(2026, 12, 1, 23, tzinfo=TZ)
    s = predbat([(t, 19.0), (t + timedelta(minutes=30), 20.0), (t + timedelta(minutes=60), 0.3), (t + timedelta(minutes=90), 0.8)])
    out = hourly(s, [t, t + timedelta(hours=1)], t)
    assert out[t] == 1.3
    assert out[t + timedelta(hours=1)] == 0.5  # the curve ends at 00:30: only the part it knows


def test_numbers_as_text_and_no_zone():
    s = {"attributes": {"external": [{"last_updated": "2026-12-01T10:00:00", "energy": "1.0"},
                                     {"last_updated": "2026-12-01T11:00:00", "energy": "2.5"},
                                     {"last_updated": "2026-12-01T12:00:00", "energy": True}]}}
    assert hourly(s, H, NOW) == {H[1]: 1.5}


def test_drop_in_the_curve_adds_nothing():
    t0 = datetime(2026, 12, 1, 10, tzinfo=TZ)
    s = predbat([(t0, 5.0), (t0 + timedelta(hours=1), 0.0)])
    assert hourly(s, H, NOW)[H[1]] == 0.0


def test_results_dict():
    t0 = datetime(2026, 12, 1, 10, tzinfo=TZ)
    s = {"attributes": {"results": {t0.isoformat(): 1.0, (t0 + timedelta(hours=1)).isoformat(): 3.0}}}
    assert hourly(s, H, NOW) == {H[1]: 2.0}


def test_hourly_kwh_list():
    s = {"attributes": {"hourly_kwh": [0.5, 1.5, "x", 2.0]}}
    assert hourly(s, H, NOW) == {H[0]: 0.5, H[1]: 1.5, H[3]: 2.0}


def test_no_forecast():
    assert hourly({"state": "3", "attributes": {"unit_of_measurement": "kWh"}}, H, NOW) == {}
    assert hourly(None, H, NOW) == {}
    assert not usable({"attributes": {"unit_of_measurement": "kWh"}})
    assert usable({"attributes": {"hourly_kwh": [1.0]}})


def test_several_add_up():
    t0 = datetime(2026, 12, 1, 10, tzinfo=TZ)
    states = {"sensor.a": predbat([(t0, 0.0), (t0 + timedelta(hours=1), 1.0)]),
              "sensor.b": {"attributes": {"hourly_kwh": [0.0, 0.5]}}}
    assert total(states, ["sensor.a", "sensor.b", "sensor.gone"], H, NOW) == {H[0]: 0.0, H[1]: 1.5}


def test_small_dip_is_not_a_restart():
    t = datetime(2026, 12, 1, 10, tzinfo=TZ)
    s = predbat([(t, 10.0), (t + timedelta(minutes=20), 10.5), (t + timedelta(minutes=40), 10.499), (t + timedelta(hours=1), 11.0)])
    assert hourly(s, H, NOW)[H[1]] == 1.001


def test_a_few_minutes_known_are_not_blown_up():
    t0 = datetime(2026, 12, 1, 9, 58, tzinfo=TZ)
    s = predbat([(t0, 0.0), (t0 + timedelta(minutes=2), 0.5), (t0 + timedelta(minutes=62), 1.5)])
    assert hourly(s, H, NOW)[H[0]] == 0.5


def test_hourly_kwh_over_a_dst_change():
    now = datetime(2026, 3, 29, 0, 10, tzinfo=TZ)  # clocks go 02:00 -> 03:00
    hours = [(h.astimezone(ZoneInfo("UTC"))).astimezone(TZ) for h in
             (datetime(2026, 3, 28, 23, tzinfo=ZoneInfo("UTC")) + timedelta(hours=i) for i in range(4))]
    out = hourly({"attributes": {"hourly_kwh": [1.0, 2.0, 3.0, 4.0]}}, hours, now)
    assert [out[h] for h in hours] == [1.0, 2.0, 3.0, 4.0]
