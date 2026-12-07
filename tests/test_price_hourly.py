"""#118: Budget Energie bills each hour at its quarters' average - planned in whole hours then."""
from datetime import datetime, timedelta, timezone

from energy_pilot.overview import hourly_avg as hourly


def test_quarters_become_the_hours_average():
    t0 = datetime(2026, 12, 7, 17, 0, tzinfo=timezone.utc)
    q = {t0 + timedelta(minutes=15 * i): v for i, v in enumerate([0.55, 0.57, 0.59, 0.61, 0.40, 0.40, 0.40, 0.40])}
    h = hourly(q)
    assert h == {t0: 0.58, t0 + timedelta(hours=1): 0.4}


def test_no_local_name_hides_a_module_function_in_overview():
    """1.1.6: plan() had a local "hourly" (the sun forecast's) hiding the module's hourly() - UnboundLocalError."""
    import inspect
    import symtable

    import energy_pilot.overview as ov

    src = inspect.getsource(ov)
    funcs = {n for n, o in vars(ov).items() if inspect.isfunction(o) and o.__module__ == ov.__name__}
    bad = []

    def walk(t):
        for ch in t.get_children():
            if ch.get_type() == "function":
                for sym in ch.get_symbols():
                    if sym.get_name() in funcs and sym.is_assigned() and sym.is_referenced() and sym.is_local():
                        bad.append((ch.get_name(), sym.get_name()))
            walk(ch)

    walk(symtable.symtable(src, "overview.py", "exec"))
    assert not bad, bad
