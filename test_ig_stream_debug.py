"""
test_ig_stream_debug.py
Debug version - tries multiple epics and prints all incoming data.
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

print("[LOGIN] ...")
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

all_data = []

def debug_handler(update: ItemUpdate):
    raw = {k: update.getValue(k) for k in update.getFields() if update.getValue(k)}
    print(f"[RAW] {raw}")
    all_data.append(raw)

client = LightstreamerClient(ls_endpoint, None)
client.addCookies(ls_endpoint, {"CST": cst, "X-SECURITY-TOKEN": x_sec})
client.connect()
print("Connected.")

# Try a few common Wall Street / DOW epics
epics_to_try = [
    "IX.D.DOW.IFS.IP",
    "IX.D.DOW.DAILY.IP",
    "IX.D.DOW.CFD.IP",
    "IX.D.DOW.MONTH.IP",
]

for epic in epics_to_try:
    item = f"PRICE:{account_id}:{epic}"
    print(f"\nTrying subscription: {item}")
    sub = Subscription(mode="MERGE", items=[item], fields=["BIDPRICE1", "ASKPRICE1", "TIMESTAMP", "UPDATE_TIME"])
    sub.addListener(debug_handler)
    client.subscribe(sub)
    time.sleep(4)

print(f"\n\n[SUMMARY] Total updates received across all epics: {len(all_data)}")
client.disconnect()