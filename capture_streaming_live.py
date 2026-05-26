"""
LIVE ACCOUNT Streaming Capture
Uses cred_ann_live.env + PRICE:{account}: style subscription
"""

import sys
sys.path.insert(0, '..')

import time
from datetime import datetime, timezone
from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGRESTClient
from ig_stream import IGStreamClient

EPIC = "CS.D.EURUSD.MINI.IP"
ENV_FILE = "cred_ann_live.env"
CAPTURE_SECONDS = 60

print("=" * 60)
print("LIVE ACCOUNT STREAMING CAPTURE")
print("EPIC: %s | Cred: %s" % (EPIC, ENV_FILE))
print("Time: %s" % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
print("=" * 60)

# Login with LIVE credentials
print("\n[1/4] Logging into LIVE account...")
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
print("[OK] Account: %s" % rest.account_id)

endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://apd.marketdatasystems.com"
print("[OK] Endpoint: %s" % endpoint)

# Bar reconstructor
closed_bars = []
crosses = []
tick_count = 0

def on_bar(bar: Bar):
    closed_bars.append(bar)
    print("[BAR] %s O=%.5f H=%.5f L=%.5f C=%.5f ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    crosses.append(direction)
    print("[KC %s] price=%.5f" % (direction.upper(), bar.close))

recon = StreamingBarReconstructor(
    bar_seconds=180, kc_period=13, kc_multiplier=2.0, atr_period=10,
    on_bar_complete=on_bar, on_kc_cross=on_cross
)

def on_price(data):
    global tick_count
    try:
        # Live account uses BIDPRICE1 / ASKPRICE1
        bid = float(data.get("BIDPRICE1", data.get("BID", 0)))
        offer = float(data.get("ASKPRICE1", data.get("OFFER", 0)))
        if bid > 0 and offer > 0:
            ts = datetime.now(timezone.utc)
            recon.on_tick(ts, bid, offer)
            tick_count += 1
            if tick_count % 10 == 0:
                bar = recon.get_current_bar()
                if bar:
                    print("[TICK %d] C=%.5f ticks=%d" % (tick_count, bar.close, bar.tick_count))
    except Exception as e:
        pass

# Streamer with LIVE tokens
print("\n[2/4] Connecting Lightstreamer (live)...")
streamer = IGStreamClient(endpoint, rest.cst, rest.x_security_token, rest.account_id)
streamer.connect()
print("[OK] Connected")

# Subscribe using PRICE:{account}:{epic} style (not MARKET:)
print("\n[3/4] Subscribing PRICE:%s:%s ..." % (rest.account_id, EPIC))
streamer.subscribe_price(EPIC, on_price, fields=["BIDPRICE1", "ASKPRICE1", "UPDATE_TIME"], use_market_style=False)
print("[OK] Subscribed")

print("\n[4/4] Capturing for %d seconds...\n" % CAPTURE_SECONDS)

start = time.time()
while time.time() - start < CAPTURE_SECONDS:
    time.sleep(8)
    bar = recon.get_current_bar()
    if bar and bar.tick_count > 0:
        print("[STATUS] %s ticks=%d last=%.5f" % (
            bar.start_time.strftime('%H:%M:%S'), bar.tick_count, bar.close))

streamer.disconnect()

print("\n" + "=" * 60)
print("CAPTURE COMPLETE (LIVE ACCOUNT)")
print("Ticks: %d | Bars closed: %d | Crosses: %d" % (tick_count, len(closed_bars), len(crosses)))
if closed_bars:
    print("\nBars from streaming:")
    for b in closed_bars:
        print("  %s | C=%.5f" % (b.start_time.strftime('%H:%M:%S'), b.close))
print("=" * 60)