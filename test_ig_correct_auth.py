"""
test_ig_correct_auth.py
Uses the proven IG Lightstreamer authentication pattern:
ls_password = "CST-xxx|XST-yyy"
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

print("[1] REST Login...")
headers = {"X-IG-API-KEY": API_KEY, "Content-Type": "application/json", "Accept": "application/json", "Version": "2"}
resp = requests.post(f"{BASE_URL}/session", json={"identifier": USERNAME, "password": PASSWORD}, headers=headers, timeout=15)
resp.raise_for_status()

body = resp.json()
account_id = body.get("currentAccountId") or body.get("accounts", [{}])[0].get("accountId")
ls_endpoint = body.get("lightstreamerEndpoint")
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

print(f"    Account: {account_id}")
print(f"    Endpoint: {ls_endpoint}")

# This is the magic line used by trading-ig
ls_password = f"CST-{cst}|XST-{x_sec}"
print(f"    LS Password format: CST-***|XST-***")

received = []

def on_tick(update: ItemUpdate):
    tick = {f: update.getValue(f) for f in ["BIDPRICE1", "ASKPRICE1", "TIMESTAMP"] if update.getValue(f)}
    print(f"[TICK] {tick}")
    received.append(tick)

print("\n[2] Lightstreamer connect with correct auth...")
client = LightstreamerClient(ls_endpoint, None)
client.connectionDetails.setUser(account_id)
client.connectionDetails.setPassword(ls_password)
client.connect()

time.sleep(2)
print(f"    Status: {client.getStatus()}")

print("\n[3] Subscribing to EUR/USD...")
item = f"MARKET:CS.D.EURUSD.MINI.IP"
sub = Subscription(mode="MERGE", items=[item], fields=["BIDPRICE1", "ASKPRICE1", "HIGH", "LOW", "TIMESTAMP", "UPDATE_TIME"])
sub.addListener(on_tick)
client.subscribe(sub)

print("[4] Listening for 15 seconds...")
time.sleep(15)

client.disconnect()
print(f"\n[RESULT] Received {len(received)} ticks.")

if len(received) > 0:
    print("[PASS] Streaming works with correct auth method!")
    sys.exit(0)
else:
    print("[FAIL] Still no ticks")
    sys.exit(1)