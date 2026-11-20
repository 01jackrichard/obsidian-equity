# Matrix Market - Trading Execution Lifecycle Flow

This document traces the complete end-to-end lifecycle of an automated trade from strategy creation on the web dashboard to local order execution with Zerodha Kite Connect.

---

## 1. High-Level Flowchart

```mermaid
flowchart TD
    A["User configures Strategy on Dashboard"] --> B["Click 'Launch LIVE Auto-Trade'"]
    B --> C["API validates parameters & creates TradingSession (SCHEDULED)"]
    C --> D["Database commits Session record"]
    D --> E["Local Execution Agent polls DB during active 30s Lease"]
    E --> F{"Session State == SCHEDULED & clock >= start_at?"}
    F -- Yes --> G["Evaluate Entry Condition (LTP >= threshold / Rule)"]
    F -- No --> E
    G --> H{"Entry Condition Met?"}
    H -- Yes --> I["Acquire Postgres Advisory Lock (72193624)"]
    H -- No --> E
    I --> J{"Mode == 'live' & Policy Checks Pass?"}
    J -- Live --> K["Submit Market BUY/SELL to Zerodha (/orders/regular)"]
    J -- Paper --> L["Record Synthetic Execution Fill"]
    K --> M["Verify Filled Qty & Avg Execution Price from Orderbook"]
    L --> N["Transition State to ACTIVE / POSITION_OPEN"]
    M --> N
    N --> O["Deploy Safety GTT Trigger (Equity / F&O only)"]
    O --> P["Continuous Tick Evaluation Loop (1.0s / WebSocket)"]
    P --> Q{"Profit Target Reached OR Stop-Loss Hit?"}
    Q -- No --> P
    Q -- Yes --> R["Cancel Safety GTT Trigger on Zerodha"]
    R --> S["Submit Exit Order to Zerodha (/orders/regular)"]
    S --> T["Verify Fill & Calculate Realized Net P&L"]
    T --> U["Transition State to COMPLETED / PROFIT or LOSS"]
    U --> V["Update Web Dashboard via Live Polling"]
```

---

## 2. Phase-by-Phase Trace

### Phase 1: Strategy Formulation & Launch (Web Dashboard)
1. **User Action:** The trader visits `https://YOUR-APP.up.railway.app/dashboard/trade`, selects an instrument (e.g. NIFTY Options, Reliance Equity, or USDINR Currency), and specifies:
   - Order Side (`BUY` or `SELL`)
   - Product Type (`MIS` Intraday or `NRML` Overnight)
   - Entry Condition (Price crossover, moving average, or immediate)
   - Target Profit (e.g. +₹1,500)
   - Maximum Stop-Loss (e.g. -₹800)
   - Auto-exit time (e.g. 15:15 IST)
2. **API Request:** Frontend issues `POST /api/strategies/{id}/sessions`.
3. **Database Write:** FastAPI backend validates parameters, checks risk rules, and persists a `TradingSession` record in state `SCHEDULED`.

### Phase 2: Lease Fencing & Local Execution Loop
1. The **Local Execution Agent** on Windows wakes up every 1.0 second.
2. It verifies its **30-Second Execution Lease** with the Cloud API (`POST /api/agent/lease/acquire`). If active, it holds leadership.
3. It opens a database transaction and requests the PostgreSQL advisory transaction lock:
   ```sql
   SELECT pg_try_advisory_xact_lock(72193624);
   ```
4. It loads all non-terminal trading sessions with `SELECT ... FOR UPDATE`.

### Phase 3: Entry Condition Evaluation
1. The engine checks current time vs `start_at` and `stop_entry_at`.
2. It fetches the latest market price from `KiteWebSocketFeed` (or REST fallback).
3. When the entry rule triggers:
   - Checks account daily loss limits and lockout rules.
   - For live trading: verifies `LIVE_TRADING_ENABLED`, checks available margin with Zerodha.
   - Places the entry order via Zerodha Kite Connect:
     ```python
     order_id = kite.place_order(
         variety="regular",
         exchange=exchange,
         tradingsymbol=symbol,
         transaction_type=side,
         quantity=quantity,
         order_type="MARKET",
         product=product,
         tag=f"MM_{session.id[:12]}"
     )
     ```
   - Persists `order_id` immediately into session `data` to prevent duplicate submissions on network hiccup.

### Phase 4: Position Monitoring & GTT Safety Net
1. While position is open:
   - If Equity or F&O, optionally deploys a two-leg OCO GTT trigger on Zerodha servers as an emergency safety net.
   - For Currency Derivatives (`CDS`), GTT is rejected and local monitoring takes full precedence.
2. In each cycle, real-time unrealized P&L is calculated:
   $$\text{Unrealized P\&L} = (\text{Current LTP} - \text{Entry Price}) \times \text{Quantity} \times \text{Multiplier}$$
3. Checks:
   - `Unrealized P&L >= Target` $\rightarrow$ Target Reached!
   - `Unrealized P&L <= -Max Loss` $\rightarrow$ Stop-Loss Hit!
   - `Time >= exit_at` $\rightarrow$ Time Expiry Square-Off!

### Phase 5: Position Exit & Ledger Finalization
1. Cancels any outstanding broker GTT triggers (`gtt.cancel_gtt(trigger_id)`) to eliminate double fills.
2. Submits market exit order to Zerodha.
3. Polls orderbook status to confirm fill:
   - Retrieves `average_price` and `filled_quantity`.
   - Computes net realized profit or loss after estimated brokerage & statutory taxes.
4. Transitions session state to `COMPLETED`, recording outcome `PROFIT` or `LOSS`.
5. Frontend dashboard updates in real-time, reflecting final realized P&L.
