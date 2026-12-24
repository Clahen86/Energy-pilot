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
    out: dict[str, Any] = {k: {"last_ms": round(v[-1] * 1000), "median_ms": round(median(v) * 1000), "max_ms": round(max(v) * 1000), "n": len(v)}
                           for k, v in sorted(_RUNS.items()) if v}
    if _STALL["n"]:
        top = lambda c: [{"at": k, "n": n} for k, n in sorted(c.items(), key=lambda x: -x[1])[:12]]  # noqa: E731
        out["stalls"] = {"n": _STALL["n"], "longest_s": round(_STALL["longest"], 1), "loop": top(_STALL["loop"]),
                         "others": top(_STALL["others"])}
    return out


# The watch (#216, a Danish tester's app stood still up to 23 s - the companion gave up on it): a thread of its own
# sees when the app's loop hasn't moved for 2 s, and notes where it is - the loop's own place in the code and what the
# other threads are doing then (a plan thread that never lets go). Only the code's own places (file, function, line),
# nothing of the home's; in the diagnostics, so the slow part can be found and made fast.
STALL_S, _SAMPLE_S = 2.0, 0.5
_STALL: dict[str, Any] = {"n": 0, "longest": 0.0, "loop": {}, "others": {}}
_beat = [0.0]


def _where(frame: Any) -> str | None:
    """The innermost place in Energy Pilot's own code on this stack, with the place that called into it."""
    own = []
    while frame is not None:
        f = frame.f_code.co_filename
        if "energy_pilot" in f and "timing.py" not in f:
            own.append(f"{f.rsplit('/', 1)[-1]}:{frame.f_code.co_name}:{frame.f_lineno}")
        frame = frame.f_back
    if not own:
        return None
    return own[0] if len(own) == 1 else f"{own[0]} < {own[-1]}"


def watch(loop: Any) -> None:
    """Start the watch on this loop (once)."""
    import asyncio
    import sys
    import threading

    if getattr(watch, "on", False):
        return
    watch.on = True  # type: ignore[attr-defined]
    tid = threading.get_ident()

    async def beat() -> None:
        while True:
            _beat[0] = time.monotonic()
            await asyncio.sleep(0.25)

    loop.create_task(beat())

    def run() -> None:
        stalled_since = None
        while True:
            time.sleep(_SAMPLE_S)
            late = time.monotonic() - _beat[0]
            if _beat[0] == 0.0 or late < STALL_S:
                if stalled_since is not None:
                    _STALL["longest"] = max(_STALL["longest"], time.monotonic() - stalled_since)
                stalled_since = None
                continue
            if stalled_since is None:
                stalled_since = _beat[0]
                _STALL["n"] += 1
            try:
                frames = sys._current_frames()  # noqa: SLF001 - the one way to see where a thread is
                if (w := _where(frames.get(tid))):
                    _STALL["loop"][w] = _STALL["loop"].get(w, 0) + 1
                for t, fr in frames.items():
                    if t not in (tid, threading.get_ident()) and (w := _where(fr)):
                        _STALL["others"][w] = _STALL["others"].get(w, 0) + 1
                for c in (_STALL["loop"], _STALL["others"]):
                    if len(c) > 200:  # kept small: the least seen go
                        for k in sorted(c, key=c.get)[:100]:
                            c.pop(k, None)
            except Exception:  # noqa: BLE001 - only a watch
                pass

    threading.Thread(target=run, name="ep-stall-watch", daemon=True).start()
