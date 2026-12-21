"""#268: "Sun only" with a Zappi switched it to Fast - the full 7 kW, the rest bought or taken from the house battery."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from energy_pilot import adapters
from energy_pilot.engine import Hour, plan_car, sun_car_kw

Z = ["select.zappi_glo_myenergi_zappi_1_charge_mode", "number.zappi_glo_myenergi_zappi_1_minimum_green_level"]


def test_zappi_sun_only_is_eco_plus_never_fast():
    calls = adapters.charger_sun("myenergi", Z)
    assert calls == [{"domain": "select", "service": "select_option",
                      "data": {"entity_id": Z[0], "option": "re:^eco\\+"}}] or calls[0]["data"]["entity_id"] == Z[0]
    assert "fast" not in str(calls).lower()
    assert adapters.charger_sun("easee", ["switch.x"]) == []  # no own sun mode: Energy Pilot follows the sun itself


def test_sun_only_plan_counts_the_surplus_alone():
    now = datetime(2026, 12, 22, 9, tzinfo=ZoneInfo("Australia/Sydney"))
    h = Hour(now + timedelta(hours=2), 0.13, 0.05, 1.3, 5.1)  # 3.8 kW over the house
    assert sun_car_kw(h, 7.4) == 3.8
    assert sun_car_kw(Hour(now, 0.1, 0.0, 2.0, 1.0), 7.4) == 0.0
    hours = [Hour(now + timedelta(hours=i), 0.13, 0.05, 1.3, 5.1 if 2 <= i <= 6 else 0.2) for i in range(12)]
    chosen = plan_car(hours, 9.4, 7.4, None, now, solar_only=True, kw_of=lambda x: sun_car_kw(x, 7.4))
    assert len(chosen) == 3  # 9.4 kWh at 3.8 kW of surplus an hour: three sunny hours, not one at 7.4 kW
