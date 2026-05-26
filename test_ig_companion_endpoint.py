"""
test_ig_companion_endpoint.py
Uses the EXACT endpoint the IG Streaming Companion is connecting to:
wss://apd144f.marketdatasystems.com/lightstreamer

This differs from the generic "https://apd.marketdatasystems.com" returned by login.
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

BASE_URL = "https://api.ig.com/gateway/deal"

print("[1] REST Login (to get CST + X-SECURITY-TOKEN)")
headers = {"X-IG-API-KEY": API_KEY, "Content-Type": "application/json", "Accept": "application/json", "Version": "2"}
resp = requests.post(f"{BASE_URL}/session", json={"identifier": USERNAME, "password": PASSWORD}, headers=headers, timeout=15)
resp.raise_for_status()

body = resp.json()
account_id = body.get("currentAccountId") or body["accounts"][0]["accountId"]
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

ls_password = f"CST-{cst}|XST-{x_sec}"

# === KEY CHANGE: Use the exact host the companion uses ===
COMPANION_ENDPOINT = "https://apd144f.marketdatasystems.com"

print(f"""
Login OK.
Account          : {account_id}
Using Companion Endpoint : {COMPANION_ENDPOINT}
Item we will subscribe to: MARKET:CS.D.EURUSD.MINI.IP
""")

received = []

def on_tick(update: ItemUpdate):
    data = {f: update.getValue(f) for f in update.getFields() if update.getValue(f)}
    print(f"[TICK] {data}")
    received.append(data)

def on_status(*args):
    print(f"[STATUS] {args}")

print("[2] Connecting to Companion endpoint...")
client = LightstreamerClient(COMPANION_ENDPOINT, None)
client.connectionDetails.setUser(account_id)
client.connectionDetails.setPassword(ls_password)
client.addListener(on_status)
client.connect()

time.sleep(2)
print(f"    Status: {client.getStatus()}")

print("\n[3] Subscribing to MARKET:CS.D.EURUSD.MINI.IP (exact companion item)")
sub = Subscription(
    mode="MERGE",
    items=["MARKET:CS.D.EURUSD.MINI.IP"],
    fields=["BID", "OFFER", "UPDATE_TIME", "HIGH", "LOW"]
)
sub.addListener(on_tick)
client.subscribe(sub)

print("[4] Listening for 15 seconds...")
time.sleep(15)

client.disconnect()

print(f"\n{'='*50}")
print(f"RESULT: {len(received)} ticks received using Companion endpoint")
print('='*50)

if len(received) > 0:
    print("[PASS] This endpoint + item combination works!")
else:
    print("[INFO] Still zero ticks. May need adapter set or other params from companion.")