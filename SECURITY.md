# Matrix Market - Security Architecture & Defense-in-Depth Whitepaper

This document details the security model, encryption standards, isolation boundaries, and risk mitigation strategies implemented across the **Matrix Market** distributed hybrid trading platform.

---

## 1. Security Architecture Principles

1. **Defense in Depth:** Multiple independent security barriers prevent unauthorized access or rogue execution.
2. **Zero Plaintext Secrets:** No passwords, broker tokens, or encryption keys are written in plaintext to persistent storage.
3. **Hardware & Profile Binding:** Local credentials on Windows are bound to the user's Windows SID and hardware Master Key via Windows DPAPI.
4. **Execution Fencing:** Monotonically increasing fencing tokens guarantee single-master execution, eliminating split-brain concurrency.
5. **No Open Inbound Ports:** The local execution agent makes only outbound TLS connections; no inbound ports or listening servers are opened on the local computer.

---

## 2. Credential Encryption with Windows DPAPI

On the local Windows execution machine, sensitive configuration items (`credentials.enc`) are encrypted using the Windows Data Protection API (`CryptProtectData`):

```c
DATA_BLOB blob_in;
DATA_BLOB blob_out;
CryptProtectData(&blob_in, L"MatrixMarketExecutionAgent", NULL, NULL, NULL, 0, &blob_out);
```

### Protection Guarantees:
- **Tied to User Account:** Only the logged-in Windows user account that encrypted the file can decrypt it.
- **Hardware Integration:** The key material is derived using Windows DPAPI and protected by LSASS (Local Security Authority Subsystem Service).
- **Offline Theft Resilience:** If an attacker copies the `credentials.enc` file to another computer or logs in as a different user on the same machine, `CryptUnprotectData` fails immediately.

---

## 3. Cloud Database & Connection Security

- **Enforced TLS:** All connections from the local execution agent to Railway PostgreSQL mandate TLS 1.3 with `sslmode=require`. Plaintext database connections are rejected.
- **Session Decryption:** User Zerodha access tokens stored in PostgreSQL are encrypted using Fernet (AES-128 in CBC mode with HMAC-SHA256). The local agent holds the `FERNET_KEY` inside its DPAPI vault to decrypt tokens in-memory only during trade cycles.

---

## 4. Single Active Leader Fencing (30s Distributed Lease)

To ensure that multiple machines cannot trade simultaneously:
```
  Local Agent A                 Cloud API Control Plane             Local Agent B
        |                                  |                              |
        |--- Acquire Lease (/lease) ------>|                              |
        |<-- OK (Token #101, Exp: 30s) ----|                              |
        |                                  |                              |
        | [TRADING ACTIVE]                 |<-- Acquire Lease (/lease) ---|
        |                                  |--- REJECTED (Held by A) ---->|
        |                                  |                              |
        |--- Voluntary Release (/release)->|                              |
        |<-- OK (Released) ----------------|                              |
        |                                  |                              |
        |                                  |<-- Acquire Lease (/lease) ---|
        |                                  |--- OK (Token #102, Exp: 30s)>|
        |                                  |    [TRADING ACTIVE]          |
```

If Agent A loses power or network connectivity without releasing its lease, the lease automatically expires on the cloud after 30 seconds. Agent B can then take over leadership cleanly.

---

## 5. Automated Credential Redaction & Log Security

The local execution agent incorporates regex-based log scrubbing (`agent/logging_config.py`):
- All database passwords in connection URLs (`postgresql://user:***@...`) are automatically replaced with `[REDACTED_DB_PASSWORD]`.
- All broker API keys, access tokens, and secret parameters are replaced with `[REDACTED_SECRET]`.
- Authorization headers (`Bearer ...`, `token ...`) are masked as `[REDACTED_AUTH]`.
- Log files rotate at 10 MB and maintain at most 5 historical archives.

---

## 6. Live Policy Safeguards & Default-Off Trading

- **Strict Environment Flags:**
  - `LIVE_TRADING_ENABLED=false`
  - `LIVE_FO_ENABLED=false`
  - `EXTERNAL_USER_LIVE_TRADING_ENABLED=false`
  By default, all live order submission flags remain strictly disabled unless explicitly authorized by the account owner.
- **Panic Kill-Switch:**
  The web dashboard provides an instant panic button (`POST /api/sessions/kill-switch` and `POST /api/positions/square-off-all`) that immediately transitions all active sessions to `EXITING` and aborts all pending entry orders.
