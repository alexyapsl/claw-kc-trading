"""
test_ig_stream_adapter.py
Test with explicit adapter set = 'PRICING'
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

print("[LOGIN]")
headers = {"X-IG-API-KEY": API_KEY, "Content-Type": "application/json", "Accept": "application/json", "Version": "2"}
resp = requests.post(f"{BASE_URL}/session", json={"identifier": USERNAME, "password": PASSWORD}, headers=headers, timeout=15)
resp.raise_for_status()

body = resp.json()
account_id = body.get("accountId") or body.get("accounts", [{}])[0].get("accountId")
ls_endpoint = body.get("lightstreamerEndpoint") or body.get("lightstreamer", {}).get("endpoint")
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

print(f"  account_id = {account_id}")
print(f"  endpoint   = {ls_endpoint}")

received = []

def on_tick(update: ItemUpdate):
    tick = {f: update.getValue(f) for f in update.getFields() if update.getValue(f)}
    print(f"[TICK] {tick}")
    received.append(tick)

print("\n[CONNECT with adapter=PRICING]")
client = LightstreamerClient(ls_endpoint, "PRICING")
client.addCookies(ls_endpoint, {"CST": cst, "X-SECURITY-TOKEN": x_sec})
client.connect()

# Give it a moment to settle
time.sleep(2)
print(f"  status: {client.getStatus()}")

print("\n[SUBSCRIBE]")
item = f"PRICE:{account_id}:CS.D.EURUSD.MINI.IP"
sub = Subscription(mode="MERGE", items=[item], fields=["BIDPRICE1", "ASKPRICE1", "TIMESTAMP", "UPDATE_TIME"])
sub.addListener(on_tick)
client.subscribe(sub)

print("[WAIT 12s]")
time.sleep(12)

client.disconnect()
print(f"\n[RESULT] {len(received)} ticks with adapter=PRICING")

if len(received) == 0:
    print("Still zero. Trying adapter='DEMO' next...")