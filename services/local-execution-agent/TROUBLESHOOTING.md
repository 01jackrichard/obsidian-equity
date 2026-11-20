# Local Execution Agent - Troubleshooting & Diagnostics

This guide provides practical solutions for common operational issues encountered while installing, pairing, or running the Matrix Market Local Execution Agent.

---

## 1. Quick Diagnostic Checklist

Always start by running the built-in diagnostic tool:
```powershell
.\scripts\doctor.ps1
```
Examine the report output. Each check marked `[FAIL]` or `[WARN]` includes an immediate remediation action.

---

## 2. Common Issues & Solutions

### Issue 1: "DPAPI decryption failed (CryptUnprotectData error)"
- **Cause:** `config/credentials.enc` was encrypted by a different Windows user or on a different physical computer.
- **Solution:** Re-run the configuration script:
  ```powershell
  .\scripts\configure.ps1
  ```
  Enter your pairing token and database credentials. This re-encrypts the credentials for your current Windows user profile.

---

### Issue 2: "Cloud Platform Connectivity [FAIL] - Connection Refused"
- **Cause:** The agent cannot reach `api_origin`.
- **Solution:**
  1. Verify the `CLOUD_API_URL` set in `config/config.json`.
  2. If using Railway, ensure the URL starts with `https://` (e.g. `https://<your-railway-api-subdomain>.up.railway.app`).
  3. Update the API URL:
     ```powershell
     $env:PYTHONPATH = "services/local-execution-agent;services/api"
     .\.venv\Scripts\python.exe -m agent.main --set-api-url https://<your-railway-api-subdomain>.up.railway.app
     ```

---

### Issue 3: "Device is not yet paired [WARN]"
- **Cause:** No `agent_token` is saved in `credentials.enc`.
- **Solution:**
  1. Open your Web Dashboard -> **Execution Node**.
  2. Click **"Pair New Machine"** and copy the 32-character token.
  3. Pair the agent:
     ```powershell
     .\scripts\configure.ps1
     # Or directly:
     .\.venv\Scripts\python.exe -m agent.main --pair YOUR_PAIRING_TOKEN
     ```

---

### Issue 4: "PostgreSQL Database Connectivity [FAIL]"
- **Cause:** Incorrect `DATABASE_URL`, network timeout, or missing SSL requirement.
- **Solution:**
  1. Obtain the public TCP Proxy or connection string from Railway PostgreSQL service settings:
     `postgresql+psycopg://postgres:PASSWORD@proxy.railway.app:PORT/railway?sslmode=require`
  2. Re-configure the database URL:
     ```powershell
     .\.venv\Scripts\python.exe -m agent.main --set-db "postgresql+psycopg://postgres:PASSWORD@proxy.railway.app:PORT/railway?sslmode=require"
     ```
  3. Test connectivity with `.\scripts\doctor.ps1`.

---

### Issue 5: "Another execution agent currently holds active lease"
- **Cause:** A previous agent instance or another registered machine has a valid 30-second lease.
- **Solution:**
  1. Wait 30 seconds for the lease to automatically expire if the other machine was powered down.
  2. Or, log in to Web Dashboard -> **Execution Node**, locate the desired machine, and click **"Activate"**. This immediately revokes the lease from other machines and assigns active execution to the target device.

---

### Issue 6: "Zerodha GTT is not supported for exchange CDS"
- **Explanation:** Zerodha Kite Connect does not support GTT (Good-Til-Triggered) for Currency Derivatives (`CDS` / `BCD`).
- **Resolution:** The agent automatically handles Currency Derivatives via local market order monitoring and trailing stops. No action needed; this warning confirms the safety check is working as intended.

---

## 3. Log Inspection

To inspect live activity or review past errors:
```powershell
# View recent output
.\scripts\status.ps1

# View full execution logs
Get-Content -Tail 50 -Wait logs\agent.log

# View background process startup logs
Get-Content logs\agent_service.log
```
