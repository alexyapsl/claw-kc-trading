# Historical data feed options for Wall Street 30 / DJ30 testing

This strategy is sensitive to candle shape, session timing, and the exact cash-index feed, so the right data source depends on what you want to validate.

## Best option if live execution will be through IG

**Use IG historical prices first.**

Why:
- it matches the broker-style CFD/cash-index feed you are most likely to execute against
- IG exposes market search plus historical prices through its API
- this avoids false confidence from testing on a slightly different index proxy

Useful IG docs:
- IG APIs overview: https://www.ig.com/en/trading-platforms/trading-apis
- IG Labs REST reference: https://labs.ig.com/rest-trading-api-reference.html

Relevant endpoints from the IG Labs reference:
- `GET /markets?searchTerm={searchTerm}` to find the exact Wall Street cash epic on your account
- `GET /prices/{epic}/{resolution}/{startDate}/{endDate}` for historical candles

Practical note:
- the exact instrument name can vary by region/account, so search for terms like `Wall Street`, `US 30`, or `Dow` and then backtest on the returned epic

## Best low-cost proxy if you only need quick strategy iteration

**Use a liquid US proxy, not a random CFD website export.**

Two decent proxy routes:

1. **DIA ETF intraday data**
   - easy to source
   - clean US cash session behavior
   - good for quick rule debugging
   - not a perfect match for broker Wall Street 30 pricing

   Providers worth checking:
   - Alpha Vantage docs: https://www.alphavantage.co/documentation/
   - EODHD intraday API: https://eodhd.com/financial-apis/intraday-historical-data-api

2. **YM futures / CME-style data**
   - better market-quality data for serious research
   - strong if you want more robust intraday testing
   - still not identical to an IG cash CFD feed, so execution levels can differ

   Provider worth checking:
   - Databento historical data: https://databento.com/historical

## Index-first vendors to evaluate

If you specifically want index-level historical series rather than ETF or futures proxies:
- Twelve Data indices page: https://twelvedata.com/indices
- Alpha Vantage index data docs: https://www.alphavantage.co/documentation/

Caution:
- availability, interval depth, and licensing vary a lot for index products
- some vendors provide daily index history easily, but intraday access may be limited, delayed, premium-only, or symbol-specific

## Recommendation order

1. **IG historical API** if the plan is IG paper/live trading
2. **DIA intraday** if you want the fastest cheap validation loop
3. **YM / Databento-grade futures data** if you want higher-quality intraday market structure testing
4. **Generic index APIs** only after checking they truly offer the exact symbol and interval depth you need

## What I would do next

If you want the most reliable workflow:
- backtest first on IG historical candles for the exact Wall Street market epic
- optionally compare the same period against DIA or YM as a sanity check
- only then wire paper trading

## Data-shape reminder for this repo

The backtester expects CSV columns:
- `timestamp`
- `open`
- `high`
- `low`
- `close`

So whichever provider you choose, normalize exports into that schema before testing.
