# Keltner Channel (KC) Trading Strategy — Dow Futures (IX.D.DOW.IFS.IP)

**Version:** 2026-05-26  
**Account:** Demo (`cred_ann_demo.env`)  
**Bar Construction:** REST per-second polling (3s interval) → 3-minute bars

## 1. Keltner Channel Calculation

- **KC Mid** = EMA(close, 13)
- **KC Upper** = KC Mid + (ATR × 1.5)
- **KC Lower** = KC Mid − (ATR × 1.5)

Multiplier (X) default = **1.5**

## 2. Signal Rules (evaluated on bar close)

**Short Signal**
- Bar open > KC Upper
- Bar close < KC Upper

**Long Signal**
- Bar open < KC Lower
- Bar close > KC Lower

## 3. Entry

- **Short Entry Price** = Low of signal bar − 3 points
- **Long Entry Price** = High of signal bar + 3 points

(Z offset default = **3**)

## 4. Stop Loss (Initial)

- **Short SL** = High of signal bar + 3 points
- **Long SL** = Low of signal bar − 3 points

## 5. Stop Loss Ratchet (Trail)

1. Move SL to **entry price** once price moves in favor:
   - Short: bar low > entry price
   - Long: bar high > entry price

2. Move SL to **KC Mid** once price closes beyond mid:
   - Short: bar close < KC Mid
   - Long: bar close > KC Mid

## 6. Target (Profit Taking)

- **Short Target** = Latest KC Lower
- **Long Target** = Latest KC Upper

Target is **recalculated after every bar close** using the latest KC values.

## 7. Order Management

- Working orders are **cancelled** if not filled within **3 full bars** after the signal bar.
- Only **one position** open at any time (no pyramiding).
- All orders use **demo account** (`cred_ann_demo.env`).

## 8. Data Source

- **Primary (current):** REST `/markets/{epic}` polled every 3 seconds (rate-limit safe)
- **Future (parked):** Lightstreamer streaming (currently returns 0 ticks outside active sessions)

---

**Implementation Status:** Order placement + management logic in development (May 2026).