"""The maths behind the screener. Pure functions, no downloads, so it is easy to test.

A "move" is one day's change: a log return for prices, a change in basis points for
yields and spreads. A z-score asks how big today's move is compared with the moves
in the window BEFORE today. Today is left out of its own yardstick on purpose: a
huge move would otherwise inflate the standard deviation it is being measured by.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

# Trading days in each lookback the dashboard offers.
WINDOWS = {"1w": 5, "1m": 21, "3m": 63, "6m": 126, "1y": 252, "5y": 1260, "10y": 2520}
DEFAULT_WINDOW = "3m"

# How much of a window must exist before we trust it. A ten-year window will be a
# few days short because of holidays, so 100% would reject almost everything.
MIN_COVERAGE = 0.9


def moves(levels: pd.Series | pd.DataFrame, kind: str):
    """Daily changes. kind='price' gives log returns, kind='yield' gives bp changes."""
    if kind == "price":
        return np.log(levels / levels.shift(1))
    if kind == "yield":  # levels are in percent, so 1 percentage point = 100bp
        return (levels - levels.shift(1)) * 100.0
    raise ValueError(f"unknown kind: {kind}")


def zscores(mv: pd.Series | pd.DataFrame, n: int):
    """z-score of every day's move against the n moves before it."""
    need = n if n <= 5 else max(5, math.ceil(n * MIN_COVERAGE))
    prior = mv.shift(1)
    mean = prior.rolling(n, min_periods=need).mean()
    sd = prior.rolling(n, min_periods=need).std(ddof=1)
    # Below this the series is effectively frozen and the ratio is meaningless.
    sd = sd.where(sd > 1e-9)
    return (mv - mean) / sd


def latest_z(mv: pd.Series) -> dict[str, float | None]:
    """Latest day's z-score for every window. None where there isn't enough history."""
    mv = mv.dropna()
    out: dict[str, float | None] = {}
    for name, n in WINDOWS.items():
        need = n if n <= 5 else max(5, math.ceil(n * MIN_COVERAGE))
        prior = mv.iloc[:-1].tail(n)
        if len(prior) < need:
            out[name] = None
            continue
        sd = prior.std(ddof=1)
        out[name] = None if not sd > 1e-9 else float((mv.iloc[-1] - prior.mean()) / sd)
    return out


def biggest_since(mv: pd.Series):
    """Last earlier date with a move at least this large in the same direction.

    Returns (date or None, trading days ago or None). None means today's move is the
    largest in the whole history we hold.
    """
    mv = mv.dropna()
    if len(mv) < 2:
        return None, None
    today, before = mv.iloc[-1], mv.iloc[:-1]
    hits = before[before >= today] if today >= 0 else before[before <= today]
    if hits.empty:
        return None, None
    d = hits.index[-1]
    return d, int(len(mv) - 1 - mv.index.get_loc(d))


def _t_two_sided(t: float, df: int) -> float:
    """P(|T| > t) for Student's t, by numerical integration (keeps scipy out)."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    x = np.linspace(0, t, 20001)
    y = c * (1 + x**2 / df) ** (-(df + 1) / 2)
    area = float(np.sum((y[1:] + y[:-1]) / 2) * (x[1] - x[0]))
    return max(0.0, 1 - 2 * area)


def chance_rate(threshold: float, n: int) -> float:
    """Share of ordinary days expected past the threshold by luck alone.

    Assumes normal moves. The mean and SD are estimated from n days, so the right
    yardstick is Student's t with n-1 degrees of freedom, scaled by sqrt(1 + 1/n).
    For n=5 this is about 14%, which is why the one-week view flags so much.
    """
    return _t_two_sided(threshold / math.sqrt(1 + 1 / n), n - 1)


def relationship(y: pd.Series, x: pd.Series, n: int = 252) -> dict | None:
    """Is y's latest move out of line with what x's move would normally imply?

    Fits y = a + b*x on the n days before today, then scores today's miss against the
    usual size of the misses.
    """
    df = pd.concat([y, x], axis=1, keys=["y", "x"], sort=True).dropna()
    if len(df) < int(n * MIN_COVERAGE) + 1:
        return None
    hist, now = df.iloc[:-1].tail(n), df.iloc[-1]
    vx = hist.x.var(ddof=1)
    if not vx > 0 or not hist.y.var(ddof=1) > 0:
        return None
    b = hist.x.cov(hist.y) / vx
    a = hist.y.mean() - b * hist.x.mean()
    resid = hist.y - (a + b * hist.x)
    sd = math.sqrt(float((resid**2).sum()) / (len(hist) - 2))
    if not sd > 1e-9:
        return None
    expected = a + b * now.x
    return {
        "date": df.index[-1],
        "corr": float(hist.x.corr(hist.y)),
        "corr_1m": float(hist.tail(21).x.corr(hist.tail(21).y)),
        "beta": float(b),
        "x_move": float(now.x),
        "actual": float(now.y),
        "expected": float(expected),
        "z": float((now.y - expected) / sd),
    }


def newey_west_t(x: np.ndarray, lags: int) -> float | None:
    """t-stat of the mean, allowing for overlap between neighbouring observations."""
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 20:
        return None
    e = x - x.mean()
    v = float(e @ e) / n
    for k in range(1, min(lags, n - 1) + 1):
        v += 2 * (1 - k / (lags + 1)) * float(e[k:] @ e[:-k]) / n
    return None if v <= 0 else float(x.mean() / math.sqrt(v / n))


def what_next(mv: pd.DataFrame, z: pd.DataFrame, threshold: float = 2.0, horizon: int = 5) -> dict:
    """After a big move, did the market carry on or bounce back?

    Results are signed so that positive = carried on in the same direction and
    negative = reversed. Assets that jump on the same day are not independent, so
    each day is averaged into ONE observation before the t-stat is worked out.
    Moves are measured relative to each asset's own average, so a rising market does
    not make every up-move look like momentum.
    """
    demeaned = mv - mv.mean()
    # Sum of the next `horizon` moves, starting the day after the event.
    fwd = demeaned[::-1].rolling(horizon, min_periods=horizon).sum()[::-1].shift(-1)
    out = {}
    for side, mask in {"up": z >= threshold, "down": z <= -threshold}.items():
        sign = 1.0 if side == "up" else -1.0
        res = (fwd * sign).where(mask)
        stacked = res.to_numpy().ravel()
        stacked = stacked[~np.isnan(stacked)]
        by_day = res.mean(axis=1).dropna()
        out[side] = {
            "events": int(len(stacked)),
            "days": int(len(by_day)),
            "mean": float(by_day.mean()) if len(by_day) else None,
            "carried_on": float((stacked > 0).mean()) if len(stacked) else None,
            "t": newey_west_t(by_day.to_numpy(), horizon - 1),
        }
    return out


def percentile_of_last(s: pd.Series, n: int = 252) -> float | None:
    """Where the latest value sits against the n values before it, 0 to 100."""
    s = s.dropna()
    prior = s.iloc[:-1].tail(n)
    if len(prior) < 60:
        return None
    return float((prior < s.iloc[-1]).mean() * 100)


def tracker(mv: pd.Series, z63: pd.Series, levels: pd.Series) -> dict:
    """The longer view of one stock: recent returns, distance from its highs, and whether it has been acting oddly.

    `pace` compares the size of daily moves over the last month with the year before that month.
    1 is normal and 2 means it has been moving twice as much as usual. The moves are measured around
    zero, not their average, so a steady run in one direction counts as movement too.
    """
    def total(n):
        return float(mv.tail(n).sum()) if len(mv) >= n else None

    year = levels.tail(252)
    recent, before = mv.tail(21), mv.iloc[:-21].tail(252)
    pace = None
    if len(before) >= 200:
        usual = math.sqrt(float((before**2).mean()))
        pace = math.sqrt(float((recent**2).mean())) / usual if usual > 1e-9 else None
    return {"w1": total(5), "m1": total(21), "m3": total(63), "y1": total(252), "high": float(levels.iloc[-1] / year.max() - 1),
            "low": float(levels.iloc[-1] / year.min() - 1), "pace": pace,
            "odd_days": int((z63.tail(21).abs() >= 2).sum())}


# ---------- regressions ----------

def _ols(y: np.ndarray, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Least squares with an intercept. Returns (coefficients with the intercept first, residuals)."""
    a = np.column_stack([np.ones(len(y)), x])
    coef, *_ = np.linalg.lstsq(a, y, rcond=None)
    return coef, y - a @ coef


def leftover(y: pd.Series, x: pd.DataFrame, fit: int = 252) -> dict | None:
    """The part of a stock's latest move that its index and sector do not explain.

    y = a + b1*index + b2*sector + e is fitted on the days BEFORE the latest one. The latest e is
    then scored against the e's in each lookback. Betas always use at least a year of data, because
    five or twenty days are far too few to estimate them; only the yardstick changes with the lookback.
    """
    df = pd.concat([y.rename("y"), x], axis=1, sort=True).dropna()
    if df.empty or df.index[-1] != y.dropna().index[-1]:
        return None
    past, now = df.iloc[:-1], df.iloc[-1]
    out: dict = {"z": {}}
    fits: dict[int, tuple] = {}
    for name, n in WINDOWS.items():
        m = max(n, fit)
        hist = past.tail(m)
        if len(hist) < math.ceil(m * MIN_COVERAGE):
            out["z"][name] = None
            continue
        if m not in fits:
            fits[m] = _ols(hist.y.to_numpy(), hist.drop(columns="y").to_numpy())
        coef, e = fits[m]
        today = float(now.y - coef[0] - coef[1:] @ now.drop("y").to_numpy())
        ref = e[-n:]
        sd = ref.std(ddof=1)
        out["z"][name] = float((today - ref.mean()) / sd) if sd > 1e-9 else None
        if m == fit:
            v = hist.y.var(ddof=0)
            out |= {"own": today, "explained": float(now.y - today), "betas": [float(b) for b in coef[1:]],
                    "r2": float(1 - (e**2).mean() / v) if v > 0 else 0.0}
    return out if "own" in out else None


def rate_link(fx: pd.Series, gap: pd.Series, drift: int = 63, fit: int = 252, h: int = 5) -> dict | None:
    """Has a currency drifted from what the interest rate gap implies?

    Changes are used, not levels: two trending levels look related even when they are not. The slope
    comes from h-day changes over the year BEFORE the drift window, so the drift is a genuine
    out-of-sample miss. The window is counted in calendar months (21 days = one month), so one bond price
    arriving late cannot slide the start date. fx is a price, gap is in basis points (base minus quote).
    """
    df = pd.concat([np.log(fx).rename("f"), gap.rename("g")], axis=1, sort=True).dropna()
    if len(df) < drift + h + math.ceil(fit * MIN_COVERAGE) + 1:
        return None
    start = int(df.index.searchsorted(df.index[-1] - pd.DateOffset(months=round(drift / 21)), side="right")) - 1
    if start < h:
        return None
    n = len(df) - 1 - start
    hist = df.diff(h).iloc[h: start + 1].tail(fit)
    if len(hist) < math.ceil(fit * MIN_COVERAGE) or not hist.g.var() > 0:
        return None
    coef, e = _ols(hist.f.to_numpy(), hist[["g"]].to_numpy())
    x = hist.g.to_numpy() - hist.g.mean()
    # Neighbouring h-day changes overlap, so the usual standard error would be far too small.
    u = x * e
    s = float(u @ u)
    for k in range(1, h):
        s += 2 * (1 - k / h) * float(u[k:] @ u[:-k])
    b = float(coef[1])
    t = b / (math.sqrt(s) / float(x @ x)) if s > 0 else 0.0
    actual = float(df.f.iloc[-1] - df.f.iloc[start])
    implied = b * float(df.g.iloc[-1] - df.g.iloc[start])
    sd = math.sqrt(float(e @ e) / (len(e) - 2) * n / h)
    # The same question asked from each day within a week of the start: does the answer depend on the day chosen?
    near = [(float(df.f.iloc[-1] - df.f.iloc[i]) - b * float(df.g.iloc[-1] - df.g.iloc[i])) / sd
            for i in range(max(0, start - 5), start + 6)] if sd > 1e-9 else [0.0]
    return {"date": df.index[-1], "start": df.index[start], "z_low": min(near), "z_high": max(near), "beta": b, "t": t, "r2": float(1 - (e @ e) / ((hist.f - hist.f.mean()) ** 2).sum()),
            "actual": actual, "implied": implied, "gap_change": float(df.g.iloc[-1] - df.g.iloc[start]),
            "z": (actual - implied) / sd if sd > 1e-9 else None}


def gaps_close(pairs: dict[str, tuple[pd.Series, pd.Series]], drift: int = 63, ahead: int = 21, z_min: float = 1.0, t_min: float = 2.0) -> dict | None:
    """History check: after a currency drifted from rates, did it move back over the next month?

    Looks once every `ahead` days so the outcomes never overlap, and averages the pairs on each date
    into one observation because they share currencies.
    """
    rows = []
    for name, (fx, gap) in pairs.items():
        df = pd.concat([fx.rename("f"), gap.rename("g")], axis=1, sort=True).dropna()
        for i in range(len(df) - ahead - 1, 252 + drift + 5, -ahead):
            part = df.iloc[max(0, i - 252 - drift - 10): i + 1]
            r = rate_link(part.f, part.g, drift)
            if r and r["t"] >= t_min and r["z"] is not None and abs(r["z"]) >= z_min:
                nxt = math.log(df.f.iloc[i + ahead] / df.f.iloc[i])
                rows.append((df.index[i].to_period("M"), -np.sign(r["z"]) * nxt))
    if len(rows) < 30:
        return None
    d = pd.DataFrame(rows, columns=["when", "back"])
    by = d.groupby("when").back.mean()
    return {"cases": len(d), "months": len(by), "share": float((d.back > 0).mean()), "mean": float(by.mean()),
            "t": float(by.mean() / (by.std(ddof=1) / math.sqrt(len(by))))}
