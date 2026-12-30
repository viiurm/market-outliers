import math
import unittest

import numpy as np
import pandas as pd

from outliers import stats


def series(vals):
    return pd.Series(vals, index=pd.bdate_range("2020-01-01", periods=len(vals)), dtype=float)


class TestMoves(unittest.TestCase):
    def test_price_and_yield(self):
        self.assertAlmostEqual(stats.moves(series([100, 110]), "price").iloc[-1], math.log(1.1))
        self.assertAlmostEqual(stats.moves(series([4.00, 4.05]), "yield").iloc[-1], 5.0)


class TestZ(unittest.TestCase):
    def test_by_hand(self):
        # prior five: 1,2,3,4,5 -> mean 3, sd sqrt(2.5). Today 8.
        z = stats.latest_z(series([1, 2, 3, 4, 5, 8]))
        self.assertAlmostEqual(z["1w"], 5 / math.sqrt(2.5))
        self.assertIsNone(z["1m"])

    def test_today_not_in_its_own_yardstick(self):
        rng = np.random.default_rng(0)
        a = series(list(rng.normal(0, 1, 80)) + [50])
        self.assertGreater(stats.latest_z(a)["3m"], 30)

    def test_rolling_matches_latest(self):
        s = series(np.random.default_rng(1).normal(0, 1, 3000))
        z = stats.latest_z(s)
        for w, n in stats.WINDOWS.items():
            self.assertAlmostEqual(stats.zscores(s, n).iloc[-1], z[w], places=6)

    def test_frozen_series(self):
        self.assertIsNone(stats.latest_z(series([0] * 80 + [1]))["3m"])


class TestChance(unittest.TestCase):
    def test_rates(self):
        self.assertAlmostEqual(stats.chance_rate(2, 100000), 0.0455, places=3)
        self.assertAlmostEqual(stats._t_two_sided(2.776, 4), 0.05, places=3)

    def test_simulation(self):
        s = series(np.random.default_rng(2).normal(0, 1, 60000))
        for n in (5, 63):
            z = stats.zscores(s, n).dropna()
            self.assertAlmostEqual((z.abs() > 2).mean(), stats.chance_rate(2, n), delta=0.005)


class TestSince(unittest.TestCase):
    def test_same_direction(self):
        s = series([0, 9, -9, 1, 5])
        d, ago = stats.biggest_since(s)
        self.assertEqual((d, ago), (s.index[1], 3))
        self.assertEqual(stats.biggest_since(series([1, 2, 3])), (None, None))


class TestRelationship(unittest.TestCase):
    def test_break(self):
        rng = np.random.default_rng(3)
        x = rng.normal(0, 1, 300)
        y = 2 * x + rng.normal(0, 0.1, 300)
        x[-1], y[-1] = 1.0, -2.0
        r = stats.relationship(series(y), series(x))
        self.assertAlmostEqual(r["beta"], 2, delta=0.05)
        self.assertAlmostEqual(r["expected"], 2, delta=0.1)
        self.assertLess(r["z"], -30)


class TestNext(unittest.TestCase):
    def test_reversal_and_timing(self):
        # A jump of +10 fully given back the next day must read as a reversal.
        rng = np.random.default_rng(4)
        v = rng.normal(0, 0.1, 2000)
        for i in range(200, 1900, 50):
            v[i], v[i + 1] = 10, -10
        mv = series(v).to_frame("a")
        z = pd.DataFrame(0.0, index=mv.index, columns=["a"])
        z.iloc[list(range(200, 1900, 50)), 0] = 5
        up = stats.what_next(mv, z)["up"]
        self.assertEqual(up["events"], 34)
        self.assertAlmostEqual(up["mean"], -10, delta=0.3)
        self.assertEqual(up["carried_on"], 0)

    def test_noise_has_no_edge(self):
        mv = pd.DataFrame(np.random.default_rng(5).normal(0, 1, (2500, 30)),
                          index=pd.bdate_range("2015-01-01", periods=2500))
        r = stats.what_next(mv, stats.zscores(mv, 63))
        for side in r.values():
            self.assertLess(abs(side["t"]), 3)


if __name__ == "__main__":
    unittest.main()
