"""How long the inverter and the charger take to react - measured here, shared, and used to wait long enough.

Each command that should change the power (the self-test's steps, the car told to start) is timed until the power
really moved. The middle of this home's last times goes out with the daily line (telemetry "learned.react"); the
worker keeps, per inverter profile and per charger, how long the slow ones of that kind take (common "react"). The
self-test and the car's "nothing flows" check then wait that long before they call it a failure - never shorter than
before, and never more than a quarter of an hour. Nothing to set.
"""

from __future__ import annotations

from statistics import median
from typing import Any

KEEP = 10
MAX_WAIT_S = 900


def seen(state: dict[str, Any], part: str, secs: float, kind: str | None = None) -> None:
    """One reaction time (seconds) for "battery" or "car". kind: the inverter profile or charger it was measured on -
    new kit starts the times afresh."""
    if not 0 <= secs <= 3600:
        return
    r = state.setdefault("react", {})
    kinds = state.setdefault("react_kind", {})
    if kind and kinds.get(part) not in (None, kind):
        r[part] = []
    if kind:
        kinds[part] = kind
    r[part] = (list(r.get(part) or []) + [round(float(secs))])[-KEEP:]


def mine(state: dict[str, Any]) -> dict[str, int]:
    """This home's middle reaction time per part - only with at least three times seen."""
    return {p: int(median(v)) for p, v in (state.get("react") or {}).items() if isinstance(v, list) and len(v) >= 3}


def key(part: str, kind: str | None) -> str | None:
    """The worker's key: "battery|<profile>" or "car|<charger platform>"."""
    return f"{part}|{kind}" if kind else None


def wait(default_s: float, settings: dict[str, Any], k: str | None) -> float:
    """How long to wait for a reaction: the default, or longer when homes with the same kit are seen to take longer
    (1.5 x their slow end) - at most MAX_WAIT_S."""
    common = ((settings.get("community") or {}).get("common") or {}).get("react") or {}
    e = common.get(k) if k else None
    try:
        slow = float((e or {}).get("p90") or 0)
    except (TypeError, ValueError):
        slow = 0.0
    return max(default_s, min(MAX_WAIT_S, round(1.5 * slow)))
