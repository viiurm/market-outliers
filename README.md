# Market outliers

A daily screener that finds markets moving much more than usual, and shows the likely story next to them.

**Dashboard:** https://viiurm.github.io/market-outliers/

It covers the S&P 500, FTSE 100, FTSE 250, Euro Stoxx 50, 95 Korean and 40 large Japanese stocks, G10 FX, the five
largest non-stablecoin cryptocurrencies, and government bond yields, curves and spreads for 12 countries. It also has an
economic calendar (expected, printed and previous figures) for 16 economies, and a tracker for every stock.

## How it works

1. Every weekday morning GitHub downloads about ten years of daily closes.
2. Each market's latest daily move is compared with its own past moves:

   $$z = \frac{x_t - \bar{x}}{s}$$

   where $x_t$ is the latest move (log return for prices, change in basis points for yields), and $\bar{x}$ and $s$ are
   the mean and standard deviation of the moves *before* it over the chosen lookback (one week to ten years).
3. Stocks are judged on their own move: the residual from regressing the stock on its index and on the average of the other
   stocks in its sector, $r_i = a + b_1 r_{index} + b_2 r_{sector} + e_i$. The betas use only days before the latest one.
4. Anything beyond two standard deviations is flagged, with headlines and a note on whether the move was shared
   with its sector, its index or other countries.
5. Currencies are compared with the gap between two countries' 2-year yields. The slope comes from 5-day changes over the
   year before the last three months, with Newey-West errors, and pairs with $t < 2$ get no verdict.
6. The page is published and an email goes out at about 7am London time.

A second update in the afternoon adds the day's US data. Every day's flagged moves are kept in `data/flag_log.csv`, and
each release's consensus forecast in `data/consensus.json`.

## Switching on the email

1. Turn on 2-Step Verification for your Google account, then create an app password at https://myaccount.google.com/apppasswords
2. In this project go to **Settings > Secrets and variables > Actions > New repository secret** and add two secrets:
   `GMAIL_ADDRESS` (your Gmail address) and `GMAIL_APP_PASSWORD` (the 16-letter password).
3. To test it, go to **Actions > Morning run > Run workflow**.

## Changing what it watches

Everything is listed in `outliers/config.py`.

## Limits

- Prices come from free, unofficial sources (Yahoo Finance, CNBC, MetaQuotes, ForexFactory and Finviz), so check a number before relying on it.
- GitHub sometimes starts scheduled runs late (it tries several times each morning), so the email can arrive after 7am.
- The "after big moves" table only includes today's index members, which flatters the results, and ignores trading costs.
- This describes past moves. It isn't investment advice.

## Running it yourself

```
pip install -r requirements.txt
python -m unittest
python -m outliers.build
cp site/* build/ && python -m http.server -d build
```
