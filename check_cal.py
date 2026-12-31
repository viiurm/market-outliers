import requests, re, html, collections, xml.etree.ElementTree as ET
from outliers.sources import BROWSER, POLITE
r=requests.get("https://www.myfxbook.com/rss/forex-economic-calendar-events",headers=POLITE,timeout=30); print("RSS",r.status_code,len(r.content))
ev=[]
for it in ET.fromstring(r.content).iter("item"):
    d=html.unescape(it.findtext("description")); td=re.findall(r"<td>(.*?)</td>",d,re.S); imp=re.search(r"sprite-([a-z]+)-impact",d)
    v=[re.sub(r"<.*?>|\s+"," ",x).strip() for x in td]
    ev.append((it.findtext("pubDate"),it.findtext("title"),it.findtext("link").split("/")[4],imp and imp[1],*v[2:5]))
print("N",len(ev),ev[0][0],"->",ev[-1][0]); print(collections.Counter(e[0][5:16] for e in ev)); print(collections.Counter(e[3] for e in ev)); print(collections.Counter(e[2] for e in ev).most_common(40))
for e in ev:
    if e[3] in("high","medium") or e[5]: print("EV",e)
print("RSSTEXT", [l for l in r.text.splitlines() if re.search("copyright|ttl|terms",l,re.I)][:5])
j=requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json",headers=POLITE,timeout=30).json(); print("FF",len(j)); [print("F",x) for x in j if x["impact"]!="Holiday"]
def mql(a,b):
    r=requests.post("https://www.mql5.com/en/economic-calendar/content",headers={**POLITE,"X-Requested-With":"XMLHttpRequest"},data={"date_mode":"1","from":a+"T00:00:00","to":b+"T23:59:59","importance":"15","currencies":"262143"},timeout=60); return r.json()
for a,b in (("2026-12-01","2026-12-14"),("2026-12-01","2026-12-31"),("2027-01-01","2027-01-31")):
    x=mql(a,b); print("MQL",a,b,len(x),collections.Counter(e["Importance"] for e in x))
x=mql("2026-12-14","2026-12-20"); [print("M",e["CurrencyCode"],e["Country"],e["EventName"],e["FullDate"][:16],e["ActualValue"],"|",e["ForecastValue"],"|",e["PreviousValue"]) for e in x if e["Importance"]=="high"]
x=mql("2027-01-01","2027-01-20"); print("CC",sorted({(e["Country"],e["CurrencyCode"]) for e in x}))
for h in ("https://finviz.com/calendar/economic","https://finviz.com/robots.txt"):
    q=requests.get(h,headers=POLITE,timeout=30); print("FINVIZ",h,q.status_code,len(q.text),q.text[:600] if "robots" in h else re.findall(r'\{"calendarId".{0,500}',q.text)[:2])
