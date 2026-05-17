from __future__ import annotations

from pathlib import Path
import argparse
import json
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from trading.keltner_reversion import (
    backtest,
    expand_batch_config,
    load_bars_from_csv,
    load_config,
    write_batch_manifest,
    write_results,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Keltner reversion backtest on OHLC CSV data.")
    config_group = parser.add_mutually_exclusive_group(required=True)
    config_group.add_argument("--config", help="Path to a single strategy config JSON file")
    config_group.add_argument("--batch-config", help="Path to a batch config JSON file with variants or parameter_grid")
    parser.add_argument("--csv", required=True, help="Path to the input OHLC CSV file")
    parser.add_argument(
        "--output-dir",
        default=str(Path("trading") / "results"),
        help="Directory for summary, trades, and variant tracking outputs",
    )
    parser.add_argument(
        "--batch-name",
        help="Optional label to use in the batch manifest filename when --batch-config is used",
    )
    return parser


def run_single_config(csv_path: str, config_path: str, output_dir: str) -> int:
    config = load_config(config_path)
    bars = load_bars_from_csv(csv_path, config)
    result = backtest(bars, config)
    summary_path, trades_path, variants_path = write_results(result, output_dir)

    print(json.dumps(result.summary, indent=2))
    print(f"Summary written to: {summary_path}")
    print(f"Trades written to: {trades_path}")
    print(f"Variant log written to: {variants_path}")
    return 0


def run_batch(csv_path: str, batch_config_path: str, output_dir: str, batch_name: str | None) -> int:
    variant_configs = expand_batch_config(batch_config_path)
    if not variant_configs:
        raise ValueError("Batch config did not produce any variants")

    results = []
    variants_path: Path | None = None
    for variant_name, config in variant_configs:
        bars = load_bars_from_csv(csv_path, config)
        result = backtest(bars, config, variant_name=variant_name)
        summary_path, trades_path, variants_path = write_results(result, output_dir)
        results.append(result)
        print(f"[{variant_name}] summary: {summary_path}")
        print(f"[{variant_name}] trades:  {trades_path}")

    manifest_path = write_batch_manifest(results, output_dir, batch_name=batch_name)
    best_result = max(results, key=lambda item: item.summary.get("net_pnl", 0.0))

    print(json.dumps({
        "batch_name": batch_name or "batch",
        "variant_count": len(results),
        "best_variant": best_result.summary,
    }, indent=2))
    if variants_path is not None:
        print(f"Variant log written to: {variants_path}")
    print(f"Batch manifest written to: {manifest_path}")
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.config:
        return run_single_config(args.csv, args.config, args.output_dir)
    return run_batch(args.csv, args.batch_config, args.output_dir, args.batch_name)


if __name__ == "__main__":
    raise SystemExit(main())
