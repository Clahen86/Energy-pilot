"""#145: the official Tibber price sensor (named in the home's language, prices only through its action) is found."""
import asyncio

from energy_pilot.detect import detect


class HA:
    def __init__(self, entities, states):
        self.entities, self.states = entities, states

    async def command(self, msg):
        return {"config/entity_registry/list": self.entities, "config/device_registry/list": [],
                "energy/get_prefs": {}}[msg["type"]]


def test_tibber_dutch_name_found():
    e = "sensor.garage_brugstraat_4_elektriciteitsprijs"
    ents = [{"entity_id": e, "platform": "tibber"}]
    states = {e: {"state": "0.27", "attributes": {"unit_of_measurement": "EUR/kWh", "max_price": 0.31}}}
    found = asyncio.run(detect(HA(ents, states)))
    assert found["price"]["entity_id"] == e
