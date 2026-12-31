import math
import unittest

import numpy as np
import pandas as pd

from outliers import stats


def idx(n):
    return pd.bdate_range(end="2026-12-30", periods=n)


class TestLeftover(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(1)
        n = 3000
        self.m = pd.Series(rng.normal(0, 0.01, n), index=idx(n))
        self.s = 0.8 * self.m + pd.Series(rng.normal(0, 0.006, n), index=idx(n))
        self.e = pd.Series(rng.normal(0, 0.01, n), index=idx(n))
        self.x = pd.concat([self.m.rename("m"), self.s.rename("s")], axis=1)

    def test_betas_and_leftover(self):
        self.e.iloc[-1] = 0.05
        y = 0.5 * self.m + 0.7 * self.s + self.e
        r = stats.leftover(y, self.x)
        self.assertAlmostEqual(r["betas"][0], 0.5, delta=0.35)
        self.assertAlmostEqual(r["betas"][1], 0.7, delta=0.35)
        self.assertAlmostEqual(r["own"], 0.05, delta=0.004)
        self.assertAlmostEqual(r["own"] + r["explained"], y.iloc[-1])
        self.assertAlmostEqual(r["z"]["1y"], 5, delta=0.7)

    def test_market_crash_is_not_a_stock_story(self):
        self.m.iloc[-1], self.e.iloc[-1] = -0.08, 0.0
        self.s.iloc[-1] = 0.8 * -0.08
        self.x = pd.concat([self.m.rename("m"), self.s.rename("s")], axis=1)
        y = 0.5 * self.m + 0.7 * self.s + self.e
        self.assertLess(stats.latest_z(y)["3m"], -5)
        self.assertLess(abs(stats.leftover(y, self.x)["z"]["3m"]), 1)

    def test_false_alarm_rate(self):
        y = 0.5 * self.m + 0.7 * self.s + self.e
        z = [stats.leftover(y.iloc[:i], self.x.iloc[:i])["z"]["3m"] for i in range(400, 3000, 4)]
        self.assertAlmostEqual(np.mean(np.abs(z) > 2), stats.chance_rate(2, 63), delta=0.025)

    def test_index_missing_that_day(self):
        self.assertIsNone(stats.leftover(self.e, self.x.iloc[:-1]))


class TestRates(unittest.TestCase):
    def make(self, seed, beta=0.0006, n=700, late=0.0):
        rng = np.random.default_rng(seed)
        dg, e = rng.normal(0, 5, n), rng.normal(0, 0.004, n)
        e[-40:] += late / 40
        return pd.Series(np.exp(np.cumsum(beta * dg + e)), index=idx(n)), pd.Series(np.cumsum(dg), index=idx(n))

    def test_slope_and_drift(self):
        r = stats.rate_link(*self.make(0, late=0.15))
        self.assertAlmostEqual(r["beta"], 0.0006, delta=0.00025)
        self.assertGreater(r["t"], 3)
        self.assertGreater(r["z"], 2.5)

    def test_one_missing_day_hardly_matters(self):
        fx, gap = self.make(3, late=0.1)
        a, b = stats.rate_link(fx, gap), stats.rate_link(fx, gap.drop(gap.index[-20]))
        self.assertEqual(a["start"], b["start"])
        self.assertAlmostEqual(a["actual"], b["actual"])
        self.assertAlmostEqual(a["z"], b["z"], delta=0.05)
        self.assertTrue(a["z_low"] <= a["z"] <= a["z_high"])

    def test_no_link_means_low_t(self):
        t = [abs(stats.rate_link(*self.make(s, beta=0))["t"]) > 2 for s in range(300)]
        self.assertLess(np.mean(t), 0.13)  # a little above 5% is normal for this correction in a year of data

    def test_drift_is_rarely_flagged_by_luck(self):
        z = [stats.rate_link(*self.make(s))["z"] for s in range(400)]
        self.assertAlmostEqual(np.mean(np.abs(z) > 2), 0.055, delta=0.035)

    def test_random_drifts_do_not_close(self):
        r = stats.gaps_close({str(s): self.make(s, n=2600) for s in range(8)})
        self.assertLess(abs(r["t"]), 3)
        self.assertAlmostEqual(r["share"], 0.5, delta=0.12)


if __name__ == "__main__":
    unittest.main()
