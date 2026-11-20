# Matrix Market - Portable Local Execution Guide

This document is the definitive operational manual for running the **Matrix Market Automated Trading Execution System** on a dedicated local Windows computer while keeping the frontend dashboard, database, and background services securely hosted on **Railway Cloud**.

---

## 1. Executive Summary

| Layer | Hosting Location | Responsibilities |
|---|---|---|
| **Website & Dashboard** | Railway Cloud (`web`) | Next.js 14 frontend, charts, auto-trade builder, strategy lab, device management |
| **Control Plane API** | Railway Cloud (`api`) | FastAPI backend, user auth, pairing tokens, lease fencing, session state |
| **Database** | Railway Cloud (`Postgres`) | PostgreSQL, sessions, orderbook, trade logs, device records |
| **Email & Aux Worker** | Railway Cloud (`email-worker`) | Periodic background jobs, notifications, daily reports |
| **Trading Execution Engine** | Local Windows Machine | High-performance execution loop, 30s lease leader, DPAPI vault, KiteTicker WebSocket, Zerodha order placement |

### Why This Hybrid Architecture?
1. **Zerodha Kite Connect IP-Whitelisting:** Zerodha requires outbound API requests to originate from static, registered IPv4 addresses. Cloud container platforms (like Railway) frequently rotate outbound IP pools across thousands of instances. Running the execution worker on a dedicated local machine provides an unchanging, dedicated public IPv4 address.
2. **Ultra-Low Latency Market Feeds:** Direct local WebSocket streaming (`KiteTicker`) with sub-millisecond local processing.
3. **No Migration Hassle:** The web dashboard, database, user authentication, and trading strategies remain 100% cloud-hosted. If your local computer restarts or you switch laptops, you simply pair the new machine without touching the cloud database or re-deploying the website.

---

## 2. Windows Environment Setup

### Prerequisites
- Windows 10 or 11 (64-bit)
- Python 3.10, 3.11, or 3.12
- PowerShell 5.1 or 7+
- Dedicated public IPv4 (home broadband with static IP or mobile tether with known IP registered on Zerodha developer portal)

### Fast-Track Installation (PowerShell)
```powershell
# Navigate to the execution agent service directory
cd C:\Work\Webtrade\services\local-execution-agent

# Run installer (creates isolated .venv and installs requirements)
.\scripts\install.ps1
```

---

## 3. Pairing with your Railway Cloud Dashboard

1. Open your browser and navigate to your Matrix Market website:
   `https://YOUR-APP.up.railway.app/dashboard/devices` (or click **Execution Node** in the sidebar).
2. Click **"Pair New Machine"**.
3. Copy the single-use pairing token (valid for 15 minutes).
4. Run the interactive configuration script in PowerShell:
   ```powershell
   .\scripts\configure.ps1
   ```
5. Follow the prompts:
   - **Cloud API URL:** `https://YOUR-API.up.railway.app`
   - **Pairing Token:** Paste the token from Step 3.
   - **PostgreSQL DATABASE_URL:** Paste your Railway Postgres TCP connection string.
   - **FERNET_KEY:** Paste your application encryption key.
   - **Kite API Key / Secret:** (Optional) Enter if using direct WebSocket feeds.
6. The script automatically stores secrets encrypted in `config/credentials.enc` using Windows DPAPI.

---

## 4. Day-to-Day Operations

### Running Diagnostics
```powershell
.\scripts\doctor.ps1
```
Ensures Python, dependencies, DPAPI encryption, public IPv4, Cloud API, and PostgreSQL connection are all passing with `[PASS]`.

### Starting the Execution Service
```powershell
.\scripts\start.ps1
```
The agent starts as a detached background process and creates `agent.pid`.

### Monitoring Live Status
```powershell
.\scripts\status.ps1
```
Outputs process memory, CPU time, pairing status, and the 10 most recent execution log entries.

### Stopping the Execution Service
```powershell
.\scripts\stop.ps1
```
Gracefully halts the execution loop, releases the 30-second execution lease to the cloud, and terminates the background process.

### Restarting the Execution Service
```powershell
.\scripts\restart.ps1
```

---

## 5. Execution Safeguards & Concurrency Fencing

- **30-Second Lease Token:** The local agent renews a cloud-held lease every 15 seconds. If the machine loses power or internet, the lease expires in 30 seconds, allowing an alternate node to be activated safely.
- **PostgreSQL Advisory Lock:** The execution loop acquires `pg_try_advisory_xact_lock(72193624)` on every iteration, guaranteeing zero overlapping execution cycles.
- **GTT Segment Validation:** Equity and F&O automatically deploy safety stop-loss and profit target triggers to Zerodha servers; Currency Derivatives (`CDS`) are safely managed via continuous local monitoring.
- **Panic Kill-Switch:** Clicking **"Emergency Square-Off All"** on the web dashboard immediately transitions all active sessions to `EXITING` and halts all order execution across all nodes.
