import io, requests, pandas as pd, datetime as dt
H = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"}
W = {"User-Agent": "market-outliers/1.0 (https://github.com/viiurm/market-outliers; personal student project)"}
for s in ["US2Y","US5Y","US10Y","US30Y"]+[f"{c}{t}Y-{c}" for c in ("GB","DE","FR","IT","ES","JP","AU","CA","CH","SE","NZ") for t in (2,5,10,30)]:
    try:
        r = requests.get(f"https://ts-api.cnbc.com/harmony/app/bars/{s}/1D/20160101000000/20261230000000/adjusted/EST5EDT.json", headers=H, timeout=40)
        b = r.json()["barData"]["priceBars"]
        x = pd.DataFrame(b); d = pd.to_datetime(x.tradeTime.str[:8]); c = x.close.astype(float)
        wk = d.dt.weekday < 5; flat = x.high.astype(float) == x.low.astype(float)
        ch = c[wk].diff() * 100
        gaps = d[wk].diff().dt.days
        print(s, r.status_code, "n", len(b), "weekday", int(wk.sum()), "flat", int((flat & wk).sum()), d.iloc[0].date(), d.iloc[-1].date(), "last", c.iloc[-1], "sd", round(ch.std(), 2), "max|ch|", round(ch.abs().max(), 1), "maxgap", gaps.max(), "per yr", d[wk].dt.year.value_counts().sort_index().to_dict())
    except Exception as e: print(s, "FAIL", type(e).__name__, str(e)[:120], getattr(r, "text", "")[:120].replace("\n", " "))
for p in ("FTSE_100_Index", "Nikkei_225", "KOSPI", "List_of_S%26P_500_companies"):
    try:
        r = requests.get("https://en.wikipedia.org/wiki/" + p, headers=W, timeout=40); print(p, r.status_code)
        for i, x in enumerate(pd.read_html(io.StringIO(r.text))):
            if len(x) > 15: print("  ", i, x.shape, list(map(str, x.columns))[:6], x.iloc[0].astype(str).tolist()[:5])
    except Exception as e: print(p, "FAIL", str(e)[:150])
