# IG Demo Execution Approach for KC Strategy

## Short answer

Yes, we can move from paper-only simulation into **real demo-order simulation** through IG.

But the best approach is **not** to keep polling historical bars and then bolt order placement on top.

The cleaner architecture is:

1. **stream live prices from IG**
2. **build 3-minute bars locally**
3. **run the KC strategy on each completed bar**
4. **use IG REST order endpoints for actual demo orders / order management**
5. **keep a local execution ledger and dashboard**

## Why this is better

### Historical polling is fine for backtesting and lightweight paper mode

But for a trading-style runner it has drawbacks:
- burns historical-data allowance
- adds unnecessary latency
- depends on backfill availability
- is not the cleanest foundation for live trading later

### Streaming + local bars is closer to the real future system

That gives us:
- one live market feed
- deterministic local 3-minute bar completion
- fewer REST calls
- better timing around signal bar close, order creation, stop movement, and exits

## Best practical broker integration choice

## Recommendation

Use a **thin local broker adapter** in our codebase, and keep the strategy engine independent from the broker implementation.

That means:
- the strategy should talk to a generic interface like `BrokerAdapter`
- the IG-specific code should live behind `IGBrokerAdapter`

This keeps us flexible and makes live transition cleaner.

### Wrapper vs direct REST

#### For fast prototype

Using the Python wrapper **`trading-ig`** is reasonable.

Why:
- it already wraps common IG REST operations
- it supports REST and streaming paths
- it reduces boilerplate while we prove the execution flow

#### For long-term design

Do **not** let the strategy depend directly on `trading-ig` calls all over the code.

Instead:
- define our own broker methods
- optionally implement them using `trading-ig` underneath at first
- later swap to direct REST if needed without rewriting strategy logic

So the best answer is:
- **use `trading-ig` as an implementation detail, not as the architecture itself**

## Strategy-specific execution design

The validated strategy is:
- KC multiplier = `1.5`
- entry offset = `3.0`
- one position at a time
- pending entry expires after 3 bars
- stop starts at signal high/low +/- offset
- target is the **live KC middle line**, so it changes every bar
- breakeven stop is armed after the required favorable bar condition

### Important implication

This means we should **not** model the strategy as a simple fixed take-profit / fixed stop order template.

Because:
- the **entry** is a stop-trigger style condition after the signal bar
- the **target is dynamic**
- the **stop may move to breakeven**
- the pending entry must **expire after 3 bars**

So the execution engine should keep local state and actively manage the order / position.

## Best order handling model

### Entry

After a valid signal bar closes:
- place an **IG working order** at the strategy entry price
- attach the initial protective stop logic
- record local metadata:
  - signal bar time
  - expiry bar count
  - intended side
  - entry price
  - stop price
  - strategy id / config id

### Pending order expiry

If not triggered within 3 completed bars:
- cancel the IG working order
- mark it as expired in the local ledger

### After fill

Once the working order fills and becomes an open demo position:
- track the opened deal id / position id
- maintain the stop locally according to strategy rules
- update stop to breakeven when conditions are met
- manage exit using strategy logic on completed bars

### Exit

Because the KC middle target updates every bar, the cleanest approach is:
- use the broker stop for protection
- use the local engine to decide when to close the position via REST

In other words:
- **hard risk protection stays at broker**
- **dynamic target / breakeven logic stays local**

That is the closest match to the backtest rules.

## Recommended system components

### 1. Market data service

Input:
- IG streaming price feed

Responsibilities:
- subscribe to the Wall Street epic
- aggregate ticks / quotes into 3-minute OHLC bars
- emit “bar closed” events

### 2. Strategy engine

Responsibilities:
- compute KC values on the live bar stream
- detect long / short signal bars
- create pending-entry intents
- update stop / target decisions for open positions

### 3. Execution engine

Responsibilities:
- place working orders on IG demo
- cancel stale pending orders
- detect fills
- close open positions when exit condition is met
- modify stops when breakeven rule triggers

### 4. Reconciliation layer

Responsibilities:
- query IG open positions / working orders periodically
- make sure local state and broker state match
- recover safely after restart

### 5. Ledger / audit trail

Store locally:
- signals detected
- order requests
- confirmed working orders
- fills
- stop changes
- exits
- P/L
- errors / rejected orders

### 6. Dashboard

Use the dashboard we already started for:
- current config
- current pending order / open trade
- cumulative stats
- last-hour stats
- recent 30-bar chart
- broker confirmation state

## What to build first

### Phase 1

- keep the current strategy logic
- add a broker adapter interface
- implement **demo-only execution mode**
- use IG working orders for entries
- use local logic for dynamic exits
- store all broker actions in a local ledger

### Phase 2

- switch market data from historical polling to streaming
- build local bar aggregator
- wire dashboard to broker state + strategy state together

### Phase 3

- restart / recovery logic
- reconciliation checks
- safety limits
- eventually allow live-mode cutover behind one explicit flag

## Safety controls that should be mandatory

Before any real demo-order runner:
- demo only by default
- explicit `--enable-demo-execution` flag
- max one open position
- max order size cap
- session filter enforced locally
- kill switch / stop button
- startup reconciliation before placing new orders
- no order placement if local state and broker state disagree

## Recommendation for this project

The best approach for us is:

1. **do not directly wire strategy logic straight into raw IG REST calls everywhere**
2. create a small **IG broker adapter** layer
3. initially use **`trading-ig`** under that adapter for speed
4. use **streaming prices + local bar building** as the target architecture
5. use **IG working orders for entries** and **local exit management** for the dynamic KC-middle target

## Practical conclusion

If the goal is “simulate how I would want to use the code in future”, the best next step is:

- build a **demo execution engine**, not just a paper runner
- architect it like a future live system
- keep the dynamic strategy decisions local
- keep broker interaction isolated behind one adapter
