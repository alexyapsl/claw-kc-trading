"""
test_ig_forex_stream.py
Test IG streaming on a 24h market (forex) to bypass weekend closure.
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

print("[1] Logging into IG live...")
headers = {"X-IG-API-KEY": API_KEY, "Content-Type": "application/json", "Accept": "application/json", "Version": "2"}
resp = requests.post(f"{BASE_URL}/session", json={"identifier": USERNAME, "password": PASSWORD}, headers=headers, timeout=15)
resp.raise_for_status()

body = resp.json()
account_id = body.get("accountId") or body.get("accounts", [{}])[0].get("accountId")
ls_endpoint = body.get("lightstreamerEndpoint") or body.get("lightstreamer", {}).get("endpoint")
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

print(f"    Account: {account_id}")
print(f"    Endpoint: {ls_endpoint}")

received = []

def on_tick(update: ItemUpdate):
    tick = {f: update.getValue(f) for f in ["BIDPRICE1", "ASKPRICE1", "TIMESTAMP"] if update.getValue(f)}
    tick["epic"] = "CS.D.EURUSD.MINI.IP"
    received.append(tick)
    print(f"[TICK] {tick}")

print("\n[2] Connecting to Lightstreamer...")
client = LightstreamerClient(ls_endpoint, None)
client.addCookies(ls_endpoint, {"CST": cst, "X-SECURITY-TOKEN": x_sec})
client.connect()
print("    Connected.")

print("\n[3] Subscribing to EUR/USD (24h market)...")
item = f"PRICE:{account_id}:CS.D.EURUSD.MINI.IP"
sub = Subscription(mode="MERGE", items=[item], fields=["BIDPRICE1", "ASKPRICE1", "HIGH", "LOW", "TIMESTAMP", "UPDATE_TIME"])
sub.addListener(on_tick)
client.subscribe(sub)
print(f"    Subscribed to {item}")

print("\n[4] Listening for 15 seconds...\n")
time.sleep(15)

client.disconnect()
print(f"\n[RESULT] Received {len(received)} ticks from forex stream.")

if len(received) > 0:
    print("[PASS] Forex streaming works!")
    sys.exit(0)
else:
    print("[FAIL] Still no ticks even on forex")
    sys.exit(1)