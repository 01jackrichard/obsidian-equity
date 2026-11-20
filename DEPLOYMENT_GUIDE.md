# Matrix Market - Railway Cloud + Local Agent Deployment Guide

This guide describes how to configure, deploy, and verify the two halves of the **Matrix Market** trading system:
1. **Railway Cloud Cluster:** Frontend (`web`), Backend API (`api`), Database (`Postgres`), and Background Worker (`email-worker`).
2. **Local Windows Trading Machine:** Dedicated execution engine running on Windows with dedicated static IPv4.

---

## 1. Railway Cloud Deployment Preparation

The cloud services remain hosted in your existing Railway project: `matrix-market`.

### Environment Variables Checklist (Railway Cloud)

#### Service: `api`
| Variable | Value / Description | Sensitive? |
|---|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` | Yes |
| `ENCRYPTION_KEY` | 32-byte Fernet key for user Kite access tokens | Yes |
| `PUBLIC_ORIGIN` | `https://YOUR-WEB-DOMAIN.up.railway.app` | No |
| `SECURE_COOKIES` | `true` | No |
| `LIVE_TRADING_ENABLED` | `false` (default off for safety) | No |
| `LIVE_FO_ENABLED` | `false` | No |
| `EXTERNAL_USER_LIVE_TRADING_ENABLED` | `false` | No |

#### Service: `web`
| Variable | Value / Description | Sensitive? |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `https://YOUR-API-DOMAIN.up.railway.app` | No |

#### Service: `Postgres`
- Ensure **TCP Proxy** is enabled in Railway PostgreSQL settings to allow the local Windows machine to connect securely via TLS from outside Railway.
- Note the public connection string:
  `postgresql+psycopg://postgres:PASSWORD@proxy.railway.app:PORT/railway?sslmode=require`

---

## 2. Local Windows Node Deployment

### Setup Instructions for Operator:
1. Install Python 3.10+ on the local Windows machine.
2. Clone or copy `services/local-execution-agent/` to `C:\Work\Webtrade\services\local-execution-agent`.
3. Open PowerShell:
   ```powershell
   cd C:\Work\Webtrade\services\local-execution-agent
   .\scripts\install.ps1
   ```
4. Pair with Cloud:
   - Visit `https://YOUR-APP.up.railway.app/dashboard/devices`.
   - Click **"Pair New Machine"** -> Copy pairing token.
   - Run `.\scripts\configure.ps1` and enter pairing token + Railway PostgreSQL URL.
5. Verify:
   ```powershell
   .\scripts\doctor.ps1
   ```
6. Start Service:
   ```powershell
   .\scripts\start.ps1
   ```

---

## 3. Zerodha Kite Connect IP-Whitelisting

1. Note the **Public IPv4** address reported by `.\scripts\doctor.ps1` or displayed on the dashboard for your active machine.
2. Navigate to [Zerodha Kite Developer Apps](https://developers.kite.trade/apps).
3. Select your active Kite app.
4. Set the **IP Whitelist** field to your dedicated public IPv4 address.
5. Save changes.

---

## 4. Rollback & Failover Strategy

If the local Windows machine loses power or internet connectivity:
1. **Cloud Safety:** If no heartbeat or lease renewal is received for 30 seconds, the cloud marks the device `OFFLINE` and expires the execution lease.
2. **Failover to Secondary Machine:**
   - On your laptop, open the Web Dashboard.
   - Click **"Activate"** on the backup machine.
   - Run `.\scripts\start.ps1` on the backup machine.
   - The backup machine starts, runs `recovery.py` to reconcile existing broker orders, and resumes trading seamlessly.
3. **Rollback to Railway Worker:**
   - If local execution is ever temporarily unavailable, the existing Railway `worker` service remains intact in your Railway project and can be re-enabled at any time without database changes.
