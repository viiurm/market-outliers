import datetime as dt, json
from outliers import sources as s
end=(dt.date.today()+dt.timedelta(days=1)).strftime("%Y%m%d000000")
for start in ("20160601000000","20261215000000"):
    for sym in ("US10Y","US2Y","ES5Y-ES","DE10Y-DE"):
        for i in range(2):
            b=s.get(f"https://ts-api.cnbc.com/harmony/app/bars/{sym}/1D/{start}/{end}/adjusted/EST5EDT.json").json()["barData"]["priceBars"]
            print(start[:8],sym,len(b),[(x["tradeTime"],x["open"],x["high"],x["low"],x["close"]) for x in b[-4:]])
j=s.get("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=US10Y|US2Y|ES5Y-ES|DE10Y-DE|JP10Y-JP&requestMethod=itv&noform=1&fund=1&output=json").json()
for q in j["FormattedQuoteResult"]["FormattedQuote"]: print({k:q.get(k) for k in ("symbol","last","last_time","last_timedate","change","previous_day_closing","open","high","low","curmktstatus")})
