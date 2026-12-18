"""#119: the plan slot by slot for the companion's plan sensor."""

from energy_pilot.web import _forecast


def test_forecast_in_kw_per_slot():
    b = {"slot_min": 15, "steps": [{"t": "2026-12-18T17:00:00+01:00", "soc": 60, "grid": 0.5, "sun": 0.0, "house": 0.25, "price": 0.3}]}
    assert _forecast(b) == [{"t": "2026-12-18T17:00:00+01:00", "soc": 60.0, "battery_kw": 1.0, "grid_kw": 2.0,
                             "house_kw": 1.0, "sun_kw": 0.0, "price": 0.3}]
    assert len(_forecast({"slot_min": 15, "steps": [{"t": "x", "soc": 1}] * 200})) == 96
