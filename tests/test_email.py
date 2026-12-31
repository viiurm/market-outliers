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

    def test_stocks_use_their_own_move(self):
        whole, own = asset("Dragged down", "stock", -5, -6), asset("Real news", "stock", 0.5, 1)
        whole["o"], own["o"] = [0.3], [4.0]
        subj, text, _ = email_alert.compose(data([whole, own]), "u")
        self.assertIn("Real news", text)
        self.assertNotIn("Dragged down", text)

    def test_quiet_day(self):
        self.assertEqual(email_alert.compose(data([asset("A", "fx", 0.2, 0.1)]), "u")[0], "No outliers, Tue 29 Dec")


class TestClock(unittest.TestCase):
    def go(self, *a, last=None):
        return wait.decide(dt.datetime(*a, tzinfo=UTC), last)

    def test_morning_once(self):
        self.assertEqual(self.go(2026, 12, 30, 4, 47), "skip")
        self.assertEqual(self.go(2026, 12, 30, 5, 23), "run")
        self.assertEqual(self.go(2026, 12, 30, 7, 23, last="2026-12-30T06:50+00:00"), "skip")
        self.assertEqual(self.go(2026, 7, 1, 4, 23), "run")
        self.assertEqual(self.go(2026, 7, 1, 6, 23, last="2026-07-01T05:50+00:00"), "skip")
        self.assertEqual(self.go(2027, 1, 2, 6, 13), "skip")  # Saturday

    def test_late_or_test_builds(self):
        self.assertEqual(self.go(2026, 12, 30, 11, 40), "run")
        # A build from just after midnight does not count as this morning's.
        self.assertEqual(self.go(2026, 12, 30, 6, 13, last="2026-12-30T00:32+00:00"), "run")

    def test_afternoon_refresh_once(self):
        self.assertEqual(self.go(2026, 12, 30, 14, 59, last="2026-12-30T06:50+00:00"), "skip")
        self.assertEqual(self.go(2026, 12, 30, 15, 37, last="2026-12-30T06:50+00:00"), "refresh")
        self.assertEqual(self.go(2026, 12, 30, 16, 37, last="2026-12-30T15:37+00:00"), "skip")
        self.assertEqual(self.go(2026, 12, 30, 15, 37), "run")
        self.assertEqual(self.go(2026, 12, 30, 21, 5), "skip")


if __name__ == "__main__":
    unittest.main()
