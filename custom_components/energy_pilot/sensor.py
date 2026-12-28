"""What the engine decides, the price now, the battery's target, what the plan saves, what it learned yesterday."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfEnergy
from homeassistant.util import dt as dt_util

from .entity import CarEntity, PilotEntity, cars


async def async_setup_entry(hass, entry, add):
    p = entry.runtime_data
    add([Decision(p), PriceNow(p), Target(p), Saving(p), Yesterday(p),
         Saved(p, "saved_today", "today"), Saved(p, "saved_month", "month"), Saved(p, "saved_year", "year"),
         Saved(p, "saved_total", "total"), BatteryCost(p),
         NextSlot(p, "next_battery_charge", "charge"), NextSlot(p, "next_car_charge", "car"), NextSlot(p, "next_battery_sell", "export"),
         Cheapest(p), Runtime(p), Energy(p, "house_today", lambda d: d.get("house_today")),
         Energy(p, "solar_forecast_today", lambda d: (d.get("solar") or {}).get("solar_today")),
         Energy(p, "solar_forecast_tomorrow", lambda d: (d.get("solar") or {}).get("solar_tomorrow")),
         PriceLevel(p), BatteryHealth(p)] + [CarNext(p, c) for c in cars(p)])


def _hours(d: dict) -> list[tuple[datetime, dict]]:
    """The plan's coming slots (the one now included), as times."""
    out = []
    now = dt_util.now()
    hours = (d.get("plan") or {}).get("hours") or []
    for i, h in enumerate(hours):
        t = dt_util.parse_datetime(str(h.get("t")))
        nxt = dt_util.parse_datetime(str(hours[i + 1]["t"])) if i + 1 < len(hours) else None
        if t and (nxt or t) > now:
            out.append((t, h))
    return out


class NextSlot(PilotEntity, SensorEntity):
    """When the plan next charges the battery from the grid, charges the car, or sells from the battery - for your own
    automations. Empty when nothing is planned in the coming hours."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, p, key, flag):
        super().__init__(p, key)
        self.flag = flag

    def _on(self, h: dict) -> bool:
        # The first car's "Next car charge" carries its name: only its own slots, not charger 2's (#274) - an older
        # Energy Pilot without car_parts: any car, as before
        if self.flag == "car" and isinstance(h.get("car_parts"), list):
            return "car" in h["car_parts"]
        return bool(h.get(self.flag))

    def _block(self):
        slots = _hours(self.d)
        for i, (t, h) in enumerate(slots):
            if self._on(h):
                j = i
                while j + 1 < len(slots) and self._on(slots[j + 1][1]):
                    j += 1
                step = (slots[1][0] - slots[0][0]) if len(slots) > 1 else None
                end = slots[j + 1][0] if j + 1 < len(slots) else (slots[j][0] + step if step else None)
                return t, end, slots[j][1]
        return None

    @property
    def native_value(self):
        b = self._block()
        return b[0] if b else None

    @property
    def extra_state_attributes(self):
        b = self._block()
        if not b:
            return {"until": None}
        out = {"until": b[1].isoformat() if b[1] else None}
        if b[2].get("soc") is not None:
            out["battery_level"] = b[2]["soc"]
        return out


class Runtime(PilotEntity, SensorEntity):
    """How long the battery lasts without power from the grid (Energy Pilot's runtime.py): the time it reaches its
    lowest level. Empty when it lasts beyond the plan. The plan's lowest level, when it is full, the cheap charging and
    a storm on its way as attributes - for your own automations ("tell me if it won't last till morning")."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:battery-clock"

    def __init__(self, p):
        super().__init__(p, "battery_runtime")

    @property
    def _r(self):
        return self.d.get("runtime") or {}

    @property
    def native_value(self):
        return dt_util.parse_datetime(str(self._r.get("until"))) if self._r.get("until") else None

    @property
    def extra_state_attributes(self):
        r = self._r
        return {"hours": r.get("hours"), "lasts_beyond": r.get("beyond"), "house_kw": r.get("house_kw"),
                "lowest_soc": (r.get("low") or {}).get("soc"), "lowest_at": (r.get("low") or {}).get("t"),
                "full_at": r.get("full"), "cheap_from": (r.get("cheap") or {}).get("from"), "cheap_to": (r.get("cheap") or {}).get("to"),
                "storm": r.get("storm")}


class Cheapest(PilotEntity, SensorEntity):
    """The start of the next of the cheapest hours (for the dishwasher and the like) - all of them as an attribute."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, p):
        super().__init__(p, "cheapest_hour")

    def _coming(self):
        now = dt_util.now()
        ts = [dt_util.parse_datetime(str(t)) for t in (self.d.get("plan") or {}).get("cheapest") or []]
        return sorted(t for t in ts if t and t.timestamp() + 3600 > now.timestamp())

    @property
    def native_value(self):
        # The cheapest of them (Energy Pilot 0.127+), not the first in time; an older Energy Pilot: the first
        one = dt_util.parse_datetime(str((self.d.get("plan") or {}).get("cheapest_one") or ""))
        if one and one.timestamp() + 3600 > dt_util.now().timestamp():
            return one
        c = self._coming()
        return c[0] if c else None

    @property
    def extra_state_attributes(self):
        return {"hours": [t.isoformat() for t in self._coming()]}


class Energy(PilotEntity, SensorEntity):
    """The house's use today so far, and the solar forecast for today and tomorrow (kWh)."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1

    def __init__(self, p, key, get):
        super().__init__(p, key)
        self.get = get
        # (no state class for house_today: it is today's use so far plus the forecast for the rest of the day, so it
        # can go down - as "total_increasing" Home Assistant took every dip for a new meter and its statistics counted
        # 60-127 kWh a day)

    @property
    def native_value(self):
        v = self.get(self.d)
        return round(float(v), 2) if isinstance(v, (int, float)) else None


class Decision(PilotEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["discharge", "charge", "grid", "hold", "export"]

    def __init__(self, p):
        super().__init__(p, "decision")

    @property
    def native_value(self):
        kind = (self.d.get("decision") or {}).get("kind")
        # A state Home Assistant doesn't know is refused, and the sensor would keep showing the last one.
        return kind if kind in self._attr_options else None

    @property
    def extra_state_attributes(self):
        dec = self.d.get("decision") or {}
        return {"text": dec.get("text"), "reason": dec.get("reason")}


class PriceNow(PilotEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY

    def __init__(self, p):
        super().__init__(p, "price_now")

    @property
    def native_unit_of_measurement(self):
        return f"{self.d.get('currency') or 'DKK'}/kWh"

    @property
    def native_value(self):
        return (self.d.get("price") or {}).get("now")


class Target(PilotEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, p):
        super().__init__(p, "battery_target")

    @property
    def native_value(self):
        return (self.d.get("decision") or {}).get("target")


class Saving(PilotEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY

    def __init__(self, p):
        super().__init__(p, "plan_saving")

    @property
    def native_unit_of_measurement(self):
        return self.d.get("currency") or "DKK"

    @property
    def native_value(self):
        return (self.d.get("engine") or {}).get("saving")

    # The plan slot by slot (t, soc, battery_kw, grid_kw, house_kw, sun_kw, price) for your own graphs - not kept in
    # the history (it changes every few minutes)
    _unrecorded_attributes = frozenset({"forecast"})

    @property
    def extra_state_attributes(self):
        return {"forecast": (self.d.get("engine") or {}).get("forecast") or []}


class Yesterday(PilotEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY

    def __init__(self, p):
        super().__init__(p, "saved_yesterday")

    @property
    def native_unit_of_measurement(self):
        return self.d.get("currency") or "DKK"

    @property
    def native_value(self):
        y = (((self.d.get("engine") or {}).get("learning") or {}).get("yesterday") or {})
        return y.get("saving")


class Saved(PilotEntity, SensorEntity):
    """Measured: what the battery saved today / this month / this year / in all."""

    _attr_device_class = SensorDeviceClass.MONETARY

    def __init__(self, p, key, period):
        super().__init__(p, key)
        self.period = period
        if period == "total":
            self._attr_state_class = SensorStateClass.TOTAL  # only "in all" never starts over

    @property
    def native_unit_of_measurement(self):
        return self.d.get("currency") or "DKK"

    @property
    def native_value(self):
        return (self.d.get("ledger") or {}).get(self.period)


class BatteryCost(PilotEntity, SensorEntity):
    """What the power in the battery cost per kWh."""

    _attr_suggested_display_precision = 2

    def __init__(self, p):
        super().__init__(p, "battery_cost")

    @property
    def native_unit_of_measurement(self):
        return f"{self.d.get('currency') or 'DKK'}/kWh"

    @property
    def native_value(self):
        return (self.d.get("ledger") or {}).get("avg_cost")

    @property
    def extra_state_attributes(self):
        g = self.d.get("ledger") or {}
        return {"kwh": g.get("battery_kwh", g.get("stored_kwh")), "source": g.get("avg_source")}


class PriceLevel(PilotEntity, SensorEntity):
    """The price now against today's and tomorrow's: cheap, normal or dear - for the washing machine and the like."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["cheap", "mid", "dear"]
    _attr_icon = "mdi:cash-clock"

    def __init__(self, p):
        super().__init__(p, "price_level")

    @property
    def native_value(self):
        now, plan = (self.d.get("price") or {}).get("now"), self.d.get("plan") or {}
        lo, hi = plan.get("price_min"), plan.get("price_max")
        if now is None or lo is None or hi is None:
            return None
        x = (now - lo) / max(0.01, hi - lo)
        return "cheap" if x < 0.33 else "mid" if x < 0.66 else "dear"

    @property
    def extra_state_attributes(self):
        plan = self.d.get("plan") or {}
        return {"price_min": plan.get("price_min"), "price_max": plan.get("price_max")}


class BatteryHealth(PilotEntity, SensorEntity):
    """What the battery really holds against its label, learned from its own charging - empty until it has learned."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:battery-heart-variant"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, p):
        super().__init__(p, "battery_health")

    @property
    def native_value(self):
        return (self.d.get("battery_health") or {}).get("pct")

    @property
    def extra_state_attributes(self):
        h = self.d.get("battery_health") or {}
        return {"learned_kwh": h.get("learned_kwh"), "nominal_kwh": h.get("nominal_kwh")}


class CarNext(CarEntity, SensorEntity):
    """When the plan next charges this car (for your own automations); empty when nothing is planned."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, p, car):
        super().__init__(p, "next_charge", car)

    def _block(self):
        now = dt_util.now()
        ts = sorted(t for t in (dt_util.parse_datetime(str(x)) for x in self.car.get("hours") or []) if t)
        if not ts:
            return None
        step = min((b - a for a, b in zip(ts, ts[1:])), default=None) or timedelta(hours=1)
        ts = [t for t in ts if t + step > now]
        if not ts:
            return None
        end = ts[0]
        for t in ts[1:]:
            if t - end > step:
                break
            end = t
        return ts[0], end + step

    @property
    def native_value(self):
        b = self._block()
        return b[0] if b else None

    @property
    def extra_state_attributes(self):
        b = self._block()
        return {**self._attr_extra_state_attributes, "until": b[1].isoformat() if b else None,
                "need_kwh": self.car.get("need_kwh"), "battery_level": self.car.get("soc")}
