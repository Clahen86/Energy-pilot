"""#216: the plan runs in a thread - the app answers meanwhile; settings saved from it are saved in the loop."""
import asyncio
import threading
import time

from energy_pilot import safefile
from energy_pilot.engine import Engine
from energy_pilot.overview import Overview


def _eng(work):
    e = Engine.__new__(Engine)
    e.run = work
    return e


def test_the_loop_answers_while_it_plans():
    async def go():
        e = _eng(lambda: time.sleep(0.3) or {"ok": 1})
        ticks = 0

        async def tick():
            nonlocal ticks
            for _ in range(10):
                await asyncio.sleep(0.01)
                ticks += 1
        res, _ = await asyncio.gather(e.run_async(), tick())
        return res, ticks
    res, ticks = asyncio.run(go())
    assert res == {"ok": 1} and ticks == 10


def test_a_read_while_home_assistant_changed_is_tried_again():
    n = []

    def work():
        n.append(1)
        if len(n) == 1:
            raise RuntimeError("dictionary changed size during iteration")
        return {"ok": 2}
    assert asyncio.run(_eng(work).run_async()) == {"ok": 2} and len(n) == 2


def test_several_changes_make_one_waiting_plan():
    n = []

    async def go():
        e = _eng(lambda: n.append(1) or time.sleep(0.05))
        for _ in range(5):
            e.run_soon()
        await asyncio.sleep(0.3)
    asyncio.run(go())
    assert len(n) == 1


def test_a_save_from_the_plans_thread_happens_in_the_loop(tmp_path):
    ov = Overview.__new__(Overview)
    seen = []
    ov.settings = {}

    async def go():
        ov._loop, ov._loop_thread = asyncio.get_running_loop(), threading.get_ident()
        real = Overview.save

        def spy(self, changes, source=None):
            seen.append(threading.get_ident())
        Overview.save = spy
        try:
            await asyncio.to_thread(real, ov, {"x": 1})
            await asyncio.sleep(0.05)
        finally:
            Overview.save = real
        return ov._loop_thread
    loop_thread = asyncio.run(go())
    assert seen == [loop_thread]


def test_files_written_from_two_threads_stay_whole(tmp_path):
    p = tmp_path / "s.json"
    ts = [threading.Thread(target=lambda i=i: [safefile.write_json(p, {"i": i, "pad": "x" * 5000}) for _ in range(20)]) for i in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert safefile.read_json(p)["pad"] == "x" * 5000
