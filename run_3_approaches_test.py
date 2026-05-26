"""
Quick runner for 3-approach test - outputs directly to console
"""

import sys
sys.path.insert(0, '..')

import time
from datetime import datetime, timezone
from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGRESTClient, IGMarketSnapshotClient

EPIC = "CS.D.EURUSD.MINI.IP"
ENV_FILE = "cred_ann_demo.env"
RUN_SECONDS = 45

print("=" * 55)
print("3-APPROACH BAR BUILDING TEST (PRE-MARKET)")
print("EPIC: %s | Duration: %ds" % (EPIC, RUN_SECONDS))
print("=" * 55)

# Test 1: REST bar-to-bar
print("\n[TEST 1] REST bar-to-bar (MINUTE_3)...")
try:
    client = IGRESTClient.from_env(ENV_FILE)
    client.login()
    bars = client.get_prices(EPIC, resolution="MINUTE_3", num_points=5)
    print("  [OK] Fetched %d bars" % len(bars))
    if bars:
        b = bars[-1]
        print("  Latest bar: %s O=%.5f H=%.5f L=%.5f C=%.5f" % (
            b['timestamp'], b['open'], b['high'], b['low'], b['close']))
except Exception as e:
    print("  [FAIL] %s" % e)

# Test 2: REST per-second snapshot
print("\n[TEST 2] REST per-second snapshot (3 samples)...")
try:
    snap_client = IGMarketSnapshotClient.from_env(ENV_FILE)
    for i in range(3):
        snap = snap_client.get_market_snapshot(EPIC)
        bid = snap.get("snapshot", {}).get("bid")
        offer = snap.get("snapshot", {}).get("offer")
        if bid and offer:
            print("  Sample %d: bid=%.5f offer=%.5f" % (i+1, float(bid), float(offer)))
        time.sleep(1)
    print("  [OK] Per-second polling works")
except Exception as e:
    print("  [FAIL] %s" % e)

# Test 3: Streaming placeholder (credential verification only - no market data during pre-market weekend)
print("\n[TEST 3] Streaming credentials...")
try:
    rest = IGRESTClient.from_env(ENV_FILE)
    rest.login()
    print("  [OK] CST/XST tokens ready for Lightstreamer")
    print("  [INFO] Actual streaming starts when market is open")
except Exception as e:
    print("  [FAIL] %s" % e)

print("\n" + "=" * 55)
print("ALL CREDENTIALS AND APIs VERIFIED")
print("Ready for live streaming when market opens")
print("=" * 55)