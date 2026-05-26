"""
CAPTURE: Live streaming ticks -> bars (60 second visible run)
Shows actual bars formed from Lightstreamer data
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
CAPTURE_SECONDS = 60

print("=" * 60)
print("LIVE STREAMING CAPTURE - %d seconds" % CAPTURE_SECONDS)
print("EPIC: %s | Time: %s" % (EPIC, datetime.now().strftime('%H:%M:%S')))
print("=" * 60)

# Login
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://demo-apd.marketdatasystems.com"

# Reconstructor
closed_bars = []
crosses = []

def on_bar(bar: Bar):
    closed_bars.append(bar)
    print("[BAR CLOSED] %s | O=%.5f H=%.5f L=%.5f C=%.5f | ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    crosses.append(direction)
    print("[KC %s CROSS] price=%.5f" % (direction.upper(), bar.close))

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
            if tick_count % 20 == 0:
                bar = recon.get_current_bar()
                if bar:
                    print("[TICK %d] forming: C=%.5f ticks=%d" % (tick_count, bar.close, bar.tick_count))
    except:
        pass

# Connect
print("\n[CONNECT] Lightstreamer...")
streamer = IGStreamClient(endpoint, rest.cst, rest.x_security_token, rest.account_id)
streamer.connect()
streamer.subscribe_price(EPIC, on_price, fields=["BID", "OFFER"], use_market_style=True)

print("[RUNNING] Capturing ticks for %ds...\n" % CAPTURE_SECONDS)

start = time.time()
while time.time() - start < CAPTURE_SECONDS:
    time.sleep(8)
    bar = recon.get_current_bar()
    if bar and bar.tick_count > 0:
        print("[STATUS] %s ticks=%d last=%.5f" % (
            bar.start_time.strftime('%H:%M:%S'), bar.tick_count, bar.close))

streamer.disconnect()

print("\n" + "=" * 60)
print("CAPTURE COMPLETE")
print("Ticks received: %d" % tick_count)
print("Bars closed: %d" % len(closed_bars))
print("KC crosses: %d" % len(crosses))
if closed_bars:
    print("\nClosed bars from streaming:")
    for b in closed_bars:
        print("  %s | C=%.5f | ticks=%d" % (b.start_time.strftime('%H:%M:%S'), b.close, b.tick_count))
print("=" * 60)