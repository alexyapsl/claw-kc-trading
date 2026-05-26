"""Quick credential test for REST + streaming"""

import sys
sys.path.insert(0, '.')

from ig_rest import IGRESTClient

print("=== Testing REST credentials (cred_ann_demo.env) ===")
try:
    client = IGRESTClient.from_env('cred_ann_demo.env')
    print("REST client created, logging in...")
    client.login()
    print("[OK] REST LOGIN SUCCESS - Account: %s" % client.account_id)

    # Test fetching a bar
    print("\nTesting bar fetch (EURUSD 3min)...")
    bars = client.get_prices("CS.D.EURUSD.MINI.IP", resolution="MINUTE_3", num_points=3)
    print("[OK] Fetched %d bars" % len(bars))
    if bars:
        b = bars[-1]
        print("  Latest: O=%.5f H=%.5f L=%.5f C=%.5f" % (b['openPrice'], b['highPrice'], b['lowPrice'], b['closePrice']))
except Exception as e:
    print("[FAIL] REST FAILED: %s" % e)
    import traceback
    traceback.print_exc()

print("\n=== Done ===")