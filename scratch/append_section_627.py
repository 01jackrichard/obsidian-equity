sec_627 = """
---

## 6.27 Auto-Reconciliation of Paused Entries and Terminal States Synchronization

### Issue Identified
- In the Sessions monitor (`/dashboard/sessions`), completed sessions (`COMPLETED` and `STOPPED`) were accumulating inside the "Active Background Auto-Trades" table rather than moving down to the "Finished Trades — Profit & Loss Outcome" table.
- A live trade on `USDINR26N20FUT` remained stuck displaying `ENTRY PAUSED` without clear explanation of why entry was halted, and had no single-click action to dismiss it.
- Top KPI summary cards reported distorted numbers (e.g., "Running in Background: 10", "0 completed trades", "₹0.00 realized P&L") because finished trades were still classified as active.

### Root Cause Analysis
1. **Frontend `TERMINAL_STATES` Omission**:
   - `workspace.tsx:37` and `personalised-dashboard.tsx:31` defined `TERMINAL_STATES = new Set(['EXITED', 'CANCELLED', 'REJECTED', 'FAILED'])`.
   - The headless worker transitions finished sessions to `'COMPLETED'` or `'STOPPED'`. Because these two states were missing from the set, `!TERMINAL_STATES.has(s.state)` evaluated to `true`, causing finished sessions to remain indefinitely in `activeSessions`.
2. **Worker Idle Hang on Expired / Denied Entries**:
   - In `worker.py`, when a session timed out past `stop_entry_at` or was denied by live policy (`LIVE_ENTRY_DISABLED`), it transitioned to `ENTRY_PAUSED` with `entry_cancelled = True`.
   - However, if the trade never entered (`entered = 0, quantity = 0`), the worker did not auto-reconcile it to `EXITING` -> `RECONCILING` -> `COMPLETED` until `cfg.exit_at` (potentially hours later).
3. **Missing Immediate Dismissal Route**:
   - `POST /api/sessions/{session_id}/stop` only flagged `emergency = True` for the worker loop without immediately transitioning 0-quantity paused or scheduled sessions.

### Solution Applied
1. **Frontend Synchronization & Telemetry (`workspace.tsx` & `personalised-dashboard.tsx`)**:
   - Expanded `TERMINAL_STATES` to include `COMPLETED`, `STOPPED`, `FAILED`, `MANUAL_INTERVENTION_REQUIRED`, `EXITED`, `CANCELLED`, `REJECTED`.
   - Introduced `isTerminal(s)` evaluator that immediately recognizes cancelled/paused sessions with 0 quantity as finished.
   - State column now displays the exact protective or pause reason (e.g., `LIVE_ENTRY_DISABLED`, `ORDER_REJECTED`, `ENTRY_WINDOW_EXPIRED`) directly beneath the `ENTRY PAUSED` pill.
   - For `ENTRY_PAUSED` rows, the Action button dynamically changes from "Exit Now" to a low-risk "Dismiss" action.
   - Added a header `Clear Paused ({count})` button to bulk-dismiss all paused entries with one click.
   - Neutral gray badge `.mm-outcome.neutral` introduced for cancelled/stopped sessions so they do not falsely show green `PROFIT`.
   - Personalized dashboard win rate and realized profit calculations now account for all completed trades.
2. **Backend Auto-Reconciliation (`worker.py`)**:
   - In both `_step_real_market` and `_step_synthetic`, when `s.state == 'ENTRY_PAUSED'` with `entry_cancelled = True` and `quantity = 0`, worker immediately transitions `move(db, s, 'EXITING')` -> `RECONCILING` -> `COMPLETED`, recording `outcome = 'CANCELLED'`.
3. **Instant Stop & Clear Paused Endpoints (`main.py`)**:
   - `POST /api/sessions/{session_id}/stop`: Immediately sets `s.state = 'COMPLETED'` with `outcome = 'CANCELLED'` if `quantity == 0` and session is paused or active without fills.
   - `POST /api/sessions/clear-paused`: Bulk endpoint to clear and archive all paused 0-quantity sessions in a single database transaction.

### Verification Evidence
- TypeScript compilation: `tsc --noEmit` -> **0 errors**.
- Railway Deployments: `api` (`75e4b578-585a-44db-969b-274c2f7d34cd`), `worker` (`838c8266-e0e9-482a-a09d-aeb4af3be15d`), `web` (`04c06286-2900-4d33-a9d2-3482723df9bf`) all **SUCCESS**.
"""

art_path = r"C:\Users\jackr\.gemini\antigravity\brain\9162c44f-aa0d-4996-9a3a-45c75eb26138\OBSIDIAN_EQUITY_DEEP_ANALYSIS_AND_AUDIT.md"
with open(art_path, "r", encoding="utf-8") as f:
    text = f.read().rstrip().rstrip('\"\'')

text = text + "\n\n" + sec_627.strip() + "\n"
with open(art_path, "w", encoding="utf-8", newline="\n") as f:
    f.write(text)

print("Appended Section 6.27 successfully! Final length:", len(text))
