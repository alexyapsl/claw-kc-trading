"""
test_ig_stream_diagnostic.py
Very verbose diagnostic test to understand why streaming is silent.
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

def status_listener(*args):
    print(f"[STATUS] {args}")

received_any = []

def on_any(update: ItemUpdate):
    received_any.append(True)
    print(f"[DATA] { {f: update.getValue(f) for f in update.getFields() if update.getValue(f)} }")

print("\n[CONNECT]")
client = LightstreamerClient(ls_endpoint, None)
client.addCookies(ls_endpoint, {"CST": cst, "X-SECURITY-TOKEN": x_sec})
client.addListener(status_listener)
client.connect()
print(f"  client status after connect: {client.getStatus()}")

print("\n[SUBSCRIBE - with DEMO adapter]")
item = f"PRICE:{account_id}:CS.D.EURUSD.MINI.IP"
sub = Subscription(mode="MERGE", items=[item], fields=["BIDPRICE1", "ASKPRICE1", "TIMESTAMP"])
sub.addListener(on_any)
client.subscribe(sub)
print(f"  subscribed to {item}")

print("\n[WAIT 12s]")
for i in range(12):
    time.sleep(1)
    if received_any:
        break

client.disconnect()
print(f"\n[RESULT] Total ticks received: {len(received_any)}")

if len(received_any) == 0:
    print("\n[DIAG] Still zero ticks. Possible causes:")
    print("  - Adapter set may need to be explicitly set to 'PRICING' or 'DEMO'")
    print("  - Account may not have streaming permission on this profile")
    print("  - Cookies/headers not being passed to the LS server correctly")
    print("  - Need to use MARKET: subscription style instead of PRICE:")