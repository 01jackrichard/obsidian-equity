# Obsidian Equity

> **Obsidian Equity** — A full-stack trading platform with a Railway-hosted cloud control plane and a portable local Zerodha Kite Connect execution agent.

---

## Notice & Proprietary Rights
**Confidential & Proprietary.**  
Copyright &copy; 2026 Jack Richard. All rights reserved.  
This software, architecture, and associated documentation are proprietary and confidential. Unauthorized copying, distribution, modification, public display, or commercial exploitation is strictly prohibited without explicit written permission from the copyright holder.

---

## Architecture Overview

Obsidian Equity separates cloud control and strategy management from broker-facing execution:

```
┌─────────────────────────────────────────────────────────────────────────┐
│                       RAILWAY CLOUD PLATFORM                            │
│                                                                         │
│   ┌─────────────────────┐                 ┌─────────────────────────┐   │
│   │   apps/web          │                 │  services/api           │   │
│   │   (Next.js 16)      │  ◄── HTTPS ──►  │  (FastAPI Backend)      │   │
│   │   Dashboard & UI    │                 │  Sessions & Auth API    │   │
│   └─────────────────────┘                 └───────────┬─────────────┘   │
│                                                       │                 │
│                                            TLS (verify-full)            │
│                                                       │                 │
│                                           ┌───────────▼─────────────┐   │
│                                           │  PostgreSQL Database    │   │
│                                           │  (Trading Sessions DB)  │   │
│                                           └───────────▲─────────────┘   │
└───────────────────────────────────────────────────────┼─────────────────┘
                                                        │
                               Distributed Lease & TLS │
                                                        │
┌───────────────────────────────────────────────────────┼─────────────────┐
│                   LOCAL TRADING EXECUTION ENVIRONMENT │                 │
│                   (Dedicated Windows Hardware / IPv4) │                 │
│                                                       │                 │
│   ┌───────────────────────────────────────────────────┴─────────────┐   │
│   │   services/local-execution-agent                                │   │
│   │   - ExecutionManager (Engine Cycles via app.worker)             │   │
│   │   - Distributed 30s Lease Fencing & Monotonic Epoch Tokens      │   │
│   │   - KiteTicker WebSocket Feed (Binary Packet Decoding)          │   │
│   │   - REST Fallback on Stale/Disconnected Feed (<5.0s)            │   │
│   │   - Windows DPAPI Credential Storage & Single-Instance Lock     │   │
│   │   - Broker GTT Trigger vs Exit Race Condition Safety            │   │
│   └───────────────────────────┬─────────────────────────────────────┘   │
│                               │                                         │
│                      Kite Connect API & WS                              │
│                               │                                         │
│                               ▼                                         │
│                   ┌───────────────────────┐                             │
│                   │   ZERODHA BROKER      │                             │
│                   │   (Kite Connect API)  │                             │
│                   └───────────────────────┘                             │
└─────────────────────────────────────────────────────────────────────────┘
```

### Key Pillars
1. **Cloud Control Plane (Railway Cloud):**
   - **Frontend (`apps/web`):** Next.js 16 (App Router), React, Tailwind CSS, TypeScript. Real-time telemetry, session monitors, execution node administration, and 1-click broker authentication.
   - **Backend API (`services/api`):** FastAPI backend enforcing strict tenant isolation, rate limiting, token rotation, and strategy validation.
   - **PostgreSQL Database:** Stores trading sessions, audit logs, and distributed execution leases.
2. **Portable Local Execution Agent (`services/local-execution-agent`):**
   - **Local Dedicated IPv4:** Runs locally on a dedicated Windows PC to satisfy Zerodha Kite Connect static IP binding requirements.
   - **Single-Device Fencing:** 30-second distributed database lease with monotonic epoch tokens prevents split-brain trading and duplicate order execution.
   - **Pre-Submission Ownership Validation:** Validates active lease ownership immediately before submitting orders to Zerodha.
   - **Zero Competing Exit Orders:** Integrates broker-side OCO safety triggers (Good-Til-Triggered) on supported segments (`NSE`, `BSE`, `NFO`, `MCX`), automatically rejects unsupported intraday (`MIS`) or currency derivatives (`CDS`), and reconciles trigger-vs-cancellation races.
   - **Strict Market Data Safety:** Enforces direct Zerodha Kite feeds for all live trading. Third-party or indicative prices (Yahoo/Google) are prohibited from driving live execution.
   - **Windows Portability & DPAPI:** Stores credentials encrypted with Windows Data Protection API (`CryptProtectData`), enforces single-process execution via `msvcrt.locking`, and provides PowerShell automation scripts for installation, diagnostics, and Windows Task Scheduler.

---

## Project Structure

```text
obsidian-equity/
├── apps/
│   └── web/                               # Next.js 16 frontend application
│       ├── app/                           # App Router pages and layouts
│       ├── components/                    # Dashboard and Execution Nodes UI
│       └── lib/                           # Navigation, telemetry, and utilities
├── services/
│   ├── api/                               # FastAPI backend services
│   │   ├── app/                           # Core API, worker, and engine modules
│   │   │   ├── agent_api.py               # Node registration and lease management
│   │   │   ├── brokers.py                 # Zerodha Kite Connect adapter
│   │   │   ├── gtt_helper.py              # Broker OCO safety trigger management
│   │   │   ├── market_feed.py             # WebSocket-first feed with REST fallback
│   │   │   └── worker.py                  # Core trading engine & position tracking
│   │   └── tests/                         # Backend and safety audit test suite
│   └── local-execution-agent/             # Portable Windows execution engine
│       ├── agent/                         # Execution manager, health, and feeds
│       │   ├── execution_manager.py       # Engine cycle invoker
│       │   ├── security.py                # Windows DPAPI encryption
│       │   └── websocket_feed.py          # KiteTicker WebSocket listener
│       ├── config/                        # Config templates (credentials.enc ignored)
│       ├── scripts/                       # PowerShell deployment & automation tools
│       │   ├── configure.ps1              # Interactive configuration script
│       │   ├── create_least_privilege_agent_role.sql # Least-privilege PostgreSQL role
│       │   ├── doctor.ps1                 # Pre-flight diagnostic tool
│       │   ├── install.ps1                # Automated dependency installer
│       │   ├── schedule-task.ps1          # Windows Task Scheduler registration
│       │   └── start.ps1                  # Agent startup script
│       └── tests/                         # Local execution agent unit tests
├── infrastructure/                        # Docker, deployment, and backup templates
├── docs/                                  # Technical and architectural specifications
│   ├── ARCHITECTURE.md                    # Detailed architectural specification
│   ├── DEPLOYMENT_GUIDE.md                # Cloud and local deployment reference
│   ├── DEVICE_MIGRATION_GUIDE.md          # Multi-machine handover runbook
│   ├── LOCAL_EXECUTION_GUIDE.md           # Local agent operation guide
│   ├── RECOVERY_RUNBOOK.md                # Failure recovery and incident response
│   ├── SECURITY.md                        # Threat model and security controls
│   ├── TRADING_EXECUTION_FLOW.md          # End-to-end order execution flow
│   └── TROUBLESHOOTING.md                 # Diagnostic and resolution guide
└── .github/
    └── workflows/
        └── ci.yml                         # Automated CI pipeline
```

---

## Installation & Setup: Local Execution Agent

To run the trading execution agent on a dedicated Windows computer:

### 1. Prerequisites
- Windows 10/11 (64-bit).
- Python 3.11+ installed and added to PATH.
- Git for Windows.
- Broadband connection with a static public IPv4 address registered with Zerodha Developer Console.

### 2. Setup Commands
Open PowerShell as an Administrator or standard user:

```powershell
# 1. Clone the repository
git clone https://github.com/01jackrichard/obsidian-equity.git C:\TradingAgent
cd C:\TradingAgent\services\local-execution-agent

# 2. Run automated installer (creates virtual environment and installs dependencies)
.\scripts\install.ps1

# 3. Configure connection (prompts for Cloud API URL, Pairing Token, DB URL)
.\scripts\configure.ps1

# 4. Run pre-flight health diagnostics
.\scripts\doctor.ps1

# 5. Start the local execution agent
.\scripts\start.ps1

# Optional: Register as Windows Task Scheduler background service
.\scripts\schedule-task.ps1
```

---

## Local Development & Testing

### Backend & Local Agent Tests (177 Tests)
```powershell
$env:PYTHONPATH = "services/api;services/local-execution-agent"
pytest services/api/tests/ services/local-execution-agent/tests/ -v
```

### Frontend Typecheck & Production Build
```powershell
cd apps/web
pnpm install
pnpm typecheck
pnpm build
```

---

## Security Model & Safeguards

- **Strict Live Trading Flags:** `LIVE_TRADING_ENABLED`, `LIVE_FO_ENABLED`, and `EXTERNAL_USER_LIVE_TRADING_ENABLED` default to `false`. Live order submission requires explicit live confirmation and multi-gate approval.
- **Least-Privilege Database Role:** The execution role has zero access to user passwords, browser sessions, MFA factors, or pairing tokens.
- **Credential Encryption:** All local secrets are encrypted with Windows DPAPI (`CryptProtectData`) tied to the local user profile.
- **Idempotency & Replay Protection:** Orders and sessions utilize cryptographic idempotency tags (`_find_broker_order_by_tag`) to prevent duplicate fills across restarts or network timeouts.
