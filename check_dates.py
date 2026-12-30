"""One-off: do the daily yields carry the right dates? Compare with official central bank data."""
import io, pandas as pd, datetime as dt
from outliers import sources as s
from outliers.config import INDICES
y, miss = s.yields(); print("missing", miss)
print(y[["US10Y","GB10Y","DE10Y","FR10Y","IT10Y","JP10Y","AU10Y","CA10Y","SE10Y","NZ10Y"]].tail(8).to_string())
def cmp(name, off, mine):
    a, b = off.diff(), mine.diff()
    print(name, {k: round(a.corr(b.shift(k)), 3) for k in (-2, -1, 0, 1, 2)}, "n", len(pd.concat([a, b], axis=1).dropna()))
w = pd.bdate_range("2023-01-01", dt.date.today())
j = pd.read_csv(io.BytesIO(s.get("https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/historical/jgbcme_all.csv", timeout=90).content), skiprows=1, index_col=0, na_values="-")
j.index = pd.to_datetime(j.index, errors="coerce"); j = j[j.index.notna()]
cmp("JP10 vs MOF", j["10Y"].astype(float).reindex(w), y.JP10Y.reindex(w))
x = pd.read_excel(io.BytesIO(s.get("https://www.rba.gov.au/statistics/tables/xls/f02d.xlsx").content), header=None, skiprows=11)
au = pd.Series(pd.to_numeric(x[4], errors="coerce").values, index=pd.to_datetime(x[0])); cmp("AU10 vs RBA", au.reindex(w), y.AU10Y.reindex(w))
t = s.get("https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A?format=csv&lang=en").text.splitlines()
de = pd.Series({p[0]: p[1] for p in (l.split(",") for l in t) if len(p) > 1 and p[0][:2] in ("19", "20")}); de.index = pd.to_datetime(de.index); de = pd.to_numeric(de, errors="coerce")
cmp("DE10 vs Bundesbank", de.reindex(w), y.DE10Y.reindex(w))
for yr in (2025, 2026):
    u = pd.read_csv(io.StringIO(s.get(f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{yr}/all?type=daily_treasury_yield_curve&field_tdr_date_value={yr}&page&_format=csv").text), index_col=0)
    u.index = pd.to_datetime(u.index); u = u.sort_index(); ww = pd.bdate_range(u.index[0], u.index[-1]); cmp(f"US10 vs Treasury {yr}", u["10 Yr"].reindex(ww), y.US10Y.reindex(ww))
    print(u["10 Yr"].tail(3).to_dict())
c, a = s.yahoo([i[0] for i in INDICES] + ["BARC.L", "SAP.DE", "ASML.AS", "7203.T", "005930.KS", "EURUSD=X", "USDJPY=X"])
print(c.tail(6).to_string())
import yfinance as yf
print(yf.Ticker("^FTSE").history(period="5d")["Close"]); print(yf.Ticker("SAP.DE").history(period="5d")["Close"])
