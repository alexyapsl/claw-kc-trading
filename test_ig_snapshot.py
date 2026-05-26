"""
test_ig_snapshot.py
Test the high-frequency market snapshot REST client.
This uses /markets/{epic} which is much lighter than historical bars.
Intended for sub-second to ~2s polling when you need finer granularity than bar polling.
"""

import time
from ig_rest import IGMarketSnapshotClient

ENV_FILE = "trading/cred_ann_live.env"

print("[SNAPSHOT TEST] Loading credentials...")
client = IGMarketSnapshotClient.from_env(ENV_FILE)

print("[SNAPSHOT TEST] Logging in...")
client.login()
print("[OK] Logged in.")

EPIC = "CS.D.EURUSD.MINI.IP"

print(f"\n[SNAPSHOT TEST] Polling {EPIC} every 1.5 seconds for 20 seconds...\n")

start = time.time()
count = 0
while time.time() - start < 20:
    try:
        snap = client.get_market_snapshot(EPIC)
        snapshot = snap.get("snapshot", {})
        print(f"[{count:02d}] bid={snapshot.get('bid')}, offer={snapshot.get('offer')}, "
              f"high={snapshot.get('high')}, low={snapshot.get('low')}, "
              f"status={snapshot.get('marketStatus')}")
        count += 1
    except Exception as e:
        print(f"[ERROR] {e}")
    time.sleep(1.5)

client.logout()
print(f"\n[SNAPSHOT TEST] Completed. Received {count} snapshots.")