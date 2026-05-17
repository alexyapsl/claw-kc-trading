from __future__ import annotations

import argparse
from datetime import timedelta
from pathlib import Path

from trading.fetch_ig_prices import (
    DEFAULT_CREDENTIALS_FILE,
    fetch_prices_range,
    format_ig_datetime,
    login_v2,
    normalize_rows,
    parse_ig_datetime,
    resolve_credentials,
    write_csv,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill IG historical data week by week until the profile hits an allowance wall.")
    parser.add_argument("--environment", choices=["demo", "live"], default="demo")
    parser.add_argument("--profile", default="primary")
    parser.add_argument("--credentials-file", default=str(DEFAULT_CREDENTIALS_FILE))
    parser.add_argument("--epic", required=True)
    parser.add_argument("--resolution", default="MINUTE_3")
    parser.add_argument("--end", required=True, help="Exclusive range end in IG format yyyy-MM-dd HH:mm:ss")
    parser.add_argument("--chunk-days", type=int, default=0)
    parser.add_argument("--max-weeks", type=int, default=52)
    parser.add_argument("--output-dir", default="trading")
    args = parser.parse_args()

    credentials = resolve_credentials(args.environment, Path(args.credentials_file), profile=args.profile)
    print(f"Using {args.environment} profile {args.profile}: {credentials.source}")
    session, login_response = login_v2(credentials.base_url, credentials.api_key, credentials.identifier, credentials.password)
    print(f"Logged in. Current account: {login_response.get('currentAccountId')}")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    current_end = parse_ig_datetime(args.end)
    successes: list[tuple[str, str, int, str]] = []
    failure: str | None = None

    for week_index in range(1, args.max_weeks + 1):
        current_start = current_end - timedelta(days=7)
        start_text = format_ig_datetime(current_start)
        end_text = format_ig_datetime(current_end)
        output_path = output_dir / f"ig_{args.profile}_{start_text[:10].replace('-', '')}_{end_text[:10].replace('-', '')}_{args.resolution.lower()}.csv"
        print(f"[{week_index}] Fetching {start_text} -> {end_text}")
        try:
            prices = fetch_prices_range(session, args.epic, args.resolution, start_text, end_text, args.chunk_days)
            rows = normalize_rows(prices)
            write_csv(output_path, rows)
            print(f"[{week_index}] Wrote {len(rows)} rows to {output_path}")
            successes.append((start_text, end_text, len(rows), str(output_path)))
            current_end = current_start
        except Exception as exc:  # noqa: BLE001
            failure = str(exc)
            print(f"[{week_index}] STOPPED: {failure}")
            break

    print(f"Successful weeks: {len(successes)}")
    if successes:
        print(f"Oldest successful start: {successes[-1][0]}")
        print(f"Newest successful end: {successes[0][1]}")
    if failure:
        print(f"Failure: {failure}")
    else:
        print("Failure: none (max-weeks reached)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
