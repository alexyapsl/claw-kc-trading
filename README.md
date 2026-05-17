# Keltner Reversion Strategy Reference

This folder contains a Python reference implementation for the Wall Street 30 / DJ30 Keltner reversion strategy discussed in chat.

## Strategy rules encoded here

- Symbol is configurable, default `WALLSTREET`.
- Timeframe is configurable, default `3` minutes.
- Keltner Channel uses:
  - middle line = `EMA(13)`
  - upper/lower lines = `EMA(13) ± 1.3 * ATR(13)`
- Short signal:
  - signal bar opens above the upper KC
  - signal bar closes back below the upper KC
  - place a sell stop at `signal low - 3`
  - stop loss at `signal high + 3`
- Long signal:
  - signal bar opens below the lower KC
  - signal bar closes back above the lower KC
  - place a buy stop at `signal high + 3`
  - stop loss at `signal low - 3`
- Pending entry expires if not filled within the next `3` bars.
- One position at a time per symbol.
- Profit target is configurable:
  - `target_mode = "middle"` uses the rolling KC middle from the last completed bar
  - `target_mode = "opposite_band"` uses the rolling opposite KC band from the last completed bar
- Breakeven logic:
  - short: if a later full bar high is below entry, move stop to entry
  - long: if a later full bar low is above entry, move stop to entry
- Optional extra stop logic: `mid_stop_adjust_on_close = true` moves the stop to the KC middle after a completed bar closes through the middle line in the trade direction.
- Session filter: US cash session only, default `09:30` to `16:00` America/New_York.

## Important implementation assumptions

A few details were not fully specified, so this reference implementation uses practical defaults:

- Orders are generated on the signal bar close and become active on the next bar.
- Stop and the rolling KC-middle target can fill intrabar.
- If both stop and target would be hit in the same bar, the engine chooses the more conservative outcome and assumes the stop is hit first.
- The target used during a bar always comes from the previous completed bar, which removes look-ahead and better matches a broker-side rolling limit workflow.
- Open trades are flattened at session end to respect the US cash-session-only requirement. This can be changed in config.

## Files

- `keltner_reversion.py` - strategy engine, backtest logic, and batch variant expansion helpers
- `run_backtest.py` - command-line runner for single runs or batch variant runs
- `paper_trade_ig.py` - live-data paper runner with strategy-variant support
- `phase1_demo_adapter.py` - scaffold for the real phase-1 IG demo-order execution adapter
- `sample_config.json` - example single-run config
- `sample_batch_config.json` - example batch config with named variants and a parameter grid
- `HISTORICAL_DATA_FEEDS.md` - research notes on IG, DIA, YM, and index-data sources for DJ30 testing
- `test_keltner_reversion.py` - smoke tests

## CSV format

Your input CSV should have these columns:

- `timestamp`
- `open`
- `high`
- `low`
- `close`

Accepted timestamps:
- ISO 8601 with timezone, recommended
- naive timestamps, interpreted using `data_timezone` from config

## Usage

Single run:

```bash
py trading\run_backtest.py --csv path\to\bars.csv --config trading\sample_config.json --output-dir trading\results
```

Batch run:

```bash
py trading\run_backtest.py --csv path\to\bars.csv --batch-config trading\sample_batch_config.json --batch-name kc_sweep --output-dir trading\results
```

Outputs:

- `summary_<run_id>.json`
- `trades_<run_id>.csv`
- `variant_runs.csv`
- `batch_manifest_<run_id>.json` for batch runs

## Batch config format

`sample_batch_config.json` supports both explicit variants and parameter sweeps:

```json
{
  "base_config": { "kc_period": 13, "kc_multiplier": 1.3 },
  "variants": [
    { "name": "baseline" },
    { "name": "wider_channel", "overrides": { "kc_multiplier": 1.5 } }
  ],
  "parameter_grid": {
    "kc_multiplier": [1.2, 1.3, 1.4],
    "entry_offset_points": [2.0, 3.0]
  }
}
```

Each run appends a row to `variant_runs.csv`, including the key config values, so you can sort and compare variants quickly.

## Historical data sourcing

See `HISTORICAL_DATA_FEEDS.md` for the short list. The practical recommendation is:

1. use IG historical prices if you plan to trade through IG
2. use DIA intraday data for cheap and fast rule iteration
3. use YM or another futures-grade feed if you want stronger intraday research quality

## IG credentials handling

`fetch_ig_prices.py` supports three credential sources, in this order:

1. explicit environment variables
2. Windows Credential Manager via Python `keyring`
3. a local fallback file such as `..\apikey.env`

For data pulls, the default environment is now `live`. You can still override with `--environment demo`, or set `IG_DATA_ENVIRONMENT` if you want a different local default.

Supported file keys include:

- `demo_api_key`
- `live_api_key`
- `username`
- `password`
- `login_url` for demo overrides, or optional environment-specific live/demo base URL overrides

To migrate secrets from `apikey.env` into Windows Credential Manager and strip them from the file:

```bash
py -m trading.store_ig_credentials --strip-file
```

For additional accounts, use a named profile:

```bash
py -m trading.store_ig_credentials --credentials-file demo2_apikey.env --profile demo2 --strip-file
py trading\fetch_ig_prices.py --environment demo --profile demo2 --search-term "Wall Street"
```

Example usage after that:

```bash
py trading\fetch_ig_prices.py --search-term "Wall Street"
py trading\fetch_ig_prices.py --epic IX.D.DOW.IFS.IP --resolution MINUTE_3 --start "2026-04-16 09:30:00" --end "2026-04-23 16:00:00" --output trading\ig_last_week_live_3m.csv
py trading\fetch_ig_prices.py --environment demo --search-term "Wall Street"
```

The fetch script picks the right API key based on `--environment`, so you do not need to hand-edit keys each time.

## Paper trader strategy variants

`paper_trade_ig.py` now supports a `--strategy-variant` switch:

- `classic_mid_exit` -> rolling KC middle target, no extra KC-middle stop ratchet
- `opposite_band_midstop` -> rolling opposite-band target plus KC-middle stop ratchet, while keeping the original breakeven-to-entry rule

Example:

```bash
py trading\paper_trade_ig.py --environment live --profile demo2 --strategy-variant opposite_band_midstop --kc-multiplier 1.6 --entry-offset-points 4.0 --output-dir results\paper_demo2_variant
```

## Phase-1 demo execution scaffold

`phase1_demo_runner.py` is now a demo-only CLI around the new adapter.

Safe read-only examples:

```bash
py trading\phase1_demo_runner.py --profile demo2 status
py trading\phase1_demo_runner.py --profile demo2 market-defaults
```

Write-capable commands require the explicit safety flag:

```bash
py trading\phase1_demo_runner.py --profile demo2 --enable-demo-execution place-working-order --side short --entry-price 45000 --stop-price 45100 --limit-price 44800
```

## Suggested next step

After validating this reference logic on historical data, the clean path is:

1. validate the rules against broker candles
2. compare parameter variants through `variant_runs.csv`
3. paper trade through the target broker API
4. only then connect to live execution
