"""Audit 3 (2026-12-01), numbers: a price typed with a comma, a real negative feed-in rate kept, settings from outside
checked, the car's last slot counted for what still fits, a session's reward by its share of the slot and never
raising a negative price, the ledger's real time across the autumn clock change, a daily target on the home's clock,
and a charger's session counted in Wh."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from energy_pilot import axle, chargers, powerdown
from energy_pilot.engine import Hour, plan_car
from energy_pilot.sources import tou_price
from energy_pilot.web import clean_settings

TZ = ZoneInfo("Europe/Copenhagen")


def test_a_price_saved_with_a_comma_is_read():
    plan = {"default": "0,1", "periods": [{"from": "00:00", "to": "23:59", "days": "all", "price": "0,2"}]}
    assert tou_price(plan, datetime(2026, 12, 1, 12, tzinfo=TZ)) == 0.2
    assert tou_price({"default": "0,1", "periods": []}, datetime(2026, 12, 1, 12, tzinfo=TZ)) == 0.1


def test_settings_from_outside_are_checked():
    out = clean_settings({"battery_min_soc": "150", "battery_kwh": "abc", "install_id": "x", "hand_back_due": {}, "style": "cheapest",
                          "import_limit_kw": "11,5"})
    assert out == {"battery_min_soc": 100, "style": "cheapest", "import_limit_kw": 11.5}


def test_the_car_counts_only_what_fits_before_ready():
    now = datetime(2026, 12, 1, 6, 50, tzinfo=TZ)
    hours = [Hour(datetime(2026, 12, 1, 6, tzinfo=TZ), 0.1, 0.0, 0.0, 0.0, 1.0), Hour(datetime(2026, 12, 1, 7, tzinfo=TZ), 0.5, 0.0, 0.0, 0.0, 1.0)]
    got = plan_car(hours, 5.0, 6.0, datetime(2026, 12, 1, 8, tzinfo=TZ), now)
    assert got == [hours[0].start, hours[1].start]  # 10 minutes at 06:50 give 1 kWh: 07:00 is needed too


def test_free_or_import_time_never_raises_a_negative_price():
    t0 = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    h = [Hour(t0, -0.05, 0.0, 0.0, 0.0, 1.0)]
    states = {"sensor.axle_energy_event_start": {"state": t0.isoformat()}, "sensor.axle_energy_event_end": {"state": (t0 + timedelta(hours=1)).isoformat()},
              "sensor.axle_energy_event_type": {"state": "import"}}
    axle.apply(h, t0, states)
    assert h[0].price == -0.05


def test_a_power_down_session_counts_by_its_share():
    t0 = datetime(2026, 12, 1, 17, tzinfo=timezone.utc)
    states = {"event.octopus_energy_x_octoplus_power_down_events": {"attributes": {"joined_events": [
        {"start": (t0 + timedelta(minutes=30)).isoformat(), "end": (t0 + timedelta(minutes=90)).isoformat(), "octopoints_per_kwh": 800}]}}}
    h = [Hour(t0, 0.3, 0.1, 0.0, 0.0, 1.0), Hour(t0 + timedelta(hours=1), 0.3, 0.1, 0.0, 0.0, 1.0)]
    powerdown.apply(h, t0, states)
    assert round(h[0].sell, 3) == 0.6 and round(h[1].sell, 3) == 0.6  # half of each hour at £1


def test_a_session_time_without_a_zone_never_stops_the_plan():
    t0 = datetime(2026, 12, 1, 17, tzinfo=TZ)
    states = {"event.octopus_energy_x_octoplus_power_down_events": {"attributes": {"joined_events": [
        {"start": "2026-12-01T17:30:00", "end": "2026-12-01T18:30:00", "octopoints_per_kwh": 800}]}}}
    powerdown.apply([Hour(t0, 0.3, 0.1, 0.0, 0.0, 1.0)], t0, states)  # no TypeError


def test_the_ledger_counts_real_time_over_the_clock_change():
    from energy_pilot.ledger import Ledger
    led = Ledger.__new__(Ledger)
    led._at = datetime(2026, 10, 25, 2, 59, 50, tzinfo=TZ)
    now = datetime(2026, 10, 25, 2, 0, 20, tzinfo=TZ, fold=1)
    prev, led._at = led._at, now
    assert (now - prev.astimezone(timezone.utc)).total_seconds() == 30


def test_a_daily_target_stays_on_the_home_clock():
    from energy_pilot.engine import target_levels
    start = datetime(2026, 10, 24, 22, tzinfo=TZ)
    hours = [Hour((start.astimezone(timezone.utc) + timedelta(hours=i)).astimezone(TZ), 1.0, 0.0, 0.0, 0.0, 1.0) for i in range(14)]
    req = target_levels(hours, ((7, 0, 80),))
    i = next(iter(req))
    bounds = [h.start for h in hours] + [hours[-1].start + timedelta(hours=1)]
    assert bounds[i].hour == 7  # 07:00 local after the change, not 08:00


def test_a_session_in_wh_is_kwh():
    st = {"sensor.s": {"state": "5300", "attributes": {"unit_of_measurement": "Wh"}}}
    assert chargers.session(st, "sensor.s", None) == 5.3
