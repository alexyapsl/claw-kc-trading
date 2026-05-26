"""
test_ig_companion_match.py
Goal: Reproduce exactly what the IG Streaming Companion does.

We know the companion works for you.
This script prints the exact parameters so you can compare side-by-side.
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

print("=" * 60)
print("IG STREAMING DIAGNOSTIC - Companion Match Mode")
print("=" * 60)

print("\n[1] REST Login (live)")
headers = {"X-IG-API-KEY": API_KEY, "Content-Type": "application/json", "Accept": "application/json", "Version": "2"}
resp = requests.post(f"{BASE_URL}/session", json={"identifier": USERNAME, "password": PASSWORD}, headers=headers, timeout=15)
resp.raise_for_status()

body = resp.json()
account_id = body.get("currentAccountId") or body["accounts"][0]["accountId"]
ls_endpoint = body["lightstreamerEndpoint"]
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

ls_password = f"CST-{cst}|XST-{x_sec}"

print(f"""
Login parameters:
  accountId           : {account_id}
  lightstreamerEndpoint: {ls_endpoint}
  CST                 : {cst[:12]}...
  X-SECURITY-TOKEN    : {x_sec[:12]}...
  LS Password (full)  : CST-***|XST-***
""")

received = []
errors = []

def on_tick(update: ItemUpdate):
    data = {f: update.getValue(f) for f in update.getFields() if update.getValue(f)}
    print(f"[TICK RECEIVED] {data}")
    received.append(data)

def on_sub_status(event):
    print(f"[SUB STATUS] {event}")

def on_client_status(*args):
    print(f"[CLIENT STATUS] {args}")

print("\n[2] Lightstreamer Connection")
client = LightstreamerClient(ls_endpoint, None)
client.connectionDetails.setUser(account_id)
client.connectionDetails.setPassword(ls_password)
client.addListener(on_client_status)
client.connect()

time.sleep(2)
print(f"    Current status: {client.getStatus()}")

# Try the exact item names that usually work in the companion
items_to_try = [
    f"PRICE:{account_id}:CS.D.EURUSD.MINI.IP",
    "MARKET:CS.D.EURUSD.MINI.IP",
    f"PRICE:{account_id}:CS.D.GBPUSD.MINI.IP",
    "MARKET:CS.D.GBPUSD.MINI.IP",
]

for item in items_to_try:
    print(f"\n[3] Trying subscription: {item}")
    received.clear()

    sub = Subscription(
        mode="MERGE",
        items=[item],
        fields=["BID", "OFFER", "BIDPRICE1", "ASKPRICE1", "UPDATE_TIME", "TIMESTAMP"]
    )
    sub.addListener(on_tick)
    sub.addListener(on_sub_status)

    try:
        client.subscribe(sub)
        print("    Subscription request sent. Waiting 8 seconds...")
        time.sleep(8)
    except Exception as e:
        print(f"    Exception during subscribe: {e}")
        errors.append(str(e))

    if received:
        print(f"    *** SUCCESS with {item} ***")
        break
    else:
        print(f"    No ticks for {item}")

client.disconnect()

print("\n" + "=" * 60)
print(f"FINAL RESULT: {len(received)} ticks received across all attempts")
print("=" * 60)

if len(received) == 0:
    print("""
Next steps for you:
1. In the IG Streaming Companion, what exact "Item" string do you subscribe to?
   (e.g. MARKET:CS.D.EURUSD.MINI.IP or PRICE:HUFQF:CS.D.EURUSD.MINI.IP)

2. What "Adapter Set" or "Data Adapter" is the companion using?

Please reply with those two values and I'll match them exactly.
""")