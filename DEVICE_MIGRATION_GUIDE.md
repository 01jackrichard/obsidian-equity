# Matrix Market - Multi-Machine Portability & Device Migration Guide

This guide details how to seamlessly migrate your automated trading execution engine from one Windows machine (e.g. desktop) to another (e.g. Lenovo LOQ laptop, travel computer, or dedicated trading mini-PC) **without re-deploying your website, database, or modifying cloud infrastructure**.

---

## 1. Why Migration is Zero-Downtime & Seamless

In the Matrix Market architecture:
- **Cloud State:** All user profiles, strategy templates, trade logs, and Zerodha OAuth connections reside safely in Railway PostgreSQL.
- **Stateless Execution:** The local execution agent is an execution container. It fetches active sessions directly from PostgreSQL upon startup.
- **Fenced Leader Election:** Two computers can both have the agent installed. The Cloud Dashboard allows you to switch active leadership with a single click.

---

## 2. Step-by-Step Migration to a Secondary Machine

```
  Existing Machine (Desktop)                       Secondary Machine (Lenovo LOQ)
  Status: ACTIVE LEADER                             Status: NOT YET INSTALLED
           |                                                    |
           | [1. Install Agent on Secondary Machine] ---------> |
           |                                                    |
           | [2. Generate Pairing Token on Web Dashboard] ----> |
           |                                                    |
           | [3. Run .\scripts\configure.ps1 on Secondary] ---> |
           |                                                    |
           | [4. Web Dashboard: Click "Activate" on Secondary Machine]
           |                                                    |
           v                                                    v
  Status: STANDBY (Paused)                          Status: ACTIVE LEADER (Executing)
```

### Step 1: Copy or Clone the Repository to the New Machine
Copy the project folder to the new Windows computer:
```powershell
# Target location:
C:\Work\Webtrade
```

### Step 2: Run the Automated Installer
Open PowerShell on the new computer:
```powershell
cd C:\Work\Webtrade\services\local-execution-agent
.\scripts\install.ps1
```
This builds an isolated virtual environment (`.venv`) and installs all dependencies.

### Step 3: Generate a Pairing Token
1. Open your web browser and navigate to:
   `https://YOUR-APP.up.railway.app/dashboard/devices`
2. Click **"Pair New Machine"**.
3. Copy the 32-character single-use pairing token.

### Step 4: Configure & Secure Credentials
In PowerShell on the new computer:
```powershell
.\scripts\configure.ps1
```
- Paste the **Pairing Token**.
- Provide the **Railway PostgreSQL DATABASE_URL** (with TLS).
- Provide your **FERNET_KEY**.
All sensitive credentials are encrypted using the new computer's Windows DPAPI vault.

### Step 5: Verify Health Diagnostics
```powershell
.\scripts\doctor.ps1
```
Confirm that all checks pass with `[PASS]`.

### Step 6: Activate as the New Leader
1. On your Web Dashboard (**Execution Node** page), you will see the new computer listed.
2. Click the green **"Activate"** button next to the new computer.
3. The cloud control plane immediately revokes the active lease from the old computer and assigns it to the new computer.
4. Start the background service on the new computer:
   ```powershell
   .\scripts\start.ps1
   ```

### Step 7: Update Zerodha Kite IP Whitelist (If Public IP Changed)
If the new computer is on a different internet connection with a different public IPv4 address:
1. Note the **Public IPv4** displayed for the machine on the dashboard (or output by `.\scripts\doctor.ps1`).
2. Log in to [Zerodha Developer Console](https://developers.kite.trade/apps).
3. Update your Kite app's **Redirect URL** / **IP Whitelist** with the new static IP address.

---

## 3. Graceful Decommissioning of Old Machine

On the old machine:
```powershell
# Stop background process
.\scripts\stop.ps1

# (Optional) If you want to wipe local credentials from the old machine:
.\scripts\uninstall.ps1
```
Choose `y` to remove `config/credentials.enc`. The old device can also be permanently revoked on the Web Dashboard by clicking **"Revoke"**.
