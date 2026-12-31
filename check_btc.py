import yfinance as yf
for s in ("BTC-USD","ETH-USD","BNB-USD"):
    t=yf.Ticker(s); h=t.history(period="5d",interval="60m")["Close"]; print(s,"HOURLY\n",h.tail(12).round(1).to_string()); print("n on 30th",(h.index.strftime("%Y-%m-%d")=="2026-12-30").sum())
    print("DAILY\n",t.history(period="7d",auto_adjust=False)[["Open","High","Low","Close"]].round(1).to_string())
m=yf.Ticker("BTC-USD").history(period="2d",interval="15m")["Close"]; print("15M\n",m.tail(14).round(1).to_string())
from outliers import sources as s; import datetime as dt
n=dt.datetime.now(dt.timezone.utc)
for i in range(3):
    e=s.earnings(n.date()-dt.timedelta(days=1),n); print("EARN",i,len(e),{k:e.get(k) for k in("JPM","DAL","STZ","BAC","TSM","KBH","JEF","UNH","C","WFC")})
