"""
test_ig_adapter_sweep.py
Try several common adapter set names to find one that keeps the connection alive.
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

headers = {"X-IG-API-KEY": API_KEY, "Content-Type": "application/json", "Accept": "application/json", "Version": "2"}
resp = requests.post(f"{BASE_URL}/session", json={"identifier": USERNAME, "password": PASSWORD}, headers=headers, timeout=15)
resp.raise_for_status()

body = resp.json()
account_id = body.get("accountId") or body.get("accounts", [{}])[0].get("accountId")
ls_endpoint = body.get("lightstreamerEndpoint") or body.get("lightstreamer", {}).get("endpoint")
cst = resp.headers["CST"]
x_sec = resp.headers["X-SECURITY-TOKEN"]

print(f"Account: {account_id}")
print(f"Endpoint: {ls_endpoint}")

ADAPTERS_TO_TRY = [None, "DEMO", "STREAMING", "PRICING", "TRADE", "MIXED", "DEFAULT"]

for adapter in ADAPTERS_TO_TRY:
    received = []
    print(f"\n=== Trying adapter_set = {adapter} ===")

    def on_tick(update: ItemUpdate):
        received.append(True)
        print(f"  [TICK] { {f: update.getValue(f) for f in ['BIDPRICE1','ASKPRICE1'] if update.getValue(f)} }")

    client = LightstreamerClient(ls_endpoint, adapter)
    client.addCookies(ls_endpoint, {"CST": cst, "X-SECURITY-TOKEN": x_sec})

    try:
        client.connect()
        time.sleep(1.5)
        status = client.getStatus()
        print(f"  Status after connect: {status}")

        if "CONNECTED" in status:
            item = f"PRICE:{account_id}:CS.D.EURUSD.MINI.IP"
            sub = Subscription(mode="MERGE", items=[item], fields=["BIDPRICE1", "ASKPRICE1", "TIMESTAMP"])
            sub.addListener(on_tick)
            client.subscribe(sub)
            print(f"  Subscribed. Waiting 6s...")
            time.sleep(6)
        else:
            print("  Not connected, skipping subscription.")

    except Exception as e:
        print(f"  Exception: {e}")

    finally:
        try:
            client.disconnect()
        except:
            pass

    print(f"  Ticks received with this adapter: {len(received)}")
    if len(received) > 0:
        print("  *** SUCCESS ***")
        break

print("\n[Sweep complete]")