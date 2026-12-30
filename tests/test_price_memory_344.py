"""#344: a power cut, Home Assistant up before the router - Octopus Energy's integration never came back, and Energy
Pilot had no prices and no plan for hours. The last days' prices stand in until it's back, and it is named."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot.overview import Overview
from energy_pilot.pricememo import PriceMemory, integration_name

TZ = ZoneInfo("Europe/London")


def go_day(day):
    """Octopus Go: 8p from 00:30 to 05:30, 27p the rest - half hours"""
    t0 = datetime(day.year, day.month, day.day, tzinfo=TZ)
    return {t0 + timedelta(minutes=30 * i): (0.08 if 1 <= i < 11 else 0.27) for i in range(48)}


def test_remembers_and_fills_today_and_tomorrow(tmp_path):
    now = datetime(2026, 12, 24, 18, 0, tzinfo=TZ)
    m = PriceMemory(tmp_path / "p.json")
    m.keep(go_day(now.date() - timedelta(days=1)), "sensor.octopus_energy_x_current_rate", now - timedelta(days=1))
    m.save()
    m2 = PriceMemory(tmp_path / "p.json")  # after a restart
    got = m2.fill(now, TZ)
    assert len(got) == 96 and m2.entity == "sensor.octopus_energy_x_current_rate"
    assert got[datetime(2026, 12, 25, 2, 0, tzinfo=TZ)] == 0.08 and got[datetime(2026, 12, 24, 19, 0, tzinfo=TZ)] == 0.27


def test_too_old_or_too_little_is_not_used(tmp_path):
    now = datetime(2026, 12, 24, 18, 0, tzinfo=TZ)
    m = PriceMemory(tmp_path / "p.json")
    m.keep({k: v for i, (k, v) in enumerate(go_day(now.date() - timedelta(days=1)).items()) if i < 10}, None, now)
    assert m.fill(now, TZ) == {}  # 10 half hours aren't a day
    m.keep(go_day(now.date() - timedelta(days=9)), None, now)
    assert m.fill(now, TZ) == {}  # let go after a week


def test_integration_name():
    assert integration_name("octopus_energy") == "Octopus Energy" and integration_name(None) is None


def test_the_plan_gets_them_when_the_sensor_is_gone(tmp_path):
    class HA:
        states = {"sensor.octopus_energy_x_current_rate": {"state": "unavailable", "attributes": {}}}
        config = {"time_zone": "Europe/London"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": {}}))
    now = datetime.now(TZ)
    m = PriceMemory(tmp_path / "energy_pilot_prices.json")
    m.keep(go_day(now.date() - timedelta(days=1)), "sensor.octopus_energy_x_current_rate", now)
    m.save()
    ov = Overview(HA(), tmp_path)
    ov.plan()
    assert ov.price_info.get("remembered") and ov.price_info.get("gone") == "Octopus Energy"
    assert not ov.price_info.get("none") and len(ov.fine_prices) == 96


def test_billed_per_hour_the_price_now_is_the_hours_average(tmp_path):
    # a meter that can't measure quarters: "price now" is the hour's average, as the plan uses it
    class HA:
        states = {}
        config = {"time_zone": "Europe/Copenhagen"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": {}, "price_hourly": True}))
    ov = Overview(HA(), tmp_path)
    tz = ZoneInfo("Europe/Copenhagen")
    h = datetime.now(tz).replace(minute=0, second=0, microsecond=0)
    ov.fine_prices = {h: 1.45, h + timedelta(hours=1): 1.2}
    assert ov._hourly_now() == 1.45


def test_the_memory_and_the_price_history_keep_their_own_files(tmp_path):
    # 1.47.0-1.48.2 kept both in energy_pilot_prices.json: each save wiped the other's (#350)
    import json

    from energy_pilot.blend import PriceModel

    old = tmp_path / "energy_pilot_prices.json"
    old.write_text(json.dumps({"prices": {"2026-12-24T10:00:00+01:00": 0.27, "2026-12-24T10:15:00+01:00": 0.28}, "entity": "sensor.p"}))
    pm = PriceModel(tmp_path)
    assert pm.hist == {"2026-12-24T10": 0.27}  # the history taken back from the memory's week
    m = PriceMemory(tmp_path / "energy_pilot_price_memory.json")
    assert len(m.prices) == 2 and m.entity == "sensor.p"  # and the memory from the old file the first time
    m.save()
    pm.save()
    assert json.loads((tmp_path / "energy_pilot_price_memory.json").read_text())["prices"]
    assert json.loads(old.read_text())["hist"]


def test_no_price_chosen_says_so_not_isnt_answering_439(tmp_path):
    class HA:
        states = {}  # the price sensor remembered is no longer there at all, and none is picked
        config = {"time_zone": "Europe/London"}

    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({"roles": {}}))
    now = datetime.now(TZ)
    m = PriceMemory(tmp_path / "energy_pilot_prices.json")
    m.keep(go_day(now.date() - timedelta(days=1)), "sensor.old_price", now)
    m.save()
    ov = Overview(HA(), tmp_path)
    ov.plan()
    assert ov.price_info.get("unchosen") and not ov.price_info.get("gone")
