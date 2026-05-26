"""
Paper Trading - REST Per-Second Bars (Approach 2)
Rate-limit safe polling of IG /markets/{epic} → StreamingBarReconstructor → KC detection

Designed for overnight / evening paper trading.
"""

import sys
sys.path.insert(0, '..')

import time
import json
from datetime import datetime, timezone
from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGMarketSnapshotClient

# === CONFIG ===
EPIC = "IX.D.DOW.IFS.IP"
ENV_FILE = "cred_ann_live.env"
POLL_INTERVAL = 3.0          # seconds — safe for rate limits (max ~20 calls/min)
BAR_SECONDS = 180            # 3-min bars
KC_PERIOD = 13
KC_MULTIPLIER = 2.0
ATR_PERIOD = 10

# === STATE ===
signals = []          # detected KC crosses (paper signals)
closed_bars = []
tick_count = 0

def on_bar(bar: Bar):
    closed_bars.append(bar)
    print("\n[BAR CLOSED] %s | O=%.5f H=%.5f L=%.5f C=%.5f | ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    signal = {
        "time": bar.start_time.isoformat(),
        "direction": direction,
        "price": bar.close,
        "upper": kc.upper,
        "lower": kc.lower,
    }
    signals.append(signal)
    print("[KC %s CROSS] price=%.5f | upper=%.5f lower=%.5f" % (
        direction.upper(), bar.close, kc.upper, kc.lower))
    # Save immediately
    with open("paper_signals.json", "w") as f:
        json.dump(signals, f, indent=2)

def main():
    print("=" * 65)
    print("PAPER TRADING — REST PER-SECOND BARS + KC DETECTION")
    print("EPIC: %s | Poll every %.1fs | Bar: %ds | KC: %d-period" % (
        EPIC, POLL_INTERVAL, BAR_SECONDS, KC_PERIOD))
    print("Started: %s" % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    print("=" * 65)

    # Login
    print("\n[LOGIN] Connecting to live account...")
    client = IGMarketSnapshotClient.from_env(ENV_FILE)
    client.login()
    print("[OK] Connected (rate-limit safe polling)")

    # Reconstructor
    recon = StreamingBarReconstructor(
        bar_seconds=BAR_SECONDS,
        kc_period=KC_PERIOD,
        kc_multiplier=KC_MULTIPLIER,
        atr_period=ATR_PERIOD,
        on_bar_complete=on_bar,
        on_kc_cross=on_cross,
    )

    print("\n[RUNNING] Polling market snapshot every %.1fs... (Ctrl+C to stop)\n" % POLL_INTERVAL)

    try:
        while True:
            try:
                snap = client.get_market_snapshot(EPIC)
                snapshot = snap.get("snapshot", {})
                bid = snapshot.get("bid")
                offer = snapshot.get("offer")
                status = snapshot.get("marketStatus", "UNKNOWN")

                if bid and offer:
                    mid = (float(bid) + float(offer)) / 2
                    ts = datetime.now(timezone.utc)
                    recon.on_tick(ts, float(bid), float(offer))
                    tick_count += 1

                    # Show current forming bar every 10 ticks
                    if tick_count % 10 == 0:
                        bar = recon.get_current_bar()
                        if bar:
                            print("[TICK %d] %s | C=%.5f ticks=%d | status=%s" % (
                                tick_count, bar.start_time.strftime('%H:%M:%S'),
                                bar.close, bar.tick_count, status))
                else:
                    print("[WARN] No bid/offer in snapshot (status=%s)" % status)

            except Exception as e:
                print("[ERROR] Snapshot failed: %s" % e)

            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print("\n" + "=" * 65)
        print("PAPER TRADING STOPPED")
        print("Total ticks: %d | Closed bars: %d | Signals: %d" % (
            tick_count, len(closed_bars), len(signals)))

        if signals:
            print("\n--- DETECTED KC CROSSES (PAPER SIGNALS) ---")
            for s in signals:
                print("  %s | %s | price=%.5f" % (s["time"][11:19], s["direction"].upper(), s["price"]))

        print("=" * 65)

if __name__ == "__main__":
    main()