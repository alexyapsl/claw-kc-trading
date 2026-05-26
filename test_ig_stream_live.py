"""
test_ig_stream_live.py
Full end-to-end test: login + stream real ticks from IG live account.
"""

import os
import sys
import time
from pathlib import Path
from dotenv import load_dotenv
import requests
from lightstreamer.client import LightstreamerClient, Subscription, ItemUpdate

ENV_PATH = Path(__file__).parent / "cred_ann_live.env"
load_dotenv(dotenv_path=ENV_PATH)

USERNAME = os.getenv("IG_USERNAME")
PASSWORD = os.getenv("IG_PASSWORD")
API_KEY = os.getenv("IG_API_KEY")
ENV_MODE = os.getenv("IG_ENV", "live").lower()

BASE_URL = "https://api.ig.com/gateway/deal" if ENV_MODE == "live" else "https://demo-api.ig.com/gateway/deal"

print("[1/4] Logging into IG...")
headers = {
    "X-IG-API-KEY": API_KEY,
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Version": "2",
}
resp = requests.post(f"{BASE_URL}/session", json={"identifier": USERNAME, "password": PASSWORD}, headers=headers, timeout=15)
resp.raise_for_status()

body = resp.json()
account_id = body.get("accountId") or body.get("accounts", [{}])[0].get("accountId")
ls_endpoint = body.get("lightstreamerEndpoint") or body.get("lightstreamer", {}).get("endpoint")
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

print(f"      Account: {account_id}")
print(f"      Endpoint: {ls_endpoint}")

received_ticks = []

def on_update(update: ItemUpdate):
    tick = {f: update.getValue(f) for f in ["BIDPRICE1", "ASKPRICE1", "TIMESTAMP"] if update.getValue(f)}
    tick["epic"] = "IX.D.DOW.IFS.IP"
    received_ticks.append(tick)
    print(f"[TICK] {tick}")

print("\n[2/4] Connecting to Lightstreamer...")
client = LightstreamerClient(ls_endpoint, None)
client.addCookies(ls_endpoint, {"CST": cst, "X-SECURITY-TOKEN": x_sec})
client.connect()
print("      Connected.")

print("\n[3/4] Subscribing to PRICE:IX.D.DOW.IFS.IP ...")
sub = Subscription(
    mode="MERGE",
    items=[f"PRICE:{account_id}:IX.D.DOW.IFS.IP"],
    fields=["BIDPRICE1", "ASKPRICE1", "HIGH", "LOW", "MID_OPEN", "TIMESTAMP", "UPDATE_TIME"],
)
sub.addListener(on_update)
client.subscribe(sub)
print("      Subscription sent.")

print("\n[4/4] Listening for 12 seconds...\n")
time.sleep(12)

client.disconnect()
print(f"\n[RESULT] Received {len(received_ticks)} ticks.")

if len(received_ticks) > 0:
    print("[PASS] Streaming works!")
    sys.exit(0)
else:
    print("[FAIL] No ticks received")
    sys.exit(1)