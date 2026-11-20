# Local Execution Agent - Installation & Setup Guide

This guide walks you through setting up and running the Matrix Market Local Execution Agent on any Windows computer (Windows 10, Windows 11, or Windows Server).

---

## 1. Prerequisites

1. **Operating System:** Windows 10, 11 (64-bit).
2. **Python:** Python 3.10, 3.11, or 3.12 (ensure `Add python.exe to PATH` was selected during installation).
3. **PowerShell:** PowerShell 5.1+ or PowerShell 7+ (default on modern Windows).
4. **Network Connection:** A stable internet connection. If using Zerodha Kite Connect live trading, a dedicated public static IPv4 address registered on your Zerodha Developer Console.

---

## 2. Step-by-Step Installation

### Step 1: Open PowerShell as your standard Windows user
Do not run as an elevated Administrator account unless you intend to run the agent as that user, because Windows DPAPI encrypts credentials specifically to the active Windows user profile.

Navigate to the agent directory:
```powershell
cd C:\Work\Webtrade\services\local-execution-agent
```

### Step 2: Run the automated installer
```powershell
.\scripts\install.ps1
```
What this script does:
- Verifies Python installation.
- Creates `config/` and `logs/` directories.
- Creates an isolated `.venv` Python virtual environment.
- Installs and upgrades all required packages (`httpx`, `sqlalchemy`, `psycopg`, `pydantic`, `cryptography`, `websockets`).
- Runs pre-flight diagnostics.

---

## 3. Configuration & Dashboard Pairing

### Step 1: Generate a pairing token on your Web Dashboard
1. Log in to your Matrix Market website.
2. Navigate to **Execution Node** (or `MANAGEMENT & CONTROLS` -> `Execution Node`).
3. Click the blue **"Pair New Machine"** button.
4. A single-use token valid for 15 minutes will appear (e.g., `GLA-L9MWkEypiWGfDslNNpMhb_6_9ExmSRFfKuFx3-8`).
5. Copy the token.

### Step 2: Run interactive configuration
```powershell
.\scripts\configure.ps1
```
The script will prompt you for:
1. **Cloud API URL:** Enter your Railway API URL (e.g., `https://<your-railway-api-subdomain>.up.railway.app` or `http://127.0.0.1:8000` for local dev).
2. **Pairing Token:** Paste the token copied from your dashboard.
3. **PostgreSQL DATABASE_URL:** Paste the direct connection string to Railway PostgreSQL (`postgresql+psycopg://execution_agent:<password>@<railway-postgres-host>:<port>/railway?sslmode=verify-full`).
4. **Encryption Key (FERNET_KEY):** The application secret key used to decrypt user Kite tokens from the database.
5. **Zerodha Kite API Key & Secret (Optional):** Used for direct local KiteTicker WebSocket feeds.

Alternatively, supply them non-interactively:
```powershell
.\scripts\configure.ps1 -BackendUrl "https://<your-railway-api-subdomain>.up.railway.app" -PairingToken "<token>"
```

All sensitive credentials are automatically encrypted via Windows DPAPI into `config/credentials.enc`.

---

## 4. Pre-Flight Verification (`doctor.ps1`)

Before starting trading execution, run the diagnostic suite:
```powershell
.\scripts\doctor.ps1
```
A diagnostic report will be output:
```
=================================================================
 MATRIX MARKET LOCAL EXECUTION AGENT - DIAGNOSTIC REPORT
=================================================================
Device Name: Node-Lucille
Device ID:   147d3e17-7320-4aa4-9e32-e1d63b6643ea
Public IPv4: 157.51.80.121
API Target:  https://api-production.up.railway.app
-----------------------------------------------------------------
[PASS]   Python Runtime
[PASS]   Dependencies
[PASS]   Local Credential Protection (DPAPI)
[PASS]   Dedicated Public IPv4
[PASS]   Cloud Platform Connectivity
[PASS]   Device Pairing & Registration
[PASS]   Database Connectivity
[PASS]   Zerodha Kite API Configuration
-----------------------------------------------------------------
STATUS: ALL CRITICAL SYSTEMS HEALTHY [READY]
=================================================================
```

---

## 5. Starting & Managing the Execution Service

### Starting the Agent
```powershell
.\scripts\start.ps1
```
The agent starts in the background. The Process ID is saved to `agent.pid` and all stdout/stderr is written to `logs/agent_service.log`.

### Checking Live Status
```powershell
.\scripts\status.ps1
```
Displays running status, memory usage, CPU time, and the latest 10 log entries.

### Stopping the Agent
```powershell
.\scripts\stop.ps1
```
Sends a graceful shutdown signal. The agent releases its 30-second execution lease to the cloud platform and cleans up the PID file.

### Restarting the Agent
```powershell
.\scripts\restart.ps1
```

---

## 6. Updating the Agent

To update dependencies or pull the latest execution agent code without disturbing your encrypted credentials:
```powershell
.\scripts\update.ps1
```
This automatically backs up `config/` to `config_backup/`, refreshes dependencies, and validates health.
