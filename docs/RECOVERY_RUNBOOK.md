# Matrix Market - Disaster Recovery & Incident Runbook

This runbook defines exact operational procedures for handling critical incidents: unexpected process crashes, network partitions, hanging broker orders, duplicate fill prevention, and database recovery.

---

## 1. Incident Severity Definitions

| Severity | Definition | Examples | Response Target |
|---|---|---|---|
| **SEV-1 (Critical)** | Live capital at risk; unknown broker position state | Worker crash with active open positions, network partition during market order | Immediate (< 2 minutes) |
| **SEV-2 (High)** | Trading halted; no active broker risk | Lease expired, database unreachable, DPAPI decryption failure | < 15 minutes |
| **SEV-3 (Moderate)** | Telemetry or UI degradation; trading normal | Heartbeat latency, dashboard chart delay | < 1 hour |

---

## 2. SEV-1 Playbook: Crash with In-Flight Live Positions

### Symptoms:
- Local Windows machine rebooted, power lost, or internet cut off during active live trade.
- Trader unsure if entry or exit orders filled on Zerodha.

### Immediate Action (Within 2 Minutes):

#### Step 1: Trigger Emergency Panic Stop (Optional)
If you suspect an order is hanging or market is moving against you:
- On your phone or laptop browser, visit your Matrix Market website.
- Click **"Emergency Square-Off All"** (or hit `/api/sessions/kill-switch`).
- This immediately marks all sessions in the cloud as `EXITING` and forbids new entries.

#### Step 2: Restart Local Execution Agent
On the trading computer:
```powershell
cd C:\Work\Webtrade\services\local-execution-agent
.\scripts\start.ps1
```

#### Step 3: Observe Automatic Startup Reconciliation
The agent automatically executes `recovery.py`:
1. Scans all active sessions (`ACTIVE`, `EXITING`, `RECONCILING`).
2. Queries Zerodha Kite orderbook using the stored order IDs and order tags (`MM_<session_id>`).
3. Updates filled quantities and average prices.
4. If an order was `OPEN` when the agent crashed and has since `COMPLETED`, the agent records the final exit price and marks the session `COMPLETED`.
5. If an order was rejected or hanging, it logs the broker status and updates the database cleanly.

#### Step 4: Verify in Zerodha Mobile / Web App
Open the official Zerodha Kite app on your mobile phone:
- Verify **Orders** tab (check for any `OPEN` or `AMO` orders).
- Verify **Positions** tab (ensure net quantity matches expected state).

---

## 3. SEV-2 Playbook: Dual-Machine Split-Brain Prevention

### Scenario:
Two machines both try to run the local execution agent.

### How the System Protects You:
1. **Cloud Lease Arbiter:** Only the machine holding the active 30-second lease can execute trades. The second machine is automatically put in `STANDBY` mode.
2. **PostgreSQL Advisory Lock:** Even if two processes somehow bypassed the cloud lease, only one can hold `pg_try_advisory_xact_lock(72193624)` at any given microsecond.

### Operator Action:
1. Visit Web Dashboard -> **Execution Node**.
2. Review the list of registered machines.
3. Determine which machine should be active.
4. Click **"Activate"** on the preferred machine and **"Standby"** or **"Revoke"** on the other.

---

## 4. SEV-2 Playbook: Hanging Broker Orders After Network Timeout

### Scenario:
The agent submitted an order to Zerodha (`/orders/regular`), but the HTTP connection timed out before Zerodha returned the JSON response.

### How the System Protects You:
- The system **never blindly resubmits an order** on timeout.
- Instead, the session state is marked with `BrokerTransportAmbiguous`.
- On the next iteration, the agent calls `adapter.get_order_status()` or inspects the Zerodha orderbook looking for the unique order tag `MM_<session_id>`.
- If Zerodha confirms the order was received, the agent captures the `order_id` and continues monitoring.
- If Zerodha confirms no order was placed, the agent retries safely.

---

## 5. SEV-3 Playbook: Database Connectivity Failure

### Symptoms:
- `.\scripts\doctor.ps1` reports `[FAIL] Database Connectivity`.
- Local logs show `psycopg.OperationalError: connection to server at ... failed`.

### Remediation:
1. Check Railway status: visit [status.railway.app](https://status.railway.app).
2. Check Railway project dashboard -> `Postgres` service -> Metrics / Settings.
3. Verify TCP Proxy is active. If Railway rotated the TCP proxy port, copy the updated connection string and run:
   ```powershell
   .\.venv\Scripts\python.exe -m agent.main --set-db "postgresql+psycopg://postgres:PASSWORD@proxy.railway.app:NEW_PORT/railway?sslmode=require"
   ```
4. Re-test with `.\scripts\doctor.ps1`.
