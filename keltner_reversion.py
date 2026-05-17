from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timezone
from itertools import product
from math import isfinite
from pathlib import Path
from statistics import mean
from typing import Any
from zoneinfo import ZoneInfo
import csv
import hashlib
import json
import re
import uuid


@dataclass
class Bar:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float


@dataclass
class StrategyConfig:
    symbol: str = "WALLSTREET"
    timeframe_minutes: int = 3
    order_size: float = 1.0
    kc_period: int = 13
    kc_multiplier: float = 1.3
    entry_offset_points: float = 3.0
    pending_expiry_bars: int = 3
    target_mode: str = "middle"
    mid_stop_adjust_on_close: bool = False
    mid_stop_adjust_on_touch: bool = False
    session_timezone: str = "America/New_York"
    session_start: str = "09:30"
    session_end: str = "16:00"
    data_timezone: str = "America/New_York"
    flatten_at_session_end: bool = True
    starting_equity: float = 0.0

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "StrategyConfig":
        return cls(**payload)

    def session_start_time(self) -> time:
        hour, minute = [int(part) for part in self.session_start.split(":", 1)]
        return time(hour=hour, minute=minute)

    def session_end_time(self) -> time:
        hour, minute = [int(part) for part in self.session_end.split(":", 1)]
        return time(hour=hour, minute=minute)

    def run_signature(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


@dataclass
class PendingOrder:
    side: str
    signal_index: int
    active_from_index: int
    expires_after_index: int
    entry_price: float
    stop_price: float
    signal_bar_high: float
    signal_bar_low: float


@dataclass
class Trade:
    side: str
    entry_time: datetime
    entry_index: int
    entry_price: float
    initial_stop_price: float
    current_stop_price: float
    target_price: float
    size: float
    signal_index: int
    exit_time: datetime | None = None
    exit_index: int | None = None
    exit_price: float | None = None
    exit_reason: str | None = None
    breakeven_armed: bool = False
    pnl_points: float | None = None
    pnl_value: float | None = None
    bars_held: int = 0


@dataclass
class BacktestResult:
    run_id: str
    config: StrategyConfig
    trades: list[Trade] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    variant_name: str | None = None


def load_json_file(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_config(path: str | Path) -> StrategyConfig:
    return StrategyConfig.from_dict(load_json_file(path))


def load_bars_from_csv(path: str | Path, config: StrategyConfig) -> list[Bar]:
    bars: list[Bar] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is not None:
            reader.fieldnames = [field.strip() for field in reader.fieldnames]
        for row in reader:
            normalized_row = {key.strip(): value for key, value in row.items() if key is not None}
            timestamp = parse_timestamp(normalized_row["timestamp"], config.data_timezone)
            bars.append(
                Bar(
                    timestamp=timestamp,
                    open=float(normalized_row["open"]),
                    high=float(normalized_row["high"]),
                    low=float(normalized_row["low"]),
                    close=float(normalized_row["close"]),
                )
            )
    bars.sort(key=lambda item: item.timestamp)
    return bars


def parse_timestamp(raw_value: str, default_timezone: str) -> datetime:
    value = raw_value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        parsed = None
        fallback_formats = (
            "%m/%d/%Y %H:%M",
            "%m/%d/%Y %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
        )
        for fmt in fallback_formats:
            try:
                parsed = datetime.strptime(value, fmt)
                break
            except ValueError:
                continue
        if parsed is None:
            raise ValueError(
                "Unsupported timestamp format. Use ISO 8601 or a common datetime format like MM/DD/YYYY HH:MM."
            )
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=ZoneInfo(default_timezone))
    return parsed


def slugify(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return normalized or "variant"


def build_run_id(variant_name: str | None = None) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    suffix = uuid.uuid4().hex[:8]
    if variant_name:
        return f"{timestamp}_{slugify(variant_name)[:24]}_{suffix}"
    return f"{timestamp}_{suffix}"


def expand_parameter_grid(parameter_grid: dict[str, list[Any]]) -> list[dict[str, Any]]:
    if not parameter_grid:
        return []

    keys = list(parameter_grid.keys())
    value_lists: list[list[Any]] = []
    for key in keys:
        values = parameter_grid[key]
        if not isinstance(values, list) or not values:
            raise ValueError(f"parameter_grid['{key}'] must be a non-empty list")
        value_lists.append(values)

    return [dict(zip(keys, combo)) for combo in product(*value_lists)]


def expand_batch_config(path_or_payload: str | Path | dict[str, Any]) -> list[tuple[str, StrategyConfig]]:
    payload = load_json_file(path_or_payload) if isinstance(path_or_payload, (str, Path)) else path_or_payload
    if not isinstance(payload, dict):
        raise ValueError("Batch config must be a JSON object")

    base_config = payload.get("base_config", {})
    variants = payload.get("variants", [])
    parameter_grid = payload.get("parameter_grid", {})
    named_configs: list[tuple[str, StrategyConfig]] = []

    if not isinstance(base_config, dict):
        raise ValueError("base_config must be a JSON object")
    if variants and not isinstance(variants, list):
        raise ValueError("variants must be a list")
    if parameter_grid and not isinstance(parameter_grid, dict):
        raise ValueError("parameter_grid must be a JSON object")

    for index, variant in enumerate(variants, start=1):
        if not isinstance(variant, dict):
            raise ValueError("Each variant entry must be an object")
        overrides = variant.get("overrides", {})
        if not isinstance(overrides, dict):
            raise ValueError("variant.overrides must be a JSON object")
        name = str(variant.get("name") or f"variant_{index:02d}")
        named_configs.append((name, StrategyConfig.from_dict({**base_config, **overrides})))

    for index, overrides in enumerate(expand_parameter_grid(parameter_grid), start=1):
        named_configs.append((f"grid_{index:02d}", StrategyConfig.from_dict({**base_config, **overrides})))

    if not named_configs:
        named_configs.append(("base", StrategyConfig.from_dict(base_config)))

    seen_names: dict[str, int] = {}
    unique_named_configs: list[tuple[str, StrategyConfig]] = []
    for name, config in named_configs:
        seen_names[name] = seen_names.get(name, 0) + 1
        unique_name = name if seen_names[name] == 1 else f"{name}_{seen_names[name]:02d}"
        unique_named_configs.append((unique_name, config))
    return unique_named_configs


def ema(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return result

    seed = mean(values[:period])
    result[period - 1] = seed
    alpha = 2.0 / (period + 1)
    current = seed
    for index in range(period, len(values)):
        current = (values[index] - current) * alpha + current
        result[index] = current
    return result


def atr(bars: list[Bar], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(bars)
    if period <= 0 or len(bars) < period:
        return result

    true_ranges: list[float] = []
    previous_close: float | None = None
    for bar in bars:
        if previous_close is None:
            tr = bar.high - bar.low
        else:
            tr = max(
                bar.high - bar.low,
                abs(bar.high - previous_close),
                abs(bar.low - previous_close),
            )
        true_ranges.append(tr)
        previous_close = bar.close

    seed = mean(true_ranges[:period])
    result[period - 1] = seed
    current = seed
    for index in range(period, len(true_ranges)):
        current = ((current * (period - 1)) + true_ranges[index]) / period
        result[index] = current
    return result


def compute_keltner_channel(
    bars: list[Bar],
    period: int,
    multiplier: float,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    closes = [bar.close for bar in bars]
    middle = ema(closes, period)
    average_true_range = atr(bars, period)
    upper: list[float | None] = [None] * len(bars)
    lower: list[float | None] = [None] * len(bars)

    for index in range(len(bars)):
        if middle[index] is None or average_true_range[index] is None:
            continue
        upper[index] = middle[index] + multiplier * average_true_range[index]
        lower[index] = middle[index] - multiplier * average_true_range[index]
    return middle, upper, lower


def is_in_session(bar: Bar, config: StrategyConfig) -> bool:
    session_zone = ZoneInfo(config.session_timezone)
    localized = bar.timestamp.astimezone(session_zone)
    start_time = config.session_start_time()
    end_time = config.session_end_time()
    current_time = localized.time()
    return start_time <= current_time <= end_time


def bar_session_date(bar: Bar, config: StrategyConfig) -> Any:
    return bar.timestamp.astimezone(ZoneInfo(config.session_timezone)).date()


def should_open_short(bar: Bar, upper_value: float) -> bool:
    return bar.open > upper_value and bar.close < upper_value


def should_open_long(bar: Bar, lower_value: float) -> bool:
    return bar.open < lower_value and bar.close > lower_value


def finalize_trade(trade: Trade, exit_time: datetime, exit_index: int, exit_price: float, exit_reason: str) -> Trade:
    trade.exit_time = exit_time
    trade.exit_index = exit_index
    trade.exit_price = exit_price
    trade.exit_reason = exit_reason
    if trade.side == "long":
        pnl_points = exit_price - trade.entry_price
    else:
        pnl_points = trade.entry_price - exit_price
    trade.pnl_points = pnl_points
    trade.pnl_value = pnl_points * trade.size
    trade.bars_held = exit_index - trade.entry_index + 1
    return trade


def target_price_for_bar(
    side: str,
    config: StrategyConfig,
    prior_completed_middle: float | None,
    prior_completed_upper: float | None,
    prior_completed_lower: float | None,
) -> float | None:
    if config.target_mode == "middle":
        return prior_completed_middle
    if config.target_mode == "opposite_band":
        return prior_completed_upper if side == "long" else prior_completed_lower
    raise ValueError(f"Unsupported target_mode: {config.target_mode}")


def backtest(bars: list[Bar], config: StrategyConfig, variant_name: str | None = None) -> BacktestResult:
    middle, upper, lower = compute_keltner_channel(bars, config.kc_period, config.kc_multiplier)
    pending_order: PendingOrder | None = None
    open_trade: Trade | None = None
    trades: list[Trade] = []
    run_id = build_run_id(variant_name)

    for index, bar in enumerate(bars):
        if not is_in_session(bar, config):
            continue

        session_date = bar_session_date(bar, config)
        next_bar = bars[index + 1] if index + 1 < len(bars) else None
        next_same_session = bool(next_bar and is_in_session(next_bar, config) and bar_session_date(next_bar, config) == session_date)

        middle_value = middle[index]
        upper_value = upper[index]
        lower_value = lower[index]
        prior_completed_middle = middle[index - 1] if index > 0 else None
        prior_completed_upper = upper[index - 1] if index > 0 else None
        prior_completed_lower = lower[index - 1] if index > 0 else None

        if open_trade:
            next_target_price = target_price_for_bar(
                open_trade.side,
                config,
                prior_completed_middle,
                prior_completed_upper,
                prior_completed_lower,
            )
            if next_target_price is not None:
                open_trade.target_price = next_target_price

        if pending_order and index > pending_order.expires_after_index:
            pending_order = None

        if pending_order and index >= pending_order.active_from_index:
            if pending_order.side == "long" and bar.high >= pending_order.entry_price:
                target_price = target_price_for_bar(
                    "long",
                    config,
                    prior_completed_middle,
                    prior_completed_upper,
                    prior_completed_lower,
                )
                if target_price is None:
                    raise ValueError("Target value missing from the last completed bar on long entry")
                open_trade = Trade(
                    side="long",
                    entry_time=bar.timestamp,
                    entry_index=index,
                    entry_price=pending_order.entry_price,
                    initial_stop_price=pending_order.stop_price,
                    current_stop_price=pending_order.stop_price,
                    target_price=target_price,
                    size=config.order_size,
                    signal_index=pending_order.signal_index,
                )
                pending_order = None
            elif pending_order.side == "short" and bar.low <= pending_order.entry_price:
                target_price = target_price_for_bar(
                    "short",
                    config,
                    prior_completed_middle,
                    prior_completed_upper,
                    prior_completed_lower,
                )
                if target_price is None:
                    raise ValueError("Target value missing from the last completed bar on short entry")
                open_trade = Trade(
                    side="short",
                    entry_time=bar.timestamp,
                    entry_index=index,
                    entry_price=pending_order.entry_price,
                    initial_stop_price=pending_order.stop_price,
                    current_stop_price=pending_order.stop_price,
                    target_price=target_price,
                    size=config.order_size,
                    signal_index=pending_order.signal_index,
                )
                pending_order = None

        if open_trade:
            exit_price: float | None = None
            exit_reason: str | None = None

            if open_trade.side == "long":
                stop_hit = bar.low <= open_trade.current_stop_price
                target_hit = bar.high >= open_trade.target_price
                if stop_hit and target_hit:
                    exit_price = open_trade.current_stop_price
                    exit_reason = "stop_loss_same_bar_conservative"
                elif stop_hit:
                    exit_price = open_trade.current_stop_price
                    exit_reason = "stop_loss"
                elif target_hit:
                    exit_price = open_trade.target_price
                    exit_reason = "target_touch"
            else:
                stop_hit = bar.high >= open_trade.current_stop_price
                target_hit = bar.low <= open_trade.target_price
                if stop_hit and target_hit:
                    exit_price = open_trade.current_stop_price
                    exit_reason = "stop_loss_same_bar_conservative"
                elif stop_hit:
                    exit_price = open_trade.current_stop_price
                    exit_reason = "stop_loss"
                elif target_hit:
                    exit_price = open_trade.target_price
                    exit_reason = "target_touch"

            if exit_price is not None and exit_reason is not None:
                trades.append(finalize_trade(open_trade, bar.timestamp, index, exit_price, exit_reason))
                open_trade = None
            else:
                if index > open_trade.entry_index:
                    if open_trade.side == "long" and bar.low > open_trade.entry_price:
                        open_trade.current_stop_price = max(open_trade.current_stop_price, open_trade.entry_price)
                        open_trade.breakeven_armed = True
                    elif open_trade.side == "short" and bar.high < open_trade.entry_price:
                        open_trade.current_stop_price = min(open_trade.current_stop_price, open_trade.entry_price)
                        open_trade.breakeven_armed = True

                if config.mid_stop_adjust_on_close and middle_value is not None:
                    # Existing close‑based KC‑mid stop ratchet
                    if open_trade.side == "long":
                        open_trade.current_stop_price = max(open_trade.current_stop_price, middle_value)
                    else:
                        open_trade.current_stop_price = min(open_trade.current_stop_price, middle_value)

                # NEW: touch‑based KC‑mid stop ratchet (optional)
                if config.mid_stop_adjust_on_touch and middle_value is not None:
                    if open_trade.side == "long" and bar.high >= middle_value:
                        # price touched/pierced the KC‑mid intrabar – move stop up to KC‑mid
                        open_trade.current_stop_price = max(open_trade.current_stop_price, middle_value)
                    elif open_trade.side == "short" and bar.low <= middle_value:
                        open_trade.current_stop_price = min(open_trade.current_stop_price, middle_value)

        if config.flatten_at_session_end and not next_same_session:
            pending_order = None
            if open_trade is not None:
                trades.append(finalize_trade(open_trade, bar.timestamp, index, bar.close, "session_end"))
                open_trade = None
            continue

        if open_trade or pending_order or middle_value is None or upper_value is None or lower_value is None:
            continue

        if should_open_short(bar, upper_value):
            pending_order = PendingOrder(
                side="short",
                signal_index=index,
                active_from_index=index + 1,
                expires_after_index=index + config.pending_expiry_bars,
                entry_price=bar.low - config.entry_offset_points,
                stop_price=bar.high + config.entry_offset_points,
                signal_bar_high=bar.high,
                signal_bar_low=bar.low,
            )
        elif should_open_long(bar, lower_value):
            pending_order = PendingOrder(
                side="long",
                signal_index=index,
                active_from_index=index + 1,
                expires_after_index=index + config.pending_expiry_bars,
                entry_price=bar.high + config.entry_offset_points,
                stop_price=bar.low - config.entry_offset_points,
                signal_bar_high=bar.high,
                signal_bar_low=bar.low,
            )

    summary = summarize_trades(trades, config, run_id, variant_name)
    return BacktestResult(run_id=run_id, config=config, trades=trades, summary=summary, variant_name=variant_name)


def summarize_trades(trades: list[Trade], config: StrategyConfig, run_id: str, variant_name: str | None = None) -> dict[str, Any]:
    pnl_values = [trade.pnl_value or 0.0 for trade in trades]
    wins = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    total_pnl = sum(pnl_values)
    equity_curve = []
    equity = config.starting_equity
    peak = equity
    max_drawdown = 0.0

    for value in pnl_values:
        equity += value
        equity_curve.append(equity)
        peak = max(peak, equity)
        max_drawdown = min(max_drawdown, equity - peak)

    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else None
    avg_pnl = (total_pnl / len(trades)) if trades else 0.0
    win_rate = (len(wins) / len(trades)) if trades else 0.0

    summary = {
        "run_id": run_id,
        "variant_name": variant_name,
        "config_signature": config.run_signature(),
        "symbol": config.symbol,
        "timeframe_minutes": config.timeframe_minutes,
        "order_size": config.order_size,
        "kc_period": config.kc_period,
        "kc_multiplier": config.kc_multiplier,
        "entry_offset_points": config.entry_offset_points,
        "pending_expiry_bars": config.pending_expiry_bars,
        "session_timezone": config.session_timezone,
        "session_start": config.session_start,
        "session_end": config.session_end,
        "data_timezone": config.data_timezone,
        "flatten_at_session_end": config.flatten_at_session_end,
        "total_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(win_rate, 6),
        "gross_profit": round(gross_profit, 6),
        "gross_loss": round(gross_loss, 6),
        "net_pnl": round(total_pnl, 6),
        "avg_pnl": round(avg_pnl, 6),
        "profit_factor": round(profit_factor, 6) if isinstance(profit_factor, float) and isfinite(profit_factor) else None,
        "max_drawdown": round(max_drawdown, 6),
        "starting_equity": config.starting_equity,
        "ending_equity": round(config.starting_equity + total_pnl, 6),
    }
    return summary


def trade_to_dict(trade: Trade) -> dict[str, Any]:
    payload = asdict(trade)
    payload["entry_time"] = trade.entry_time.isoformat()
    payload["exit_time"] = trade.exit_time.isoformat() if trade.exit_time else None
    return payload


def write_results(result: BacktestResult, output_dir: str | Path) -> tuple[Path, Path, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    summary_path = directory / f"summary_{result.run_id}.json"
    trades_path = directory / f"trades_{result.run_id}.csv"
    variants_path = directory / "variant_runs.csv"

    with summary_path.open("w", encoding="utf-8") as handle:
        json.dump(result.summary, handle, indent=2)
        handle.write("\n")

    trade_rows = [trade_to_dict(trade) for trade in result.trades]
    trade_fieldnames = [
        "side",
        "entry_time",
        "entry_index",
        "entry_price",
        "initial_stop_price",
        "current_stop_price",
        "target_price",
        "size",
        "signal_index",
        "exit_time",
        "exit_index",
        "exit_price",
        "exit_reason",
        "breakeven_armed",
        "pnl_points",
        "pnl_value",
        "bars_held",
    ]
    with trades_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=trade_fieldnames)
        writer.writeheader()
        writer.writerows(trade_rows)

    summary_row = dict(result.summary)
    summary_fields = list(summary_row.keys())
    write_header = not variants_path.exists()
    with variants_path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=summary_fields)
        if write_header:
            writer.writeheader()
        writer.writerow(summary_row)

    return summary_path, trades_path, variants_path


def write_batch_manifest(results: list[BacktestResult], output_dir: str | Path, batch_name: str | None = None) -> Path:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    batch_run_id = build_run_id(batch_name or "batch")
    manifest_path = directory / f"batch_manifest_{batch_run_id}.json"
    rankings = sorted(
        [result.summary for result in results],
        key=lambda row: row.get("net_pnl", 0.0),
        reverse=True,
    )

    payload = {
        "batch_run_id": batch_run_id,
        "batch_name": batch_name or "batch",
        "variant_count": len(results),
        "best_variant": rankings[0] if rankings else None,
        "worst_variant": rankings[-1] if rankings else None,
        "results": rankings,
    }

    with manifest_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")

    return manifest_path


__all__ = [
    "Bar",
    "BacktestResult",
    "StrategyConfig",
    "backtest",
    "compute_keltner_channel",
    "expand_batch_config",
    "expand_parameter_grid",
    "load_bars_from_csv",
    "load_config",
    "trade_to_dict",
    "write_batch_manifest",
    "write_results",
]
