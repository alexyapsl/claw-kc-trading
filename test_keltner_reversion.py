from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import tempfile
import unittest

from trading.keltner_reversion import (
    Bar,
    StrategyConfig,
    backtest,
    compute_keltner_channel,
    expand_batch_config,
    expand_parameter_grid,
    is_in_session,
    load_bars_from_csv,
    parse_timestamp,
)


class KeltnerReversionTests(unittest.TestCase):
    def test_in_session_filter_uses_new_york_time(self) -> None:
        config = StrategyConfig()
        bar = Bar(
            timestamp=datetime(2026, 4, 20, 13, 30, tzinfo=ZoneInfo("UTC")),
            open=100.0,
            high=101.0,
            low=99.0,
            close=100.5,
        )
        self.assertTrue(is_in_session(bar, config))

    def test_in_session_filter_rejects_non_cash_session_bar(self) -> None:
        config = StrategyConfig()
        bar = Bar(
            timestamp=datetime(2026, 4, 20, 12, 30, tzinfo=ZoneInfo("UTC")),
            open=100.0,
            high=101.0,
            low=99.0,
            close=100.5,
        )
        self.assertFalse(is_in_session(bar, config))

    def test_keltner_channel_has_values_after_seed_period(self) -> None:
        start = datetime(2026, 4, 20, 9, 30, tzinfo=ZoneInfo("America/New_York"))
        bars = []
        price = 100.0
        for index in range(20):
            open_price = price
            close_price = price + 0.5
            bars.append(
                Bar(
                    timestamp=start + timedelta(minutes=3 * index),
                    open=open_price,
                    high=close_price + 1.0,
                    low=open_price - 1.0,
                    close=close_price,
                )
            )
            price += 0.25

        middle, upper, lower = compute_keltner_channel(bars, 13, 1.3)
        self.assertIsNone(middle[11])
        self.assertIsNotNone(middle[12])
        self.assertIsNotNone(upper[12])
        self.assertIsNotNone(lower[12])

    def test_backtest_runs_and_flattens_at_session_end(self) -> None:
        config = StrategyConfig(flatten_at_session_end=True)
        start = datetime(2026, 4, 20, 9, 30, tzinfo=ZoneInfo("America/New_York"))
        bars = []
        price = 100.0
        for index in range(30):
            wiggle = 2.0 if index % 2 == 0 else -2.0
            open_price = price + wiggle
            close_price = price - wiggle
            high_price = max(open_price, close_price) + 1.0
            low_price = min(open_price, close_price) - 1.0
            bars.append(
                Bar(
                    timestamp=start + timedelta(minutes=3 * index),
                    open=open_price,
                    high=high_price,
                    low=low_price,
                    close=close_price,
                )
            )
            price += 0.5

        result = backtest(bars, config, variant_name="baseline")
        self.assertIn("total_trades", result.summary)
        self.assertGreaterEqual(result.summary["total_trades"], 0)
        self.assertEqual(result.summary["variant_name"], "baseline")

    def test_expand_parameter_grid_builds_cartesian_product(self) -> None:
        grid = expand_parameter_grid(
            {
                "kc_multiplier": [1.2, 1.3],
                "entry_offset_points": [2.0, 3.0],
            }
        )
        self.assertEqual(len(grid), 4)
        self.assertIn({"kc_multiplier": 1.2, "entry_offset_points": 2.0}, grid)
        self.assertIn({"kc_multiplier": 1.3, "entry_offset_points": 3.0}, grid)

    def test_expand_batch_config_supports_variants_and_grid(self) -> None:
        variants = expand_batch_config(
            {
                "base_config": {
                    "symbol": "WALLSTREET",
                    "timeframe_minutes": 3,
                    "kc_period": 13,
                },
                "variants": [
                    {"name": "baseline"},
                    {"name": "baseline", "overrides": {"kc_multiplier": 1.5}},
                ],
                "parameter_grid": {
                    "entry_offset_points": [2.0, 3.0],
                },
            }
        )
        variant_names = [name for name, _ in variants]
        self.assertEqual(variant_names, ["baseline", "baseline_02", "grid_01", "grid_02"])
        self.assertEqual(variants[1][1].kc_multiplier, 1.5)
        self.assertEqual(variants[2][1].entry_offset_points, 2.0)

    def test_parse_timestamp_accepts_common_non_iso_formats(self) -> None:
        parsed = parse_timestamp("1/8/2026 4:09", "America/New_York")
        self.assertEqual(parsed.year, 2026)
        self.assertEqual(parsed.month, 1)
        self.assertEqual(parsed.day, 8)
        self.assertEqual(parsed.hour, 4)
        self.assertEqual(parsed.minute, 9)
        self.assertEqual(parsed.tzinfo, ZoneInfo("America/New_York"))

    def test_load_bars_from_csv_handles_utf8_bom_header(self) -> None:
        csv_payload = "\ufefftimestamp,open,high,low,close\n1/8/2026 4:09,100,101,99,100.5\n"
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", suffix=".csv", delete=False) as handle:
            handle.write(csv_payload)
            csv_path = handle.name

        bars = load_bars_from_csv(csv_path, StrategyConfig())
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].open, 100.0)
        self.assertEqual(bars[0].close, 100.5)


if __name__ == "__main__":
    unittest.main()
