"""
test_ig_rest.py
Quick test of the IG REST client using your live credentials.
"""

from ig_rest import IGRESTClient

# Change this if you want to use a different credential file
ENV_FILE = "trading/cred_ann_live.env"

print(f"[TEST] Loading credentials from {ENV_FILE}")
client = IGRESTClient.from_env(ENV_FILE)

print("[TEST] Logging in...")
client.login()
print(f"[OK] Logged in. Account: {client.account_id}")

print("\n[TEST] Fetching last 50 3-minute bars for EUR/USD...")
bars = client.get_prices("CS.D.EURUSD.MINI.IP", resolution="MINUTE_3", num_points=50)

print(f"[OK] Received {len(bars)} bars")
if bars:
    print("First bar:", bars[0])
    print("Last bar :", bars[-1])

print("\n[TEST] Fetching last 20 1-minute bars for Wall Street 30...")
bars2 = client.get_prices("IX.D.DOW.IFS.IP", resolution="MINUTE", num_points=20)
print(f"[OK] Received {len(bars2)} bars")
if bars2:
    print("First:", bars2[0])
    print("Last :", bars2[-1])

client.logout()
print("\n[SUCCESS] REST client works with live credentials.")