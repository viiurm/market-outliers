import requests, json, re, collections
from outliers.sources import BROWSER, POLITE
def t(name,f):
    print("=== ",name)
    try: f()
    except Exception as e: print("FAIL",type(e).__name__,str(e)[:200])
def robots(h):
    r=requests.get(f"https://{h}/robots.txt",headers=POLITE,timeout=20); print(h,r.status_code); print("\n".join(l for l in r.text.splitlines() if re.search(r"user-agent: \*|calendar|rss|content|^disallow: /$",l,re.I))[:1200])
def mql(a,b):
    r=requests.post("https://www.mql5.com/en/economic-calendar/content",headers={**BROWSER,"X-Requested-With":"XMLHttpRequest","Referer":"https://www.mql5.com/en/economic-calendar"},data={"date_mode":"1","from":a,"to":b,"importance":"15","currencies":"262143"},timeout=40)
    print(r.status_code,r.headers.get("content-type"),len(r.content)); j=r.json(); print(len(j),collections.Counter(x.get("CurrencyCode") for x in j)); print(json.dumps(j[0])[:900])
    for x in j:
        if x.get("Importance")=="high": print({k:x.get(k) for k in ("EventName","CurrencyCode","FullDate","ActualValue","ForecastValue","PreviousValue","OldPreviousValue","Importance","Processed")})
def rss():
    r=requests.get("https://www.myfxbook.com/rss/forex-economic-calendar-events",headers=BROWSER,timeout=30); print(r.status_code,r.headers.get("content-type"),len(r.content)); print(r.text[:2500])
def ff():
    j=requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json",headers=BROWSER,timeout=30).json(); print(len(j)); [print(x) for x in j if x["impact"] in("High","Medium","Holiday")]
def te():
    r=requests.get("https://api.tradingeconomics.com/calendar?c=guest:guest&f=json",headers=POLITE,timeout=30); print(r.status_code,r.text[:700])
for h in ("www.mql5.com","www.myfxbook.com","nfs.faireconomy.media","tradingeconomics.com"): t("robots "+h,lambda: robots(h))
t("mql week",lambda: mql("2026-12-28T00:00:00","2027-01-09T23:59:59"))
t("mql cpi week",lambda: mql("2026-12-07T00:00:00","2026-12-12T23:59:59"))
t("mql 2019",lambda: mql("2019-06-03T00:00:00","2019-06-08T23:59:59"))
t("myfxbook",rss); t("ff",ff); t("te",te)
