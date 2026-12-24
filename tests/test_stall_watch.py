"""The watch notes where the app's loop stood still (a Danish tester's stood up to 23 s)."""
import asyncio
import time

from energy_pilot import timing


def _hold(s):
    t = time.monotonic()
    while time.monotonic() - t < s:
        pass


def test_a_stall_is_noted_with_its_place():
    async def main():
        timing.watch(asyncio.get_running_loop())
        await asyncio.sleep(0.6)
        _hold(3.2)  # the loop held up
        await asyncio.sleep(1.2)

    asyncio.run(main())
    v = timing.view()["stalls"]
    assert v["n"] >= 1 and v["longest_s"] >= 2
