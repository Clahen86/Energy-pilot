"""#337: the savings for a spreadsheet - a day a row (two years) or an hour a row (the last 90 days)."""

from datetime import datetime, timedelta, timezone

from energy_pilot.ledger import HOURS_KEEP_D, Ledger

T = datetime(2026, 12, 24, 10, tzinfo=timezone.utc)


def _run(led, minutes, flow, price=2.0, start=T):
    t = start
    led.tick(t, flow, price, 0.5, 10, 10, 1.0, "free")
    for _ in range(minutes):
        t += timedelta(minutes=1)
        led.tick(t, flow, price, 0.5, 10, 10, 1.0, "free")


def test_days_and_hours_add_up(tmp_path):
    led = Ledger(tmp_path)
    _run(led, 119, {"battery": -1000, "pv": 0, "house": 1000, "grid": 0, "soc": 60})  # the battery covers 1 kW for 2 h (a step counts in the hour it ends)
    hours = led.state["hours"]
    assert sorted(hours) == ["2026-12-24T10:00", "2026-12-24T11:00"]
    day = led.state["days"]["2026-12-24"]
    assert abs(sum(h["saved"] for h in hours.values()) - day["saved"]) < 0.01
    lines = led.csv("hour").splitlines()
    assert lines[0].startswith("hour;saved;cost") and len(lines) == 3 and lines[1].startswith("2026-12-24T10:00;")
    d = led.csv("day", comma=True).splitlines()
    assert d[0].startswith("date;saved;") and d[1].startswith("2026-12-24;") and "," in d[1].split(";")[1]


def test_old_hours_are_dropped(tmp_path):
    led = Ledger(tmp_path)
    led.state["hours"] = {"2026-01-01T00:00": {"saved": 1.0}}
    led._trim(T)
    assert "2026-01-01T00:00" not in led.state["hours"] and HOURS_KEEP_D == 90


def test_empty_file_has_its_header(tmp_path):
    assert Ledger(tmp_path).csv("day").startswith("date;saved;")
