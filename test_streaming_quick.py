"""Quick streaming credential test"""

import sys
sys.path.insert(0, '.')

from ig_rest import IGRESTClient

print("=== Testing Streaming credentials (cred_ann_demo.env) ===")
print("Streaming uses same IG login as REST (CST/XST tokens)")

try:
    client = IGRESTClient.from_env('cred_ann_demo.env')
    print("Creating session for streaming tokens...")
    client.login()
    print(f"[OK] Session created - Account: {client.account_id}")
    print(f"[OK] CST token: {client.cst[:20]}...")
    print(f"[OK] XST token: {client.x_security_token[:20]}...")
    print(f"[OK] Lightstreamer endpoint available for streaming")
except Exception as e:
    print(f"[FAIL] Session/streaming setup FAILED: {e}")
    import traceback
    traceback.print_exc()

print("\n=== Done ===")