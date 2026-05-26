"""
LIVE STREAMING CAPTURE - writes all output to file + console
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

# Open log file
log = open("live_stream_capture.log", "w", buffering=1)
def log_print(msg):
    print(msg)
    log.write(msg + "\n")

log_print("=" * 60)
log_print("LIVE ACCOUNT STREAMING + BAR RECONSTRUCTOR")
log_print("EPIC: %s | Cred: %s" % (EPIC, ENV_FILE))
log_print("Started: %s" % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
log_print("=" * 60)

# Login
log_print("\n[1] Logging into LIVE account...")
rest = IGRESTClient.from_env(ENV_FILE)
rest.login()
log_print("[OK] Account: %s" % rest.account_id)

endpoint = getattr(rest, 'lightstreamer_endpoint', None) or "https://apd.marketdatasystems.com"
log_print("[OK] Endpoint: %s" % endpoint)

# Reconstructor
closed_bars = []
crosses = []
tick_count = 0

def on_bar(bar: Bar):
    closed_bars.append(bar)
    log_print("[BAR] %s O=%.5f H=%.5f L=%.5f C=%.5f ticks=%d" % (
        bar.start_time.strftime('%H:%M:%S'),
        bar.open, bar.high, bar.low, bar.close, bar.tick_count))

def on_cross(bar: Bar, kc: KCState, direction: str):
    crosses.append(direction)
    log_print("[KC %s CROSS] price=%.5f upper=%.5f lower=%.5f" % (
        direction.upper(), bar.close, kc.upper, kc.lower))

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
            if tick_count % 15 == 0:
                bar = recon.get_current_bar()
                if bar:
                    log_print("[TICK %d] C=%.5f ticks=%d" % (tick_count, bar.close, bar.tick_count))
    except:
        pass

# Streamer
log_print("\n[2] Connecting Lightstreamer (live)...")
streamer = IGStreamClient(endpoint, rest.cst, rest.x_security_token, rest.account_id)
streamer.connect()
log_print("[OK] Connected")

log_print("\n[3] Subscribing PRICE:%s:%s ..." % (rest.account_id, EPIC))
streamer.subscribe_price(EPIC, on_price, fields=["BIDPRICE1", "ASKPRICE1", "UPDATE_TIME"], use_market_style=False)
log_print("[OK] Subscribed")

log_print("\n[4] Capturing %d seconds of live ticks...\n" % CAPTURE_SECONDS)

start = time.time()
while time.time() - start < CAPTURE_SECONDS:
    time.sleep(8)
    bar = recon.get_current_bar()
    if bar and bar.tick_count > 0:
        log_print("[STATUS] %s ticks=%d last=%.5f" % (
            bar.start_time.strftime('%H:%M:%S'), bar.tick_count, bar.close))

streamer.disconnect()
log.close()

print("\n" + "=" * 60)
print("CAPTURE COMPLETE - see live_stream_capture.log")
print("Ticks: %d | Bars: %d | Crosses: %d" % (tick_count, len(closed_bars), len(crosses)))
print("=" * 60)