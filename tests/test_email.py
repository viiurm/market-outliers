import datetime as dt
import unittest

from outliers import email_alert, wait

UTC = dt.timezone.utc


def asset(n, c, z, m, ok=True, k="price"):
    return dict(id=n, n=n, c=c, k=k, m=m, ok=ok, z=[z], why="Why <b>")


def data(assets, news=None):
    return dict(windows=[{"id": "3m"}], default="3m", threshold=2.0, assets=assets, asof="2026-12-29", news=news or {},
                mood={"score": 40}, stale=[1], built="2026-12-30T06:50+00:00", places={"US": "United States"}, calendar=[
                    dict(t="2026-12-30T13:30+00:00", c="US", n="Initial Jobless Claims", e="188K", p="181K", main=True),
                    dict(t="2026-12-30T13:30+00:00", c="US", n="Small thing", e="1", p="2", main=False),
                    dict(t="2026-12-31T13:30+00:00", c="US", n="Later thing", e="1", p="2", main=True)])


class TestEmail(unittest.TestCase):
    def test_contents(self):
        d = data([asset("Gilts 30Y", "yield", -2.4, -9.1, k="yield"), asset("Calm", "fx", 1.0, 0.1), asset("Late", "stock", 9, 9, ok=False),
                  *[asset(f"S{i}", "stock", 3 + i, 5) for i in range(20)]], {"S19": [{"t": "A <script>", "s": "FT", "u": "https://x"}]})
        subj, text, html = email_alert.compose(d, "https://page")
        self.assertEqual(subj, "21 outliers, Tue 29 Dec: Gilts 30Y −9.1bp")
        self.assertIn("And 5 more stocks", text)
        self.assertNotIn("Late", text)
        self.assertNotIn("Calm", text)
        self.assertNotIn("<script>", html)
        self.assertIn("https://page", html)
        self.assertIn("13:30 United States Initial Jobless Claims: expected 188K, previous 181K", text)
        self.assertNotIn("Small thing", text)
        self.assertNotIn("Later thing", text)

    def test_quiet_day(self):
        self.assertEqual(email_alert.compose(data([asset("A", "fx", 0.2, 0.1)]), "u")[0], "No outliers, Tue 29 Dec")


class TestClock(unittest.TestCase):
    def go(self, *a, last=None):
        return wait.should_run(dt.datetime(*a, tzinfo=UTC), last)

    def test_one_run_in_winter_and_summer(self):
        self.assertFalse(self.go(2026, 12, 30, 4, 47))
        self.assertTrue(self.go(2026, 12, 30, 5, 23))
        self.assertFalse(self.go(2026, 12, 30, 7, 23, last="2026-12-30T06:50+00:00"))
        self.assertTrue(self.go(2026, 7, 1, 4, 23))
        self.assertFalse(self.go(2026, 7, 1, 6, 23, last="2026-07-01T05:50+00:00"))
        self.assertFalse(self.go(2026, 12, 30, 10, 5))

    def test_late_start_and_test_runs(self):
        self.assertTrue(self.go(2026, 12, 30, 7, 40))
        # A run from just after midnight does not count as this morning's.
        self.assertTrue(self.go(2026, 12, 30, 6, 13, last="2026-12-30T00:32+00:00"))
        self.assertFalse(self.go(2027, 1, 2, 6, 13))  # Saturday


if __name__ == "__main__":
    unittest.main()
