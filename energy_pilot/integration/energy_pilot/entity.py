"""Common base: one device, "Energipilot"."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, Pilot


# The first car's entities and their extra-car names, "{car}: …" (#274)
NAMED = {"next_car_charge": "car_next_charge", "charge_now": "car_charge_now", "next_trip": "car_next_trip",
         "ready_at": "car_ready_at", "at_most": "car_at_most", "charge_to": "car_charge_to", "car_in": "car_car_in"}


def main_car_name(pilot: Pilot) -> str:
    """The first car's name: the car picked in its charger, else the device its level comes from - or ""."""
    ev = (pilot.data or {}).get("ev") or {}
    c = ev.get("car") or {}
    return next((x.get("name") for x in c.get("choices") or [] if x.get("id") == c.get("id")), "") or ev.get("name") or ""


class PilotEntity(CoordinatorEntity[Pilot]):
    _attr_has_entity_name = True

    def __init__(self, pilot: Pilot, key: str) -> None:
        super().__init__(pilot)
        self._attr_translation_key = key
        self._attr_unique_id = f"{DOMAIN}_{key}"
        if key in NAMED and (name := main_car_name(pilot)):
            # the first car's entities named after it too ("Polestar 4: Charge now"), like the extra cars' - the ids
            # stay as they are, so dashboards and automations go on working
            self._attr_translation_key = NAMED[key]
            self._attr_translation_placeholders = {"car": name}
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, "pilot")}, name="Energy Pilot", manufacturer="Energy Pilot")

    @property
    def d(self) -> dict:
        return self.coordinator.data or {}

    @property
    def s(self) -> dict:
        return self.d.get("settings_full") or {}


def cars(pilot: Pilot) -> list[dict]:
    """The extra cars (charger 2, 3 …) as the app shows them."""
    return (pilot.data or {}).get("cars") or []


class CarEntity(PilotEntity):
    """One of an extra car's entities: the same as the first car's, named after the car ("Tesla: Charge now")."""

    def __init__(self, pilot: Pilot, key: str, car: dict) -> None:
        super().__init__(pilot, f"car_{key}")
        self.n = car["n"]
        self._attr_unique_id = f"{DOMAIN}_car{self.n}_{key}"
        self._attr_translation_placeholders = {"car": car.get("name") or f"Car {self.n}"}
        self._attr_extra_state_attributes = {"ep_car": self.n, "ep_key": key}  # the dashboard card finds its buttons by these

    @property
    def car(self) -> dict:
        return next((c for c in self.d.get("cars") or [] if c.get("n") == self.n), {})

    async def send(self, body: dict) -> None:
        await self.coordinator.post("/api/charger", {"n": self.n, **body})
