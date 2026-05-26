"""
Quick status check - connect, get 30s of streaming ticks, show bar progress
"""

import sys
sys.path.insert(0, '..')

import time
from datetime import datetime, timezone
from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGRESTClient
from ig_stream import IGStreamClient

EPIC = "CS.D.EURUSD.MINI.IP"
ENV_FILE = "cred_ann_demo.env"

print("=" * 55)
print("STREAMING BAR STATUS CHECK")
print("Fetching ~30s of live ticks from Lightstreamer...")
print("=" * 55)

# Login
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://demo-apd.marketdatasystems.com"

# Streamer
streamer = IGStreamClient(endpoint, rest.cst, rest.x_security_token, rest.account_id)

# Bar reconstructor with visible output
bars_seen = []
crosses_seen = []

def on_bar(bar: Bar):
    bars_seen.append(bar)
    print("[BAR] %s O=%.5f H=%.5f L=%.5f C=%.5f ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    crosses_seen.append(direction)
    print("[KC %s] price=%.5f" % (direction.upper(), bar.close))

recon = StreamingBarReconstructor(
    bar_seconds=180, kc_period=13, kc_multiplier=2.0, atr_period=10,
    on_bar_complete=on_bar, on_kc_cross=on_cross
)

tick_count = 0
def on_price(data):
    global tick_count
    try:
        bid = float(data.get("BID", 0))
        offer = float(data.get("OFFER", 0))
        if bid > 0 and offer > 0:
            ts = datetime.now(timezone.utc)
            recon.on_tick(ts, bid, offer)
            tick_count += 1
    except:
        pass

print("\nConnecting and subscribing...")
streamer.connect()
streamer.subscribe_price(EPIC, on_price, fields=["BID", "OFFER"], use_market_style=True)

print("Collecting 30 seconds of ticks...\n")
start = time.time()
while time.time() - start < 30:
    time.sleep(5)
    bar = recon.get_current_bar()
    if bar and bar.tick_count > 0:
        print("[LIVE] %s ticks=%d last=%.5f" % (
            bar.start_time.strftime('%H:%M:%S'), bar.tick_count, bar.close))

streamer.disconnect()

print("\n" + "=" * 55)
print("RESULT: %d ticks | %d bars closed | %d crosses" % (tick_count, len(bars_seen), len(crosses_seen)))
if bars_seen:
    for b in bars_seen:
        print("  Closed: %s C=%.5f" % (b.start_time.strftime('%H:%M:%S'), b.close))
print("=" * 55)