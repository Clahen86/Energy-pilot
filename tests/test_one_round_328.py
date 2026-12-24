"""#328: two control rounds at once (the minute's, a new plan's) both read the last order before either kept its own -
a near-same power was written twice within seconds. One round at a time."""
import asyncio

from energy_pilot.control import Controller


def test_rounds_wait_for_each_other():
    c = Controller.__new__(Controller)
    seen, inside = [], [0]

    async def _tick(parts=None):
        inside[0] += 1
        seen.append(inside[0])
        await asyncio.sleep(0.01)
        inside[0] -= 1

    c._tick = _tick

    async def main():
        await asyncio.gather(c.tick(), c.tick(("battery",)), c.tick())

    asyncio.run(main())
    assert seen == [1, 1, 1]
