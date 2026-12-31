import requests, json, statistics as st, re
from outliers.sources import BROWSER, POLITE
t=requests.get("https://www.mql5.com/robots.txt",headers=POLITE,timeout=20).text
i=t.lower().rfind("user-agent: *"); print("ROBOTS*",t[i:i+1500])
def mql(a,b,h=POLITE):
    r=requests.post("https://www.mql5.com/en/economic-calendar/content",headers={**h,"X-Requested-With":"XMLHttpRequest"},data={"date_mode":"1","from":a+"T00:00:00","to":b+"T23:59:59","importance":"15","currencies":"262143"},timeout=60); print("GET",a,b,r.status_code,len(r.content)); return r.json()
j=mql("2025-12-01","2026-12-31"); print("YEAR",len(j),j[0]["FullDate"],j[-1]["FullDate"])
W=[("USD","CPI m/m"),("USD","Core CPI m/m"),("USD","Nonfarm Payrolls"),("USD","Unemployment Rate"),("USD","Initial Jobless Claims"),("USD","ISM Manufacturing PMI"),("USD","Retail Sales m/m"),("USD","Fed Interest Rate Decision"),("GBP","CPI y/y"),("GBP","BoE Interest Rate Decision"),("GBP","GDP m/m"),("EUR","CPI y/y"),("EUR","ECB Deposit Facility Rate Decision"),("JPY","BoJ Interest Rate Decision"),("JPY","Tokyo Core CPI y/y"),("AUD","CPI y/y"),("AUD","Employment Change"),("AUD","RBA Interest Rate Decision"),("CAD","CPI y/y"),("CAD","BoC Interest Rate Decision"),("SEK","Riksbank Interest Rate Decision"),("NOK","Norges Bank Interest Rate Decision"),("KRW","BoK Interest Rate Decision")]
for c,n in W:
    x=[e for e in j if e["CurrencyCode"]==c and e["EventName"]==n and e["Processed"]]
    print(c,n,len(x),"act",sum(bool(e["ActualValue"]) for e in x),"fc",sum(bool(e["ForecastValue"]) for e in x),[(e["FullDate"][:10],e["ActualValue"].replace("\xa0",""),e["ForecastValue"].replace("\xa0",""),e["PreviousValue"].replace("\xa0","")) for e in x[-4:]])
print("RATE NAMES",sorted({(e["CurrencyCode"],e["EventName"]) for e in j if "Rate Decision" in e["EventName"]}))
hi=[e for e in j if e["Importance"]=="high"]; print("HIGH",len(hi),"with fc",sum(bool(e["ForecastValue"]) for e in hi)); print("COUNTRIES",sorted({(e["Country"],e["CountryName"],e["CurrencyCode"]) for e in j},key=str)[:60])
print("MED sample",sorted({(e["CurrencyCode"],e["EventName"]) for e in j if e["Importance"]=="medium" and e["CurrencyCode"] in("GBP","AUD","JPY","KRW")})[:120])
print("EXAMPLE types",{(e["EventType"],e["TimeMode"]) for e in j})
f=mql("2027-01-01","2027-02-15"); print("FUTURE",len(f),f[-1]["FullDate"]); print([(e["CurrencyCode"],e["EventName"],e["FullDate"][:16],e["ForecastValue"]) for e in f if e["Importance"]=="high"][:70])
