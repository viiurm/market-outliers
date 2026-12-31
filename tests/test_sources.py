import datetime as dt
import unittest

import numpy as np
import pandas as pd

from outliers import build, sources as s

UTC = dt.timezone.utc


def daily(vals, end="2026-12-30"):
    return pd.Series(vals, index=pd.bdate_range(end=end, periods=len(vals)), dtype=float)


class TestFinished(unittest.TestCase):
    def last(self, region, now):
        return s.finished_only(daily([1, 2, 3, 4]), region, now).index[-1].date().isoformat()

    def test_morning_run(self):
        now = dt.datetime(2026, 12, 30, 6, 50, tzinfo=UTC)
        self.assertEqual(self.last("US", now), "2026-12-29")
        self.assertEqual(self.last("UK", now), "2026-12-29")
        self.assertEqual(self.last("24H", now), "2026-12-29")
        self.assertEqual(self.last("KR", now), "2026-12-30")  # Seoul shut at 06:30 GMT

    def test_still_trading(self):
        self.assertEqual(self.last("KR", dt.datetime(2026, 12, 30, 1, 0, tzinfo=UTC)), "2026-12-29")
        self.assertEqual(self.last("UK", dt.datetime(2026, 12, 30, 17, 0, tzinfo=UTC)), "2026-12-30")


class TestCleaning(unittest.TestCase):
    def test_pence_flip(self):
        fixed = s.fix_units(daily([410, 412, 4.13, 4.10, 411]))
        self.assertTrue(((fixed > 400) & (fixed < 420)).all())

    def test_bad_print_removed_real_crash_kept(self):
        rng = np.random.default_rng(0)
        v = 100 * np.exp(np.cumsum(rng.normal(0, 0.005, 300)))
        bad = v.copy()
        bad[150] *= 1.4
        self.assertEqual(len(s.drop_spikes(daily(bad), "price")), 299)
        crash = v.copy()
        crash[150:] *= 0.7
        self.assertEqual(len(s.drop_spikes(daily(crash), "price")), 300)
        last = v.copy()
        last[-1] *= 1.4
        self.assertEqual(len(s.drop_spikes(daily(last), "price")), 300)

    def test_cnbc_holiday_and_weekend(self):
        b = lambda d, c, h=None, l=None: dict(tradeTime=d + "000000", open=c, close=c, high=h or c, low=l or c)
        got = s.parse_cnbc([b("20261224", "3.0", "3.1", "2.9"), b("20261225", "3.0"), b("20261227", "3.2", "3.3", "3.1"),
                            b("20261228", "3.1", "3.2", "3.0")])
        self.assertEqual([d.day for d in got.index], [24, 28])

    def test_missing_last_day(self):
        have, asof = daily([5.028, 5.036], end="2026-12-28"), pd.Timestamp("2026-12-29")
        q = {"last_time": "2026-12-30T02:22:46.000-0500", "previous_day_closing": "5.064%"}
        self.assertEqual(s.add_previous_close(have, asof, q).loc[asof], 5.064)
        # Same close as before means yesterday was a holiday; an old quote proves nothing.
        self.assertEqual(len(s.add_previous_close(have, asof, {**q, "previous_day_closing": "5.036%"})), 2)
        self.assertEqual(len(s.add_previous_close(have, asof, {**q, "last_time": "2026-12-29T16:00:00"})), 2)
        self.assertEqual(len(s.add_previous_close(have, asof, {})), 2)
        self.assertEqual(s.merge_closes([have, daily([5.036, 5.064], end="2026-12-29")]).iloc[-1], 5.064)

    def test_hourly_close_needs_the_last_hour(self):
        full = pd.Series(range(24), index=pd.date_range("2026-12-29", periods=24, freq="h", tz="UTC"), dtype=float)
        partial = pd.Series(range(21), index=pd.date_range("2026-12-30", periods=21, freq="h", tz="UTC"), dtype=float)
        got = s.hourly_closes(pd.concat([full, partial]), "24H")
        self.assertEqual({str(k.date()): v for k, v in got.items()}, {"2026-12-29": 23.0})
        us = pd.Series([1.0, 2.0], index=pd.DatetimeIndex(["2026-12-30 14:30", "2026-12-30 20:30"], tz="UTC"))
        self.assertEqual(list(s.hourly_closes(us, "US")), [2.0])
        self.assertEqual(len(s.hourly_closes(us.iloc[:1], "US")), 0)

    def test_tickers(self):
        self.assertEqual([s._london(x) for x in ("BT.A", "BA.", "VOD")], ["BT-A.L", "BA.L", "VOD.L"])


class TestNews(unittest.TestCase):
    def test_rss(self):
        x = b"""<rss><channel><item><title>Uber &amp;amp; co fall - FT</title><source url="x">FT</source>
        <link>https://a.b/c</link><pubDate>Tue, 29 Dec 2026 10:00:00 GMT</pubDate></item>
        <item><title>bad link</title><link>javascript:alert(1)</link><pubDate>Tue, 29 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        got = s.parse_rss(x)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["t"], "Uber & co fall")

    def test_junk(self):
        for t in ("UBER Stock Quote Price and Forecast", "Bodycote Plc - Holding(s) in Company"):
            self.assertTrue(s.JUNK.search(t), t)
        self.assertTrue(s.MOVED.search("Uber shares fall on stake sale"))
        self.assertFalse(s.JUNK.search("Uber shares fall as Kingdom Holding discloses partial stake sale"))


class TestBuild(unittest.TestCase):
    def test_weekday(self):
        self.assertEqual(build.previous_weekday(dt.date(2026, 12, 28)), dt.date(2026, 12, 25))
        self.assertEqual(build.previous_weekday(dt.date(2026, 12, 30)), dt.date(2026, 12, 29))

    def test_names(self):
        self.assertEqual(build.clean_name("RS Group"), "RS Group")
        self.assertEqual(build.clean_name("BT Group plc"), "BT Group")
        self.assertEqual(build.clean_name("BP"), "BP")
        self.assertFalse(s.mentions("Yes Bank shares fall after Rs 53,180-crore proposal", "RS Group"))
        self.assertFalse(s.mentions("What comes next for markets", "Next"))
        self.assertTrue(s.mentions("Next shares rise", "Next"))
        self.assertTrue(s.mentions("RS Group falls 6% on cyberattack warning", "RS Group"))
        self.assertTrue(s.mentions("Gilt yields jump", "gilt"))
        self.assertEqual(build.clean_name("Apple Inc."), "Apple")
        self.assertEqual(build.clean_name("Alphabet Inc. (Class A)"), "Alphabet")

    def test_gap_is_held_back(self):
        idx = pd.bdate_range(end="2026-12-29", periods=10)
        mk = lambda i, ix: dict(id=i, name=i, cls="stock", mv=pd.Series(0.0, index=ix), fresh=True)
        assets = {k: mk(k, idx) for k in "abc"} | {"d": mk("d", idx.delete(-2))}
        self.assertEqual(build.hold_back_gaps(assets, dict.fromkeys("abcd", "UK")), ["d"])
        self.assertFalse(assets["d"]["fresh"])
        self.assertTrue(assets["a"]["fresh"])


if __name__ == "__main__":
    unittest.main()
