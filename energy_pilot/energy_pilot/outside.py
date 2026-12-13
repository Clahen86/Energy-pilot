"""Something else is steering a battery Energy Pilot controls: an automation, the inverter's own schedule, the
supplier's app. Two would fight - each setting the battery back - so Energy Pilot steps aside instead: it only follows
that battery (planning in shadow) and says so, with one tap to take control back.

Two signs, both only while Energy Pilot controls the battery and nothing of its own explains them:
- the battery's own settings that Energy Pilot writes are changed by something else 3 times within 24 hours;
- the battery does what neither Energy Pilot's plan nor its own self-use would: it charges from the grid (more than
  1 kW in while the house buys more than 1 kW) or sells (more than 1 kW out while more than 1 kW goes to the grid)
  for 10 minutes while the plan holds it or runs it as normal - and its level moves the same way.

It ends by itself 48 hours after the last sign. Taking control back ignores the signs for 7 days.
"""

from __future__ import annotations

from typing import Any

CHANGES = 3  # settings changed by something else this many times …
CHANGES_S = 24 * 3600  # … within a day
SIDE_W = 1000.0  # charging from (or selling to) the grid: both the battery and the grid above 1 kW …
SIDE_S = 600  # … for 10 minutes
CLEAR_S = 48 * 3600  # it ends by itself this long after the last sign
IGNORE_S = 7 * 24 * 3600  # control taken back: signs ignored this long


class Watch:
    """The signs as they come, in memory (a restart starts counting afresh; what was found is kept in the settings)."""

    def __init__(self) -> None:
        self.changes: dict[str, list[float]] = {}
        self.runs: dict[str, dict[str, Any]] = {}

    def changed(self, part: str, now: float) -> bool:
        """A setting of this battery was changed by something else. True from the CHANGES-th time within a day."""
        seen = [t for t in self.changes.get(part, []) if now - t < CHANGES_S] + [now]
        self.changes[part] = seen
        return len(seen) >= CHANGES

    def acts(self, part: str, intent: str | None, power_w: float | None, grid_w: float | None, sun_w: float | None,
             soc: float | None, now: float) -> bool:
        """The battery charges from the grid or sells to it on its own, for SIDE_S, while the plan holds it or runs it
        as normal, and its level follows. power_w: + = charging; grid_w: + = buying."""
        kind = _kind(power_w, grid_w, sun_w) if intent in ("hold", "normal") and soc is not None else None
        run = self.runs.get(part)
        if kind is None:
            self.runs.pop(part, None)
            return False
        if run is None or run["kind"] != kind:
            self.runs[part] = {"kind": kind, "since": now, "soc": soc}
            return False
        moved = soc - run["soc"]
        return now - run["since"] >= SIDE_S and (moved > 0 if kind == "charge" else moved < 0)

    def forget(self, part: str) -> None:
        self.runs.pop(part, None)
        self.changes.pop(part, None)


def _kind(power_w: float | None, grid_w: float | None, sun_w: float | None) -> str | None:
    if power_w is None or grid_w is None:
        return None
    # (more charging than the sun gives: the grid fills it - not a hybrid storing the sun its AC side can't pass on)
    if power_w > SIDE_W and grid_w > SIDE_W and power_w > float(sun_w or 0.0):
        return "charge"
    if power_w < -SIDE_W and grid_w < -SIDE_W:
        return "sell"
    return None


def active(settings: dict[str, Any], part: str) -> dict[str, Any] | None:
    """What was found for this battery (since, last, why) while it stands - None when nothing is."""
    d = (settings.get("outside_control") or {}).get(part)
    return d if isinstance(d, dict) else None


def ignored(settings: dict[str, Any], part: str, now: float) -> bool:
    """Control was taken back: signs aren't listened to for IGNORE_S."""
    try:
        return now < float((settings.get("outside_ok") or {}).get(part) or 0)
    except (TypeError, ValueError):
        return False


def over(d: dict[str, Any], now: float) -> bool:
    """CLEAR_S have gone without a sign: Energy Pilot controls it again."""
    try:
        return now - float(d.get("last") or 0) > CLEAR_S
    except (TypeError, ValueError):
        return True
