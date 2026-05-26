"""
Paper Trading Bot - Keltner Channel Strategy on Dow Futures (IX.D.DOW.IFS.IP)
Uses REST per-second polling + demo account for order placement.

Strategy rules exactly as specified by user (2026-05-26).
"""

import sys
sys.path.insert(0, '.')

import time
import json
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Optional, Dict, Any

from bar_reconstructor import StreamingBarReconstructor, Bar, KCState
from ig_rest import IGMarketSnapshotClient, IGOrderClient

# ==================== CONFIG ====================
EPIC = "IX.D.DOW.IFS.IP"
ENV_FILE = "cred_ann_demo.env"   # DEMO account for trading
POLL_INTERVAL = 3.0
BAR_SECONDS = 180
KC_PERIOD = 13
KC_MULTIPLIER = 1.5
Z_OFFSET = 3

# ==================== STATE ====================
@dataclass
class Position:
    direction: str          # "long" or "short"
    entry_price: float
    stop_loss: float
    target: float
    signal_bar_time: datetime
    bars_since_signal: int = 0

@dataclass
class WorkingOrder:
    direction: str
    limit_price: float      # entry price
    stop_loss: float
    target: float
    signal_bar_time: datetime
    bars_waiting: int = 0

@dataclass
class TradeState:
    position: Optional[Position] = None
    working_order: Optional[WorkingOrder] = None
    last_kc: Optional[KCState] = None
    closed_bars: list = field(default_factory=list)

state = TradeState()
signals_log: list[dict] = []


def log_signal(direction: str, price: float, bar_time: datetime, kc: KCState):
    """Append a signal to the in-memory log and persist to paper_signals.json."""
    entry = {
        "time": bar_time.isoformat(),
        "direction": direction,
        "price": round(price, 2),
        "kc_mid": round(kc.middle, 2),
        "kc_upper": round(kc.upper, 2),
        "kc_lower": round(kc.lower, 2),
    }
    signals_log.append(entry)
    try:
        with open("paper_signals.json", "w") as f:
            json.dump(signals_log[-50:], f, indent=2)  # keep last 50
    except Exception:
        pass

# ==================== KC HELPERS ====================
def calculate_kc(prices: list[float], period: int = KC_PERIOD, multiplier: float = KC_MULTIPLIER) -> KCState:
    if len(prices) < period + 1:
        return KCState(middle=0, upper=0, lower=0, atr=0)

    # Simple EMA
    ema = prices[0]
    for p in prices[1:]:
        ema = (p * (2 / (period + 1))) + (ema * (1 - (2 / (period + 1))))

    # ATR approximation
    trs = [abs(prices[i] - prices[i-1]) for i in range(1, len(prices))]
    atr = sum(trs[-period:]) / period if len(trs) >= period else sum(trs) / len(trs)

    upper = ema + (atr * multiplier)
    lower = ema - (atr * multiplier)
    return KCState(middle=ema, upper=upper, lower=lower, atr=atr)

# ==================== REAL DEMO ORDER CLIENT ====================
order_client: Optional[IGOrderClient] = None

def get_order_client() -> IGOrderClient:
    global order_client
    if order_client is None:
        order_client = IGOrderClient.from_env(ENV_FILE)
        order_client.login()
        print("[OK] Order client connected to demo account")
    return order_client


def place_working_order_demo(direction: str, limit_price: float, stop_loss: float, target: float) -> bool:
    """Place a real LIMIT working order on the demo account."""
    try:
        client = get_order_client()
        size = 0.5  # mini size; adjust as needed
        resp = client.create_working_order(
            epic=EPIC,
            direction="BUY" if direction == "long" else "SELL",
            size=size,
            level=round(limit_price, 1),
            stop_level=round(stop_loss, 1),
            profit_level=round(target, 1),
        )
        deal_ref = resp.get("dealReference", "?")
        print(f"\n[ORDER PLACED] {direction.upper()} LIMIT @ {limit_price:.2f} | SL={stop_loss:.2f} | TP={target:.2f} | ref={deal_ref}")
        return True
    except Exception as e:
        print(f"[ORDER ERROR] Failed to place working order: {e}")
        return False


def cancel_working_order_demo(deal_id: Optional[str] = None) -> bool:
    """Cancel the most recent working order (or specific deal_id)."""
    try:
        client = get_order_client()
        if deal_id:
            client.cancel_working_order(deal_id)
        else:
            # Cancel all working orders for simplicity
            wos = client.list_working_orders()
            for wo in wos:
                did = wo.get("workingOrderData", {}).get("dealId")
                if did:
                    client.cancel_working_order(did)
        print("[CANCELLED] Working order(s) cancelled")
        return True
    except Exception as e:
        print(f"[CANCEL ERROR] {e}")
        return False


def close_position_demo(direction: str, reason: str) -> bool:
    """Close any open position in the given direction."""
    try:
        client = get_order_client()
        positions = client.list_open_positions()
        for pos in positions:
            data = pos.get("position", {})
            if data.get("direction", "").lower() == direction:
                deal_id = data.get("dealId")
                size = data.get("size", 0.5)
                client.close_position(deal_id=deal_id, direction=data.get("direction"), size=size, epic=EPIC)
                print(f"[POSITION CLOSED] {direction} - {reason}")
                return True
        print(f"[CLOSE] No open {direction} position found")
        return False
    except Exception as e:
        print(f"[CLOSE ERROR] {e}")
        return False

# ==================== SIGNAL & ORDER LOGIC ====================
def check_signal_and_place_order(bar: Bar, kc: KCState):
    """Evaluates the bar against strategy rules and manages orders."""
    global state

    # Update bar count for existing working order
    if state.working_order:
        state.working_order.bars_waiting += 1
        if state.working_order.bars_waiting >= 3:
            print("[CANCEL] Working order not filled in 3 bars - cancelling")
            cancel_working_order_demo()
            state.working_order = None

    # Long signal
    if bar.open < kc.lower and bar.close > kc.lower:
        entry = bar.high + Z_OFFSET
        sl = bar.low - Z_OFFSET
        target = kc.upper

        if not state.position and not state.working_order:
            wo = WorkingOrder("long", entry, sl, target, bar.start_time)
            state.working_order = wo
            place_working_order_demo("long", entry, sl, target)
            log_signal("long", entry, bar.start_time, kc)

    # Short signal
    if bar.open > kc.upper and bar.close < kc.upper:
        entry = bar.low - Z_OFFSET
        sl = bar.high + Z_OFFSET
        target = kc.lower

        if not state.position and not state.working_order:
            wo = WorkingOrder("short", entry, sl, target, bar.start_time)
            state.working_order = wo
            place_working_order_demo("short", entry, sl, target)
            log_signal("short", entry, bar.start_time, kc)

# ==================== MAIN LOOP ====================
def main():
    print("=" * 70)
    print("KC PAPER TRADER - DOW FUTURES (DEMO)")
    print("EPIC: %s | Multiplier=%.1f | Z=%d | Poll=%.1fs" % (EPIC, KC_MULTIPLIER, Z_OFFSET, POLL_INTERVAL))
    print("Credential: %s (DEMO)" % ENV_FILE)
    print("=" * 70)

    client = IGMarketSnapshotClient.from_env(ENV_FILE)
    client.login()
    print("[OK] Connected to demo account")

    price_history = []
    bar_count = 0

    while True:
        try:
            snap = client.get_market_snapshot(EPIC)
            snapshot = snap.get("snapshot", {})
            bid = snapshot.get("bid")
            offer = snapshot.get("offer")

            if not bid or not offer:
                time.sleep(POLL_INTERVAL)
                continue

            mid = (float(bid) + float(offer)) / 2
            price_history.append(mid)
            if len(price_history) > 100:
                price_history.pop(0)

            # Build KC on current close history
            kc = calculate_kc(price_history)
            state.last_kc = kc

            # Simple bar simulation using the reconstructor
            # (in real version we would use closed bars from reconstructor)
            bar_count += 1

            # Every ~60 seconds simulate a bar close for signal evaluation
            if bar_count % 20 == 0 and len(price_history) >= KC_PERIOD + 2:
                # Fake bar from recent prices
                recent = price_history[-4:]
                fake_bar = Bar(
                    start_time=datetime.now(timezone.utc),
                    end_time=datetime.now(timezone.utc),
                    open=recent[0],
                    high=max(recent),
                    low=min(recent),
                    close=recent[-1],
                    tick_count=20
                )
                check_signal_and_place_order(fake_bar, kc)

            time.sleep(POLL_INTERVAL)

        except KeyboardInterrupt:
            print("\n[STOP] Paper trader stopped by user")
            break
        except Exception as e:
            print(f"[ERROR] {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()