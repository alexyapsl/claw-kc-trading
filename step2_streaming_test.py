"""
Step 2 - Corrected Streaming Test with Full Logging
MARKET: subscription + BID/OFFER (proven pattern)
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
DURATION = 120

log_file = open("step2_streaming_result.txt", "w", buffering=1)

def log(msg):
    print(msg)
    log_file.write(msg + "\n")

log("=" * 70)
log("STEP 2: CORRECTED LIGHTSTREAMER TEST (MARKET: + BID/OFFER)")
log("EPIC: %s | Duration: %ds" % (EPIC, DURATION))
log("Time: %s" % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
log("=" * 70)

# Login
log("\n[1] Logging into LIVE account...")
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
log("[OK] Account: %s" % rest.account_id)

endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://apd.marketdatasystems.com"

# Stats
closed_bars = []
crosses = []
tick_count = 0

def on_bar(bar: Bar):
    closed_bars.append(bar)
    log("[BAR CLOSED] %s | O=%.2f H=%.2f L=%.2f C=%.2f | ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    crosses.append(direction)
    log("[KC %s CROSS] price=%.2f" % (direction.upper(), bar.close))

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
            if tick_count % 20 == 0:
                bar = recon.get_current_bar()
                if bar:
                    log("[TICK %d] C=%.2f ticks=%d" % (tick_count, bar.close, bar.tick_count))
    except:
        pass

log("\n[2] Connecting Lightstreamer...")
streamer = IGStreamClient(endpoint, rest.cst, rest.x_security_token, rest.account_id)
streamer.connect()
log("[OK] Connected")

log("\n[3] Subscribing MARKET:%s (BID/OFFER)..." % EPIC)
streamer.subscribe_price(EPIC, on_price, fields=["BID", "OFFER", "UPDATE_TIME"], use_market_style=True)
log("[OK] Subscribed")

log("\n[4] Capturing for %d seconds...\n" % DURATION)

start = time.time()
while time.time() - start < DURATION:
    time.sleep(8)
    bar = recon.get_current_bar()
    if bar and bar.tick_count > 0:
        log("[STATUS] %s ticks=%d last=%.2f" % (
            bar.start_time.strftime('%H:%M:%S'), bar.tick_count, bar.close))

streamer.disconnect()
log_file.close()

print("\n" + "=" * 70)
print("STEP 2 COMPLETE - Results written to step2_streaming_result.txt")
print("Ticks: %d | Bars: %d | Crosses: %d" % (tick_count, len(closed_bars), len(crosses)))
print("=" * 70)