import datetime as dt, collections, yfinance as yf, pandas as pd
from outliers import econ, sources, config
now=dt.datetime.now(dt.timezone.utc)
ev,dec,w=econ.load(now); print("W",w); print("DEC",[(d["c"],d["bank"],d["t"]) for d in dec])
print("N",len(ev),"main",sum(e["main"] for e in ev),collections.Counter(e["c"] for e in ev if e["main"]))
for e in ev:
    if e["main"] or e["e"]: print("E",e["t"],e["c"],e["n"],"| a",e["a"],"| e",e["e"],"| p",e["p"],"| r",e["r"],"|",e["s"],"main" if e["main"] else "")
print("NOTMAIN",sorted({e["n"] for e in ev if not e["main"] and e["c"] in("US","GB","EZ","JP","AU")})[:230])
s=sources.earnings(now.date()-dt.timedelta(days=1),now); print("EARN",len(s),dict(list(s.items())[:12]))
bad=[]
for k,(n,_) in config.KOREA.items():
    try: bad.append((k,n,yf.Ticker(k+".KS").get_history_metadata().get("longName") or yf.Ticker(k+".KS").history_metadata.get("shortName")))
    except Exception as x: bad.append((k,n,"FAIL "+type(x).__name__))
print("KR",bad)
