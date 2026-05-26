"""
test_ig_stream.py
Phase-1 test: validate login + obtain streaming endpoint with live credentials.
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv
import requests

ENV_PATH = Path(__file__).parent / "cred_ann_live.env"
load_dotenv(dotenv_path=ENV_PATH)

USERNAME = os.getenv("IG_USERNAME")
PASSWORD = os.getenv("IG_PASSWORD")
API_KEY = os.getenv("IG_API_KEY")
ENV_MODE = os.getenv("IG_ENV", "live").lower()

BASE_URL = "https://api.ig.com/gateway/deal" if ENV_MODE == "live" else "https://demo-api.ig.com/gateway/deal"

headers = {
    "X-IG-API-KEY": API_KEY,
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Version": "2",
}

print("[TEST] Logging into IG with live credentials...")
resp = requests.post(
    f"{BASE_URL}/session",
    json={"identifier": USERNAME, "password": PASSWORD},
    headers=headers,
    timeout=15
)
resp.raise_for_status()

body = resp.json()
account_id = body.get("accountId") or body.get("accounts", [{}])[0].get("accountId")
ls_endpoint = body.get("lightstreamerEndpoint") or body.get("lightstreamer", {}).get("endpoint")

print(f"[PASS] Login successful")
print(f"       Account ID     : {account_id}")
print(f"       Streaming URL  : {ls_endpoint}")
print(f"       CST header     : {resp.headers.get('CST', 'missing')[:20]}...")
print(f"       X-SEC-TOKEN    : {resp.headers.get('X-SECURITY-TOKEN', 'missing')[:20]}...")

if account_id and ls_endpoint:
    print("\n[SUCCESS] Credentials and streaming endpoint are valid.")
    sys.exit(0)
else:
    print("\n[FAIL] Could not extract streaming details.")
    sys.exit(1)