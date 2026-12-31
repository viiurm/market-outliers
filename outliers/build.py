"""Downloads the data, scores every market and writes the files the page reads."""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import config, econ, sources, stats

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build"
LONDON = ZoneInfo("Europe/London")
MAX_NEWS = 110


def r(x, n=3):
    return None if x is None or not math.isfinite(x) else round(float(x), n)


def pct(log_ret: float) -> float:
    """Log return to an ordinary percentage change."""
    return (math.exp(log_ret) - 1) * 100


def previous_weekday(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while d.weekday() > 4:
        d -= dt.timedelta(days=1)
    return d


def fmt_move(a: dict) -> str:
    return f"{a['move']:+.1f}bp" if a["kind"] == "yield" else f"{a['move']:+.1f}%"


# ---------- assembling ----------

def make_assets(uni, close, adj, ylds, now) -> dict[str, dict]:
    """id -> {meta, level series, move series}, cleaned and with unfinished days removed."""
    assets: dict[str, dict] = {}

    def add(id_, name, cls, group, sector, kind, region, level, basis, bench=None):
        level, basis = level.dropna(), basis.dropna()
        if len(basis) < 30:
            return
        if id_.endswith(".L"):
            level, basis = sources.fix_units(level), sources.fix_units(basis)
        basis = sources.finished_only(sources.drop_spikes(basis, "price" if kind == "price" else "yield"), region, now)
        mv = stats.moves(basis, kind).dropna()
        if len(mv) < 30:
            return
        assets[id_] = dict(id=id_, name=name, cls=cls, group=group, sector=sector, kind=kind, bench=bench,
                           levels=level.reindex(mv.index).ffill(), mv=mv, z63=stats.zscores(mv, 63))

    for s, n, reg in config.INDICES:
        if s in close:
            add(s, n, "index", "Indices", None, "price", reg, close[s], close[s])
    for s, n in config.FX:
        if s in close:
            add(s, n, "fx", "FX", None, "price", "24H", close[s], close[s])
    for s, n in config.CONTEXT:
        if s in close:
            add(s, n, "other", "Commodities and VIX", None, "price", "US" if s == "^VIX" else "24H", close[s], close[s])
    for s, n in config.CRYPTO:
        if s in close:
            # Coins trade at weekends too. Weekday closes keep them comparable with everything else,
            # so a Monday move covers the weekend, as it does for stocks and FX.
            c = close[s].dropna()
            c = c[c.index.weekday < 5]
            add(s, n, "crypto", "Crypto", None, "price", "24H", c, c)
    for u in uni:
        if u["id"] in close and u["id"] in adj:
            label, bench, reg = config.STOCK_SETS[u["set"]]
            add(u["id"], u["name"], "stock", label, u["sector"], "price", reg, close[u["id"]], adj[u["id"]], bench)
    names = {c: n for c, n, _ in config.COUNTRIES}
    for k in ylds:
        code, tenor = k[:2], k[2:]
        add(k, f"{names[code]} {tenor}", "yield", names[code], tenor, "yield", "24H", ylds[k], ylds[k])
    for id_, name, a, b in config.SPREADS:
        if a in assets and b in assets:
            s = (assets[a]["levels"] - assets[b]["levels"]).dropna()
            kind = "Curves" if id_.endswith("s") else "Spreads"
            add(id_, name, "spread", kind, None, "yield", "24H", s, s)
    return assets


def score(assets, asof: dt.date) -> None:
    for a in assets.values():
        mv = a["mv"]
        a["date"] = mv.index[-1].date()
        a["fresh"] = a["date"] >= asof
        a["raw"] = float(mv.iloc[-1])
        a["move"] = pct(a["raw"]) if a["kind"] == "price" else a["raw"]
        a["level"] = float(a["levels"].iloc[-1])
        a["z"] = stats.latest_z(mv)
        since, ago = stats.biggest_since(mv)
        a["since"], a["ago"] = (since.date().isoformat() if since is not None else None), ago


def hold_back_gaps(assets, regions) -> list[str]:
    """If a stock is missing the day before its latest one, its "daily" move really covers
    two days and would look like an outlier. Treat it as late instead of flagging it."""
    out = []
    for reg in set(regions.values()):
        members = [a for a in assets.values() if regions.get(a["id"]) == reg and a["cls"] in ("stock", "index")]
        seen: dict = {}
        for a in members:
            for d in a["mv"].index[-6:]:
                seen[d] = seen.get(d, 0) + 1
        open_days = [d for d, n in seen.items() if n >= 0.5 * len(members)]
        for a in members:
            last, before = a["mv"].index[-1], a["mv"].index[-2]
            if any(before < d < last for d in open_days):
                a["fresh"], a["gap"] = False, True
                out.append(a["name"])
    return out


# ---------- regressions ----------

def drivers(assets) -> dict[str, pd.DataFrame]:
    """For each stock, its index's moves and the average move of the OTHER stocks in its sector.

    The stock itself is left out of its sector average, or a big move would partly explain itself.
    """
    out: dict[str, pd.DataFrame] = {}
    groups: dict = {}
    for a in assets.values():
        if a["cls"] == "stock" and a["bench"] in assets:
            groups.setdefault((a["bench"], a["group"], a["sector"]), []).append(a)
    for (bench, _, _), members in groups.items():
        ix = assets[bench]["mv"].rename("index")
        if len(members) < 4:  # too few others to call it a sector
            out |= {a["id"]: ix.to_frame() for a in members}
            continue
        mv = pd.concat([a["mv"].rename(a["id"]) for a in members], axis=1, sort=True)
        total, count = mv.sum(axis=1), mv.count(axis=1)
        for a in members:
            others = (total - mv[a["id"]].fillna(0)) / (count - mv[a["id"]].notna()).where(lambda n: n >= 3)
            out[a["id"]] = pd.concat([ix, others.rename("sector")], axis=1, sort=True)
    return out


def add_leftovers(assets) -> None:
    x = drivers(assets)
    for a in assets.values():
        a["reg"] = stats.leftover(a["mv"], x[a["id"]]) if a["id"] in x else None
        # What decides whether a stock is flagged: its own move where we can work it out, the whole move otherwise.
        a["zf"] = a["reg"]["z"] if a["reg"] else a["z"]


def fx_against_rates(assets) -> dict:
    rows, pairs = [], {}
    for s, (b, q) in config.RATE_GAPS.items():
        if not all(k in assets for k in (s, b, q)):
            continue
        fx = assets[s]["levels"]
        gap = ((assets[b]["levels"] - assets[q]["levels"]) * 100).dropna()
        pairs[s] = (fx, gap)
        spans = {n: stats.rate_link(fx, gap, d) for n, d in (("1m", 21), ("3m", 63), ("6m", 126))}
        main_ = spans["3m"]
        if not main_ or main_["z"] is None:
            continue
        df = pd.concat([fx.rename("f"), gap.rename("g")], axis=1, sort=True).dropna().loc[main_["start"]:]
        base = df.f.iloc[0]
        rows.append({
            "id": s, "n": assets[s]["name"], "tenor": b[2:], "date": main_["date"].date().isoformat(), "linked": main_["t"] >= 2,
            "per10": r((math.exp(main_["beta"] * 10) - 1) * 100, 2), "t": r(main_["t"], 1), "r2": r(main_["r2"] * 100, 0),
            "gap": r(gap.iloc[-1], 0), "gapch": r(main_["gap_change"], 0), "actual": r(pct(main_["actual"]), 1), "implied": r(pct(main_["implied"]), 1),
            "z": r(main_["z"], 2), "zr": sorted((r(main_["z_low"], 1), r(main_["z_high"], 1)), key=abs), "spans": {k: None if not v or v["z"] is None else {"z": r(v["z"], 2), "ok": v["t"] >= 2} for k, v in spans.items()},
            "days": [d.date().isoformat() for d in df.index], "fx": [float(f"{v:.6g}") for v in df.f],
            "path": [float(f"{base * math.exp(main_['beta'] * (g - df.g.iloc[0])):.6g}") for g in df.g]})
    rows.sort(key=lambda d: (not d["linked"], -abs(d["z"])))
    hist = stats.gaps_close(pairs)
    if hist:
        hist = {"cases": hist["cases"], "months": hist["months"], "share": r(hist["share"] * 100, 0), "mean": r(hist["mean"] * 100, 2), "t": r(hist["t"], 1)}
    return {"rows": rows, "history": hist}


# ---------- what explains a move ----------

def explain(a: dict, assets: dict, sector_median: dict) -> str:
    """Plain arithmetic: how much of the move is shared with the market around it."""
    same_day = lambda x: x if x and x["date"] == a["date"] else None  # noqa: E731
    if a["cls"] == "stock":
        ix = same_day(assets.get(a["bench"]))
        sec = sector_median.get((a["group"], a["sector"], a["date"]))
        sec_txt = f"{a['sector']} median {sec[0]:+.1f}%" if sec and sec[1] >= 3 else None
        ix_txt = f"{ix['name']} {ix['move']:+.1f}%" if ix else None
        facts = ", ".join(x for x in (sec_txt, ix_txt) if x)
        if not a.get("reg"):
            return facts
        ex, own = pct(a["reg"]["explained"]), a["move"] - pct(a["reg"]["explained"])
        label = "Mostly its market and sector" if ex * a["move"] > 0 and abs(ex) >= 0.5 * abs(a["move"]) else "Specific to this company"
        who = "its index and sector explain" if len(a["reg"]["betas"]) > 1 else "its index explains"
        return f"{label}: {who} {ex:+.1f}%, leaving {own:+.1f}%" + (f" ({facts})" if facts else "")
    if a["cls"] == "yield":
        code, tenor = a["id"][:2], a["id"][2:]
        peers = [assets.get(c + tenor) for c, *_ in config.COUNTRIES if c != code]
        peers = [p["raw"] for p in peers if p and p["date"] == a["date"]]
        if len(peers) < 3:
            return ""
        med = float(np.median(peers))
        shared = med * np.sign(a["raw"]) >= 0.5 * abs(a["raw"])
        word = "Part of a global move" if shared else "Mainly a domestic move"
        return f"{word} (other countries' {tenor} median {med:+.1f}bp)"
    if a["cls"] == "spread":
        legs = next((s for s in config.SPREADS if s[0] == a["id"]), None)
        x, y = same_day(assets.get(legs[2])), same_day(assets.get(legs[3]))
        if not x or not y:
            return ""
        lead = x if abs(x["raw"]) >= abs(y["raw"]) else y
        return f"Led by {lead['name']} ({x['name']} {x['raw']:+.1f}bp, {y['name']} {y['raw']:+.1f}bp)"
    if a["cls"] == "crypto":
        others = [x["move"] for x in assets.values() if x["cls"] == "crypto" and x["id"] != a["id"] and x["date"] == a["date"]]
        if len(others) < 3:
            return ""
        med = float(np.median(others))
        shared = med * np.sign(a["raw"]) >= 0.5 * abs(a["move"])
        return f"{'Moved with the other coins' if shared else 'Mostly specific to this coin'} (their median {med:+.1f}%)"
    if a["cls"] == "fx" and a["name"][:3] != a["name"][4:]:
        base, quote = a["name"].split("/")
        # Each currency's average move against the dollar, positive = stronger.
        vs_usd = {}
        for s, n in config.FX:
            p = same_day(assets.get(s))
            if p and "USD" in n:
                b, q = n.split("/")
                vs_usd[b if q == "USD" else q] = p["raw"] * 100 * (1 if q == "USD" else -1)
        if len(vs_usd) < 5:
            return ""
        strength = {**vs_usd, "USD": 0.0}
        avg = float(np.mean(list(strength.values())))
        b, q = strength.get(base, 0) - avg, strength.get(quote, 0) - avg
        lead, v = (base, b) if abs(b) >= abs(q) else (quote, q)
        return f"Mainly {lead} {'strength' if v > 0 else 'weakness'} ({lead} {v:+.1f}% against the G10 average)"
    return ""


def sector_medians(assets) -> dict:
    out: dict = {}
    for a in assets.values():
        if a["cls"] == "stock":
            out.setdefault((a["group"], a["sector"], a["date"]), []).append(a["move"])
    return {k: (float(np.median(v)), len(v)) for k, v in out.items()}


# ---------- headlines ----------

BOND_WORDS = {
    "US": ("Treasury yields", ("treasur", "yield", "fed", "bond")), "GB": ("gilt yields", ("gilt", "yield", "bank of england", "bond")),
    "DE": ("Bund yields", ("bund", "yield", "ecb", "bond", "euro zone")), "FR": ("French OAT bond yields", ("french", "france", "oat", "yield")),
    "IT": ("Italian BTP bond yields", ("ital", "btp", "yield")), "ES": ("Spanish bond yields", ("spain", "spanish", "yield")),
    "JP": ("JGB yields Bank of Japan", ("jgb", "japan", "boj", "yield")), "AU": ("Australian bond yields RBA", ("austral", "rba", "yield")),
    "CA": ("Canadian bond yields Bank of Canada", ("canad", "yield")), "CH": ("Swiss bond yields SNB", ("swiss", "snb", "yield")),
    "SE": ("Swedish bond yields Riksbank", ("swed", "riksbank", "yield")), "NZ": ("New Zealand bond yields RBNZ", ("new zealand", "rbnz", "yield")),
}
CCY = {"USD": "dollar", "EUR": "euro", "GBP": "sterling", "JPY": "yen", "CHF": "Swiss franc", "CAD": "Canadian dollar",
       "AUD": "Australian dollar", "NZD": "New Zealand dollar", "SEK": "Swedish krona", "NOK": "Norwegian krone"}
NOISE = re.compile(r"\b(plc|inc|corp|corporation|company|co|group|holdings?|limited|ltd|sa|se|ag|nv|the|class [abc]|trust)\b\.?|\(.*?\)|[,]", re.I)


def clean_name(n: str) -> str:
    short = re.sub(r"\s+", " ", NOISE.sub(" ", n)).strip(" .&-")
    if len(short) <= 4 and short != n:
        # "RS Group" must not become "RS": that matched every headline quoting a price in rupees (Rs).
        return re.sub(r"\s+(plc|inc\.?|ltd|limited)$", "", re.sub(r"\(.*?\)", "", n).strip(), flags=re.I)
    return short or n


def search_for(a: dict) -> tuple[str, tuple[str, ...]]:
    """(what to search for, words that prove a headline is about it)"""
    if a["cls"] == "stock":
        name = clean_name(a["name"])
        # One short word such as "Next" or "Visa" matches too much, so ask for the whole name.
        return f'"{name}" shares OR stock', (name,)
    if a["cls"] == "yield":
        return BOND_WORDS[a["id"][:2]]
    if a["cls"] == "spread":
        legs = next(s for s in config.SPREADS if s[0] == a["id"])
        q1, w1 = BOND_WORDS[legs[2][:2]]
        return (q1 + " yield curve", w1) if a["group"] == "Curves" else (f"{q1} spread", w1)
    if a["cls"] == "fx":
        b, q = a["name"].split("/")
        other = CCY[q] if b == "USD" else CCY[b]
        return f"{other} currency", (other, a["name"], b + q)
    if a["cls"] == "crypto":
        return f"{a['name']} price crypto", (a["name"], a["id"].split("-")[0])
    return {"^VIX": ("VIX volatility", ("vix", "volatil")), "GC=F": ("gold price", ("gold",)), "HG=F": ("copper price", ("copper",)),
            "BZ=F": ("oil price Brent", ("oil", "brent", "crude"))}.get(a["id"], (f"{a['name']} stocks", (a["name"].split()[0],)))


def ft_bbg_query(a: dict) -> str:
    q, _ = search_for(a)
    return clean_name(a["name"]) if a["cls"] == "stock" else q


def pick_news_jobs(assets) -> dict:
    def worst(a):
        zs = [abs(z[w]) for z in (a["z"], a["zf"]) for w in ("1m", "3m", "6m", "1y") if z[w] is not None]
        return max(zs, default=0)
    hot = [a for a in assets.values() if a["fresh"] and worst(a) >= config.THRESHOLD]
    # Bonds, FX and indices first: there are few of them and they set the story.
    hot.sort(key=lambda a: (a["cls"] == "stock", -worst(a)))
    return {a["id"]: search_for(a) for a in hot[:MAX_NEWS]}


# ---------- extras ----------

MOOD_GROUPS = {"S&P 500": ("S&P 500",), "UK stocks": ("FTSE 100", "FTSE 250"), "European stocks": ("Euro Stoxx 50",),
               "Asian stocks": ("Korea", "Japan"), "FX": ("FX",), "Bonds": None}  # crypto is left out: it would swamp the rest


def mood(assets, asof: dt.date) -> dict | None:
    """How unusual was the whole day? Average size of move in each market, ranked against the past year."""
    cols = {}
    for name, groups in MOOD_GROUPS.items():
        pick = [a["z63"].abs().rename(a["id"]) for a in assets.values()
                if (a["cls"] == "yield" if groups is None else a["group"] in groups and a["cls"] != "index")]
        if pick:
            d = pd.concat(pick, axis=1, sort=True)
            cols[name] = d.mean(axis=1).where(d.count(axis=1) >= 0.5 * d.shape[1])
    m = pd.DataFrame(cols).sort_index()
    m = m[m.index.date <= asof]
    overall = m.mean(axis=1).where(m.count(axis=1) >= 4).dropna()
    if overall.empty:
        return None
    day = overall.index[-1]
    pc = stats.percentile_of_last(overall)
    if pc is None:
        return None
    parts = []
    for name in m:
        s = m[name].dropna()
        if len(s) and s.index[-1] == day:
            p = stats.percentile_of_last(s)
            if p is not None:
                parts.append({"name": name, "score": round(p)})
    hist = [round(float((overall.iloc[max(0, i - 252):i] < overall.iloc[i]).mean() * 100)) for i in range(max(252, len(overall) - 60), len(overall))]
    return {"score": round(pc), "date": day.date().isoformat(), "parts": parts, "history": hist,
            "history_dates": [d.date().isoformat() for d in overall.index[-len(hist):]] if hist else []}


def relationships(assets) -> list[dict]:
    out = []
    for y, x in config.RELATIONSHIPS:
        if y not in assets or x not in assets:
            continue
        ay, ax = assets[y], assets[x]
        rel = stats.relationship(ay["mv"], ax["mv"])
        if not rel or abs(rel["corr"]) < 0.3:
            continue  # they do not move together enough for a gap to mean anything
        conv = lambda a, v: pct(v) if a["kind"] == "price" else v  # noqa: E731
        out.append({"y": ay["name"], "x": ax["name"], "yid": y, "xid": x, "yu": ay["kind"], "xu": ax["kind"],
                    "date": rel["date"].date().isoformat(), "corr": r(rel["corr"], 2), "corr1m": r(rel["corr_1m"], 2),
                    "actual": r(conv(ay, rel["actual"]), 2), "expected": r(conv(ay, rel["expected"]), 2),
                    "xmove": r(conv(ax, rel["x_move"]), 2), "z": r(rel["z"], 2)})
    return sorted(out, key=lambda d: -abs(d["z"]))


def after_big_moves(assets) -> list[dict]:
    sets = [(label, [a for a in assets.values() if a["cls"] == "stock" and a["group"] == label])
            for label, *_ in config.STOCK_SETS.values()]
    sets += [("G10 FX", [a for a in assets.values() if a["cls"] == "fx"]),
             ("Crypto", [a for a in assets.values() if a["cls"] == "crypto"]),
             ("Government bond yields", [a for a in assets.values() if a["cls"] == "yield"]),
             ("Curves and spreads", [a for a in assets.values() if a["cls"] == "spread"])]
    out = []
    for label, members in sets:
        if not members:
            continue
        mv = pd.concat([a["mv"].rename(a["id"]) for a in members], axis=1, sort=True).sort_index()
        mv = mv[mv.count(axis=1) >= 0.5 * mv.notna().any().sum()]
        z = pd.concat([a["z63"].rename(a["id"]) for a in members], axis=1, sort=True).reindex(mv.index)
        unit = "%" if members[0]["kind"] == "price" else "bp"
        row = {"name": label, "unit": unit, "n": len(members), "from": mv.index[0].date().isoformat()}
        for h in (1, 5):
            res = stats.what_next(mv, z, config.THRESHOLD, h)
            for side, v in res.items():
                row[f"{side}{h}"] = {"events": v["events"], "days": v["days"], "t": r(v["t"], 1),
                                     "mean": r(None if v["mean"] is None else v["mean"] * (100 if unit == "%" else 1), 2),
                                     "carried": r(None if v["carried_on"] is None else v["carried_on"] * 100, 0)}
        out.append(row)
    return out


def own_history(a: dict) -> dict:
    """The same question for one market on its own."""
    mv, z = a["mv"].to_frame("a"), a["z63"].to_frame("a")
    res = stats.what_next(mv, z, config.THRESHOLD, 5)
    k = 100 if a["kind"] == "price" else 1
    return {s: {"n": v["events"], "mean": r(None if v["mean"] is None else v["mean"] * k, 2),
                "carried": r(None if v["carried_on"] is None else v["carried_on"] * 100, 0)} for s, v in res.items()}


# ---------- the written note ----------

def clusters(assets, window=stats.DEFAULT_WINDOW) -> list[dict]:
    """Sectors where at least three members, and 30% of them, are out of line the same way."""
    g: dict = {}
    for a in assets.values():
        if a["cls"] == "stock" and a["fresh"]:
            g.setdefault((a["group"], a["sector"]), []).append(a)
    out = []
    for (grp, sec), members in g.items():
        for sign in (1, -1):
            hit = [a for a in members if (a["z"][window] or 0) * sign >= config.THRESHOLD]
            if len(hit) >= 3 and len(hit) / len(members) >= 0.3:
                out.append({"group": grp, "sector": sec, "hit": len(hit), "of": len(members), "sign": sign,
                            "median": float(np.median([a["move"] for a in members]))})
    return sorted(out, key=lambda c: -c["hit"])


def list_join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def write_note(assets, md, rels, news, events, now, rates) -> list[dict]:
    """Short paragraphs built only from the numbers above, each with an optional headline."""
    w = stats.DEFAULT_WINDOW
    out: list[dict] = []

    def say(text, *ids):
        head = next((news[i][0] for i in ids if i in news), None)
        out.append({"text": text, "news": head})

    if md:
        s, day = md["score"], dt.date.fromisoformat(md["date"])
        word = ("a very quiet" if s < 15 else "a quieter than usual" if s < 40 else "a fairly normal" if s < 65
                else "a busier than usual" if s < 85 else "a very unusual")
        say(f"{day:%A} {day.day} {day:%B} was {word} day. Moves were bigger than on {s}% of days in the past year.")
    ix = [a for a in assets.values() if a["cls"] == "index" and a["fresh"]]
    if ix:
        ix.sort(key=lambda a: -abs(a["z"][w] or 0))
        top = ix[0]
        # Asia has already closed today by the time this runs, so say which day each group is for.
        days = sorted({a["date"] for a in ix})
        listed = "; ".join((f"{d:%A}: " if len(days) > 1 else "") + ", ".join(
            f"{a['name']} {a['move']:+.1f}%" for a in sorted(ix, key=lambda a: -a["move"]) if a["date"] == d) for d in days)
        say("Stock indices. " + listed +
            (f". {top['name']} stood out most, at {top['z'][w]:+.1f} standard deviations." if abs(top["z"][w] or 0) >= config.THRESHOLD
             else ". None of them was outside its normal range."), top["id"])
    for cls, what in (("yield", "government bond yield"), ("spread", "curve or spread"), ("fx", "currency pair"), ("crypto", "coin")):
        xs = sorted((a for a in assets.values() if a["cls"] == cls and a["fresh"] and a["z"][w] is not None), key=lambda a: -abs(a["z"][w]))
        if not xs:
            continue
        n, a = sum(abs(x["z"][w]) >= config.THRESHOLD for x in xs), xs[0]
        why = a.get("why") or ""
        lead = f"{n} of {len(xs)} {what}s moved more than two standard deviations. The biggest was" if n else \
               f"No {what} moved more than two standard deviations. The closest was"
        data = ""
        if a.get("ev") is not None and n:
            seen = [events[i] for i in (a["ev"]["home"] or a["ev"]["us"])[:2]]
            data = (" Data that day: " + "; ".join(econ.describe(e) for e in seen) + ".") if seen else " There was no major data that day to explain it."
        say(f"{lead} {a['name']}, {fmt_move(a)} ({a['z'][w]:+.1f}σ)." + (f" {why}." if why else "") + data, a["id"])
    cl = clusters(assets)
    if cl:
        say("Whole sectors that moved together: " + list_join([f"{c['group']} {c['sector']} ({c['hit']} of {c['of']} flagged, median {c['median']:+.1f}%)" for c in cl[:3]]) + ".")
    st = sorted((a for a in assets.values() if a["cls"] == "stock" and a["fresh"] and a["zf"][w] is not None), key=lambda a: -abs(a["zf"][w]))
    if st:
        n = sum(abs(a["zf"][w]) >= config.THRESHOLD for a in st)
        luck = stats.chance_rate(config.THRESHOLD, stats.WINDOWS[w]) * len(st)
        say(f"{n} of {len(st)} stocks were flagged once their index and sector were taken out, against about {luck:.0f} expected by luck. The most extreme: " +
            list_join([f"{a['name']} {fmt_move(a)} ({a['zf'][w]:+.1f}σ)" for a in st[:3]]) + ".", *[a["id"] for a in st[:3]])
    broken = [x for x in rels if abs(x["z"]) >= config.THRESHOLD and assets[x["yid"]]["fresh"]]
    if broken:
        b = broken[0]
        u = lambda k: "bp" if k == "yield" else "%"  # noqa: E731
        say(f"Out of step: {b['y']} moved {b['actual']:+.1f}{u(b['yu'])} when {b['x']}'s {b['xmove']:+.1f}{u(b['xu'])} would normally mean about {b['expected']:+.1f}{u(b['yu'])}.")
    off = [x for x in rates["rows"] if x["linked"] and abs(x["z"]) >= config.THRESHOLD]
    if off:
        x = off[0]
        say(f"{x['n']} has drifted from interest rates: it moved {x['actual']:+.1f}% over three months, when the {x['tenor'][0]}-year rate gap implied about {x['implied']:+.1f}% ({x['z']:+.1f}σ).")
    today = now.astimezone(LONDON).date().isoformat()
    due = [e for e in events if e["main"] and econ.local_day(e, "Europe/London") == today and e["t"] > now.isoformat()]
    if due:
        due.sort(key=lambda e: (not e["e"], e["t"]))
        clock = lambda e: dt.datetime.fromisoformat(e["t"]).astimezone(LONDON).strftime("%H:%M")  # noqa: E731
        say("Still to come today: " + list_join([f"{econ.describe(e)} at {clock(e)}" for e in sorted(due[:4], key=lambda e: e["t"])]) + ".")
    return out


# ---------- files ----------

EPOCH = dt.date(2010, 1, 1)


def series_file(a: dict) -> dict:
    days = [(d.date() - EPOCH).days for d in a["mv"].index]
    k = 1e4 if a["kind"] == "price" else 100  # moves stored as whole hundredths of a percent / of a bp
    lv = a["levels"].to_numpy()
    return {"d0": days[0], "dd": [b - c for c, b in zip(days, days[1:])], "lv": [float(f"{v:.6g}") for v in lv],
            "mv": [int(round(v * k)) for v in a["mv"]], "own": own_history(a)}


def slug(i: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", i)


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc)
    asof = previous_weekday(now.astimezone(LONDON).date())
    uni, warnings = sources.universe()
    symbols = [u["id"] for u in uni] + [x[0] for x in (*config.INDICES, *config.FX, *config.CONTEXT, *config.CRYPTO)]
    print(f"{len(symbols)} Yahoo symbols, run date {now:%Y-%m-%d %H:%M} UTC, latest full day {asof}")
    close, adj = sources.yahoo(symbols)
    regions = {s: reg for s, _, reg in config.INDICES} | {u["id"]: config.STOCK_SETS[u["set"]][2] for u in uni}
    around_clock = {s: "24H" for s, _ in (*config.CRYPTO, *config.FX)}
    sources.fill_late(close, adj, regions | around_clock, now)
    ylds, _ = sources.yields(asof)
    assets = make_assets(uni, close, adj, ylds, now)
    score(assets, asof)
    skipped = hold_back_gaps(assets, regions)

    wanted = {s: s for s in symbols} | {f"{c}{t}Y": f"{n} {t}Y" for c, n, ts in config.COUNTRIES for t in ts}
    by_id = {u["id"]: u["name"] for u in uni}
    missing = [by_id.get(k, v) for k, v in wanted.items() if k not in assets]
    n_stock = sum(a["cls"] == "stock" for a in assets.values())
    if n_stock < 0.8 * len(uni) or sum(a["cls"] == "yield" for a in assets.values()) < 25:
        sys.exit(f"Too much data missing to publish: {n_stock}/{len(uni)} stocks. Keeping yesterday's page.")

    events, decisions, cal_warnings = econ.load(now)
    warnings += cal_warnings
    results = sources.earnings(asof, now)
    print(f"earnings dates: {sum(u['id'] in results for u in uni)} stocks")
    add_leftovers(assets)
    rates = fx_against_rates(assets)
    med = sector_medians(assets)
    for a in assets.values():
        a["why"] = explain(a, assets, med)
        a["ev"] = econ.for_move(a, events)
    jobs = pick_news_jobs(assets)
    news, failed = sources.headlines(jobs)
    print(f"headlines: {len(news)} of {len(jobs)} found, {failed} searches failed")
    macro = sources.macro_news()
    if failed > 0.3 * max(1, len(jobs)):
        warnings.append(f"{failed} of {len(jobs)} headline searches failed, so some moves have no headline")
    if not macro:
        warnings.append("The general news feeds did not load")
    md, rels = mood(assets, asof), relationships(assets)
    note = write_note(assets, md, rels, news, events, now, rates)

    OUT.mkdir(exist_ok=True)
    (OUT / "series").mkdir(exist_ok=True)
    rows = []
    for a in assets.values():
        rows.append({"id": a["id"], "f": slug(a["id"]), "n": a["name"], "c": a["cls"], "g": a["group"], "s": a["sector"],
                     "k": a["kind"], "l": float(f"{a['level']:.6g}"), "m": r(a["move"], 2), "d": a["date"].isoformat(),
                     "ok": a["fresh"], "z": [r(a["z"][w], 2) for w in stats.WINDOWS], "since": a["since"], "ago": a["ago"],
                     "why": a["why"], "q": ft_bbg_query(a)})
        if a["ev"] is not None:
            rows[-1]["ev"] = a["ev"]
        if a.get("reg"):
            g = a["reg"]
            rows[-1]["o"] = [r(g["z"][w], 2) for w in stats.WINDOWS]
            rows[-1]["rg"] = [r(a["move"] - pct(g["explained"]), 2), r(pct(g["explained"]), 2), r(g["r2"] * 100, 0)] + [r(b, 2) for b in g["betas"]]
        if a["cls"] in ("stock", "crypto"):
            tr = stats.tracker(a["mv"], a["z63"], a["levels"])
            rows[-1]["tr"] = [r(None if tr[k] is None else pct(tr[k]), 1) for k in ("w1", "m1", "m3", "y1")] + \
                [r(tr["high"] * 100, 1), r(tr["low"] * 100, 1), r(tr["pace"], 2), tr["odd_days"]]
            er = results.get(a["id"], {})
            if er and a["group"] == "S&P 500":
                rows[-1]["er"] = [er.get("last"), er.get("next")]
        (OUT / "series" / f"{slug(a['id'])}.json").write_text(json.dumps(series_file(a), separators=(",", ":")))
    if skipped:
        print("held back for a missing day:", skipped)
    stale = sorted(({"n": a["name"], "d": a["date"].isoformat(), "gap": bool(a.get("gap"))} for a in assets.values() if not a["fresh"]), key=lambda x: x["d"])
    data = {
        "built": now.isoformat(timespec="minutes"), "asof": asof.isoformat(), "threshold": config.THRESHOLD,
        "windows": [{"id": w, "n": n} for w, n in stats.WINDOWS.items()], "default": stats.DEFAULT_WINDOW,
        "luck": {w: {str(t): r(stats.chance_rate(t, n) * 100, 2) for t in (2, 2.5, 3)} for w, n in stats.WINDOWS.items()},
        "countries": [{"c": c, "n": n, "t": list(ts)} for c, n, ts in config.COUNTRIES],
        "mood": md, "note": note, "assets": rows, "news": news, "macro": macro, "rels": rels,
        "calendar": events, "places": econ.NAMES, "decisions": decisions, "rates": rates,
        "after": after_big_moves(assets), "stale": stale, "missing": missing, "warnings": warnings,
    }
    (OUT / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    log_flags(assets, asof)
    print(f"{len(rows)} markets, {len(stale)} late, {len(missing)} missing: {missing[:20]}")
    for p in note:
        print(" -", p["text"], "|", (p["news"] or {}).get("t", ""))


def log_flags(assets, asof) -> None:
    """Keep a permanent record of what was flagged each day, so the screener can be judged later."""
    path = ROOT / "data" / "flag_log.csv"
    old = list(csv.reader(path.open())) if path.exists() else [["date", "id", "name", "move", "unit", "z_3m", "z_3m_own"]]
    if len(old[0]) == 6:  # older rows were judged on the whole move only
        old = [old[0] + ["z_3m_own"]] + [row + [""] for row in old[1:]]
    have = {(row[0], row[1]) for row in old[1:]}
    w = stats.DEFAULT_WINDOW
    for a in assets.values():
        key = (a["date"].isoformat(), a["id"])
        own = a["reg"]["z"][w] if a.get("reg") else None
        if a["fresh"] and max(abs(a["z"][w] or 0), abs(own or 0)) >= config.THRESHOLD and key not in have:
            old.append([*key, a["name"], f"{a['move']:.2f}", "bp" if a["kind"] == "yield" else "%", "" if a["z"][w] is None else f"{a['z'][w]:.2f}", "" if own is None else f"{own:.2f}"])
    with path.open("w", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(old)


if __name__ == "__main__":
    main()
