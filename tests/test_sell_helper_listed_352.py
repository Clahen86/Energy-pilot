"""#352: an own helper for the feed-in price (spot less 5 øre, unit "kr") wasn't in the list and couldn't be picked."""

from types import SimpleNamespace

from energy_pilot.overview import Overview


def test_own_price_helpers_are_listed_not_picked():
    st = lambda u, n="": {"state": "0.8", "attributes": {"unit_of_measurement": u, "friendly_name": n}}  # noqa: E731
    ha = SimpleNamespace(states={"sensor.min_hjaelper": st("kr", "Min hjælper"),
                                 "input_number.salg_oere": st("øre"),
                                 "sensor.elpris_minus_5": st(""),
                                 "sensor.grid_power": st("W", "Grid price-ish power"),
                                 "sensor.temperatur": st("°C")})
    ov = Overview.__new__(Overview)
    ov.ha, ov.settings, ov.engine, ov.detected = ha, {}, None, {}
    rows = {r["entity_id"]: r for r in ov.candidates()["sell_price"]}
    assert {"sensor.min_hjaelper", "input_number.salg_oere", "sensor.elpris_minus_5"} <= set(rows)
    assert "sensor.grid_power" not in rows and "sensor.temperatur" not in rows
    assert not any(r["guess"] for r in rows.values())
