"""
LIVE Streaming + Bar Reconstructor (Approach 3)
Connects to IG Lightstreamer and feeds real-time ticks into StreamingBarReconstructor.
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

print("=" * 60)
print("LIVE STREAMING + BAR RECONSTRUCTOR (APPROACH 3)")
print("EPIC: %s" % EPIC)
print("=" * 60)

# Login for tokens
print("\n[1/3] Logging in for streaming tokens...")
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
print("[OK] Logged in as %s" % rest.account_id)
endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://demo-apd.marketdatasystems.com"
print("[OK] Using endpoint: %s" % endpoint)

# Create streamer
print("\n[2/3] Connecting to Lightstreamer...")
endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://demo-apd.marketdatasystems.com"
streamer = IGStreamClient(
    endpoint,
    rest.cst,
    rest.x_security_token,
    rest.account_id
)

# Create bar reconstructor
crosses = []
def on_bar(bar: Bar):
    print("[BAR] %s O=%.5f H=%.5f L=%.5f C=%.5f ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    crosses.append(direction)
    print("[KC %s CROSS] price=%.5f upper=%.5f lower=%.5f" % (
        direction.upper(), bar.close, kc.upper, kc.lower))

recon = StreamingBarReconstructor(
    bar_seconds=180,
    kc_period=13,
    kc_multiplier=2.0,
    atr_period=10,
    on_bar_complete=on_bar,
    on_kc_cross=on_cross
)

tick_count = 0
last_price = None

def on_price(data):
    global tick_count, last_price
    try:
        bid = float(data.get("BID", 0))
        offer = float(data.get("OFFER", 0))
        if bid > 0 and offer > 0:
            ts = datetime.now(timezone.utc)
            recon.on_tick(ts, bid, offer)
            tick_count += 1
            last_price = (bid + offer) / 2
            if tick_count % 50 == 0:
                print("[STREAM] %d ticks received, last=%.5f" % (tick_count, last_price))
    except Exception as e:
        print("[ERROR] on_price: %s" % e)

# Subscribe
print("\n[3/3] Subscribing to %s..." % EPIC)
streamer.connect()
streamer.subscribe_price(EPIC, on_price, fields=["BID", "OFFER", "UPDATE_TIME"], use_market_style=True)

print("\n[RUNNING] Streaming to bar_reconstructor... (Ctrl+C to stop)")
print("-" * 60)

try:
    while True:
        time.sleep(10)
        bar = recon.get_current_bar()
        if bar:
            print("[LIVE] Forming bar: ticks=%d O=%.5f H=%.5f L=%.5f C=%.5f" % (
                bar.tick_count, bar.open, bar.high, bar.low, bar.close))
except KeyboardInterrupt:
    print("\n[STOP] Shutting down...")
    streamer.disconnect()
    print("Total ticks: %d | Crosses: %d" % (tick_count, len(crosses)))
    print("[DONE]")