"""
Quick market status check - does IG return live prices right now?
"""

import sys
sys.path.insert(0, '..')

from datetime import datetime, timezone
from ig_rest import IGRESTClient, IGMarketSnapshotClient

EPIC = "CS.D.EURUSD.MINI.IP"
ENV_FILE = "cred_ann_demo.env"

print("=" * 55)
print("MARKET STATUS CHECK")
print("Time (HK): %s" % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
print("=" * 55)

# Test 1: REST snapshot
print("\n[1] REST market snapshot...")
try:
    snap = IGMarketSnapshotClient.from_env(ENV_FILE)
    data = snap.get_market_snapshot(EPIC)
    snapshot = data.get("snapshot", {})
    bid = snapshot.get("bid")
    offer = snapshot.get("offer")
    market_status = snapshot.get("marketStatus", "UNKNOWN")
    print("  Bid: %s | Offer: %s | Status: %s" % (bid, offer, market_status))
except Exception as e:
    print("  FAIL: %s" % e)

# Test 2: Recent 3min bars via REST
print("\n[2] REST 3min bars (last 3)...")
try:
    rest = IGRESTClient.from_env(ENV_FILE)
    rest.login()
    bars = rest.get_prices(EPIC, resolution="MINUTE_3", num_points=3)
    for b in bars:
        print("  %s O=%.5f H=%.5f L=%.5f C=%.5f" % (
            b['timestamp'], b['open'], b['high'], b['low'], b['close']))
except Exception as e:
    print("  FAIL: %s" % e)

print("\n" + "=" * 55)
print("If prices above are updating = market is open for REST")
print("If streaming shows 0 ticks after 30s = IG not pushing updates (weekend/demo mode)")
print("=" * 55)