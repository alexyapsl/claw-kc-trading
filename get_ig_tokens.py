# -*- coding: utf-8 -*-
"""
Utility to obtain IG authentication tokens (CST and X‑Security‑Token) from
username, password and API key stored in an .env file.
The script writes an ``ig_auth.json`` file that the live runner expects.
"""

import os
import json
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv  # pip install python-dotenv

# -------------------------------------------------
# Load credentials from the .env file – you can edit the path
# -------------------------------------------------
ENV_PATH = Path("trading/cred_ann_demo.env")  # default demo env file
if not ENV_PATH.is_file():
    sys.stderr.write(f"❌ Env file not found: {ENV_PATH}\n")
    sys.exit(1)

load_dotenv(dotenv_path=ENV_PATH)

USERNAME = os.getenv("IG_USERNAME")
PASSWORD = os.getenv("IG_PASSWORD")
API_KEY = os.getenv("IG_API_KEY")
ENV_MODE = os.getenv("IG_ENV", "demo").lower()

if not all([USERNAME, PASSWORD, API_KEY]):
    sys.stderr.write("❌ Missing one of IG_USERNAME, IG_PASSWORD, IG_API_KEY in env file\n")
    sys.exit(1)

# -------------------------------------------------
# Determine IG base URL (demo vs live)
# -------------------------------------------------
BASE_URL = (
    "https://demo-api.ig.com/gateway/deal"
    if ENV_MODE == "demo"
    else "https://api.ig.com/gateway/deal"
)
SESSION_URL = f"{BASE_URL}/session"

# -------------------------------------------------
# Perform login request
# -------------------------------------------------
headers = {
    "X-IG-API-KEY": API_KEY,
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Version": "2",
}
payload = {"identifier": USERNAME, "password": PASSWORD}

try:
    resp = requests.post(SESSION_URL, json=payload, headers=headers, timeout=15)
    resp.raise_for_status()
except Exception as exc:
    sys.stderr.write(f"❌ IG login failed: {exc}\n")
    sys.exit(1)

# -------------------------------------------------
# Extract needed fields
# -------------------------------------------------
CST = resp.headers.get("CST")
X_SEC = resp.headers.get("X-SECURITY-TOKEN")
body = resp.json()
account_id = body.get("accountId")
lightstreamer_endpoint = body.get("lightstreamerEndpoint")

if not all([CST, X_SEC, account_id, lightstreamer_endpoint]):
    sys.stderr.write("❌ Failed to obtain all required auth fields from IG response\n")
    sys.exit(1)

auth_data = {
    "cst": CST,
    "x-security-token": X_SEC,
    "accountId": account_id,
    "lightstreamerEndpoint": lightstreamer_endpoint,
}

# Write to ig_auth.json in the workspace root
OUT_PATH = Path("ig_auth.json")
OUT_PATH.write_text(json.dumps(auth_data, indent=2))
print(f"✅ Auth file written to {OUT_PATH.resolve()}")
