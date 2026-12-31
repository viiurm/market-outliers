import datetime as dt, collections, time, pandas as pd, yfinance as yf
pd.set_option("display.width",220)
G=["US","GB","EA","EZ","EU","EMU","XM","DE","FR","IT","ES","JP","AU","CA","CH","SE","NZ","KR","CN","NO"]
def pull(a,b):
    out=[]
    for off in range(0,3000,100):
        try: e=yf.Calendars(start=a,end=b).get_economic_events_calendar(limit=100,offset=off)
        except Exception as x: print("FAIL",a,off,type(x).__name__,str(x)[:120]); break
        if e is None or e.empty: break
        out.append(e.reset_index())
        if len(e)<100: break
        time.sleep(.4)
    return pd.concat(out,ignore_index=True) if out else pd.DataFrame()
for a,b in (("2026-12-08","2026-12-12"),("2026-12-15","2026-12-19"),("2026-12-29","2027-01-02")):
    d=pull(a,b); print("=== ",a,b,d.shape,"dups",d.duplicated().sum()); print(dict(collections.Counter(d["Region"]).most_common(60)))
    print("times",d["Event Time"].min(),d["Event Time"].max(),"midnight",(pd.to_datetime(d["Event Time"],utc=True).dt.hour==0).mean().round(2))
    x=d[d["Region"].isin(["US","GB","JP","AU","CA","DE"]) & d["Expected"].notna()]; print(x.head(75).to_string()[:9500])
for a,b in (("2025-12-09","2025-12-12"),("2024-06-11","2024-06-14"),("2020-06-09","2020-06-12")):
    d=pull(a,b); print("HIST",a,d.shape); 
    if len(d): print(d[(d["Region"]=="US")].head(12).to_string())
