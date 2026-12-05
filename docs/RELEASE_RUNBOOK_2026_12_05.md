# Coordinated Live Execution Release Runbook

**Date:** 2026-12-05 (IST)  
**Base Commit:** `5930d36` (`fix(kill-switch): close zero-qty sessions and route broker square-off through active local agent`) + local working-tree changes  
**Target Topology:** Railway (`apps/web`, `services/api`, `services/api` cloud paper worker) → Windows Local Execution Agent (`Node-Lucille`) → Zerodha Kite Connect

> [!IMPORTANT]
> **Do not enable `EXECUTION_JOURNAL_READY=true` or `LIVE_TRADING_ENABLED=true` until all pre-deployment checks, migration `0003`, role grants, PostgreSQL concurrency verification, and legacy session reconciliation are complete.**

---

## 1. Release Scope & Version Compatibility

All three components must be deployed together from the same release commit:
- **API (`services/api/app/main.py`, `agent_api.py`, `order_intents.py`, `brokers.py`, `market_feed.py`, `gtt_helper.py`, `worker.py`)**
- **Cloud Paper Worker (`python -m app.worker`)** — runs paper/synthetic sessions only; yields to any active local lease and skips `mode == 'live'` sessions.
- **Local Execution Agent (`services/local-execution-agent`)** — runs `python -m agent.main --run` on `Node-Lucille` (or updated bundle).
- **Web Dashboard (`apps/web`)** — surfaces `connection_only`, `execution_enabled`, `readiness_reason`, and `agent_ready` / `warning` on Start Execution.

---

## 2. Pre-Deployment Checks

1. **Backup PostgreSQL** before running any migration (snapshot / `pg_dump` of production DB).
2. **Verify environment flags** on Railway API & Worker remain safe during rollout:
   - `LIVE_TRADING_ENABLED=false`
   - `LIVE_FO_ENABLED=false`
   - `EXTERNAL_USER_LIVE_TRADING_ENABLED=false`
   - `EXECUTION_JOURNAL_READY=false`
3. **Verify Railway billing/quota** (previous audit noted trial balance warning; ensure active plan before live trading).
4. **Verify `Node-Lucille` outbound IPv4** (`136.185.14.223`) matches Zerodha developer console whitelist.

---

## 3. Deployment Order

1. **Take PostgreSQL backup.**
2. **Run database migration `0003_order_intents.py`:**
   ```bash
   cd services/api
   python -m alembic upgrade head
   ```
3. **Apply least-privilege role grants** for `execution_agent` (as PostgreSQL admin):
   Execute `services/local-execution-agent/scripts/create_least_privilege_agent_role.sql` so `execution_agent` has `SELECT, INSERT, UPDATE` on `order_intents` and `order_intent_events`.
4. **Deploy Railway services** (`api`, `worker`, `web`) from the release commit.
5. **Verify `/api/health`** returns `database: "ok"` and note it reflects `paper-worker` heartbeat, not local live-agent readiness.
6. **Verify `Node-Lucille` locally** without starting live execution:
   ```powershell
   cd C:\Work\Webtrade\services\local-execution-agent
   C:\Work\Webtrade\.venv\Scripts\python.exe -m agent.main --doctor --json
   ```
   Confirm `Database Table & Column Permissions` now reports `PASS` and `overall_healthy: true`.

---

## 4. Backup & Rollback Procedure

- **Migration `0003` has no destructive downgrade** by design so financial audit rows in `order_intents` and `order_intent_events` are preserved.
- If API/worker rollback is required:
  1. Immediately set `LIVE_TRADING_ENABLED=false` and `EXECUTION_JOURNAL_READY=false`.
  2. Stop the local execution agent (`stop.ps1` after `--stop-check`).
  3. Redeploy the previous Railway API/worker/web images; additive `order_intents` tables do not break older schema reads, and `order_intents` rows remain intact for audit.
  4. Never `DROP TABLE order_intents` or `order_intent_events` during rollback.

---

## 5. Legacy Unresolved Sessions & Cutover Criteria

Before setting `EXECUTION_JOURNAL_READY=true`:
1. Inspect all `TradingSession` rows not in `COMPLETED / STOPPED / FAILED`, especially any in `MANUAL_INTERVENTION_REQUIRED` (4 sessions were previously noted in production).
2. Reconcile them against Zerodha Kite **Orders**, **Positions**, and **GTTs** in the Zerodha Kite web/mobile console.
3. Run PostgreSQL concurrency & failover validation in an isolated PostgreSQL database (advisory locks `72193624` and `72193625`, `FOR UPDATE SKIP LOCKED`, and independent `order_intents` commit on outer rollback).
4. Cleanly transition `Node-Lucille` from `--connect-only` to `--run`:
   - Verify PID in `services/local-execution-agent/connection_monitor.pid` is `python -m agent.main --connect-only` and stop it cleanly.
   - Activate `Node-Lucille` in the Execution Devices UI (`STANDBY` → `ACTIVE`).
   - Start `python -m agent.main --run` (or `services/local-execution-agent/scripts/start.ps1`).
5. Only after all checks pass and you are ready to supervise live validation, enable `EXECUTION_JOURNAL_READY=true` and `LIVE_TRADING_ENABLED=true`.
