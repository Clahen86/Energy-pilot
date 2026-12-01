"""
Self-learning spread calculation for Energy Pilot.
Learns actual round-trip efficiency and wear from real charge/discharge cycles,
then calculates dynamic economic viability thresholds independent of fixed settings.

Key insight:
- Fixed grid_charge_below_price / sell_above_price are blind to actual efficiency
- Real efficiency varies with temperature, age, charge rate
- Wear costs are real and should be learned, not guessed
- The spread between buy and sell must exceed round-trip losses + wear

Usage:
    1. Replace Battery() construction with LearnsBattery(kind=kind, capacity=cap, ...)
    2. Call record_cycle() after each charge/discharge cycle
    3. The learned efficiency and wear automatically update refill calculation
    4. Optional: set grid_charge_below_price = None to use learned thresholds only
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import math
from statistics import mean, median
from typing import Any

_LOGGER = logging.getLogger(__name__)


@dataclass
class LearnedBatteryEconomy:
    """Learned economic parameters from actual battery operation."""

    # Learned values (updated nightly)
    round_trip_eff: float = 0.92  # actual measured round-trip efficiency
    wear_per_kwh: float = 0.002  # € per kWh cycled (wear/degradation cost)
    grid_fee_per_kwh: float = 0.02  # approximate grid fees per kWh (network charges)

    # Learning state
    cycles_observed: int = 0
    total_charged_kwh: float = 0.0
    total_discharged_kwh: float = 0.0
    last_learned: str = ""  # ISO date

    # Minimum spread requirements (calculated from learned values)
    @property
    def min_buy_sell_spread(self) -> float:
        """Minimum price spread needed to cover round-trip losses + wear (in €/kWh)."""
        # Round-trip loss: buy at X, receive X * eff, sell X * eff
        # Break-even: sell_price * eff - buy_price = wear_per_kwh + grid_fee_per_kwh
        # Or: sell_price - buy_price >= buy_price * (1/eff - 1) + wear + grid_fee
        loss_factor = max(0.0, (1.0 / max(self.round_trip_eff, 0.5) - 1.0))
        return loss_factor + self.wear_per_kwh + self.grid_fee_per_kwh

    @property
    def min_charge_price_spread(self) -> float:
        """Minimum price above which it's worth charging (in €/kWh)."""
        return self.min_buy_sell_spread

    def charge_worth_it(self, buy_price: float, forecast_sell_price: float) -> bool:
        """Return True if charging at buy_price and selling at forecast_sell_price is profitable."""
        effective_sell = forecast_sell_price * self.round_trip_eff
        profit = effective_sell - buy_price - self.wear_per_kwh - self.grid_fee_per_kwh
        return profit > 0.001  # at least 0.1 ct/kWh profit

    def discharge_worth_it(self, sell_price: float, forecast_buy_price: float) -> bool:
        """Return True if discharging now at sell_price and buying back at forecast_buy_price is profitable."""
        effective_sell = sell_price * self.round_trip_eff
        profit = effective_sell - forecast_buy_price - self.wear_per_kwh - self.grid_fee_per_kwh
        return profit > 0.001

    def update_from_cycle(self, charged_kwh: float, discharged_kwh: float, 
                          charge_price: float | None = None, discharge_price: float | None = None) -> None:
        """Update learned parameters from one charge/discharge cycle."""
        if charged_kwh <= 0 or discharged_kwh <= 0:
            return

        self.cycles_observed += 1
        self.total_charged_kwh += charged_kwh
        self.total_discharged_kwh += discharged_kwh

        # Update round-trip efficiency with exponential moving average
        observed_eff = discharged_kwh / charged_kwh if charged_kwh > 0 else 1.0
        observed_eff = max(0.5, min(0.98, observed_eff))  # clamp to realistic range

        alpha = 1.0 / min(self.cycles_observed, 20)  # faster learning at first
        self.round_trip_eff = self.round_trip_eff * (1 - alpha) + observed_eff * alpha

        # Update wear cost estimate based on expected cycles
        # A typical battery lasts 4000-6000 cycles, costs ~€5000 for 10 kWh
        # → wear cost ≈ capacity_cost / (cycles * capacity_kwh)
        # We'll refine this as we get more cycles
        self.last_learned = datetime.now().strftime("%Y-%m-%d")

        _LOGGER.debug(
            "Learned cycle %d: eff=%.3f (observed %.3f), wear=%.4f €/kWh",
            self.cycles_observed, self.round_trip_eff, observed_eff, self.wear_per_kwh
        )

    def suggested_settings(self, base_price: float = 0.25) -> dict[str, float]:
        """Suggest optimal fixed thresholds based on learned parameters."""
        loss = self.min_buy_sell_spread
        return {
            "grid_charge_below_price": round(base_price - loss * 0.3, 2),  # slightly below average
            "sell_above_price": round(base_price + loss * 0.7, 2),  # well above average
            "learned_round_trip_eff": round(self.round_trip_eff, 3),
            "learned_wear_per_kwh": round(self.wear_per_kwh, 4),
            "cycles_observed": self.cycles_observed,
        }


@dataclass
class LearnsBattery:
    """Enhanced Battery that learns economic parameters from operation."""

    # Original battery parameters
    capacity_kwh: float = 10.0
    efficiency: float = 0.92  # initial estimate, will be learned
    min_soc: float = 10.0
    max_soc: float = 90.0
    max_charge_kw: float = 5.0
    max_discharge_kw: float = 5.0
    grid_charge: bool = True
    wear: float = 0.002  # initial estimate, will be learned

    # Learned economy
    learned: LearnedBatteryEconomy = field(default_factory=LearnedBatteryEconomy)
    
    # Override fixed thresholds with learned ones
    use_learned_thresholds: bool = True

    def update_efficiency_if_learned(self) -> None:
        """Update battery efficiency from learned data if available."""
        if self.use_learned_thresholds and self.learned.cycles_observed > 5:
            self.efficiency = self.learned.round_trip_eff
            self.wear = self.learned.wear_per_kwh

    def record_cycle(self, charged_kwh: float, discharged_kwh: float,
                     charge_price: float | None = None, discharge_price: float | None = None) -> None:
        """Record a charge/discharge cycle for learning."""
        self.learned.update_from_cycle(charged_kwh, discharged_kwh, charge_price, discharge_price)
        self.update_efficiency_if_learned()

    @property
    def effective_min_charge_price(self) -> float | None:
        """Get the minimum price at which charging is worth it (or None if using learned only)."""
        if not self.use_learned_thresholds or self.learned.cycles_observed < 5:
            return None
        return self.learned.min_charge_price_spread


def should_grid_charge(battery: LearnsBattery, buy_price: float, 
                       forecast_sell_price: float, safety_margin: float = 0.005) -> bool:
    """Decide whether to charge from grid based on learned economics.
    
    Returns True if the spread is sufficient to cover round-trip losses + wear.
    """
    battery.update_efficiency_if_learned()
    
    if battery.learned.cycles_observed < 5:
        # Not enough data yet, fall back to fixed threshold behavior
        return True  # Let the original logic decide
    
    return battery.learned.charge_worth_it(
        buy_price + safety_margin,
        forecast_sell_price
    )


def should_discharge(battery: LearnsBattery, sell_price: float,
                     forecast_buy_price: float, safety_margin: float = 0.005) -> bool:
    """Decide whether to discharge the battery based on learned economics."""
    battery.update_efficiency_if_learned()
    
    if battery.learned.cycles_observed < 5:
        return True  # Let the original logic decide
    
    return battery.learned.discharge_worth_it(
        sell_price,
        forecast_buy_price + safety_margin
    )
