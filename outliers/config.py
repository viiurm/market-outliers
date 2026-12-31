"""What the screener watches. Edit the lists here to add or drop markets."""

THRESHOLD = 2.0
SITE_TITLE = "Market outliers"

# yfinance symbols. Region decides when a trading day counts as finished.
INDICES = [
    ("^GSPC", "S&P 500", "US"), ("^IXIC", "Nasdaq Composite", "US"),
    ("^FTSE", "FTSE 100", "UK"), ("^FTMC", "FTSE 250", "UK"),
    ("^STOXX50E", "Euro Stoxx 50", "EU"),
    ("^KS11", "KOSPI", "KR"), ("^N225", "Nikkei 225", "JP"),
]
FX = [
    ("EURUSD=X", "EUR/USD"), ("GBPUSD=X", "GBP/USD"), ("USDJPY=X", "USD/JPY"),
    ("USDCHF=X", "USD/CHF"), ("USDCAD=X", "USD/CAD"), ("AUDUSD=X", "AUD/USD"),
    ("NZDUSD=X", "NZD/USD"), ("USDSEK=X", "USD/SEK"), ("USDNOK=X", "USD/NOK"),
    ("EURGBP=X", "EUR/GBP"), ("EURJPY=X", "EUR/JPY"), ("EURCHF=X", "EUR/CHF"),
    ("GBPAUD=X", "GBP/AUD"), ("GBPJPY=X", "GBP/JPY"), ("GBPCHF=X", "GBP/CHF"), ("GBPCAD=X", "GBP/CAD"),
]
# The five largest coins that are not pegged to the dollar.
CRYPTO = [("BTC-USD", "Bitcoin"), ("ETH-USD", "Ethereum"), ("BNB-USD", "BNB"), ("XRP-USD", "XRP"), ("SOL-USD", "Solana")]
CONTEXT = [("GC=F", "Gold"), ("BZ=F", "Brent crude"), ("HG=F", "Copper"), ("^VIX", "VIX")]

# (code, name used on the page, tenors with a usable daily series)
COUNTRIES = [
    ("US", "US Treasuries", (2, 5, 10, 30)), ("GB", "Gilts", (2, 5, 10, 30)),
    ("DE", "Bunds", (2, 5, 10, 30)), ("FR", "OATs", (2, 5, 10, 30)),
    ("IT", "BTPs", (2, 5, 10, 30)), ("ES", "Spain", (2, 5, 10, 30)),
    ("JP", "JGBs", (2, 5, 10, 30)), ("AU", "Australia", (2, 5, 10)),
    ("CA", "Canada", (2, 5, 10, 30)), ("CH", "Switzerland", (2, 10)),
    ("SE", "Sweden", (2, 10)), ("NZ", "New Zealand", (5, 10)),
]
SPREADS = [  # (id, name, long leg, short leg) -> long minus short, in bp
    *[(f"{c}2s10s", f"{n} 2s10s", f"{c}10Y", f"{c}2Y") for c, n in
      (("US", "US"), ("GB", "UK"), ("DE", "Germany"), ("FR", "France"), ("IT", "Italy"),
       ("ES", "Spain"), ("JP", "Japan"), ("AU", "Australia"), ("CA", "Canada"))],
    *[(f"{c}5s30s", f"{n} 5s30s", f"{c}30Y", f"{c}5Y") for c, n in
      (("US", "US"), ("GB", "UK"), ("DE", "Germany"), ("FR", "France"), ("IT", "Italy"),
       ("JP", "Japan"))],
    ("IT-DE10", "BTP-Bund 10Y", "IT10Y", "DE10Y"), ("FR-DE10", "OAT-Bund 10Y", "FR10Y", "DE10Y"),
    ("ES-DE10", "Spain-Bund 10Y", "ES10Y", "DE10Y"), ("IT-FR10", "BTP-OAT 10Y", "IT10Y", "FR10Y"),
    *[(f"US-{c}10", f"US-{n} 10Y", "US10Y", f"{c}10Y") for c, n in
      (("DE", "Germany"), ("GB", "UK"), ("JP", "Japan"), ("AU", "Australia"), ("CA", "Canada"))],
    ("US-DE2", "US-Germany 2Y", "US2Y", "DE2Y"), ("US-GB2", "US-UK 2Y", "US2Y", "GB2Y"),
    ("US-JP2", "US-Japan 2Y", "US2Y", "JP2Y"), ("GB-DE10", "Gilt-Bund 10Y", "GB10Y", "DE10Y"),
]

# (market being judged, market that usually explains it). ids as used on the page.
RELATIONSHIPS = [
    ("EURUSD=X", "US-DE2"), ("GBPUSD=X", "US-GB2"), ("USDJPY=X", "US10Y"), ("USDJPY=X", "US-JP10"),
    ("GBPUSD=X", "EURUSD=X"), ("AUDUSD=X", "NZDUSD=X"), ("AUDUSD=X", "HG=F"), ("USDSEK=X", "USDNOK=X"),
    ("USDCAD=X", "BZ=F"), ("USDCHF=X", "EURUSD=X"),
    ("GB10Y", "US10Y"), ("DE10Y", "US10Y"), ("GB10Y", "DE10Y"), ("FR10Y", "DE10Y"), ("IT10Y", "DE10Y"),
    ("IT10Y", "FR10Y"), ("ES10Y", "IT10Y"), ("AU10Y", "US10Y"), ("CA10Y", "US10Y"), ("GB2Y", "DE2Y"),
    ("GC=F", "US10Y"), ("^VIX", "^GSPC"), ("^GSPC", "^IXIC"), ("^FTSE", "^STOXX50E"), ("^FTMC", "^FTSE"),
    ("^KS11", "^N225"), ("000660.KS", "005930.KS"), ("^FTSE", "GBPUSD=X"),
    ("BTC-USD", "^IXIC"), ("ETH-USD", "BTC-USD"), ("SOL-USD", "BTC-USD"), ("XRP-USD", "BTC-USD"),
]

# There is no clean table of these on Wikipedia, so they are listed by hand.
KOREA = {
    "005930": ("Samsung Electronics", "Technology"), "000660": ("SK Hynix", "Technology"),
    "373220": ("LG Energy Solution", "Batteries"), "207940": ("Samsung Biologics", "Health care"),
    "005380": ("Hyundai Motor", "Autos"), "000270": ("Kia", "Autos"),
    "068270": ("Celltrion", "Health care"), "105560": ("KB Financial", "Financials"),
    "055550": ("Shinhan Financial", "Financials"), "035420": ("Naver", "Internet"),
    "012450": ("Hanwha Aerospace", "Defence and shipbuilding"),
    "329180": ("HD Hyundai Heavy", "Defence and shipbuilding"), "005490": ("POSCO Holdings", "Materials"),
    "051910": ("LG Chem", "Batteries"), "006400": ("Samsung SDI", "Batteries"),
    "035720": ("Kakao", "Internet"), "028260": ("Samsung C&T", "Holding companies"),
    "012330": ("Hyundai Mobis", "Autos"), "086790": ("Hana Financial", "Financials"),
    "032830": ("Samsung Life", "Financials"), "000810": ("Samsung Fire & Marine", "Financials"),
    "034020": ("Doosan Enerbility", "Energy and power"), "015760": ("KEPCO", "Energy and power"),
    "009540": ("HD Korea Shipbuilding", "Defence and shipbuilding"),
    "042660": ("Hanwha Ocean", "Defence and shipbuilding"), "010130": ("Korea Zinc", "Materials"),
    "033780": ("KT&G", "Consumer"), "066570": ("LG Electronics", "Technology"),
    "009150": ("Samsung Electro-Mechanics", "Technology"), "017670": ("SK Telecom", "Telecoms"),
    "030200": ("KT Corp", "Telecoms"), "316140": ("Woori Financial", "Financials"),
    "138040": ("Meritz Financial", "Financials"), "096770": ("SK Innovation", "Energy and power"),
    "003550": ("LG Corp", "Holding companies"), "034730": ("SK Inc", "Holding companies"),
    "402340": ("SK Square", "Technology"), "010140": ("Samsung Heavy", "Defence and shipbuilding"),
    "064350": ("Hyundai Rotem", "Defence and shipbuilding"), "352820": ("HYBE", "Consumer"),
    "011200": ("HMM", "Transport"), "003490": ("Korean Air", "Transport"), "086280": ("Hyundai Glovis", "Transport"),
    "180640": ("Hanjin KAL", "Transport"), "018260": ("Samsung SDS", "Technology"), "011070": ("LG Innotek", "Technology"),
    "034220": ("LG Display", "Technology"), "042700": ("Hanmi Semiconductor", "Technology"),
    "024110": ("Industrial Bank of Korea", "Financials"), "323410": ("KakaoBank", "Financials"), "377300": ("KakaoPay", "Financials"),
    "071050": ("Korea Investment Holdings", "Financials"), "006800": ("Mirae Asset Securities", "Financials"),
    "005940": ("NH Investment & Securities", "Financials"), "016360": ("Samsung Securities", "Financials"),
    "039490": ("Kiwoom Securities", "Financials"), "088350": ("Hanwha Life", "Financials"), "005830": ("DB Insurance", "Financials"),
    "010950": ("S-Oil", "Energy and power"), "267260": ("HD Hyundai Electric", "Energy and power"),
    "298040": ("Hyosung Heavy", "Energy and power"), "010120": ("LS Electric", "Energy and power"),
    "009830": ("Hanwha Solutions", "Energy and power"), "047810": ("Korea Aerospace", "Defence and shipbuilding"),
    "079550": ("LIG Nex1", "Defence and shipbuilding"), "272210": ("Hanwha Systems", "Defence and shipbuilding"),
    "443060": ("HD Hyundai Marine Solution", "Defence and shipbuilding"), "004020": ("Hyundai Steel", "Materials"),
    "011170": ("Lotte Chemical", "Materials"), "011780": ("Kumho Petrochemical", "Materials"),
    "003670": ("POSCO Future M", "Batteries"), "047050": ("POSCO International", "Holding companies"),
    "006260": ("LS Corp", "Holding companies"), "000150": ("Doosan", "Holding companies"), "267250": ("HD Hyundai", "Holding companies"),
    "078930": ("GS Holdings", "Holding companies"), "001040": ("CJ Corp", "Holding companies"),
    "161390": ("Hankook Tire", "Autos"), "241560": ("Doosan Bobcat", "Autos"), "128940": ("Hanmi Pharm", "Health care"),
    "000100": ("Yuhan", "Health care"), "326030": ("SK Biopharmaceuticals", "Health care"), "302440": ("SK Bioscience", "Health care"),
    "259960": ("Krafton", "Internet"), "036570": ("NCSoft", "Internet"), "251270": ("Netmarble", "Internet"),
    "097950": ("CJ CheilJedang", "Consumer"), "090430": ("Amorepacific", "Consumer"), "051900": ("LG H&H", "Consumer"),
    "271560": ("Orion", "Consumer"), "003230": ("Samyang Foods", "Consumer"), "278470": ("APR", "Consumer"),
    "139480": ("E-Mart", "Consumer"), "021240": ("Coway", "Consumer"), "000720": ("Hyundai E&C", "Construction"),
}
JAPAN = {
    "7203": ("Toyota", "Autos"), "6758": ("Sony", "Technology"), "8306": ("MUFG", "Financials"),
    "6861": ("Keyence", "Industrials"), "9984": ("SoftBank Group", "Telecoms and internet"),
    "8035": ("Tokyo Electron", "Technology"), "6098": ("Recruit", "Telecoms and internet"),
    "9983": ("Fast Retailing", "Consumer"), "6501": ("Hitachi", "Industrials"),
    "8316": ("SMFG", "Financials"), "8411": ("Mizuho", "Financials"), "4063": ("Shin-Etsu Chemical", "Materials"),
    "6857": ("Advantest", "Technology"), "7974": ("Nintendo", "Consumer"),
    "8058": ("Mitsubishi Corp", "Trading houses"), "8031": ("Mitsui & Co", "Trading houses"),
    "8001": ("Itochu", "Trading houses"), "7011": ("Mitsubishi Heavy", "Industrials"),
    "9432": ("NTT", "Telecoms and internet"), "9433": ("KDDI", "Telecoms and internet"),
    "4568": ("Daiichi Sankyo", "Health care"), "4502": ("Takeda", "Health care"),
    "8766": ("Tokio Marine", "Financials"), "7267": ("Honda", "Autos"), "6902": ("Denso", "Autos"),
    "6367": ("Daikin", "Industrials"), "6981": ("Murata", "Technology"), "7741": ("Hoya", "Health care"),
    "4519": ("Chugai Pharma", "Health care"), "3382": ("Seven & i", "Consumer"),
    "2914": ("Japan Tobacco", "Consumer"), "6594": ("Nidec", "Industrials"),
    "6503": ("Mitsubishi Electric", "Industrials"), "6702": ("Fujitsu", "Technology"),
    "7751": ("Canon", "Technology"), "6146": ("Disco", "Technology"),
    "9434": ("SoftBank Corp", "Telecoms and internet"), "6723": ("Renesas", "Technology"),
    "4661": ("Oriental Land", "Consumer"), "8802": ("Mitsubishi Estate", "Financials"),
}
# Stock universe -> (label, index used as its benchmark, region)
STOCK_SETS = {
    "sp500": ("S&P 500", "^GSPC", "US"), "ftse100": ("FTSE 100", "^FTSE", "UK"),
    "ftse250": ("FTSE 250", "^FTMC", "UK"), "stoxx50": ("Euro Stoxx 50", "^STOXX50E", "EU"),
    "korea": ("Korea", "^KS11", "KR"), "japan": ("Japan", "^N225", "JP"),
}
# When each region's day is over: (time zone, hour, minute). Bars before this are dropped.
CLOSES = {
    "US": ("America/New_York", 16, 0), "UK": ("Europe/London", 16, 30), "EU": ("Europe/Paris", 17, 30),
    "KR": ("Asia/Seoul", 15, 30), "JP": ("Asia/Tokyo", 15, 30),
    # FX, futures and bonds trade round the clock, so only a finished London day counts.
    "24H": ("Europe/London", 24, 0),
}

# Currency pair -> the interest rate gap it is compared with (base minus quote). Two-year yields carry the
# market's view of central banks. New Zealand has no two-year series, so its five-year is used. Norway has neither.
RATE_GAPS = {
    "EURUSD=X": ("DE2Y", "US2Y"), "GBPUSD=X": ("GB2Y", "US2Y"), "USDJPY=X": ("US2Y", "JP2Y"), "USDCHF=X": ("US2Y", "CH2Y"),
    "USDCAD=X": ("US2Y", "CA2Y"), "AUDUSD=X": ("AU2Y", "US2Y"), "NZDUSD=X": ("NZ5Y", "US5Y"), "USDSEK=X": ("US2Y", "SE2Y"),
    "EURGBP=X": ("DE2Y", "GB2Y"), "EURJPY=X": ("DE2Y", "JP2Y"), "EURCHF=X": ("DE2Y", "CH2Y"), "GBPAUD=X": ("GB2Y", "AU2Y"),
    "GBPJPY=X": ("GB2Y", "JP2Y"), "GBPCHF=X": ("GB2Y", "CH2Y"), "GBPCAD=X": ("GB2Y", "CA2Y"),
}
