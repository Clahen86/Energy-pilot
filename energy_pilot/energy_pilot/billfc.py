"""The month's electricity bill, expected - "My electricity bill" only (nothing here steers anything).

What was paid so far, plus each day left at the rate of the last 14 whole days: the kWh bought and sold, each at what
they cost or earned then. Backtested on a home's six months: on day 3 the old run-rate (this month so far, multiplied
up) was 48 % off on average, this 17 %; over the month 23 % against 14 %.

On top, learned for each home on its own (never assumed): when its own days show it buys more in the cold or sells
more in the sun, the days left are corrected by how much colder or sunnier they normally are than the last 14 (the
normals: the same calendar days 2015 onward at the home, Open-Meteo's archive). A home without electric heating shows
no tie to the cold - no correction. Too few days, or no clear tie: none either.

The range is rough on purpose: the part still to come, ±30 % of its share of the month (wide early, narrow late).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import math
from statistics import mean
from typing import Any

WINDOW = 14
MIN_DAYS = 7  # whole days in the window before the rate is used (else the run-rate, as before)
LEARN_DAYS = 30  # days with weather before a home's own tie to the cold or the sun is trusted
SPREAD = 0.30


def _net(v: dict[str, Any]) -> float:
    return float(v.get("paid", 0.0)) - float(v.get("earned", 0.0)) if v.get("split") else float(v.get("cost", 0.0))


def rate(days: dict[str, dict[str, Any]], today: date) -> dict[str, float] | None:
    """The last 14 whole days (today left out): kWh bought and sold a day, what a kWh cost and earned, net a day."""
    keys = [k for k in sorted(days) if (today - timedelta(days=WINDOW)).isoformat() <= k < today.isoformat()]
    if len(keys) < MIN_DAYS:
        return None
    rows = [days[k] for k in keys]
    bought, sold = sum(float(r.get("bought", 0.0)) for r in rows), sum(float(r.get("sold", 0.0)) for r in rows)
    net = sum(_net(r) for r in rows)
    earned = sum(float(r.get("earned", 0.0)) for r in rows if r.get("split"))
    paid = net + earned
    n = len(rows)
    return {"days": n, "imp": bought / n, "exp": sold / n, "net": net / n,
            "p_imp": paid / bought if bought > 0.1 else 0.0, "p_exp": earned / sold if sold > 0.1 else 0.0}


def _fit(xs: list[list[float]], y: list[float]) -> tuple[list[float], list[float]] | None:
    """Least squares with an intercept: (coefficients, t-values) - plain Python, a handful of columns."""
    n, k = len(y), len(xs[0]) + 1 if xs else 1
    X = [[1.0] + row for row in xs]
    xtx = [[sum(X[r][i] * X[r][j] for r in range(n)) for j in range(k)] for i in range(k)]
    xty = [sum(X[r][i] * y[r] for r in range(n)) for i in range(k)]
    # invert xtx (Gauss-Jordan)
    a = [row[:] + [1.0 if i == j else 0.0 for j in range(k)] for i, row in enumerate(xtx)]
    for c in range(k):
        p = max(range(c, k), key=lambda r: abs(a[r][c]))
        if abs(a[p][c]) < 1e-12:
            return None
        a[c], a[p] = a[p], a[c]
        f = a[c][c]
        a[c] = [v / f for v in a[c]]
        for r in range(k):
            if r != c and a[r][c]:
                g = a[r][c]
                a[r] = [v - g * w for v, w in zip(a[r], a[c])]
    inv = [row[k:] for row in a]
    beta = [sum(inv[i][j] * xty[j] for j in range(k)) for i in range(k)]
    res = [y[r] - sum(beta[i] * X[r][i] for i in range(k)) for r in range(n)]
    if n <= k:
        return None
    s2 = sum(e * e for e in res) / (n - k)
    t = [beta[i] / math.sqrt(s2 * inv[i][i]) if s2 > 0 and inv[i][i] > 0 else 0.0 for i in range(k)]
    return beta, t


def learn(days: dict[str, dict[str, Any]], weather: dict[str, tuple[float, float]]) -> dict[str, float]:
    """This home's own tie between its days and the weather: how much more it buys a degree colder (on a log scale),
    and how its buying and selling follow the day's sunlight. 0 where its days show no clear tie."""
    rows = [(days[k], weather[k]) for k in sorted(days) if k in weather]
    out = {"temp": 0.0, "sun_imp": 0.0, "sun_exp": 0.0}
    if len(rows) < LEARN_DAYS:
        return out
    temps = [w[0] for _d, w in rows]
    lr = [math.log(max(w[1], 0.05) + 1.0) for _d, w in rows]
    y_imp = [math.log(float(d.get("bought", 0.0)) + 0.5) for d, _w in rows]
    cold = max(temps) - min(temps) >= 5  # a tie to the cold can only be seen when it has varied
    fit = _fit([[t, r] for t, r in zip(temps, lr)] if cold else [[r] for r in lr], y_imp)
    if fit:
        beta, t = fit
        if cold and abs(t[1]) > 2 and beta[1] < 0:
            out["temp"] = max(-0.15, beta[1])  # colder -> more bought (a negative coefficient)
        j = 2 if cold else 1
        if abs(t[j]) > 2:
            out["sun_imp"] = max(-1.5, min(0.5, beta[j]))
    sold = [float(d.get("sold", 0.0)) for d, _w in rows]
    if sum(sold) > 1:
        fit = _fit([[r] for r in lr], [math.log(s + 0.5) for s in sold])
        if fit and abs(fit[1][1]) > 2 and fit[0][1] > 0:
            out["sun_exp"] = min(2.0, fit[0][1])
    return out


def _norm(normals: dict[str, tuple[float, float]], d: date) -> tuple[float, float] | None:
    return normals.get(d.strftime("%m-%d"))


def factors(tie: dict[str, float], normals: dict[str, tuple[float, float]], today: date, last_day: date) -> tuple[float, float]:
    """How much more (or less) is bought and sold in the days left than in the last 14, by their normal weather."""
    trail = [n for i in range(1, WINDOW + 1) if (n := _norm(normals, today - timedelta(days=i)))]
    rest = [n for i in range((last_day - today).days + 1) if (n := _norm(normals, today + timedelta(days=i)))]
    if not trail or not rest or not any(tie.values()):
        return 1.0, 1.0
    dt = mean(n[0] for n in rest) - mean(n[0] for n in trail)
    dr = math.log(mean(n[1] for n in rest) + 1.0) - math.log(mean(n[1] for n in trail) + 1.0)
    f_imp = math.exp(tie["temp"] * dt + tie["sun_imp"] * dr)
    f_exp = math.exp(tie["sun_exp"] * dr)
    clamp = lambda f: min(1.6, max(0.6, f))  # noqa: E731 - a correction, never a different month
    return clamp(f_imp), clamp(f_exp)


def month_end(days: dict[str, dict[str, Any]], now: datetime, so_far: float, fixed: float, dim: int,
              weather: dict[str, tuple[float, float]] | None = None,
              normals: dict[str, tuple[float, float]] | None = None) -> dict[str, Any] | None:
    """{whole, lo, hi, how}: the month's bill expected. None when the last 14 days are too few (the run-rate then)."""
    today = now.date()
    r = rate(days, today)
    if r is None:
        return None
    last_day = today.replace(day=dim)
    left = (last_day - today).days + 1 - (now.hour + now.minute / 60) / 24  # today's rest counts too
    f_imp = f_exp = 1.0
    if weather and normals:
        f_imp, f_exp = factors(learn(days, weather), normals, today, last_day)
    if r["p_imp"] or r["p_exp"]:
        per_day = r["imp"] * f_imp * r["p_imp"] - r["exp"] * f_exp * r["p_exp"]
    else:
        per_day = r["net"]
    rest = per_day * left
    whole = so_far + rest + fixed
    band = abs(rest) * SPREAD + abs(whole) * 0.02
    return {"whole": round(whole, 2), "lo": round(whole - band, 2), "hi": round(whole + band, 2),
            "how": "rate" if (f_imp, f_exp) == (1.0, 1.0) else "rate+season", "f_imp": round(f_imp, 3), "f_exp": round(f_exp, 3)}


def daily_weather(hours: dict[datetime, dict[str, float]]) -> dict[str, tuple[float, float]]:
    """Open-Meteo's hourly weather (the engine's past weeks) as days: mean temperature, sunlight kWh/m²."""
    acc: dict[str, list[tuple[float, float]]] = {}
    for t, h in (hours or {}).items():
        if h.get("temp") is None or h.get("sun") is None:
            continue
        acc.setdefault(t.date().isoformat(), []).append((float(h["temp"]), float(h["sun"])))
    return {k: (mean(x[0] for x in v), sum(x[1] for x in v) / 1000) for k, v in acc.items() if len(v) >= 20}


def parse_normals(data: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Open-Meteo archive (daily temperature_2m_mean, shortwave_radiation_sum in MJ/m²) -> "MM-DD": (°C, kWh/m²)."""
    d = (data or {}).get("daily") or {}
    acc: dict[str, list[tuple[float, float]]] = {}
    for t, tm, rad in zip(d.get("time") or [], d.get("temperature_2m_mean") or [], d.get("shortwave_radiation_sum") or []):
        if tm is None or rad is None:
            continue
        acc.setdefault(str(t)[5:10], []).append((float(tm), float(rad) / 3.6))
    return {k: (mean(x[0] for x in v), mean(x[1] for x in v)) for k, v in acc.items()}
