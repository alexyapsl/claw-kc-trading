"""
Step 2 — Corrected Streaming + Bar Reconstructor (DOW FUTURES)
Uses MARKET: subscription + BID/OFFER fields (proven patterns from GitHub examples)
"""

import sys
sys.path.insert(0, '..')

import time
from datetime import datetime, timezone
from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGRESTClient
from ig_stream import IGStreamClient

EPIC = "IX.D.DOW.IFS.IP"
ENV_FILE = "cred_ann_live.env"
CAPTURE_SECONDS = 120   # 2-minute test window first

print("=" * 65)
print("STEP 2: CORRECTED STREAMING (MARKET: + BID/OFFER)")
print("EPIC: %s | Live Account" % EPIC)
print("Started: %s" % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
print("=" * 65)

# Login
print("\n[1] Logging into LIVE account...")
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
print("[OK] Account: %s" % rest.account_id)

endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://apd.marketdatasystems.com"

# Stats
closed_bars = []
crosses = []
tick_count = 0

def on_bar(bar: Bar):
    closed_bars.append(bar)
    print("[BAR] %s O=%.2f H=%.2f L=%.2f C=%.2f ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    crosses.append(direction)
    print("[KC %s CROSS] price=%.2f" % (direction.upper(), bar.close))

recon = StreamingBarReconstructor(
    bar_seconds=180, kc_period=13, kc_multiplier=2.0, atr_period=10,
    on_bar_complete=on_bar, on_kc_cross=on_cross
)

def on_price(data):
    global tick_count
    try:
        bid = float(data.get("BID", 0))
        offer = float(data.get("OFFER", 0))
        if bid > 0 and offer > 0:
            ts = datetime.now(timezone.utc)
            recon.on_tick(ts, bid, offer)
            tick_count += 1
            if tick_count % 15 == 0:
                bar = recon.get_current_bar()
                if bar:
                    print("[TICK %d] C=%.2f ticks=%d" % (tick_count, bar.close, bar.tick_count))
    except:
        pass

# Connect with corrected subscription style
print("\n[2] Connecting Lightstreamer (live)...")
streamer = IGStreamClient(endpoint, rest.cst, rest.x_security_token, rest.account_id)
streamer.connect()
print("[OK] Connected")

print("\n[3] Subscribing MARKET:%s ..." % EPIC)
streamer.subscribe_price(EPIC, on_price, fields=["BID", "OFFER", "UPDATE_TIME"], use_market_style=True)
print("[OK] Subscribed (MARKET: style)")

print("\n[4] Capturing for %d seconds...\n" % CAPTURE_SECONDS)

start = time.time()
while time.time() - start < CAPTURE_SECONDS:
    time.sleep(8)
    bar = recon.get_current_bar()
    if bar and bar.tick_count > 0:
        print("[STATUS] %s ticks=%d last=%.2f" % (
            bar.start_time.strftime('%H:%M:%S'), bar.tick_count, bar.close))

streamer.disconnect()

print("\n" + "=" * 65)
print("STEP 2 CAPTURE COMPLETE")
print("Ticks: %d | Bars closed: %d | Crosses: %d" % (tick_count, len(closed_bars), len(crosses)))
print("=" * 65)