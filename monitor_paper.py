"""
Quick monitor for the running paper trader (Step 1)
Shows current forming bar + any KC signals
"""

import sys
sys.path.insert(0, '..')

import json
from datetime import datetime
from bar_reconstructor import StreamingBarReconstructor

# We can't easily read the running reconstructor state,
# so we monitor via files + give instructions

print("=" * 60)
print("PAPER TRADER MONITOR (IX.D.DOW.IFS.IP)")
print("Time:", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
print("=" * 60)

# Check signals
try:
    with open("paper_signals.json") as f:
        signals = json.load(f)
    print("\n[KC CROSSES DETECTED]: %d" % len(signals))
    for s in signals[-5:]:   # show last 5
        print("  %s | %s | price=%.2f" % (
            s["time"][11:19], s["direction"].upper(), s["price"]))
except FileNotFoundError:
    print("\n[KC CROSSES]: None yet (paper_signals.json not created)")

print("\n[HOW TO MONITOR]")
print("  - Signals file : Get-Content paper_signals.json")
print("  - Kill trader  : Stop-Process -Id <pid>")
print("  - View log     : The background process prints to console only")
print("=" * 60)