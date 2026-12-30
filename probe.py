"""One-off: which free sources answer from GitHub's machines, and how fresh are they?"""
import io, json, traceback, zipfile
import pandas as pd, requests
H = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"}
def show(name, f):
    print("=====", name)
    try: print(f())
    except Exception as e: print("FAIL", type(e).__name__, str(e)[:300])
def get(u, **k):
    r = requests.get(u, headers=H, timeout=40, **k); r.raise_for_status(); return r
def fred(): return get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10").text[-120:]
def buba(m): return get(f"https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.{m}.R.A.A._Z._Z.A?format=csv&lang=en").text[-200:]
def mof(u): r = get(u); return len(r.content), r.content[:200], r.content[-250:]
def rba():
    x = pd.read_excel(io.BytesIO(get("https://www.rba.gov.au/statistics/tables/xls/f02d.xlsx").content), header=None)
    return x.iloc[:11, :8].to_string() + "\n" + x.tail(3).iloc[:, :8].to_string()
def boe():
    z = zipfile.ZipFile(io.BytesIO(get("https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/latest-yield-curve-data.zip").content)); return z.namelist()
def cnbc_q():
    s = "|".join(["US10Y","GB2Y-GB","GB10Y-GB","DE2Y-DE","DE10Y-DE","FR2Y-FR","FR10Y-FR","IT2Y-IT","IT10Y-IT","ES10Y-ES","JP2Y-JP","JP10Y-JP","AU2Y-AU","AU10Y-AU","CA10Y-CA","CH10Y-CH","SE10Y-SE","NZ10Y-NZ"])
    j = get(f"https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols={s}&requestMethod=itv&noform=1&fund=1&output=json").json()
    return "\n".join(str({k: q.get(k) for k in ("symbol","last","last_time","change","previous_day_closing")}) for q in j["FormattedQuoteResult"]["FormattedQuote"])
def cnbc_h(s, r):
    b = get(f"https://ts-api.cnbc.com/harmony/app/charts/{r}.json?symbol={s}").json()["barData"]["priceBars"]
    return len(b), b[0], b[-2:]
def yahoo():
    import yfinance as yf
    d = yf.download(["AAPL","VOD.L","005930.KS","7203.T","SAP.DE","EURUSD=X","USDSEK=X","^GSPC","^VIX"], period="10y", auto_adjust=False, progress=False)["Close"]
    return d.tail(5).to_string() + "\n" + d.count().to_string()
def wiki(u):
    t = pd.read_html(io.StringIO(get(u).text)); return [(i, x.shape, list(map(str, x.columns))[:6]) for i, x in enumerate(t) if len(x) > 25]
def news(): return get("https://news.google.com/rss/search?q=Nvidia+stock+when:2d&hl=en-GB&gl=GB&ceid=GB:en").text[:700]
show("fred", fred)
for m in ("R02XX", "R10XX"): show("bundesbank " + m, lambda: buba(m))
show("mof cur", lambda: mof("https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv"))
show("mof all", lambda: mof("https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/historical/jgbcme_all.csv"))
show("rba", rba); show("boe", boe); show("cnbc quotes", cnbc_q)
for s in ("FR10Y-FR", "IT2Y-IT", "AU10Y-AU", "GB2Y-GB"):
    for r in ("1Y", "5Y", "ALL"): show(f"cnbc hist {s} {r}", lambda: cnbc_h(s, r))
show("yahoo", yahoo)
for p in ("List_of_S%26P_500_companies", "FTSE_100_Index", "FTSE_250_Index", "EURO_STOXX_50"): show("wiki " + p, lambda: wiki("https://en.wikipedia.org/wiki/" + p))
show("news", news)
