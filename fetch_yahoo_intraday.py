from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


@dataclass
class Bar:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float


def parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)


def build_url(
    symbol: str,
    interval: str,
    start: datetime | None,
    end: datetime | None,
    range_value: str | None,
    include_prepost: bool,
) -> str:
    params = {
        "interval": interval,
        "includePrePost": "true" if include_prepost else "false",
        "events": "div,splits",
    }
    if range_value:
        params["range"] = range_value
    else:
        if start is None or end is None:
            raise ValueError("start and end are required when range is not provided")
        params["period1"] = str(int(start.timestamp()))
        params["period2"] = str(int(end.timestamp()))
    quoted_symbol = quote(symbol, safe="")
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{quoted_symbol}?{urlencode(params)}"


def fetch_bars(
    symbol: str,
    interval: str,
    start: datetime | None,
    end: datetime | None,
    range_value: str | None,
    include_prepost: bool,
) -> list[Bar]:
    url = build_url(symbol, interval, start, end, range_value, include_prepost)
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0 Safari/537.36",
            "Accept": "application/json,text/plain,*/*",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urlopen(request) as response:
        payload = json.load(response)

    chart = payload.get("chart", {})
    if chart.get("error"):
        raise RuntimeError(chart["error"])

    results = chart.get("result") or []
    if not results:
        raise RuntimeError("No chart results returned")

    result = results[0]
    timestamps = result.get("timestamp") or []
    quote = (result.get("indicators") or {}).get("quote") or []
    if not quote:
        raise RuntimeError("No OHLC quote data returned")

    ohlc = quote[0]
    opens = ohlc.get("open") or []
    highs = ohlc.get("high") or []
    lows = ohlc.get("low") or []
    closes = ohlc.get("close") or []

    rows: list[Bar] = []
    for index, timestamp in enumerate(timestamps):
        try:
            open_price = opens[index]
            high_price = highs[index]
            low_price = lows[index]
            close_price = closes[index]
        except IndexError:
            continue

        if None in (open_price, high_price, low_price, close_price):
            continue

        rows.append(
            Bar(
                timestamp=datetime.fromtimestamp(timestamp, tz=timezone.utc),
                open=float(open_price),
                high=float(high_price),
                low=float(low_price),
                close=float(close_price),
            )
        )

    return rows


def resample_bars(bars: list[Bar], minutes: int) -> list[Bar]:
    if minutes <= 1:
        return bars

    buckets: list[list[Bar]] = []
    current_bucket: list[Bar] = []
    current_key: tuple[datetime.date, int, int] | None = None

    for bar in bars:
        bucket_minute = (bar.timestamp.minute // minutes) * minutes
        key = (bar.timestamp.date(), bar.timestamp.hour, bucket_minute)
        if current_key != key:
            if current_bucket:
                buckets.append(current_bucket)
            current_bucket = [bar]
            current_key = key
        else:
            current_bucket.append(bar)

    if current_bucket:
        buckets.append(current_bucket)

    resampled: list[Bar] = []
    for bucket in buckets:
        resampled.append(
            Bar(
                timestamp=bucket[0].timestamp.replace(minute=(bucket[0].timestamp.minute // minutes) * minutes, second=0, microsecond=0),
                open=bucket[0].open,
                high=max(item.high for item in bucket),
                low=min(item.low for item in bucket),
                close=bucket[-1].close,
            )
        )

    return resampled


def write_csv(rows: list[Bar], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "open", "high", "low", "close"])
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "timestamp": row.timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "open": f"{row.open:.6f}",
                    "high": f"{row.high:.6f}",
                    "low": f"{row.low:.6f}",
                    "close": f"{row.close:.6f}",
                }
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch intraday OHLC data from Yahoo Finance and normalize it for this backtester.")
    parser.add_argument("--symbol", required=True, help="Yahoo Finance ticker, for example DIA")
    parser.add_argument("--start", help="UTC start date in YYYY-MM-DD format")
    parser.add_argument("--end", help="UTC end date in YYYY-MM-DD format, exclusive")
    parser.add_argument("--range", dest="range_value", help="Yahoo rolling range, for example 5d or 7d")
    parser.add_argument("--interval", default="1m", help="Yahoo interval, for example 1m or 5m")
    parser.add_argument("--resample-minutes", type=int, default=1, help="Optionally resample the fetched bars into this minute size")
    parser.add_argument("--output", required=True, help="Path to the normalized CSV output")
    parser.add_argument("--include-prepost", action="store_true", help="Include extended-hours bars when the provider exposes them")
    args = parser.parse_args()

    if not args.range_value and (not args.start or not args.end):
        parser.error("Provide either --range or both --start and --end")

    start = parse_date(args.start) if args.start else None
    end = parse_date(args.end) if args.end else None

    rows = fetch_bars(args.symbol, args.interval, start, end, args.range_value, args.include_prepost)
    rows = resample_bars(rows, args.resample_minutes)

    output_path = Path(args.output)
    write_csv(rows, output_path)

    print(f"Fetched {len(rows)} bars to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
