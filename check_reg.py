"""One-off: do the regressions earn their place? Tested on the past year / ten years of real data."""
import datetime as dt, json, math, numpy as np, pandas as pd
from outliers import build, config, sources, stats
now=dt.datetime.now(dt.timezone.utc); asof=build.previous_weekday(now.date())
uni,_=sources.universe(); syms=[u["id"] for u in uni]+[x[0] for x in (*config.INDICES,*config.FX,*config.CONTEXT)]
close,adj=sources.yahoo(syms); reg={s:r for s,_,r in config.INDICES}|{u["id"]:config.STOCK_SETS[u["set"]][2] for u in uni}
sources.fill_late(close,adj,reg,now); y,_=sources.yields(asof); A=build.make_assets(uni,close,adj,y,now); build.score(A,asof)
X=build.drivers(A); raw,own={}, {}
for a in A.values():
    if a["cls"]!="stock" or a["group"]!="S&P 500": continue
    df=pd.concat([a["mv"].rename("y"),X[a["id"]]],axis=1,sort=True).dropna()
    if len(df)<252*2+70: continue
    v=df.to_numpy(); n=len(df); Rz=np.full(n,np.nan)
    for i in range(n-504,n):   # exactly the live rule, replayed day by day for two years
        h=v[i-252:i]; c,e=stats._ols(h[:,0],h[:,1:]); t=v[i,0]-c[0]-c[1:]@v[i,1:]; ref=e[-63:]; Rz[i]=(t-ref.mean())/ref.std(ddof=1)
    own[a["id"]]=pd.Series(Rz,index=df.index); raw[a["id"]]=a["z63"].reindex(df.index)
R=pd.DataFrame(raw).tail(504); O=pd.DataFrame(own).tail(504)
fr=(R.abs()>=2).mean(axis=1)*100; fo=(O.abs()>=2).mean(axis=1)*100
print("STOCKS n",R.shape,"avg % flagged raw",round(fr.mean(),2),"own",round(fo.mean(),2),"median",round(fr.median(),2),round(fo.median(),2),"max",round(fr.max(),1),round(fo.max(),1))
top=fr.nlargest(10); print("BUSY",[(str(d.date()),round(fr[d],1),round(fo[d],1)) for d in top.index]); print("quiet half raw/own",round(fr[fr<=fr.median()].mean(),2),round(fo[fr<=fr.median()].mean(),2))
f=build.fx_against_rates(A)
for r in f["rows"]: print("FX",{k:v for k,v in r.items() if k not in("days","fx","path")})
print("HIST",f["history"])
P={s:(A[s]["levels"],((A[b]["levels"]-A[q]["levels"])*100).dropna()) for s,(b,q) in config.RATE_GAPS.items() if all(k in A for k in(s,b,q))}
for zm in(0.5,1.0,1.5,2.0):
    for ah in(21,42,63): print("CLOSE z>=",zm,"ahead",ah,stats.gaps_close(P,63,ah,zm))
print("AUD",A["AUDUSD=X"]["levels"].iloc[[-1,-22,-64,-127,-253]].round(4).tolist(),"AU2",A["AU2Y"]["levels"].iloc[[-1,-22,-64,-127,-253]].tolist(),"US2",A["US2Y"]["levels"].iloc[[-1,-22,-64,-127,-253]].tolist(), "1y range",A["AUDUSD=X"]["levels"].tail(252).min(),A["AUDUSD=X"]["levels"].tail(252).max())
