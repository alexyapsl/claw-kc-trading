from __future__ import annotations

from pathlib import Path
import argparse
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.ticker import FuncFormatter

from trading.keltner_reversion import (
    backtest,
    compute_keltner_channel,
    is_in_session,
    load_bars_from_csv,
    load_config,
    should_open_long,
    should_open_short,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Plot OHLC candles with Keltner Channel debug overlays.")
    parser.add_argument("--csv", required=True, help="Path to the input OHLC CSV file")
    parser.add_argument("--config", required=True, help="Path to the strategy config JSON file")
    parser.add_argument("--output", required=True, help="Output PNG path")
    parser.add_argument("--title", help="Optional custom chart title")
    return parser


def iter_true_runs(values: list[bool]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate(values):
        if value and start is None:
            start = index
        elif not value and start is not None:
            runs.append((start, index - 1))
            start = None
    if start is not None:
        runs.append((start, len(values) - 1))
    return runs


def main() -> int:
    args = build_parser().parse_args()
    config = load_config(args.config)
    bars = load_bars_from_csv(args.csv, config)
    middle, upper, lower = compute_keltner_channel(bars, config.kc_period, config.kc_multiplier)
    result = backtest(bars, config)

    localized_times = [bar.timestamp.astimezone(bar.timestamp.tzinfo) for bar in bars]
    x_values = mdates.date2num(localized_times)
    in_session = [is_in_session(bar, config) for bar in bars]

    long_signals: list[int] = []
    short_signals: list[int] = []
    in_session_signal_count = 0
    out_session_signal_count = 0
    for index, bar in enumerate(bars):
        if upper[index] is None or lower[index] is None:
            continue
        if should_open_long(bar, lower[index]):
            long_signals.append(index)
            if in_session[index]:
                in_session_signal_count += 1
            else:
                out_session_signal_count += 1
        elif should_open_short(bar, upper[index]):
            short_signals.append(index)
            if in_session[index]:
                in_session_signal_count += 1
            else:
                out_session_signal_count += 1

    fig, ax = plt.subplots(figsize=(18, 9), constrained_layout=True)

    candle_width = 0.0018
    for start, end in iter_true_runs(in_session):
        ax.axvspan(x_values[start], x_values[end], color="#fff4bf", alpha=0.35, zorder=0)

    for index, bar in enumerate(bars):
        color = "#16a34a" if bar.close >= bar.open else "#dc2626"
        ax.vlines(x_values[index], bar.low, bar.high, color=color, linewidth=1.0, zorder=2)
        body_low = min(bar.open, bar.close)
        body_height = max(abs(bar.close - bar.open), 0.05)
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

    ax.plot(x_values, middle, color="#2563eb", linewidth=1.4, label="KC middle (EMA 13)", zorder=4)
    ax.plot(x_values, upper, color="#7c3aed", linewidth=1.2, label="KC upper", zorder=4)
    ax.plot(x_values, lower, color="#0f766e", linewidth=1.2, label="KC lower", zorder=4)

    if long_signals:
        ax.scatter(
            [x_values[index] for index in long_signals],
            [bars[index].low - 4 for index in long_signals],
            marker="^",
            s=70,
            color="#16a34a",
            label="Long signal bar",
            zorder=5,
        )
    if short_signals:
        ax.scatter(
            [x_values[index] for index in short_signals],
            [bars[index].high + 4 for index in short_signals],
            marker="v",
            s=70,
            color="#dc2626",
            label="Short signal bar",
            zorder=5,
        )

    for trade in result.trades:
        entry_x = mdates.date2num(trade.entry_time.astimezone(trade.entry_time.tzinfo))
        exit_x = mdates.date2num(trade.exit_time.astimezone(trade.exit_time.tzinfo)) if trade.exit_time else None
        entry_marker = "o" if trade.side == "long" else "s"
        ax.scatter([entry_x], [trade.entry_price], marker=entry_marker, s=55, color="#111827", zorder=6)
        if exit_x is not None and trade.exit_price is not None:
            ax.scatter([exit_x], [trade.exit_price], marker="x", s=65, color="#111827", zorder=6)

    session_windows = len(iter_true_runs(in_session))
    default_title = (
        f"{config.symbol} 3m candles with Keltner Channel | trades={len(result.trades)} | "
        f"signals in session={in_session_signal_count}, out of session={out_session_signal_count}"
    )
    ax.set_title(args.title or default_title)
    ax.set_ylabel("Index level")
    ax.grid(True, alpha=0.2)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))
    ax.tick_params(axis="x", rotation=30)

    session_patch = Rectangle((0, 0), 1, 1, facecolor="#fff4bf", alpha=0.35, edgecolor="none")
    handles, labels = ax.get_legend_handles_labels()
    handles.append(session_patch)
    labels.append(f"US cash session window(s): {session_windows}")
    ax.legend(handles, labels, loc="upper left")

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=160)
    plt.close(fig)
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
