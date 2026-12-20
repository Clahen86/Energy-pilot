"""#275: the feed-in price picker listed power sensors ("grid export power") and not the price sensors."""
import json

from energy_pilot.overview import Overview


class HA:
    def __init__(self, states):
        self.states = states


def test_feed_in_price_offers_prices_not_watts(tmp_path):
    states = {
        "sensor.p1_meter_export_power": {"state": "0", "attributes": {"unit_of_measurement": "W", "device_class": "power"}},
        "sensor.p1_meter_export_energy": {"state": "120", "attributes": {"unit_of_measurement": "kWh", "device_class": "energy"}},
        "sensor.entso_e_current_price": {"state": "0.11", "attributes": {"unit_of_measurement": "EUR/kWh"}},
        "sensor.amber_feed_in_price": {"state": "0.05", "attributes": {"unit_of_measurement": "AUD/kWh"}},
    }
    (tmp_path / "energy_pilot_settings.json").write_text(json.dumps({}))
    rows = {r["entity_id"]: r["guess"] for r in Overview(HA(states), tmp_path).candidates()["sell_price"]}
    assert rows == {"sensor.entso_e_current_price": False, "sensor.amber_feed_in_price": True}
    price = {r["entity_id"] for r in Overview(HA(states), tmp_path).candidates()["price"]}
    assert "sensor.p1_meter_export_power" not in price
