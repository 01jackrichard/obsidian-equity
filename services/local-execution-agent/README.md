# Matrix Market Local Execution Agent

A portable, secure, local trading execution engine designed for Windows, integrating with the **Matrix Market Railway Cloud Platform** and **Zerodha Kite Connect**.

---

## 1. Overview & Architecture

Matrix Market operates as a hybrid trading architecture:
- **Cloud Control Plane (Railway):** Web frontend (`web`), central FastAPI (`api`), PostgreSQL (`Postgres`), and background tasks remain hosted on Railway Cloud.
- **Dedicated Local Execution Agent (Windows):** Runs locally on a dedicated Windows computer (e.g., Lenovo LOQ or portable trading laptop) providing a stable, dedicated outbound public IPv4 address for **Zerodha Kite Connect IP-whitelisting**.

```
  +----------------------------------------------------------------+
  |                   RAILWAY CLOUD PLATFORM                       |
  |  +--------------------+     +-------------------------------+  |
  |  | Next.js Dashboard  |     | FastAPI Backend (Control API) |  |
  |  +---------+----------+     +---------------+---------------+  |
  |            |                                |                  |
  |            +------------+     +-------------+                  |
  |                         |     |                                |
  |                   +-----v-----v-----+                          |
  |                   | PostgreSQL (TLS)|                          |
  |                   +--------^--------+                          |
  +----------------------------|-----------------------------------+
                               | Outbound TLS (Mutual Auth)
                               | Heartbeat & Lease Fencing (HTTPS)
  +----------------------------|-----------------------------------+
  | LOCAL WINDOWS MACHINE (Dedicated Static Public IPv4)           |
  |  +-------------------------+--------------------------------+  |
  |  | Matrix Market Execution Agent (Python 3.10+)             |  |
  |  |  - Execution Manager (30s Lease Fencing Loop)            |  |
  |  |  - Windows DPAPI Encrypted Credential Vault              |  |
  |  |  - Kite WebSocket Streaming & REST Fallback Feed         |  |
  |  |  - Automated Crash-Recovery Engine                       |  |
  |  +-------------------------+--------------------------------+  |
  |                            | HTTPS Orders & Streaming WSS      |
  |                            v                                   |
  |              ZERODHA KITE CONNECT BROKER API                   |
  +----------------------------------------------------------------+
```

---

## 2. Key Capabilities

1. **Hardware-Tied & DPAPI Protected:**
   Credentials (`agent_token`, `DATABASE_URL`, `FERNET_KEY`, `KITE_API_KEY`) are encrypted using the Windows Data Protection API (`CryptProtectData`) tied to the local user profile. No plaintext secrets stored on disk.
2. **Single Active Leader Fencing (30s Lease):**
   Prevents accidental concurrent execution if installed on multiple machines. The active machine renews a 30-second lease token; if lease renewal lapses, execution halts immediately.
3. **KiteTicker WebSocket Feed & REST Fallback:**
   Streams live tick data via WebSocket and automatically falls back to REST quotes when ticks are stale (>5s).
4. **Safety GTT Trigger Management:**
   Places safety stop-loss and target triggers on Zerodha servers for Equity (`NSE`/`BSE`) and Equity F&O (`NFO`). Explicitly excludes Currency Derivatives (`CDS`) which Zerodha GTT does not support.
5. **Crash Recovery & Reconciliation:**
   On startup, checks in-flight orders and orderbook tags against Zerodha to prevent hanging positions or duplicate entries.

---

## 3. Quick Start (Windows PowerShell)

Open PowerShell in this directory:

```powershell
# 1. Install virtual environment and dependencies
.\scripts\install.ps1

# 2. Interactive configuration (pair with cloud dashboard and configure DB)
.\scripts\configure.ps1

# 3. Verify all systems pass diagnostics
.\scripts\doctor.ps1

# 4. Start background execution service
.\scripts\start.ps1

# 5. Check live status
.\scripts\status.ps1
```

---

## 4. Directory Layout

```
services/local-execution-agent/
├── agent/
│   ├── __init__.py           # Package version
│   ├── bootstrap.py          # Unified config & directory resolver
│   ├── connectivity.py       # Cloud API client (Pairing, Heartbeat, Leases)
│   ├── device.py             # Hardware UUID & Public IPv4 lookup
│   ├── execution_manager.py  # Central engine loop & lease fencing
│   ├── gtt_manager.py        # Safe Kite GTT orders (Equity/F&O only)
│   ├── health.py             # Diagnostic suite (--doctor)
│   ├── heartbeat.py          # Daemon thread sending periodic telemetry
│   ├── logging_config.py     # 10MB rotating logs with regex credential redaction
│   ├── main.py               # CLI entrypoint
│   ├── recovery.py           # Broker startup reconciliation
│   ├── security.py           # Windows DPAPI encryption
│   └── websocket_feed.py     # Binary KiteTicker WebSocket feed
├── config/
│   ├── config.json           # Public configuration
│   └── credentials.enc       # DPAPI-encrypted credentials
├── logs/
│   ├── agent.log             # Rotating structured logs
│   └── agent_service.log     # Background process stdout/stderr
├── scripts/
│   ├── configure.ps1         # Interactive pairing & setup
│   ├── doctor.ps1            # Health checks
│   ├── install.ps1           # Automated setup
│   ├── restart.ps1           # Graceful restart
│   ├── start.ps1             # Service start
│   ├── status.ps1            # Live status
│   ├── stop.ps1              # Graceful termination
│   ├── uninstall.ps1         # Clean uninstall
│   └── update.ps1            # Safe update preserving credentials
├── tests/
│   └── test_agent.py         # Unit tests
└── requirements.txt          # Python dependencies
```
