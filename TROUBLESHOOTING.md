# Matrix Market - Root Troubleshooting & Diagnostics Manual

This manual provides an exhaustive diagnostic reference for operators of the **Matrix Market** hybrid trading infrastructure.

---

## 1. Quick Diagnostic Decision Tree

```
Does the problem affect the Web UI, API, or Execution Agent?
│
├── WEB UI / FRONTEND (Next.js)
│   ├── "Connection Refused / 502 Bad Gateway" -> Check Railway 'web' service deployment logs.
│   └── "Failed to fetch / CORS error" -> Check NEXT_PUBLIC_API_URL or Railway public domain.
│
├── CLOUD API (FastAPI)
│   ├── "500 Internal Server Error" -> Check Railway 'api' logs; verify PostgreSQL connection.
│   └── "Origin Rejected (403)" -> Verify PUBLIC_ORIGIN matches the frontend domain.
│
└── LOCAL EXECUTION AGENT (Windows)
    ├── Run .\scripts\doctor.ps1
    ├── Check logs\agent.log
    └── See Section 2 below for specific error remediation.
```

---

## 2. Local Execution Agent Diagnostic Matrix

| Symptom / Error Message | Root Cause | Immediate Remediation |
|---|---|---|
| `[FAIL] Python Runtime` | Python < 3.10 or wrong python in PATH | Install Python 3.11/3.12 x64 and check "Add to PATH" |
| `[FAIL] Dependencies Missing` | Missing packages in virtual environment | Run `.\scripts\install.ps1` or `pip install -r requirements.txt` |
| `[FAIL] DPAPI Roundtrip Error` | User profile permissions or corrupted DPAPI keys | Run PowerShell as standard user (not elevated Administrator) |
| `[FAIL] Cloud API Refused` | Wrong `api_origin` or Railway API service offline | Run `python -m agent.main --set-api-url https://api-production.up.railway.app` |
| `[WARN] Device Unpaired` | No `agent_token` saved locally | Go to Dashboard -> Execution Node -> "Pair New Machine", run `.\scripts\configure.ps1` |
| `[FAIL] Database Refused` | Wrong connection string or missing `sslmode=require` | Use Railway TCP Proxy URL: `postgresql+psycopg://user:pass@host:port/db?sslmode=require` |
| `Another machine holds active lease` | Previous instance didn't release lease | Wait 30 seconds for auto-expiry, or click "Activate" on Dashboard |
| `Zerodha GTT not supported for CDS` | Kite limitation on Currency Derivatives | Working as designed; currency uses local monitoring |

---

## 3. Investigating Log Files

### Cloud Logs (Railway)
Use the Railway CLI or Dashboard to view service logs:
```bash
# Railway CLI logs
railway logs --service api
railway logs --service worker
```

### Local Agent Logs (Windows PowerShell)
```powershell
# 1. Inspect live stdout/stderr of the service
Get-Content -Tail 50 -Wait C:\Work\Webtrade\services\local-execution-agent\logs\agent_service.log

# 2. Inspect structured rotating logs
Get-Content -Tail 50 -Wait C:\Work\Webtrade\services\local-execution-agent\logs\agent.log

# 3. Search for recent errors in logs
Select-String -Path C:\Work\Webtrade\services\local-execution-agent\logs\agent.log -Pattern "ERROR", "EXCEPTION", "FAILED" | Select-Object -Last 20
```

---

## 4. Disaster Recovery & Emergency Procedures

If market conditions become erratic or an order fails unexpectedly:
1. **Trigger Panic Kill-Switch:**
   Click **"Emergency Square-Off All"** on the Web Dashboard (or issue `POST /api/sessions/kill-switch`).
2. **Stop Local Process:**
   ```powershell
   .\scripts\stop.ps1
   ```
3. **Inspect Zerodha Orderbook:**
   Log into Zerodha Kite web/mobile app directly to verify actual open positions and square off manually if required.
4. **Run Startup Reconciliation:**
   Restarting the agent automatically triggers `BrokerReconciliationEngine` to reconcile in-flight orders with Zerodha before resuming.
