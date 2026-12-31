"""The economic calendar: what is due, what was expected and what was printed.

Two free sources are combined, because neither is enough alone:
  * MetaQuotes (mql5.com) has times, printed values, previous values and revisions for every
    country. It also has a "forecast", but that is its own model and NOT what economists
    expected, so it is deliberately ignored. (It had US CPI at +0.1% in December 2026 when
    the consensus was -0.1%.)
  * ForexFactory's public weekly feed has the real consensus, but only for the current week and
    without printed values. Each day's consensus is saved in data/consensus.json so that
    last week's numbers are still there on Monday and a history of surprises builds up.
  * Finviz has US consensus and printed values for the current week. It only fills US gaps, because
    MetaQuotes sometimes leaves a print such as weekly jobless claims blank.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import sources

STORE = Path(__file__).resolve().parent.parent / "data" / "consensus.json"
UTC = dt.timezone.utc
# ISO number -> (code, name, time zone used to decide which trading day an event belongs to)
PLACES = {
    840: ("US", "United States", "America/New_York"), 826: ("GB", "United Kingdom", "Europe/London"),
    999: ("EZ", "Euro area", "Europe/Paris"), 276: ("DE", "Germany", "Europe/Berlin"),
    250: ("FR", "France", "Europe/Paris"), 380: ("IT", "Italy", "Europe/Rome"), 724: ("ES", "Spain", "Europe/Madrid"),
    392: ("JP", "Japan", "Asia/Tokyo"), 36: ("AU", "Australia", "Australia/Sydney"), 124: ("CA", "Canada", "America/Toronto"),
    756: ("CH", "Switzerland", "Europe/Zurich"), 752: ("SE", "Sweden", "Europe/Stockholm"), 578: ("NO", "Norway", "Europe/Oslo"),
    554: ("NZ", "New Zealand", "Pacific/Auckland"), 410: ("KR", "South Korea", "Asia/Seoul"), 156: ("CN", "China", "Asia/Shanghai"),
}
NAMES = {c: n for c, n, _ in PLACES.values()}
ZONES = {c: z for c, _, z in PLACES.values()}
FF_COUNTRY = {"USD": "US", "GBP": "GB", "EUR": "EZ", "JPY": "JP", "AUD": "AU", "CAD": "CA", "CHF": "CH", "NZD": "NZ", "CNY": "CN"}
FF_PREFIX = {"german": "DE", "french": "FR", "italian": "IT", "spanish": "ES"}

# ForexFactory's name -> MetaQuotes' name, where the wording is too different to match by eye.
ALIAS = {
    "non-farm employment change": "nonfarm payrolls", "adp non-farm employment change": "adp nonfarm employment change",
    "unemployment claims": "initial jobless claims", "federal funds rate": "fed interest rate decision",
    "official bank rate": "boe interest rate decision", "main refinancing rate": "ecb interest rate decision",
    "cash rate": "rba interest rate decision", "official cash rate": "rbnz interest rate decision",
    "boj policy rate": "boj interest rate decision", "overnight rate": "boc interest rate decision",
    "snb policy rate": "snb interest rate decision", "chicago pmi": "mni chicago business barometer",
    "crude oil inventories": "eia crude oil stocks change", "natural gas storage": "eia natural gas storage change",
    "fomc meeting minutes": "fomc minutes", "claimant count change": "claimant count change",
    "kof economic barometer": "kof leading indicator", "m3 money supply y/y": "ecb m3 money supply y/y",
    "private loans y/y": "ecb households loans y/y", "cb consumer confidence": "cb consumer confidence index",
    # Finviz's names
    "non farm payrolls": "nonfarm payrolls", "adp employment change": "adp nonfarm employment change", "inflation rate m/m": "cpi m/m",
    "inflation rate y/y": "cpi y/y", "core inflation rate m/m": "core cpi m/m", "core inflation rate y/y": "core cpi y/y",
    "gdp growth rate q/q": "gdp q/q", "jolts": "jolts job openings", "ism services": "ism non-manufacturing pmi",
    "average earnings index 3m/y": "average weekly earnings, total pay y/y", "ism services pmi": "ism non-manufacturing pmi",
}

# The releases that move bonds, FX and indices. Everything else is only in the "All" view.
MAIN = re.compile(
    r"interest rate decision|deposit facility rate|\bcpi\b|\bhicp\b|pce price|nonfarm payrolls|unemployment rate|employment change|"
    r"jobless claims|average (hourly|weekly) earnings|wage price index|\bgdp\b|retail sales|\bism\b|"
    r"(manufacturing|services|composite) pmi|fomc|minutes|press conference|(governor|chair|president) \w+ (speech|testimony)|"
    r"jolts|tankan|durable goods orders m/m|cb consumer confidence|michigan inflation expectations|labor cash earnings|policy meeting accounts|\bifo\b|\bzew\b|michigan consumer sentiment|ppi m/m|monetary policy (report|statement)|outlook report", re.I)
MINOR = re.compile(r"n\.s\.a|excl|\bex\b|price expectations|consumer expectations|cleveland|dallas|richmond|trimmed|weighted|continuing|4-week|private|manufacturing payrolls|"
                   r"government payrolls|participation|deflator|price index q/q|control|\bcpi$|\bhicp$|new orders|employment index|prices paid|\bu6\b|gdp sales|full-time|deficit|electronic card|^core durable", re.I)


def clean(v) -> str:
    return re.sub(r"\s+", "", str(v or "").replace("\u200b", "").replace("\xa0", ""))


SCALE = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}


def number(v: str) -> float | None:
    """'-6K' -> -6000, '3.7%' -> 3.7, '$-6.71B' -> -6.71e9. None if there is no number."""
    m = re.fullmatch(r"([+-]?)[^\d.+-]*([+-]?)(\d[\d,]*\.?\d*|\.\d+)\s*([KMBT]?)%?", clean(v))
    if not m:
        return None
    x = float(m[3].replace(",", "")) * SCALE.get(m[4], 1)
    return -x if "-" in (m[1], m[2]) else x


def places(v: str) -> int:
    m = re.search(r"\.(\d+)", v)
    return len(m[1]) if m else 0


def same_value(a: str, b: str) -> bool | None:
    """True if two figures agree once both are rounded to the coarser one. None if either is missing."""
    x, y = number(a), number(b)
    if x is None or y is None:
        return None
    unit = lambda v: SCALE.get((re.search(r"([KMBT])%?$", v) or [None, ""])[1], 1)  # noqa: E731
    step = max(unit(clean(a)) * 10.0 ** -places(clean(a)), unit(clean(b)) * 10.0 ** -places(clean(b)))
    return abs(x - y) <= step * 0.5001


def surprise(actual: str, expected: str) -> str | None:
    x, y = number(actual), number(expected)
    if x is None or y is None:
        return None
    return "in line" if same_value(actual, expected) else "above" if x > y else "below"


# ---------- downloads ----------

def metaquotes(a: dt.date, b: dt.date) -> list[dict]:
    r = requests.post("https://www.mql5.com/en/economic-calendar/content", timeout=60,
                      headers={**sources.POLITE, "X-Requested-With": "XMLHttpRequest"},
                      data={"date_mode": "1", "from": f"{a}T00:00:00", "to": f"{b}T23:59:59", "importance": "15", "currencies": "262143"})
    r.raise_for_status()
    return r.json()


def parse_metaquotes(rows: list[dict]) -> list[dict]:
    out = {}
    for e in rows:
        if e.get("Country") not in PLACES:
            continue
        c = PLACES[e["Country"]][0]
        when = dt.datetime.fromisoformat(e["FullDate"]).replace(tzinfo=UTC)
        holiday = e.get("Importance") == "none"
        actual, prev, was = clean(e.get("ActualValue")), clean(e.get("PreviousValue")), clean(e.get("OldPreviousValue"))
        name = e["EventName"].strip()
        ev = {"t": when.isoformat(timespec="minutes"), "c": c, "n": name, "a": actual, "e": "", "p": prev, "r": was if was != prev else "",
              "main": bool(MAIN.search(name)) and not MINOR.search(name) and not holiday, "hol": holiday,
              "allday": e.get("TimeMode") != 0}
        key = (c, name, when.date())
        # The same release is sometimes listed twice; keep the one with a printed value.
        if key not in out or (actual and not out[key]["a"]):
            out[key] = ev
    return sorted(out.values(), key=lambda e: e["t"])


def forexfactory() -> list[dict]:
    rows = sources.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", sources.POLITE, tries=3).json()
    return parse_forexfactory(rows)


def parse_forexfactory(rows: list[dict]) -> list[dict]:
    out = []
    for e in rows:
        c = FF_COUNTRY.get(e.get("country"))
        if not c or e.get("impact") == "Holiday":
            continue
        title = e["title"].strip()
        first = title.split()[0].lower()
        if first in FF_PREFIX:
            c, title = FF_PREFIX[first], title.split(None, 1)[1]
        when = dt.datetime.fromisoformat(e["date"]).astimezone(UTC)
        out.append({"t": when.isoformat(timespec="minutes"), "c": c, "n": title, "e": clean(e.get("forecast")), "p": clean(e.get("previous")),
                    "impact": e.get("impact", "")})
    return out


def parse_finviz(page: str) -> list[dict]:
    """US rows from the data embedded in Finviz's calendar page. Its times are New York times."""
    out, dec, i = [], json.JSONDecoder(), 0
    swap = {"mom": "m/m", "yoy": "y/y", "qoq": "q/q"}
    while (i := page.find('{"calendarId"', i)) >= 0:
        try:
            e, end = dec.raw_decode(page, i)
        except ValueError:
            i += 1
            continue
        i = end
        if e.get("allDay") or not e.get("date"):
            continue
        when = dt.datetime.fromisoformat(e["date"]).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)
        name = re.sub(r"\b(mom|yoy|qoq)\b", lambda m: swap[m[0].lower()], e["event"], flags=re.I)
        # "teforecast" is a model's guess, so only the consensus in "forecast" counts as expected.
        out.append({"t": when.isoformat(timespec="minutes"), "c": "US", "n": name, "e": clean(e.get("forecast")), "p": clean(e.get("previous")),
                    "a": clean(e.get("actual")), "impact": "High" if e.get("importance") == 3 else ""})
    return out


# ---------- joining the two ----------

STAGE = re.compile(r"\b(prelim|preliminary|prel|flash|final|revised|advance|adv|second estimate|2nd est|3rd est)\b|[,.()]", re.I)
PERIOD = re.compile(r"\b([mqy3w])/([mqy])\b", re.I)


def norm(n: str) -> str:
    n = re.sub(r"\s+", " ", STAGE.sub(" ", n.lower())).strip()
    return ALIAS.get(n, n)


def similarity(ff: dict, mq: dict) -> float:
    """0 to about 1.3. Same country and nearly the same time are required before this is asked."""
    a, b = norm(ff["n"]), norm(mq["n"])
    pa, pb = PERIOD.search(a), PERIOD.search(b)
    if pa and pb and pa[0] != pb[0]:
        return 0.0
    if ("core" in a) != ("core" in b) or ("hicp" in a) != ("hicp" in b):
        return 0.0  # different measures of inflation, even when the figures are close
    score = 1.0 if a == b else SequenceMatcher(None, " ".join(sorted(a.split())), " ".join(sorted(b.split()))).ratio()
    # The previous figure is a strong clue, but it may since have been revised, so check both versions.
    checks = [x for x in (same_value(ff["p"], mq["p"]), same_value(ff["p"], mq["r"])) if x is not None]
    return score + (0.3 if any(checks) else -0.25 if checks and score < 1 else 0.0)


def join(events: list[dict], consensus: list[dict]) -> tuple[int, list[dict]]:
    """Copy each consensus figure onto its event. Returns (matched, the ones left over)."""
    by_place: dict[str, list[dict]] = {}
    for e in events:
        by_place.setdefault(e["c"], []).append(e)
    pairs, left = [], []
    for i, f in enumerate(consensus):
        t = dt.datetime.fromisoformat(f["t"])
        for e in by_place.get(f["c"], []):
            if abs((dt.datetime.fromisoformat(e["t"]) - t).total_seconds()) <= 45 * 60:
                s = similarity(f, e)
                if s >= 0.78:
                    pairs.append((s, i, id(e), f, e))
    used_f, used_e = set(), set()
    for s, i, j, f, e in sorted(pairs, key=lambda p: -p[0]):  # best matches first, each used once
        if i in used_f or j in used_e:
            continue
        used_f.add(i)
        used_e.add(j)
        e["e"] = e["e"] or f["e"]
        e["a"] = e["a"] or f.get("a", "")
        if f.get("src") != "finviz" and not e.get("a_time"):
            e["t"], e["a_time"] = f["t"], True  # the two differ by up to half an hour; ForexFactory's times are the checked ones
        if f.get("impact") == "High":
            e["main"] = True
    left = [f for i, f in enumerate(consensus) if i not in used_f and f["e"]]
    return len(used_f), left


def remember(new: list[dict], now: dt.datetime) -> list[dict]:
    """Merge today's consensus into the saved file. A figure is frozen once the release is out."""
    saved = json.loads(STORE.read_text()) if STORE.exists() else []
    known = {(e["c"], e["n"], e["t"][:10], e.get("src", "")): e for e in saved}
    for e in new:
        k = (e["c"], e["n"], e["t"][:10], e.get("src", ""))
        out_already = dt.datetime.fromisoformat(e["t"]) < now
        if (e["e"] or e.get("a")) and (k not in known or not out_already):
            known[k] = {x: e.get(x, "") for x in ("t", "c", "n", "e", "p", "a", "impact", "src")}
        elif k in known and e.get("a") and not known[k].get("a"):
            known[k]["a"] = e["a"]  # the print arrives later; the consensus stays as it was
    rows = sorted(known.values(), key=lambda e: (e["t"], e["c"], e["n"]))
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n")
    return rows


def load(now: dt.datetime) -> tuple[list[dict], list[dict], list[str]]:
    """(events from ten days ago to four weeks ahead, next rate decisions, warnings)"""
    warnings: list[str] = []
    today = now.date()
    try:
        events = parse_metaquotes(metaquotes(today - dt.timedelta(days=10), today + dt.timedelta(days=16)) +
                                  metaquotes(today + dt.timedelta(days=17), today + dt.timedelta(days=45)) +
                                  metaquotes(today + dt.timedelta(days=46), today + dt.timedelta(days=75)))
    except Exception as e:  # noqa: BLE001
        print("calendar failed:", type(e).__name__, str(e)[:120])
        return [], [], ["The economic calendar did not load today"]
    backup = []
    try:
        backup = [{**e, "src": "finviz"} for e in parse_finviz(sources.get("https://finviz.com/calendar/economic", sources.POLITE, tries=2).text)]
    except Exception as e:  # noqa: BLE001
        print("US backup failed:", type(e).__name__, str(e)[:120])
    try:
        fresh = forexfactory()
    except Exception as e:  # noqa: BLE001
        print("consensus failed:", type(e).__name__, str(e)[:120])
        fresh = []
        warnings.append("Today's consensus forecasts did not load, so some expected figures may be missing")
    start = (now - dt.timedelta(days=10)).isoformat()
    saved = [e for e in remember(fresh + backup, now) if e["t"] >= start]
    book = [e for e in saved if e.get("src") != "finviz"]
    n, left = join(events, book)
    had = sum(bool(e["a"]) for e in events)
    m, _ = join(events, [e for e in saved if e.get("src") == "finviz"])
    print(f"US backup: matched {m} of {len(backup)} rows, filled {sum(bool(e['a']) for e in events) - had} missing prints")
    print(f"calendar: {len(events)} events, consensus for {n} of {len(book)}; unmatched: {[(e['c'], e['n']) for e in left]}")
    for f in left:  # a consensus with no partner is still worth showing
        events.append({"t": f["t"], "c": f["c"], "n": f["n"], "a": "", "e": f["e"], "p": f["p"], "r": "", "main": f["impact"] == "High",
                       "hol": False, "allday": False, "lone": True})
    for e in events:
        if re.search(r"\bhicp\b", e["n"], re.I) and not e["e"] and e["c"] != "EZ":
            e["main"] = False  # the national CPI is the one quoted, unless the consensus is for this version
        e["s"] = surprise(e["a"], e["e"])
        e.pop("a_time", None)
    decisions, seen = [], set()
    for e in sorted(events, key=lambda e: e["t"]):
        bank = re.match(r"(.+?) (Deposit Facility |)(Interest )?Rate Decision", e["n"])
        if bank and e["t"] >= now.isoformat() and e["c"] not in seen:
            seen.add(e["c"])
            decisions.append({"c": e["c"], "bank": bank[1], "t": e["t"]})
    horizon = (now + dt.timedelta(days=28)).isoformat()
    return sorted((e for e in events if e["t"] <= horizon), key=lambda e: e["t"]), decisions, warnings


# ---------- linking data to moves ----------

def local_day(e: dict, zone: str | None = None) -> str:
    return dt.datetime.fromisoformat(e["t"]).astimezone(ZoneInfo(zone or ZONES[e["c"]])).date().isoformat()


CCY_PLACE = {"USD": ["US"], "GBP": ["GB"], "EUR": ["EZ", "DE", "FR", "IT", "ES"], "JPY": ["JP"], "AUD": ["AU"], "CAD": ["CA"], "CHF": ["CH"],
             "NZD": ["NZ"], "SEK": ["SE"], "NOK": ["NO"]}
INDEX_PLACE = {"^GSPC": ["US"], "^IXIC": ["US"], "^FTSE": ["GB"], "^FTMC": ["GB"], "^STOXX50E": ["EZ", "DE", "FR"], "^KS11": ["KR"], "^N225": ["JP"], "^VIX": ["US"]}
EURO = {"DE", "FR", "IT", "ES"}


def watched(a: dict) -> list[str]:
    """Countries whose data would be the first suspect for this market. Empty for single stocks and crypto."""
    if a["cls"] == "yield":
        c = a["id"][:2]
        return [c, "EZ"] if c in EURO else [c]
    if a["cls"] == "spread":
        codes = re.findall(r"(US|GB|DE|FR|IT|ES|JP|AU|CA)", a["id"])
        return list(dict.fromkeys(codes + (["EZ"] if EURO & set(codes) else [])))
    if a["cls"] == "fx":
        b, q = a["name"].split("/")
        return CCY_PLACE[b] + CCY_PLACE[q]
    return INDEX_PLACE.get(a["id"], [])


def for_move(a: dict, events: list[dict]) -> dict | None:
    """Main releases on the day of the move: home ones, plus US ones because those move everybody."""
    home = watched(a)
    if not home or not events:
        return None
    day = a["date"].isoformat()
    zone = "Europe/London" if a["cls"] == "fx" else None
    hits = [i for i, e in enumerate(events) if e["main"] and (e["c"] in home or e["c"] == "US") and local_day(e, zone) == day]
    return {"home": [i for i in hits if events[i]["c"] in home], "us": [i for i in hits if events[i]["c"] not in home]}


def describe(e: dict) -> str:
    txt = f"{NAMES[e['c']]} {e['n']}"
    if e["a"]:
        txt += f" {e['a']}"
        if e["e"]:
            txt += f", {e['s']} the {e['e']} expected" if e["s"] != "in line" else f", in line with the {e['e']} expected"
    elif e["e"]:
        txt += f" (expected {e['e']})"
    return txt
