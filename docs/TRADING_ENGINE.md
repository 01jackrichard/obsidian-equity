# Trading engine
Pure Decimal domain functions define legal states, instrument validation, P&L, reconciliation and protective decisions. Pydantic rejects binary float inputs and non-finite financial values.

Supported execution is deliberately narrow: one BUY entry in a fictional SYNTHETIC-OPTION, a user-defined >= or <= tick threshold, maximum one session per user, bounded partial fills, estimated fees, slippage and time/target/loss exits. Synthetic ticks follow a documented triangle path around 100, not any exchange feed. One tick is evaluated per committed worker pass. Synthetic calendar runs continuously; live exchange calendar is not implemented.

State path: DRAFT -> VALIDATING -> READY -> SCHEDULED -> STARTING -> ACTIVE. Entry cutoff pauses entries. Target/loss/emergency/time exits cancel the remaining entry intent, reconcile, fill at most the configured partial quantity per pass, and confirm zero residual before COMPLETED. Market staleness pauses entries. Timeout/disconnection/manual-conflict fixtures require intervention. Recovery exits persisted paper exposure instead of resuming entries.

Trigger P&L is estimated net: realized + marked unrealized - configured estimated fees. Per-trade and session loss use the stricter boundary because this release supports one position. Actual broker fees, taxes, spread and market impact are not modeled. Final booked live net P&L is unavailable.

Causal replay evaluates a signal at a bar close and executes only at the next bar open. It returns open-position mark-to-market results, never mislabels unrealized results as booked net profit. Full backtesting product remains incomplete.
