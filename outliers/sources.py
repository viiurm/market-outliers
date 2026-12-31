"""Everything that touches the internet. Each function returns plain pandas objects."""
from __future__ import annotations

import datetime as dt
import html
import io
import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from . import config

BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"}
POLITE = {"User-Agent": "market-outliers/1.0 (https://github.com/viiurm/market-outliers; personal student project)"}
CACHE = Path(__file__).resolve().parent.parent / "data" / "universe.json"


def get(url: str, headers=BROWSER, tries: int = 4, timeout: int = 30) -> requests.Response:
    err: Exception | None = None
    for i in range(tries):
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            err = e
            time.sleep(1.5 * 2**i)
    raise err  # type: ignore[misc]


# ---------- which stocks are in each index ----------

def _wiki(page: str, needs: tuple[str, ...], rows: tuple[int, int]) -> pd.DataFrame:
    tables = pd.read_html(io.StringIO(get(f"https://en.wikipedia.org/wiki/{page}", POLITE).text))
    for t in tables:
        t.columns = [re.sub(r"\[.*?\]", "", str(c)).strip() for c in t.columns]
        if all(any(n.lower() in c.lower() for c in t.columns) for n in needs) and rows[0] <= len(t) <= rows[1]:
            return t
    raise ValueError(f"no matching table on {page}")


def _col(t: pd.DataFrame, word: str) -> pd.Series:
    return t[next(c for c in t.columns if word.lower() in c.lower())].astype(str).str.strip()


def _london(tk: str) -> str:
    return tk.rstrip(".").replace(".", "-").replace("/", "-") + ".L"


def universe() -> tuple[list[dict], list[str]]:
    """Index members with sectors. Falls back to the last saved list if a page fails."""
    saved = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    fresh, warnings = {}, []

    def sp500():
        t = _wiki("List_of_S%26P_500_companies", ("Symbol", "GICS Sector"), (480, 520))
        return [[s.replace(".", "-"), n, g] for s, n, g in zip(_col(t, "Symbol"), _col(t, "Security"), _col(t, "GICS Sector"))]

    def ftse(page, rows):
        t = _wiki(page, ("Company", "Ticker", "sector"), rows)
        return [[_london(s), n, g] for s, n, g in zip(_col(t, "Ticker"), _col(t, "Company"), _col(t, "sector"))]

    def stoxx():
        t = _wiki("EURO_STOXX_50", ("Ticker", "Main listing", "Sector"), (45, 55))
        return [[s, n, g] for s, n, g in zip(_col(t, "Ticker"), _col(t, "Name"), _col(t, "Sector"))]

    jobs = {"sp500": sp500, "ftse100": lambda: ftse("FTSE_100_Index", (95, 105)),
            "ftse250": lambda: ftse("FTSE_250_Index", (235, 260)), "stoxx50": stoxx}
    for key, job in jobs.items():
        try:
            fresh[key] = job()
        except Exception as e:  # noqa: BLE001 - any failure means use the saved list
            if key not in saved:
                raise
            fresh[key] = saved[key]
            warnings.append(f"{config.STOCK_SETS[key][0]} member list could not be refreshed, using the saved one ({type(e).__name__})")
    fresh["korea"] = [[k + ".KS", *v] for k, v in config.KOREA.items()]
    fresh["japan"] = [[k + ".T", *v] for k, v in config.JAPAN.items()]
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(fresh, ensure_ascii=False, indent=0, sort_keys=True))
    out, seen = [], set()
    for key, rows in fresh.items():
        for sym, name, sector in rows:
            if sym not in seen:
                seen.add(sym)
                out.append({"id": sym, "name": name, "sector": sector, "set": key})
    return out, warnings


# ---------- cleaning ----------

def finished_only(s: pd.Series, region: str, now: dt.datetime) -> pd.Series:
    """Drop a trading day that is still in progress, or that Yahoo has pre-dated."""
    tz, h, m = config.CLOSES[region]
    local = now.astimezone(ZoneInfo(tz))
    done_today = h < 24 and local >= local.replace(hour=h, minute=m, second=0, microsecond=0) + dt.timedelta(minutes=15)
    last = local.date() if done_today else local.date() - dt.timedelta(days=1)
    return s[s.index.date <= last]


def fix_units(s: pd.Series) -> pd.Series:
    """London prices sometimes flip between pounds and pence. Undo 100x jumps."""
    r = np.log(s / s.shift(1))
    flips = pd.Series(0.0, index=s.index)
    flips[(r - np.log(100)).abs() < 0.22] = 1
    flips[(r + np.log(100)).abs() < 0.22] = -1
    if not flips.any():
        return s
    level = flips.cumsum()
    return s / 100 ** (level - level.iloc[-1])


def drop_spikes(s: pd.Series, kind: str) -> pd.Series:
    """Remove one-day bad prints: a huge jump that is almost exactly undone next day.

    The latest day is never removed, because there is no next day to prove it wrong.
    """
    s = s.dropna()
    ch = np.log(s / s.shift(1)) if kind == "price" else s.diff()
    nxt = ch.shift(-1)
    typical = ch.abs().rolling(63, min_periods=20, center=True).median()
    floor = 0.03 if kind == "price" else 0.10
    bad = (ch.abs() > (12 * typical).clip(lower=floor)) & ((ch + nxt).abs() < 0.15 * ch.abs())
    return s[~bad.fillna(False)]


# ---------- prices ----------

def yahoo(symbols: list[str], batch: int = 80) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(close, dividend-adjusted close), ten-plus years daily."""
    import yfinance as yf

    start = (dt.date.today() - dt.timedelta(days=int(365.25 * 10.6))).isoformat()
    closes, adjs = [], []

    def pull(chunk):
        d = yf.download(chunk, start=start, auto_adjust=False, progress=False, threads=8, group_by="column", timeout=30)
        if d is None or d.empty:
            return
        closes.append(d["Close"].dropna(how="all", axis=1))
        adjs.append(d["Adj Close"].dropna(how="all", axis=1))

    todo = list(symbols)
    for attempt in range(3):
        size = batch if attempt == 0 else 20
        for i in range(0, len(todo), size):
            try:
                pull(todo[i:i + size])
            except Exception as e:  # noqa: BLE001
                print("yahoo batch failed:", type(e).__name__, e)
            time.sleep(1)
        have = set().union(*[set(c.columns) for c in closes]) if closes else set()
        todo = [s for s in symbols if s not in have]
        if not todo:
            break
        time.sleep(15)
    if todo:
        print("yahoo missing:", todo)

    def join(parts):
        d = pd.concat(parts, axis=1, sort=True)
        d = d.loc[:, ~d.columns.duplicated()].sort_index()
        d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
        return d
    return join(closes), join(adjs)


def hourly_closes(hourly: pd.Series, region: str) -> pd.Series:
    """Each weekday's close from hourly prices, but only where the final hour is actually there.

    The hourly feed can lag, and the latest price it has is then not the close.
    """
    tz, h, m = config.CLOSES[region]
    s = hourly.tz_convert(tz)
    s = s[s.index.weekday < 5].tz_localize(None)
    last = s.groupby(s.index.normalize()).tail(1)
    minute = last.index.hour * 60 + last.index.minute
    last = last[minute >= h * 60 + m - 60]
    last.index = last.index.normalize()
    return last


def fill_late(close: pd.DataFrame, adj: pd.DataFrame, regions: dict[str, str], now: dt.datetime) -> list[str]:
    """Yahoo sometimes leaves out the last daily bar for hours. Its latest quote still has the price.

    Only fills a day that is finished, that the symbol lacks, and that the quote is actually stamped with.
    """
    import yfinance as yf

    late = []
    for s, reg in regions.items():
        if s not in close or s not in adj:
            continue
        have = finished_only(close[s].dropna(), reg, now)
        days = finished_only(pd.Series(1, index=pd.bdate_range(end=now.date(), periods=5)), reg, now).index
        if len(have) and len(days) and have.index[-1] < days[-1]:
            late.append(s)

    def one(s):
        try:
            tk = yf.Ticker(s)
            tk.history(period="5d")
            m = tk.history_metadata
            when = pd.Timestamp(m["regularMarketTime"], unit="s", tz="UTC") if not isinstance(m["regularMarketTime"], pd.Timestamp) \
                else m["regularMarketTime"]
            local = when.tz_convert(m["exchangeTimezoneName"])
            got = {local.normalize().tz_localize(None): float(m["regularMarketPrice"])}
            if s.startswith("^") or s.endswith(("-USD", "=X", "=F")):  # no closing auction, so the last hourly value is the close
                hourly = tk.history(period="5d", interval="60m")["Close"].dropna()
                for day, px in hourly_closes(hourly, regions[s]).items():
                    got.setdefault(day, float(px))
            return s, got
        except Exception as e:  # noqa: BLE001
            print("late fill failed:", s, type(e).__name__, str(e)[:80])
            return s, {}

    filled = []
    with ThreadPoolExecutor(6) as ex:
        for s, got in ex.map(one, late):
            for day, px in sorted(got.items()):
                # Judge by finished days only: today's half-made bar must not hide a gap before it.
                have = finished_only(close[s].dropna(), regions[s], now)
                if not px or day <= have.index[-1] or not len(finished_only(pd.Series([px], index=[day]), regions[s], now)):
                    continue
                ratio = adj[s].dropna().asof(have.index[-1]) / have.iloc[-1]
                close.loc[day, s], adj.loc[day, s] = px, px * ratio
                filled.append(s)
    close.sort_index(inplace=True)
    adj.sort_index(inplace=True)
    print(f"late prices: {len(late)} symbols behind, {len(set(filled))} filled from the latest quote")
    return filled


# ---------- bond yields ----------

def cnbc_symbol(code: str, tenor: int) -> str:
    return f"US{tenor}Y" if code == "US" else f"{code}{tenor}Y-{code}"


def parse_cnbc(bars: list[dict]) -> pd.Series:
    d = pd.DataFrame(bars)
    d.index = pd.to_datetime(d["tradeTime"].str[:8])
    d = d[["open", "high", "low", "close"]].astype(float)
    d = d[~d.index.duplicated(keep="last")].sort_index()
    d = d[d.index.weekday < 5]
    # A bar with no trading range that repeats the last close is a holiday, not a quiet day.
    holiday = (d.high == d.low) & (d.close == d.close.shift(1))
    return d.loc[~holiday & (d.close != 0), "close"]


def merge_closes(parts: list[pd.Series]) -> pd.Series:
    """Combine answers to the same question. Where they overlap, the later answer wins."""
    d = pd.concat(parts)
    return d[~d.index.duplicated(keep="last")].sort_index()


def add_previous_close(s: pd.Series, asof: pd.Timestamp, quote: dict) -> pd.Series:
    """Backup for a missing last day: today's live quote says where yesterday closed.

    If that equals the last close we hold, yesterday was a holiday and there is nothing to add.
    """
    try:
        traded = pd.Timestamp(quote["last_time"][:10])
        prev = float(quote["previous_day_closing"].rstrip("%"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return s
    next_day = asof + pd.offsets.BDay(1)
    if s.index[-1] >= asof or traded != next_day or prev <= -5 or prev == 0 or abs(prev - s.iloc[-1]) < 0.0006:
        return s
    return pd.concat([s, pd.Series([prev], index=[asof])])


def yields(asof: dt.date | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Daily closes for every bond. The source sometimes leaves the newest day out of one answer
    and includes it in the next, so keep asking with a different range until it shows up."""
    want = pd.Timestamp(asof) if asof else None
    today = dt.date.today()
    end = (today + dt.timedelta(days=1)).strftime("%Y%m%d000000")
    long = int(365.25 * 10.6)
    jobs = [(f"{c}{t}Y", cnbc_symbol(c, t)) for c, _, ts in config.COUNTRIES for t in ts]

    def ask(sym, days):
        start = (today - dt.timedelta(days=days)).strftime("%Y%m%d000000")
        r = get(f"https://ts-api.cnbc.com/harmony/app/bars/{sym}/1D/{start}/{end}/adjusted/EST5EDT.json")
        return parse_cnbc(r.json()["barData"]["priceBars"])

    def one(job):
        key, sym = job
        try:
            parts = [ask(sym, long)]
        except Exception as e:  # noqa: BLE001
            print("yield failed:", key, type(e).__name__, str(e)[:100])
            return key, None
        for days in (45, long - 7, 30):
            if want is None or merge_closes(parts).index[-1] >= want:
                break
            try:
                parts.append(ask(sym, days))
            except Exception as e:  # noqa: BLE001
                print("yield retry failed:", key, type(e).__name__)
        return key, merge_closes(parts)

    with ThreadPoolExecutor(4) as ex:
        got = dict(ex.map(one, jobs))
    missing = [k for k, v in got.items() if v is None]
    good = {k: v for k, v in got.items() if v is not None}
    if not good:
        raise RuntimeError("no bond yields could be downloaded")
    behind = {cnbc_symbol(c, t): f"{c}{t}Y" for c, _, ts in config.COUNTRIES for t in ts
              if want is not None and f"{c}{t}Y" in good and good[f"{c}{t}Y"].index[-1] < want}
    if behind:
        try:
            j = get("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=" + "|".join(behind) +
                    "&requestMethod=itv&noform=1&fund=1&output=json").json()
            for q in j["FormattedQuoteResult"]["FormattedQuote"]:
                k = behind.get(q.get("symbol"))
                if k:
                    good[k] = add_previous_close(good[k], want, q)
        except Exception as e:  # noqa: BLE001
            print("bond quotes failed:", type(e).__name__)
        print("yields behind:", {k: str(good[k].index[-1].date()) for k in behind.values()})
    return pd.DataFrame(good).sort_index(), missing


# ---------- headlines ----------

def earnings(asof: dt.date, now: dt.datetime) -> dict[str, dict]:
    """US results: who just reported, and who reports in the next two weeks. {ticker: {last, next}}"""
    import yfinance as yf

    def pull() -> dict[str, dict]:
        out: dict[str, dict] = {}
        for a, b, key in ((asof - dt.timedelta(days=4), now.date(), "last"), (now.date(), now.date() + dt.timedelta(days=21), "next")):
            for page in range(20):
                d = yf.Calendars(start=a, end=b).get_earnings_calendar(limit=100, offset=page * 100, filter_most_active=False)
                if d is None or d.empty:
                    break
                when = next((c for c in d.columns if "date" in c.lower()), None)
                for sym, row in d.iterrows():
                    day = pd.Timestamp(row[when])
                    if pd.notna(day):
                        slot, iso = out.setdefault(str(sym), {}), day.date().isoformat()
                        slot[key] = max(slot.get(key, iso), iso) if key == "last" else min(slot.get(key, iso), iso)
                if len(d) < 100:
                    break
                time.sleep(0.5)
        return out

    for i in range(3):
        try:
            return pull()
        except Exception as e:  # noqa: BLE001 - a nice extra, never worth failing the run for
            print("earnings failed:", type(e).__name__, str(e)[:100])
            time.sleep(8 * (i + 1))
    return {}


def parse_rss(xml: bytes, limit: int = 20) -> list[dict]:
    out = []
    for it in ET.fromstring(xml).iter("item"):
        title = html.unescape(it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(dt.timezone.utc)
        except (TypeError, ValueError):
            continue
        link = (it.findtext("link") or "").strip()
        if title and link.startswith("https://"):
            out.append({"t": title, "s": src, "u": link, "d": when.isoformat(timespec="minutes")})
        if len(out) >= limit:
            break
    return out


def google_news(query: str, days: int = 3) -> list[dict]:
    q = quote_plus(f"{query} when:{days}d")
    return parse_rss(get(f"https://news.google.com/rss/search?q={q}&hl=en-GB&gl=GB&ceid=GB:en", tries=3).content)


# Quote pages and regulatory boilerplate that match a name but explain nothing.
JUNK = re.compile(r"stock (price|quote)|quote (&|and) history|share price (today|live)|price and forecast|form 8|holding\(s\)|"
                  r"voting rights|director/pdmr|transaction in own|net asset value|dividend analysis|true worth|price target history|"
                  r"^reg - |block listing|total voting", re.I)
PROMO = re.compile(r"kalkine|marketbeat|stocktwits|simplywall|zacks|trefis|gurufocus|newsbreak", re.I)
MOVED = re.compile(r"\b(shares?|stock|yields?|currency|price)\b.*\b(rise|rises|rose|jump|jumps|soar|soars|surge|surges|gain|gains|climb|climbs|rally|rallies|"
                   r"fall|falls|fell|drop|drops|slump|slumps|slide|slides|plunge|plunges|sink|sinks|tumble|tumbles|lower|higher|down|up|"
                   r"underperforms|outperforms)\b|\b(why|after|as)\b", re.I)


def mentions(title: str, word: str) -> bool:
    """Is the word in the headline? Short names such as Next, BP or 3M must match in capitals too."""
    strict = len(word) <= 4 and word != word.lower()
    return re.search(rf"\b{re.escape(word)}", title, 0 if strict else re.I) is not None


def headlines(jobs: dict[str, tuple[str, tuple[str, ...]]], keep: int = 3) -> tuple[dict[str, list[dict]], int]:
    """jobs: id -> (search, words of which at least one must be in the headline)."""
    failed = 0

    def matching(found, words):
        hits, seen = [], set()
        for h in found:
            low = h["t"].lower()
            stem = re.sub(r"\W+", "", low)[:45]
            if stem in seen or JUNK.search(h["t"]) or PROMO.search(h["s"]) or not any(mentions(h["t"], w) for w in words):
                continue
            seen.add(stem)
            hits.append(h)
        return hits

    def one(item):
        key, (query, words) = item
        try:
            hits = matching(google_news(query), words)
            if not hits and query.startswith('"'):  # nothing about the shares, so try the name alone
                hits = matching(google_news(query.split('" ')[0] + '"'), words)
        except Exception as e:  # noqa: BLE001
            print("news failed:", key, type(e).__name__)
            return key, None
        time.sleep(0.4)
        # Headlines that talk about a move come first, then better-known outlets, then the newest.
        hits.sort(key=lambda h: h["d"], reverse=True)
        hits.sort(key=lambda h: (not MOVED.search(h["t"]), not h["s"].startswith(TRUSTED)))
        return key, hits[:keep]

    out = {}
    with ThreadPoolExecutor(4) as ex:
        for key, hits in ex.map(one, jobs.items()):
            if hits is None:
                failed += 1
            elif hits:
                out[key] = hits
    return out, failed


MACRO_FEEDS = [
    ("BBC", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("CNBC", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
]
# Searches for the wider story, kept to outlets worth reading.
MACRO_SEARCHES = ["bond yields", "central bank interest rates", "stock markets Wall Street FTSE", "inflation economy", "dollar currency"]
TRUSTED = ("Financial Times", "Bloomberg", "Reuters", "The Wall Street Journal", "WSJ", "CNBC", "BBC", "The Guardian", "The Economist",
           "Barron's", "MarketWatch", "The New York Times", "Associated Press", "AP News", "Nikkei Asia", "The Times", "Sky News")
MACRO_WORDS = re.compile(
    r"\b(inflation|interest rate|rate (cut|hike|rise)|central bank|fed\b|federal reserve|bank of england|boe\b|ecb\b|"
    r"bank of japan|boj\b|bond|gilt|yield|treasur|gdp|recession|unemployment|jobs report|payroll|tariff|dollar|sterling|"
    r"pound|yen\b|euro\b|oil price|budget|markets?\b|stocks|shares|ftse|wall street)", re.I)


def macro_news(limit: int = 12) -> list[dict]:
    items = []
    for name, url in MACRO_FEEDS:
        try:
            got = parse_rss(get(url, tries=2).content, 40)
        except Exception as e:  # noqa: BLE001
            print("feed failed:", name, type(e).__name__)
            continue
        cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=40)).isoformat(timespec="minutes")
        items += [{**h, "s": name} for h in got if h["d"] >= cutoff and MACRO_WORDS.search(h["t"])][:6]
    for q in MACRO_SEARCHES:
        try:
            items += [h for h in google_news(q, 1) if h["s"].startswith(TRUSTED) and not JUNK.search(h["t"])][:4]
        except Exception as e:  # noqa: BLE001
            print("macro search failed:", q, type(e).__name__)
    out, seen = [], set()
    for h in sorted(items, key=lambda h: h["d"], reverse=True):
        stem = re.sub(r"\W+", "", h["t"].lower())[:40]
        if stem not in seen:
            seen.add(stem)
            out.append(h)
    return out[:limit]
