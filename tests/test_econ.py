import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from outliers import econ, stats

UTC = dt.timezone.utc


def mq(country, name, when, a="", p="", r="", imp="high", fc=""):
    return {"Country": country, "EventName": name, "FullDate": when, "ActualValue": a, "PreviousValue": p, "OldPreviousValue": r,
            "ForecastValue": fc, "Importance": imp, "TimeMode": 0}


def ff(ccy, title, date, f="", p="", imp="High"):
    return {"country": ccy, "title": title, "date": date, "forecast": f, "previous": p, "impact": imp}


class TestNumbers(unittest.TestCase):
    def test_parse(self):
        for s, v in {"-6\xa0K": -6e3, "3.7%": 3.7, "$\u200b435.328\u00a0B": 435.328e9, "$-6.71B": -6.71e9, "-0.1%": -0.1, "": None, "n/a": None,
                     "1,250K": 1.25e6, "56.2": 56.2}.items():
            got = econ.number(s)
            self.assertEqual(got is None, v is None, s)
            if v is not None:
                self.assertAlmostEqual(got, v, msg=s)

    def test_rounding(self):
        self.assertTrue(econ.same_value("0.8M", "0.827M"))
        self.assertTrue(econ.same_value("188K", "188K"))
        self.assertFalse(econ.same_value("0.2%", "0.3%"))
        self.assertIsNone(econ.same_value("", "0.3%"))

    def test_surprise(self):
        self.assertEqual(econ.surprise("-0.1%", "-0.1%"), "in line")
        self.assertEqual(econ.surprise("53.9", "56.2"), "below")
        self.assertEqual(econ.surprise("70K", "-6K"), "above")
        self.assertIsNone(econ.surprise("", "1%"))


class TestJoin(unittest.TestCase):
    def setUp(self):
        self.ev = econ.parse_metaquotes([
            mq(840, "CPI m/m", "2026-12-10T13:30:00", "-0.1%", "0.4%", fc="0.1%"), mq(840, "Core CPI m/m", "2026-12-10T13:30:00", "0.2%", "0.3%"),
            mq(840, "CPI y/y", "2026-12-10T13:30:00", "3.7%"), mq(840, "Initial Jobless Claims", "2026-12-10T13:30:00", "181 K"),
            mq(276, "CPI m/m", "2026-12-10T13:30:00", "0.3%", "0.1%"), mq(840, "MNI Chicago Business Barometer", "2026-12-30T14:45:00", "53.9", "57.4")])

    def get(self, c, n):
        return next(e for e in self.ev if e["c"] == c and e["n"] == n)

    def test_right_figure_on_right_release(self):
        n, left = econ.join(self.ev, econ.parse_forexfactory([
            ff("USD", "Core CPI m/m", "2026-12-10T08:30:00-05:00", "0.25%", "0.3%"), ff("USD", "CPI m/m", "2026-12-10T08:30:00-05:00", "-0.1%", "0.4%"),
            ff("USD", "CPI y/y", "2026-12-10T08:30:00-05:00", "3.8%"), ff("USD", "Unemployment Claims", "2026-12-10T08:30:00-05:00", "188K"),
            ff("EUR", "German Prelim CPI m/m", "2026-12-10T08:30:00-05:00", "0.2%", "0.1%"),
            ff("USD", "Chicago PMI", "2026-12-30T09:45:00-05:00", "56.2", "57.4", "Low"), ff("USD", "Something Unknown", "2026-12-30T09:45:00-05:00", "9")]))
        self.assertEqual(n, 6)
        self.assertEqual([e["n"] for e in left], ["Something Unknown"])
        self.assertEqual([self.get("US", x)["e"] for x in ("CPI m/m", "Core CPI m/m", "CPI y/y", "Initial Jobless Claims")], ["-0.1%", "0.25%", "3.8%", "188K"])
        self.assertEqual(self.get("DE", "CPI m/m")["e"], "0.2%")
        self.assertEqual(self.get("US", "MNI Chicago Business Barometer")["e"], "56.2")

    def test_national_cpi_is_not_hicp(self):
        ev = econ.parse_metaquotes([mq(724, "CPI y/y", "2026-12-30T08:00:00", "3.5%", "4.0%"), mq(724, "HICP y/y", "2026-12-30T08:00:00", "3.4%", "4.1%")])
        econ.join(ev, econ.parse_forexfactory([ff("EUR", "Spanish Flash CPI y/y", "2026-12-30T03:00:00-05:00", "3.7%", "4.1%", "Low")]))
        self.assertEqual({e["n"]: e["e"] for e in ev}, {"CPI y/y": "3.7%", "HICP y/y": ""})

    def test_model_forecast_is_never_used(self):
        self.assertTrue(all(e["e"] == "" for e in self.ev))

    def test_wrong_time_does_not_match(self):
        self.assertEqual(econ.join(self.ev, econ.parse_forexfactory([ff("USD", "CPI m/m", "2026-12-11T08:30:00-05:00", "1%")]))[0], 0)

    def test_repeat_listing_keeps_the_printed_one(self):
        e = econ.parse_metaquotes([mq(756, "SNB Interest Rate Decision", "2026-12-10T08:30:00", "0.00%"), mq(756, "SNB Interest Rate Decision", "2026-12-10T09:00:00")])
        self.assertEqual([x["a"] for x in e], ["0.00%"])


class TestFinviz(unittest.TestCase):
    def test_fills_gaps_only(self):
        page = 'x{"calendarId":1,"event":"Initial Jobless Claims","date":"2026-12-24T08:30:00","actual":"190K","previous":"181K","forecast":"188K","teforecast":"185K","importance":2,"allDay":false}' \
               ',{"calendarId":2,"event":"Core Inflation Rate MoM","date":"2026-12-10T08:30:00","actual":"0.9%","previous":"0.3%","forecast":null,"teforecast":"0.5%","importance":3,"allDay":false}y'
        rows = econ.parse_finviz(page)
        self.assertEqual([(r["t"][:16], r["n"], r["e"]) for r in rows], [("2026-12-24T13:30", "Initial Jobless Claims", "188K"), ("2026-12-10T13:30", "Core Inflation Rate m/m", "")])
        ev = econ.parse_metaquotes([mq(840, "Initial Jobless Claims", "2026-12-24T13:30:00", "", "181 K"), mq(840, "Core CPI m/m", "2026-12-10T13:30:00", "0.2%", "0.3%")])
        self.assertEqual(econ.join(ev, rows)[0], 2)
        self.assertEqual({e["n"]: (e["a"], e["e"]) for e in ev}, {"Initial Jobless Claims": ("190K", "188K"), "Core CPI m/m": ("0.2%", "")})

    def test_what_counts_as_main(self):
        ev = econ.parse_metaquotes([mq(840, n, "2026-12-10T13:30:00") for n in (
            "Core PCE Price Index m/m", "CPI y/y", "CPI", "CPI n.s.a.", "Nonfarm Payrolls", "Government Payrolls", "ISM Manufacturing PMI", "CPI excl. Tobacco y/y", "Fed Chair Powell Speech",
            "Durable Goods Orders excl. Defense m/m", "Australia Consumer Price Index (CPI) y/y")])
        self.assertEqual({e["n"] for e in ev if e["main"]}, {"Core PCE Price Index m/m", "CPI y/y", "Nonfarm Payrolls", "ISM Manufacturing PMI", "Fed Chair Powell Speech",
                                                            "Australia Consumer Price Index (CPI) y/y"})


class TestMemory(unittest.TestCase):
    def test_frozen_after_release(self):
        old = econ.STORE
        with tempfile.TemporaryDirectory() as d:
            econ.STORE = Path(d) / "c.json"
            try:
                row = lambda e: econ.parse_forexfactory([ff("USD", "CPI m/m", "2026-12-10T08:30:00-05:00", e)])  # noqa: E731
                econ.remember(row("0.1%"), dt.datetime(2026, 12, 7, tzinfo=UTC))
                econ.remember(row("-0.1%"), dt.datetime(2026, 12, 10, 7, tzinfo=UTC))
                econ.remember(row("9%"), dt.datetime(2026, 12, 11, tzinfo=UTC))
                econ.remember([], dt.datetime(2026, 12, 14, tzinfo=UTC))
                self.assertEqual([e["e"] for e in json.loads(econ.STORE.read_text())], ["-0.1%"])
                econ.remember([{**row("7%")[0], "a": "0.0%"}], dt.datetime(2026, 12, 14, tzinfo=UTC))
                self.assertEqual([(e["e"], e["a"]) for e in json.loads(econ.STORE.read_text())], [("-0.1%", "0.0%")])
            finally:
                econ.STORE = old


class TestLink(unittest.TestCase):
    def test_days_and_places(self):
        ev = econ.parse_metaquotes([mq(392, "GDP q/q", "2026-12-07T23:50:00", "-0.2%"), mq(840, "Nonfarm Payrolls", "2026-12-08T13:30:00", "1K"),
                                    mq(826, "GDP m/m", "2026-12-08T07:00:00", "0.0%"), mq(840, "CPI n.s.a.", "2026-12-08T13:30:00", "3")])
        a = {"id": "JP10Y", "cls": "yield", "name": "JGBs 10Y", "date": dt.date(2026, 12, 8)}
        got = econ.for_move(a, ev)  # 23:50 UTC on the 7th is the 8th in Tokyo
        self.assertEqual([ev[i]["n"] for i in got["home"]], ["GDP q/q"])
        self.assertEqual([ev[i]["n"] for i in got["us"]], ["Nonfarm Payrolls"])
        fx = econ.for_move({"id": "GBPUSD=X", "cls": "fx", "name": "GBP/USD", "date": dt.date(2026, 12, 8)}, ev)
        self.assertEqual(len(fx["home"]), 2)
        self.assertIsNone(econ.for_move({"id": "AAPL", "cls": "stock", "name": "Apple", "date": dt.date(2026, 12, 8)}, ev))
        self.assertEqual(econ.watched({"cls": "spread", "id": "IT-DE10"}), ["IT", "DE", "EZ"])
        self.assertEqual(econ.watched({"cls": "spread", "id": "US2s10s"}), ["US"])


class TestTracker(unittest.TestCase):
    def test_pace_and_returns(self):
        idx = pd.bdate_range(end="2026-12-29", periods=400)
        rng = np.random.default_rng(0)
        v = np.concatenate([rng.normal(0, 0.01, 379), rng.normal(0, 0.03, 21)])
        mv = pd.Series(v, index=idx)
        lv = 100 * np.exp(mv.cumsum())
        t = stats.tracker(mv, stats.zscores(mv, 63), lv)
        self.assertAlmostEqual(t["pace"], 3, delta=0.8)
        self.assertAlmostEqual(np.exp(t["m1"]) - 1, lv.iloc[-1] / lv.iloc[-22] - 1)
        self.assertLessEqual(t["high"], 0)
        self.assertGreaterEqual(t["low"], 0)
        self.assertGreater(t["odd_days"], 3)
        self.assertIsNone(stats.tracker(mv.tail(100), mv.tail(100), lv.tail(100))["pace"])


if __name__ == "__main__":
    unittest.main()
