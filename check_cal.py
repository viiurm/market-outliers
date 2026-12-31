import json, datetime as dt, requests, collections
from outliers.sources import BROWSER
def nas(d):
    r=requests.get(f"https://api.nasdaq.com/api/calendar/economicevents?date={d}",headers={**BROWSER,"Accept":"application/json, text/plain, */*","Origin":"https://www.nasdaq.com","Referer":"https://www.nasdaq.com/"},timeout=40)
    return r.status_code,(r.json().get("data") or {}).get("rows") or []
for d in ("2026-12-16","2026-12-17","2026-12-30","2026-12-31","2027-01-05","2027-01-08","2027-01-13","2027-01-29"):
    try:
        c,rows=nas(d); print("NASDAQ",d,c,len(rows),dict(collections.Counter(x["country"] for x in rows).most_common(14)))
        for x in [x for x in rows if x["country"] in ("United States","United Kingdom","Euro Zone","Germany","Japan","Australia")][:9]: print("   ",{k:(v or "")[:60] for k,v in x.items()})
    except Exception as e: print("NASDAQ",d,"FAIL",type(e).__name__,str(e)[:200])
for f in ("thisweek","nextweek"):
    try:
        r=requests.get(f"https://nfs.faireconomy.media/ff_calendar_{f}.json",headers=BROWSER,timeout=30); print("FF",f,r.status_code,len(r.content)); print(r.json()[:4])
    except Exception as e: print("FF",f,"FAIL",str(e)[:120])
import yfinance as yf; print("yf",yf.__version__)
try:
    c=yf.Calendars(start="2026-12-28",end="2027-01-09"); e=c.get_economic_events_calendar(limit=100); print(e.shape); print(e.to_string()[:5000])
except Exception as e: print("YF FAIL",type(e).__name__,str(e)[:300])
h=yf.download(["BTC-USD","ETH-USD","SOL-USD","XRP-USD","BNB-USD","DOGE-USD"],period="10y",progress=False,auto_adjust=False)["Close"]; print(h.tail(4).to_string()); print({k:str(h[k].first_valid_index())[:10] for k in h})
