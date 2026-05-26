"""
3-Approach Bar Building Comparison Harness
Tests REST bar-to-bar, REST per-second, and Streaming against live data.
"""

import sys
sys.path.insert(0, '..')

import time
import threading
from datetime import datetime, timezone
from typing import Dict, Any

from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGRESTClient, IGMarketSnapshotClient

try:
    from ig_stream import IGStreamClient
    STREAM_AVAILABLE = True
except ImportError:
    STREAM_AVAILABLE = False

# Config
EPIC = "CS.D.EURUSD.MINI.IP"
ENV_FILE = "cred_ann_demo.env"
RUN_SECONDS = 60  # 1 minute test window


class ApproachTest:
    def __init__(self, name: str):
        self.name = name
        self.recon = StreamingBarReconstructor(
            bar_seconds=180,
            kc_period=13,
            kc_multiplier=2.0,
            atr_period=10,
            on_bar_complete=self._on_bar,
            on_kc_cross=self._on_cross,
        )
        self.bars_received = 0
        self.crosses = []
        self.errors = []

    def _on_bar(self, bar: Bar):
        self.bars_received += 1
        print("[%s] Bar closed: %s O=%.5f H=%.5f L=%.5f C=%.5f ticks=%d" % (
            self.name, bar.start_time.strftime('%H:%M:%S'),
            bar.open, bar.high, bar.low, bar.close, bar.tick_count))

    def _on_cross(self, bar: Bar, kc: KCState, direction: str):
        self.crosses.append(direction)
        print("[%s] KC %s CROSS at %s | price=%.5f" % (
            self.name, direction.upper(), bar.start_time.strftime('%H:%M:%S'), bar.close))

    def feed_tick(self, ts: datetime, bid: float, ask: float):
        try:
            self.recon.on_tick(ts, bid, ask)
        except Exception as e:
            self.errors.append(str(e))

    def feed_bar(self, bar_data: Dict[str, Any]):
        """Approach 1: REST MINUTE_3 bar"""
        try:
            ts = datetime.strptime(bar_data["timestamp"], "%Y/%m/%d %H:%M:%S").replace(tzinfo=timezone.utc)
            self.recon.on_tick(ts, bar_data["open"], bar_data["open"])
            self.recon.on_tick(ts + (180 / 4), bar_data["high"], bar_data["high"])
            self.recon.on_tick(ts + (180 / 2), bar_data["low"], bar_data["low"])
            self.recon.on_tick(ts + 179, bar_data["close"], bar_data["close"])
            self.bars_received += 1
        except Exception as e:
            self.errors.append(str(e))

    def summary(self):
        return {
            "name": self.name,
            "bars": self.bars_received,
            "crosses": len(self.crosses),
            "errors": len(self.errors),
        }


def approach_1_rest_bar_to_bar(test: ApproachTest, client: IGRESTClient):
    """Approach 1: Fetch MINUTE_3 bars on each close"""
    print("[Approach 1] Starting REST bar-to-bar for %s" % EPIC)
    last_count = 0
    start = time.time()
    while time.time() - start < RUN_SECONDS:
        try:
            bars = client.get_prices(EPIC, resolution="MINUTE_3", num_points=5)
            if len(bars) > last_count:
                new_bars = bars[last_count:]
                for b in new_bars:
                    test.feed_bar(b)
                last_count = len(bars)
        except Exception as e:
            test.errors.append("Approach1: %s" % e)
        time.sleep(30)


def approach_2_rest_per_second(test: ApproachTest, client: IGMarketSnapshotClient):
    """Approach 2: Poll market snapshot every second"""
    print("[Approach 2] Starting REST per-second polling for %s" % EPIC)
    start = time.time()
    while time.time() - start < RUN_SECONDS:
        try:
            snap = client.get_market_snapshot(EPIC)
            bid = snap.get("snapshot", {}).get("bid")
            offer = snap.get("snapshot", {}).get("offer")
            if bid and offer:
                ts = datetime.now(timezone.utc)
                test.feed_tick(ts, float(bid), float(offer))
        except Exception as e:
            test.errors.append("Approach2: %s" % e)
        time.sleep(1)


def main():
    print("=" * 60)
    print("3-APPROACH BAR BUILDING COMPARISON")
    print("EPIC: %s | Duration: %ds" % (EPIC, RUN_SECONDS))
    print("=" * 60)

    # Shared REST client for approach 1
    rest_client = IGRESTClient.from_env(ENV_FILE)
    rest_client.login()

    # Create 3 test harnesses
    test1 = ApproachTest("REST-bar-to-bar")
    test2 = ApproachTest("REST-per-sec")

    threads = []

    # Start approach 1
    t1 = threading.Thread(target=approach_1_rest_bar_to_bar, args=(test1, rest_client), daemon=True)
    t1.start()
    threads.append(t1)

    # Start approach 2
    snap_client = IGMarketSnapshotClient.from_env(ENV_FILE)
    t2 = threading.Thread(target=approach_2_rest_per_second, args=(test2, snap_client), daemon=True)
    t2.start()
    threads.append(t2)

    # Approach 3 placeholder (requires lightstreamer-client installed)
    if STREAM_AVAILABLE:
        print("[Approach 3] Streaming available but skipped (needs market open)")
    else:
        print("[Approach 3] SKIPPED - lightstreamer-client not installed")

    print("\nRunning for %d seconds...\n" % RUN_SECONDS)
    time.sleep(RUN_SECONDS + 5)

    # Results
    print("\n" + "=" * 60)
    print("RESULTS SUMMARY")
    print("=" * 60)
    for t in [test1, test2]:
        s = t.summary()
        print("%-20s | bars=%3d | crosses=%2d | errors=%d" % (s['name'], s['bars'], s['crosses'], s['errors']))

    print("\n[Done]")


if __name__ == "__main__":
    main()
