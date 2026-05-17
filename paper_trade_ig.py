from __future__ import annotations

from pathlib import Path
import argparse
import csv
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.ticker import FuncFormatter

from trading.fetch_ig_prices import (
    DEFAULT_CREDENTIALS_FILE,
    fetch_prices,
    login_v2,
    resolve_credentials,
    select_price,
)
from trading.keltner_reversion import (
    Bar,
    PendingOrder,
    StrategyConfig,
    Trade,
    bar_session_date,
    compute_keltner_channel,
    finalize_trade,
    is_in_session,
    parse_timestamp,
    should_open_long,
    should_open_short,
    target_price_for_bar,
)


@dataclass
class PaperState:
    bars: list[Bar] = field(default_factory=list)
    pending_order: PendingOrder | None = None
    open_trade: Trade | None = None
    last_processed_timestamp: str | None = None
    historical_replayed_trades: int = 0
    live_closed_trades: int = 0
    live_events: list[dict[str, Any]] = field(default_factory=list)
    live_closed_trade_history: list[Trade] = field(default_factory=list)
    all_closed_trades: list[Trade] = field(default_factory=list)


def to_iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def serialize_trade(trade: Trade | None) -> dict[str, Any] | None:
    if trade is None:
        return None
    payload = asdict(trade)
    payload["entry_time"] = to_iso(trade.entry_time)
    payload["exit_time"] = to_iso(trade.exit_time)
    return payload


def serialize_pending_order(order: PendingOrder | None) -> dict[str, Any] | None:
    return asdict(order) if order else None


def floor_to_timeframe(value: datetime, timeframe_minutes: int) -> datetime:
    minute_bucket = (value.minute // timeframe_minutes) * timeframe_minutes
    return value.replace(minute=minute_bucket, second=0, microsecond=0)


def build_default_config() -> StrategyConfig:
    return StrategyConfig(
        symbol="WALLSTREET",
        timeframe_minutes=3,
        order_size=1.0,
        kc_period=13,
        kc_multiplier=1.5,
        entry_offset_points=3.0,
        pending_expiry_bars=3,
        target_mode="middle",
        mid_stop_adjust_on_close=False,
        session_timezone="America/New_York",
        session_start="09:30",
        session_end="16:00",
        data_timezone="UTC",
        flatten_at_session_end=True,
        starting_equity=0.0,
    )


def ig_item_to_bar(item: dict[str, Any]) -> Bar | None:
    timestamp = item.get("snapshotTimeUTC")
    if timestamp:
        if not timestamp.endswith("Z"):
            timestamp = f"{timestamp}Z"
    else:
        timestamp = item.get("snapshotTime")
        if timestamp is None:
            return None
        timestamp = timestamp.replace("/", "-").replace(" ", "T") + "Z"

    open_price = select_price(item.get("openPrice") or {})
    high_price = select_price(item.get("highPrice") or {})
    low_price = select_price(item.get("lowPrice") or {})
    close_price = select_price(item.get("closePrice") or {})
    if None in (open_price, high_price, low_price, close_price):
        return None

    return Bar(
        timestamp=parse_timestamp(timestamp, "UTC"),
        open=float(open_price),
        high=float(high_price),
        low=float(low_price),
        close=float(close_price),
    )


def fetch_recent_bars(session: Any, epic: str, resolution: str, start: datetime, end: datetime) -> list[Bar]:
    prices = fetch_prices(
        session,
        epic,
        resolution,
        start.strftime("%Y-%m-%d %H:%M:%S"),
        end.strftime("%Y-%m-%d %H:%M:%S"),
    )
    bars = [bar for item in prices if (bar := ig_item_to_bar(item)) is not None]
    bars.sort(key=lambda item: item.timestamp)
    deduped: dict[str, Bar] = {bar.timestamp.isoformat(): bar for bar in bars}
    return [deduped[key] for key in sorted(deduped)]


def merge_bars(existing: list[Bar], latest: list[Bar]) -> list[Bar]:
    merged = {bar.timestamp.isoformat(): bar for bar in existing}
    for bar in latest:
        merged[bar.timestamp.isoformat()] = bar
    return [merged[key] for key in sorted(merged)]


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def append_trade_csv(path: Path, trade: Trade) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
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
    row = asdict(trade)
    row["entry_time"] = to_iso(trade.entry_time)
    row["exit_time"] = to_iso(trade.exit_time)
    exists = path.exists()
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def write_status(path: Path, config: StrategyConfig, state: PaperState, runner_started_at: str) -> None:
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "runner_started_at": runner_started_at,
        "mode": "paper_only",
        "note": "This runner simulates trades locally. It does not place real IG orders.",
        "config": asdict(config),
        "bar_count": len(state.bars),
        "last_processed_timestamp": state.last_processed_timestamp,
        "historical_replayed_trades": state.historical_replayed_trades,
        "live_closed_trades": state.live_closed_trades,
        "live_events_logged": len(state.live_events),
        "pending_order": serialize_pending_order(state.pending_order),
        "open_trade": serialize_trade(state.open_trade),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def is_last_bar_of_session(bar: Bar, config: StrategyConfig) -> bool:
    session_zone = ZoneInfo(config.session_timezone)
    localized = bar.timestamp.astimezone(session_zone)
    close_candidate = localized + timedelta(minutes=config.timeframe_minutes)
    return close_candidate.time() >= config.session_end_time()


def find_start_index(bars: list[Bar], last_processed_timestamp: str | None) -> int:
    if last_processed_timestamp is None:
        return 0
    for index, bar in enumerate(bars):
        if bar.timestamp.isoformat() > last_processed_timestamp:
            return index
    return len(bars)


def event_timestamp(payload: dict[str, Any]) -> datetime:
    return parse_timestamp(payload["timestamp"], "UTC")


def metrics_from_events_and_trades(
    events: list[dict[str, Any]],
    trades: list[Trade],
    cutoff: datetime | None = None,
) -> dict[str, Any]:
    filtered_events = events
    filtered_trades = trades
    if cutoff is not None:
        filtered_events = [event for event in events if event_timestamp(event) >= cutoff]
        filtered_trades = [trade for trade in trades if trade.exit_time and trade.exit_time >= cutoff]

    long_signals = sum(1 for event in filtered_events if event.get("type") == "pending_created" and event.get("side") == "long")
    short_signals = sum(1 for event in filtered_events if event.get("type") == "pending_created" and event.get("side") == "short")
    trades_entered = sum(1 for event in filtered_events if event.get("type") == "trade_opened")

    pnl_values = [float(trade.pnl_value or 0.0) for trade in filtered_trades]
    wins = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]

    return {
        "signals_long": long_signals,
        "signals_short": short_signals,
        "trades_entered": trades_entered,
        "wins": len(wins),
        "average_win_amount": (sum(wins) / len(wins)) if wins else 0.0,
        "losses": len(losses),
        "average_loss_amount": (sum(losses) / len(losses)) if losses else 0.0,
        "total_profit_loss": sum(pnl_values),
    }


def apply_strategy_variant(config: StrategyConfig, variant_name: str) -> None:
    if variant_name == "classic_mid_exit":
        config.target_mode = "middle"
        config.mid_stop_adjust_on_close = False
        return
    if variant_name == "opposite_band_midstop":
        config.target_mode = "opposite_band"
        config.mid_stop_adjust_on_close = True
        return
    raise ValueError(f"Unsupported strategy variant: {variant_name}")


def write_dashboard_metrics(path: Path, config: StrategyConfig, state: PaperState, runner_started_at: str) -> None:
    now_utc = datetime.now(timezone.utc)
    last_hour_cutoff = now_utc - timedelta(hours=1)
    payload = {
        "updated_at": now_utc.isoformat(),
        "runner_started_at": runner_started_at,
        "mode": "paper_only",
        "config": {
            "symbol": config.symbol,
            "timeframe_minutes": config.timeframe_minutes,
            "kc_period": config.kc_period,
            "kc_multiplier": config.kc_multiplier,
            "entry_offset_points": config.entry_offset_points,
            "target_mode": config.target_mode,
            "mid_stop_adjust_on_close": config.mid_stop_adjust_on_close,
            "session_timezone": config.session_timezone,
            "session_start": config.session_start,
            "session_end": config.session_end,
        },
        "current": {
            "last_processed_timestamp": state.last_processed_timestamp,
            "historical_replayed_trades": state.historical_replayed_trades,
            "live_closed_trades": state.live_closed_trades,
            "pending_order": serialize_pending_order(state.pending_order),
            "open_trade": serialize_trade(state.open_trade),
        },
        "live_time": metrics_from_events_and_trades(state.live_events, state.live_closed_trade_history),
        "last_hour": metrics_from_events_and_trades(state.live_events, state.live_closed_trade_history, cutoff=last_hour_cutoff),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def build_recent_snapshot(config: StrategyConfig, state: PaperState, count: int = 30) -> dict[str, Any]:
    bars = state.bars[-count:]
    if not bars:
        return {"updated_at": datetime.now(timezone.utc).isoformat(), "bars": [], "trades": []}

    middle, upper, lower = compute_keltner_channel(state.bars, config.kc_period, config.kc_multiplier)
    offset = len(state.bars) - len(bars)

    bar_payloads: list[dict[str, Any]] = []
    for local_index, bar in enumerate(bars):
        index = offset + local_index
        middle_value = middle[index]
        upper_value = upper[index]
        lower_value = lower[index]
        bar_payloads.append({
            "timestamp": to_iso(bar.timestamp),
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "kc_middle": middle_value,
            "kc_upper": upper_value,
            "kc_lower": lower_value,
            "long_signal": bool(lower_value is not None and should_open_long(bar, lower_value)),
            "short_signal": bool(upper_value is not None and should_open_short(bar, upper_value)),
        })

    recent_start = bars[0].timestamp
    recent_end = bars[-1].timestamp
    trades_payload = []
    for trade in state.all_closed_trades:
        if trade.entry_time >= recent_start or (trade.exit_time and trade.exit_time >= recent_start):
            trades_payload.append({
                "side": trade.side,
                "entry_time": to_iso(trade.entry_time),
                "entry_price": trade.entry_price,
                "exit_time": to_iso(trade.exit_time),
                "exit_price": trade.exit_price,
                "exit_reason": trade.exit_reason,
                "pnl_value": trade.pnl_value,
            })

    if state.open_trade and state.open_trade.entry_time >= recent_start:
        trades_payload.append({
            "side": state.open_trade.side,
            "entry_time": to_iso(state.open_trade.entry_time),
            "entry_price": state.open_trade.entry_price,
            "exit_time": None,
            "exit_price": None,
            "exit_reason": None,
            "pnl_value": None,
        })

    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "range_start": to_iso(recent_start),
        "range_end": to_iso(recent_end),
        "bars": bar_payloads,
        "trades": trades_payload,
        "pending_order": serialize_pending_order(state.pending_order),
        "open_trade": serialize_trade(state.open_trade),
    }


def write_recent_snapshot(path: Path, snapshot: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")


def render_recent_chart(path: Path, config: StrategyConfig, snapshot: dict[str, Any]) -> None:
    bars = snapshot.get("bars") or []
    if not bars:
        return

    parsed_times = [parse_timestamp(item["timestamp"], "UTC") for item in bars]
    x_values = mdates.date2num(parsed_times)
    fig, ax = plt.subplots(figsize=(14, 7), constrained_layout=True)

    candle_width = 0.0018
    for index, item in enumerate(bars):
        color = "#16a34a" if item["close"] >= item["open"] else "#dc2626"
        ax.vlines(x_values[index], item["low"], item["high"], color=color, linewidth=1.0, zorder=2)
        body_low = min(item["open"], item["close"])
        body_height = max(abs(item["close"] - item["open"]), 0.05)
        rect = Rectangle(
            (x_values[index] - candle_width / 2, body_low),
            candle_width,
            body_height,
            facecolor=color,
            edgecolor=color,
            linewidth=1.0,
            alpha=0.85,
            zorder=3,
        )
        ax.add_patch(rect)

    ax.plot(x_values, [item["kc_middle"] for item in bars], color="#2563eb", linewidth=1.4, label="KC middle", zorder=4)
    ax.plot(x_values, [item["kc_upper"] for item in bars], color="#7c3aed", linewidth=1.2, label="KC upper", zorder=4)
    ax.plot(x_values, [item["kc_lower"] for item in bars], color="#0f766e", linewidth=1.2, label="KC lower", zorder=4)

    long_indices = [index for index, item in enumerate(bars) if item.get("long_signal")]
    short_indices = [index for index, item in enumerate(bars) if item.get("short_signal")]
    if long_indices:
        ax.scatter([x_values[index] for index in long_indices], [bars[index]["low"] - 4 for index in long_indices], marker="^", s=70, color="#16a34a", label="Long signal", zorder=5)
    if short_indices:
        ax.scatter([x_values[index] for index in short_indices], [bars[index]["high"] + 4 for index in short_indices], marker="v", s=70, color="#dc2626", label="Short signal", zorder=5)

    timestamp_to_x = {item["timestamp"]: x_values[index] for index, item in enumerate(bars)}
    for trade in snapshot.get("trades") or []:
        entry_x = timestamp_to_x.get(trade.get("entry_time"))
        exit_x = timestamp_to_x.get(trade.get("exit_time")) if trade.get("exit_time") else None
        if entry_x is not None and trade.get("entry_price") is not None:
            marker = "o" if trade.get("side") == "long" else "s"
            ax.scatter([entry_x], [trade["entry_price"]], marker=marker, s=55, color="#111827", zorder=6)
        if exit_x is not None and trade.get("exit_price") is not None:
            ax.scatter([exit_x], [trade["exit_price"]], marker="x", s=65, color="#111827", zorder=6)

    ax.set_title(f"{config.symbol} recent 30 bars | KC={config.kc_multiplier} offset={config.entry_offset_points}")
    ax.set_ylabel("Index level")
    ax.grid(True, alpha=0.2)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
    ax.tick_params(axis="x", rotation=30)
    ax.legend(loc="upper left")

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def update_outputs(
    config: StrategyConfig,
    state: PaperState,
    runner_started_at: str,
    status_path: Path,
    dashboard_path: Path,
    snapshot_path: Path,
    chart_path: Path,
) -> None:
    write_status(status_path, config, state, runner_started_at)
    write_dashboard_metrics(dashboard_path, config, state, runner_started_at)
    snapshot = build_recent_snapshot(config, state, count=30)
    write_recent_snapshot(snapshot_path, snapshot)
    render_recent_chart(chart_path, config, snapshot)


def advance_state(
    state: PaperState,
    config: StrategyConfig,
    mode: str,
) -> tuple[list[dict[str, Any]], list[Trade]]:
    if not state.bars:
        return [], []

    middle, upper, lower = compute_keltner_channel(state.bars, config.kc_period, config.kc_multiplier)
    start_index = find_start_index(state.bars, state.last_processed_timestamp)
    events: list[dict[str, Any]] = []
    closed_trades: list[Trade] = []

    for index in range(start_index, len(state.bars)):
        bar = state.bars[index]
        state.last_processed_timestamp = bar.timestamp.isoformat()

        if not is_in_session(bar, config):
            continue

        session_date = bar_session_date(bar, config)
        next_bar = state.bars[index + 1] if index + 1 < len(state.bars) else None
        next_same_session = bool(next_bar and is_in_session(next_bar, config) and bar_session_date(next_bar, config) == session_date)
        session_ending_now = is_last_bar_of_session(bar, config)

        middle_value = middle[index]
        upper_value = upper[index]
        lower_value = lower[index]
        prior_completed_middle = middle[index - 1] if index > 0 else None
        prior_completed_upper = upper[index - 1] if index > 0 else None
        prior_completed_lower = lower[index - 1] if index > 0 else None

        if state.open_trade:
            next_target_price = target_price_for_bar(
                state.open_trade.side,
                config,
                prior_completed_middle,
                prior_completed_upper,
                prior_completed_lower,
            )
            if next_target_price is not None:
                state.open_trade.target_price = next_target_price

        if state.pending_order and index > state.pending_order.expires_after_index:
            if mode == "live":
                events.append({
                    "type": "pending_expired",
                    "timestamp": to_iso(bar.timestamp),
                    "side": state.pending_order.side,
                    "entry_price": state.pending_order.entry_price,
                })
            state.pending_order = None

        if state.pending_order and index >= state.pending_order.active_from_index:
            if state.pending_order.side == "long" and bar.high >= state.pending_order.entry_price:
                target_price = target_price_for_bar(
                    "long",
                    config,
                    prior_completed_middle,
                    prior_completed_upper,
                    prior_completed_lower,
                )
                if target_price is None:
                    raise ValueError("Target value missing from the last completed bar on long entry")
                state.open_trade = Trade(
                    side="long",
                    entry_time=bar.timestamp,
                    entry_index=index,
                    entry_price=state.pending_order.entry_price,
                    initial_stop_price=state.pending_order.stop_price,
                    current_stop_price=state.pending_order.stop_price,
                    target_price=target_price,
                    size=config.order_size,
                    signal_index=state.pending_order.signal_index,
                )
                if mode == "live":
                    events.append({
                        "type": "trade_opened",
                        "timestamp": to_iso(bar.timestamp),
                        "side": "long",
                        "entry_price": state.open_trade.entry_price,
                        "stop_price": state.open_trade.current_stop_price,
                        "target_price": state.open_trade.target_price,
                    })
                state.pending_order = None
            elif state.pending_order.side == "short" and bar.low <= state.pending_order.entry_price:
                target_price = target_price_for_bar(
                    "short",
                    config,
                    prior_completed_middle,
                    prior_completed_upper,
                    prior_completed_lower,
                )
                if target_price is None:
                    raise ValueError("Target value missing from the last completed bar on short entry")
                state.open_trade = Trade(
                    side="short",
                    entry_time=bar.timestamp,
                    entry_index=index,
                    entry_price=state.pending_order.entry_price,
                    initial_stop_price=state.pending_order.stop_price,
                    current_stop_price=state.pending_order.stop_price,
                    target_price=target_price,
                    size=config.order_size,
                    signal_index=state.pending_order.signal_index,
                )
                if mode == "live":
                    events.append({
                        "type": "trade_opened",
                        "timestamp": to_iso(bar.timestamp),
                        "side": "short",
                        "entry_price": state.open_trade.entry_price,
                        "stop_price": state.open_trade.current_stop_price,
                        "target_price": state.open_trade.target_price,
                    })
                state.pending_order = None

        if state.open_trade:
            exit_price: float | None = None
            exit_reason: str | None = None

            if state.open_trade.side == "long":
                stop_hit = bar.low <= state.open_trade.current_stop_price
                target_hit = bar.high >= state.open_trade.target_price
                if stop_hit and target_hit:
                    exit_price = state.open_trade.current_stop_price
                    exit_reason = "stop_loss_same_bar_conservative"
                elif stop_hit:
                    exit_price = state.open_trade.current_stop_price
                    exit_reason = "stop_loss"
                elif target_hit:
                    exit_price = state.open_trade.target_price
                    exit_reason = "target_touch"
            else:
                stop_hit = bar.high >= state.open_trade.current_stop_price
                target_hit = bar.low <= state.open_trade.target_price
                if stop_hit and target_hit:
                    exit_price = state.open_trade.current_stop_price
                    exit_reason = "stop_loss_same_bar_conservative"
                elif stop_hit:
                    exit_price = state.open_trade.current_stop_price
                    exit_reason = "stop_loss"
                elif target_hit:
                    exit_price = state.open_trade.target_price
                    exit_reason = "target_touch"

            if exit_price is not None and exit_reason is not None:
                closed_trade = finalize_trade(state.open_trade, bar.timestamp, index, exit_price, exit_reason)
                closed_trades.append(closed_trade)
                state.all_closed_trades.append(closed_trade)
                if mode == "historical":
                    state.historical_replayed_trades += 1
                else:
                    state.live_closed_trades += 1
                    state.live_closed_trade_history.append(closed_trade)
                    events.append({
                        "type": "trade_closed",
                        "timestamp": to_iso(bar.timestamp),
                        "side": closed_trade.side,
                        "exit_reason": closed_trade.exit_reason,
                        "entry_price": closed_trade.entry_price,
                        "exit_price": closed_trade.exit_price,
                        "pnl_points": closed_trade.pnl_points,
                        "pnl_value": closed_trade.pnl_value,
                    })
                state.open_trade = None
            else:
                if index > state.open_trade.entry_index:
                    if state.open_trade.side == "long" and bar.low > state.open_trade.entry_price:
                        state.open_trade.current_stop_price = max(state.open_trade.current_stop_price, state.open_trade.entry_price)
                        state.open_trade.breakeven_armed = True
                    elif state.open_trade.side == "short" and bar.high < state.open_trade.entry_price:
                        state.open_trade.current_stop_price = min(state.open_trade.current_stop_price, state.open_trade.entry_price)
                        state.open_trade.breakeven_armed = True

                if config.mid_stop_adjust_on_close and middle_value is not None:
                    if state.open_trade.side == "long" and bar.close > middle_value:
                        state.open_trade.current_stop_price = max(state.open_trade.current_stop_price, middle_value)
                    elif state.open_trade.side == "short" and bar.close < middle_value:
                        state.open_trade.current_stop_price = min(state.open_trade.current_stop_price, middle_value)

        if config.flatten_at_session_end and (session_ending_now or (next_bar is not None and not next_same_session)):
            state.pending_order = None
            if state.open_trade is not None:
                closed_trade = finalize_trade(state.open_trade, bar.timestamp, index, bar.close, "session_end")
                closed_trades.append(closed_trade)
                state.all_closed_trades.append(closed_trade)
                if mode == "historical":
                    state.historical_replayed_trades += 1
                else:
                    state.live_closed_trades += 1
                    state.live_closed_trade_history.append(closed_trade)
                    events.append({
                        "type": "trade_closed",
                        "timestamp": to_iso(bar.timestamp),
                        "side": closed_trade.side,
                        "exit_reason": closed_trade.exit_reason,
                        "entry_price": closed_trade.entry_price,
                        "exit_price": closed_trade.exit_price,
                        "pnl_points": closed_trade.pnl_points,
                        "pnl_value": closed_trade.pnl_value,
                    })
                state.open_trade = None
            continue

        if state.open_trade or state.pending_order or middle_value is None or upper_value is None or lower_value is None:
            continue

        if should_open_short(bar, upper_value):
            state.pending_order = PendingOrder(
                side="short",
                signal_index=index,
                active_from_index=index + 1,
                expires_after_index=index + config.pending_expiry_bars,
                entry_price=bar.low - config.entry_offset_points,
                stop_price=bar.high + config.entry_offset_points,
                signal_bar_high=bar.high,
                signal_bar_low=bar.low,
            )
            if mode == "live":
                events.append({
                    "type": "pending_created",
                    "timestamp": to_iso(bar.timestamp),
                    "side": "short",
                    "entry_price": state.pending_order.entry_price,
                    "stop_price": state.pending_order.stop_price,
                })
        elif should_open_long(bar, lower_value):
            state.pending_order = PendingOrder(
                side="long",
                signal_index=index,
                active_from_index=index + 1,
                expires_after_index=index + config.pending_expiry_bars,
                entry_price=bar.high + config.entry_offset_points,
                stop_price=bar.low - config.entry_offset_points,
                signal_bar_high=bar.high,
                signal_bar_low=bar.low,
            )
            if mode == "live":
                events.append({
                    "type": "pending_created",
                    "timestamp": to_iso(bar.timestamp),
                    "side": "long",
                    "entry_price": state.pending_order.entry_price,
                    "stop_price": state.pending_order.stop_price,
                })

    if mode == "live" and events:
        state.live_events.extend(events)

    return events, closed_trades


def sleep_until_next_check(timeframe_minutes: int, poll_seconds: int) -> None:
    now = datetime.now(timezone.utc)
    next_boundary = floor_to_timeframe(now, timeframe_minutes) + timedelta(minutes=timeframe_minutes)
    seconds = max(1.0, min(float(poll_seconds), (next_boundary - now).total_seconds()))
    time.sleep(seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a live-data IG paper trading loop for the Keltner reversion strategy.")
    parser.add_argument("--environment", choices=["demo", "live"], default="live")
    parser.add_argument("--profile", default="primary")
    parser.add_argument("--credentials-file", default=str(DEFAULT_CREDENTIALS_FILE))
    parser.add_argument("--epic", default="IX.D.DOW.IFS.IP")
    parser.add_argument("--resolution", default="MINUTE_3")
    parser.add_argument("--lookback-hours", type=float, default=8.0, help="Startup history window in hours. Keep this small to avoid burning IG historical allowance.")
    parser.add_argument("--refetch-hours", type=float, default=2.0, help="Incremental refetch window in hours for new bars.")
    parser.add_argument("--poll-seconds", type=int, default=30)
    parser.add_argument("--max-cycles", type=int, default=0, help="0 means run forever")
    parser.add_argument("--oneshot", action="store_true")
    parser.add_argument("--output-dir", default="results\\paper")
    parser.add_argument("--strategy-variant", choices=["classic_mid_exit", "opposite_band_midstop"], default="classic_mid_exit")
    parser.add_argument("--kc-multiplier", type=float, default=1.5)
    parser.add_argument("--entry-offset-points", type=float, default=3.0)
    args = parser.parse_args()

    config = build_default_config()
    apply_strategy_variant(config, args.strategy_variant)
    config.kc_multiplier = args.kc_multiplier
    config.entry_offset_points = args.entry_offset_points

    output_dir = Path(args.output_dir)
    events_path = output_dir / f"events_{args.environment}_{args.profile}.jsonl"
    trades_path = output_dir / f"trades_{args.environment}_{args.profile}.csv"
    status_path = output_dir / f"status_{args.environment}_{args.profile}.json"
    dashboard_path = output_dir / f"dashboard_{args.environment}_{args.profile}.json"
    snapshot_path = output_dir / f"recent_30_{args.environment}_{args.profile}.json"
    chart_path = output_dir / f"recent_30_{args.environment}_{args.profile}.png"
    runner_started_at = datetime.now(timezone.utc).isoformat()

    credentials = resolve_credentials(args.environment, Path(args.credentials_file), profile=args.profile)
    print(f"Using IG credentials for {args.environment} ({credentials.source})")
    session, login_response = login_v2(credentials.base_url, credentials.api_key, credentials.identifier, credentials.password)
    print(f"Logged into IG {args.environment}. Current account: {login_response.get('currentAccountId')}")

    state = PaperState()
    last_fetch_end: datetime | None = None
    cycle = 0

    while True:
        now_utc = datetime.now(timezone.utc)
        fetch_end = floor_to_timeframe(now_utc, config.timeframe_minutes)
        if last_fetch_end is not None and fetch_end <= last_fetch_end:
            if args.oneshot:
                break
            sleep_until_next_check(config.timeframe_minutes, args.poll_seconds)
            continue

        history_start = fetch_end - timedelta(hours=args.lookback_hours if not state.bars else args.refetch_hours)
        try:
            recent_bars = fetch_recent_bars(session, args.epic, args.resolution, history_start, fetch_end)
        except RuntimeError as exc:
            if "exceeded-account-historical-data-allowance" in str(exc):
                print(f"IG allowance hit, backing off: {exc}")
                if args.oneshot:
                    raise
                time.sleep(max(300, args.poll_seconds))
                continue
            raise
        if not state.bars:
            state.bars = recent_bars
            advance_state(state, config, mode="historical")
            print(
                f"Initialized paper state with {len(state.bars)} bars through {state.last_processed_timestamp} | "
                f"historical replay trades={state.historical_replayed_trades}"
            )
        else:
            state.bars = merge_bars(state.bars, recent_bars)
            events, closed_trades = advance_state(state, config, mode="live")
            for event in events:
                append_jsonl(events_path, event)
            for trade in closed_trades:
                append_trade_csv(trades_path, trade)
            print(
                f"Cycle {cycle + 1}: bars={len(state.bars)} last={state.last_processed_timestamp} "
                f"pending={'yes' if state.pending_order else 'no'} open={'yes' if state.open_trade else 'no'} "
                f"new_events={len(events)} live_closed={len(closed_trades)}"
            )

        update_outputs(config, state, runner_started_at, status_path, dashboard_path, snapshot_path, chart_path)
        last_fetch_end = fetch_end
        cycle += 1

        if args.oneshot or (args.max_cycles and cycle >= args.max_cycles):
            break

        sleep_until_next_check(config.timeframe_minutes, args.poll_seconds)

    print(f"Paper status written to: {status_path}")
    print(f"Dashboard metrics: {dashboard_path}")
    print(f"Recent 30-bar snapshot: {snapshot_path}")
    print(f"Recent 30-bar chart: {chart_path}")
    print(f"Paper events log: {events_path}")
    print(f"Paper trades log: {trades_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
