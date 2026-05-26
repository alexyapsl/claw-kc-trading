"""
LIVE STREAMING CAPTURE - DOW FUTURES (IX.D.DOW.IFS.IP)
This is the epic your working companion uses successfully.
"""

import sys
sys.path.insert(0, '..')

import time
from datetime import datetime, timezone
from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGRESTClient
from ig_stream import IGStreamClient

EPIC = "IX.D.DOW.IFS.IP"   # Dow futures - the one your companion receives
ENV_FILE = "cred_ann_live.env"
CAPTURE_SECONDS = 90

print("=" * 65)
print("LIVE STREAMING + BAR RECONSTRUCTOR (DOW FUTURES)")
print("EPIC: %s" % EPIC)
print("Credential: %s (live)" % ENV_FILE)
print("Time: %s" % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
print("=" * 65)

# Login
print("\n[1] Logging into LIVE account...")
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
print("[OK] Account: %s" % rest.account_id)

endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://apd.marketdatasystems.com"
print("[OK] Endpoint: %s" % endpoint)

# Stats
closed_bars = []
crosses = []
tick_count = 0

def on_bar(bar: Bar):
    closed_bars.append(bar)
    print("[BAR CLOSED] %s | O=%.2f H=%.2f L=%.2f C=%.2f | ticks=%d" % (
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
        bid = float(data.get("BIDPRICE1", data.get("BID", 0)))
        offer = float(data.get("ASKPRICE1", data.get("OFFER", 0)))
        if bid > 0 and offer > 0:
            ts = datetime.now(timezone.utc)
            recon.on_tick(ts, bid, offer)
            tick_count += 1
            if tick_count % 20 == 0:
                bar = recon.get_current_bar()
                if bar:
                    print("[TICK %d] C=%.2f ticks=%d" % (tick_count, bar.close, bar.tick_count))
    except:
        pass

# Streamer
print("\n[2] Connecting Lightstreamer (live)...")
streamer = IGStreamClient(endpoint, rest.cst, rest.x_security_token, rest.account_id)
streamer.connect()
print("[OK] Connected")

print("\n[3] Subscribing PRICE:%s:%s ..." % (rest.account_id, EPIC))
streamer.subscribe_price(EPIC, on_price, fields=["BIDPRICE1", "ASKPRICE1", "UPDATE_TIME"], use_market_style=False)
print("[OK] Subscribed")

print("\n[4] Capturing live DOW ticks for %d seconds...\n" % CAPTURE_SECONDS)

start = time.time()
while time.time() - start < CAPTURE_SECONDS:
    time.sleep(8)
    bar = recon.get_current_bar()
    if bar and bar.tick_count > 0:
        print("[STATUS] %s ticks=%d last=%.2f" % (
            bar.start_time.strftime('%H:%M:%S'), bar.tick_count, bar.close))

streamer.disconnect()

print("\n" + "=" * 65)
print("CAPTURE COMPLETE")
print("Ticks received: %d" % tick_count)
print("Bars closed: %d" % len(closed_bars))
print("KC crosses: %d" % len(crosses))

if closed_bars:
    print("\n--- BARS BUILT FROM STREAMING ---")
    for b in closed_bars:
        print("  %s | O=%.2f H=%.2f L=%.2f C=%.2f | ticks=%d" % (
            b.start_time.strftime('%H:%M:%S'),
            b.open, b.high, b.low, b.close, b.tick_count))
else:
    print("\n(No bars closed during capture window)")

print("=" * 65)