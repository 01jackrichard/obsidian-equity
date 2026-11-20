# Matrix Market - System Architecture Specification

This document provides a comprehensive technical breakdown of the **Matrix Market** distributed hybrid trading platform.

---

## 1. High-Level System Topology

```
+-----------------------------------------------------------------------------------------+
|                                  RAILWAY CLOUD CLUSTER                                  |
|                                                                                         |
|  +--------------------------+          +---------------------------------------------+  |
|  |     web (Next.js 14)     |          |             api (FastAPI / Uvicorn)         |  |
|  |  - Trading Dashboard     |  HTTPS   |  - Authentication & MFA                     |  |
|  |  - Auto-Trade Builder    +--------->|  - Strategy & Session API                   |  |
|  |  - Live Candlestick View |          |  - Device Management & Pairing Tokens       |  |
|  |  - Execution Node Mgr    |          |  - 30s Lease Fencing Control Plane          |  |
|  +--------------------------+          +----------------------+----------------------+  |
|                                                               |                         |
|                                        +----------------------+                         |
|                                        | TLS                                            |
|                                        v                                                |
|                              +-------------------+                                      |
|                              | Postgres (16 TLS) |                                      |
|                              | - Sessions        |                                      |
|                              | - Devices & Leases|                                      |
|                              | - Audit & Records |                                      |
|                              +---------^---------+                                      |
+----------------------------------------|------------------------------------------------+
                                         |
                                         | PostgreSQL Wire Protocol via TLS
                                         | (`sslmode=require`)
                                         |
+----------------------------------------|------------------------------------------------+
|  LOCAL DEDICATED WINDOWS NODE          |                                                |
|  (Lenovo LOQ / Portable Node)          |                                                |
|                                        |                                                |
|  +-------------------------------------+---------------------------------------------+  |
|  |            services/local-execution-agent (Python 3.10+)                          |  |
|  |                                                                                   |  |
|  |  +-----------------------------+      +----------------------------------------+  |  |
|  |  |      ExecutionManager       |      |           CloudAgentClient             |  |  |
|  |  |  - Main 1.0s Polling Loop   |<---->|  - Heartbeat Telemetry (10s)           |  |  |
|  |  |  - Advisory Lock (72193624) |      |  - 30s Lease Fencing (/lease/acquire)  |  |  |
|  |  |  - App Worker run_once()    |      |  - Device Registration (/register)     |  |  |
|  |  +--------------+--------------+      +----------------------------------------+  |  |
|  |                 |                                                                 |  |
|  |  +--------------v--------------+      +----------------------------------------+  |  |
|  |  |     KiteWebSocketFeed       |      |             GTTOrderManager            |  |  |
|  |  |  - Binary KiteTicker Stream |      |  - OCO Triggers (NSE, BSE, NFO)        |  |  |
|  |  |  - In-Memory Tick Cache     |      |  - CDS Rejection & Safety Filter       |  |  |
|  |  |  - 5s REST Fallback         |      |  - Auto-Cancel on Manual Exit          |  |  |
|  |  +--------------+--------------+      +----------------------------------------+  |  |
|  |                 |                                                                 |  |
|  |  +--------------v--------------+      +----------------------------------------+  |  |
|  |  |    BrokerRecoveryEngine     |      |            Security Module             |  |  |
|  |  |  - Crash Orderbook Reconcile|      |  - Windows DPAPI (CryptProtectData)    |  |  |
|  |  |  - Hanging Order Cleanup    |      |  - Regex Credential Redacting Logger   |  |  |
|  |  +-----------------------------+      +----------------------------------------+  |  |
|  +-------------------------------------+---------------------------------------------+  |
|                                        |                                                |
+----------------------------------------|------------------------------------------------+
                                         |
                                         | HTTPS (Kite Connect API v3)
                                         | WSS (wss://ws.kite.trade)
                                         v
                         +-------------------------------+
                         | ZERODHA KITE CONNECT PLATFORM |
                         | (Outbound Static IP Whitelist)|
                         +-------------------------------+
```

---

## 2. Core Subsystems

### 2.1 Cloud Control Plane (`services/api/app/agent_api.py`)
- Acts as the central device registry and coordination arbiter.
- Provides cryptographic single-use pairing tokens (`POST /api/agent/pairing-token`) with 15-minute expirations.
- Handles registration (`POST /api/agent/register`) and issues unique per-device `agent_token`s.
- Maintains the distributed **Execution Lease** (`Record(kind='execution_lease')`):
  - 30-second duration with auto-renewal.
  - Incrementing integer fencing token (`fencing_token`).
  - Strict leader election: only one machine can be `is_fenced_leader=True` at any given second.

### 2.2 Local Execution Engine (`services/local-execution-agent/agent/execution_manager.py`)
- Coordinates the execution lifecycle on the Windows host.
- Gated by the 30-second lease: if lease acquisition fails, the engine transitions to `STANDBY` and suppresses all trade evaluation ticks.
- Executes `run_once()` which enters a PostgreSQL transaction protected by advisory lock `72193624`.
- Collects execution telemetry (ticks, uptime, active positions, broker status) and forwards it to the cloud via the background heartbeat daemon.

### 2.3 KiteTicker Binary WebSocket Feed (`agent/websocket_feed.py`)
- Maintains persistent WebSocket connection to `wss://ws.kite.trade`.
- Parses Zerodha's proprietary binary protocol (2-byte packet count, variable length payload, 4-byte instrument token, 4-byte LTP divisor).
- Maintains thread-safe in-memory tick cache.
- Fallback mechanism: if WebSocket data is older than 5.0 seconds (e.g. during disconnect or reconnect backoff), the system automatically falls back to REST polling.

### 2.4 Broker-Side Safety Net (`agent/gtt_manager.py`)
- Deploys two-leg OCO (target + stop-loss) GTT triggers on Zerodha's matching engine for Equity (`NSE`, `BSE`) and Futures & Options (`NFO`).
- **Segment Filter:** Explicitly rejects Currency Derivatives (`CDS`), as Zerodha does not support GTT on currency derivatives.
- Auto-cancels active GTT triggers immediately upon local execution exit to prevent duplicate fills.

### 2.5 Security Vault (`agent/security.py`)
- Leverages native Windows DPAPI (`CryptProtectData` in `Crypt32.dll`) to encrypt database credentials and API secrets.
- Redacting logger automatically masks credentials and connection strings in all log files.

---

## 3. Communication Protocols

| Link | Protocol | Auth / Security | Port |
|---|---|---|---|
| Dashboard -> API | HTTPS | Session Cookie + CSRF | 443 |
| Local Agent -> API | HTTPS | Header `X-Agent-Token` | 443 |
| Local Agent -> Postgres | PostgreSQL Wire | TLS (`sslmode=require`) + DB Password | 5432 / TCP Proxy |
| Local Agent -> Zerodha | HTTPS / WSS | Token `api_key:access_token` + Static IPv4 Whitelist | 443 |
