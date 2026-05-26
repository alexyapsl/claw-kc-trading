"""
test_ig_final.py
Closest possible reproduction of the proven working pattern from trading-ig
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
account_id = body.get("currentAccountId") or body["accounts"][0]["accountId"]
ls_endpoint = body["lightstreamerEndpoint"]
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

ls_password = f"CST-{cst}|XST-{x_sec}"

received = []

def on_tick(update: ItemUpdate):
    print(f"[TICK] { {k: update.getValue(k) for k in update.getFields() if update.getValue(k)} }")
    received.append(True)

def on_status(*args):
    print(f"[STATUS] {args}")

print("\n[CONNECT]")
client = LightstreamerClient(ls_endpoint, None)
client.connectionDetails.setUser(account_id)
client.connectionDetails.setPassword(ls_password)
client.addListener(on_status)
client.connect()

print(f"Status: {client.getStatus()}")

print("\n[SUBSCRIBE - MARKET style]")
sub = Subscription(mode="MERGE", items=["MARKET:CS.D.EURUSD.MINI.IP"], fields=["BID", "OFFER", "UPDATE_TIME"])
sub.addListener(on_tick)
client.subscribe(sub)

print("[LISTEN 12s]")
time.sleep(12)

client.disconnect()
print(f"\n[RESULT] Ticks: {len(received)}")