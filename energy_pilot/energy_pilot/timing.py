"""How long the heavy parts take on this computer (#216): the last, the slowest and the middle of the last 50 runs -
in the diagnostics, so a slow app can be fixed where it really is slow. Only measured, nothing changes by it."""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from statistics import median
import time
from typing import Any, Iterator

_RUNS: dict[str, deque] = {}


def add(name: str, seconds: float) -> None:
    _RUNS.setdefault(name, deque(maxlen=50)).append(seconds)


@contextmanager
def measure(name: str) -> Iterator[None]:
    t0 = time.perf_counter()
    try:
        yield
    finally:
        add(name, time.perf_counter() - t0)


def view() -> dict[str, Any]:
    return {k: {"last_ms": round(v[-1] * 1000), "median_ms": round(median(v) * 1000), "max_ms": round(max(v) * 1000), "n": len(v)}
            for k, v in sorted(_RUNS.items()) if v}
