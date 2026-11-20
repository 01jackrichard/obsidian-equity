# Local Execution Agent - Security Architecture & Credential Protection

This document outlines the security architecture, threat model, credential management, and isolation guarantees of the Matrix Market Local Execution Agent.

---

## 1. Threat Model & Security Principles

The local execution agent is designed with zero-trust defense-in-depth:
1. **No Plaintext Secrets on Disk:** Plaintext database URLs, Kite API secrets, and authentication tokens are never written to unencrypted configuration files.
2. **User-Profile Binding (Windows DPAPI):** Decryption is physically tied to the Windows user account and the machine's hardware Master Key.
3. **Automated Credential Redaction:** Every log message passes through regex filtering to mask tokens, passwords, and connection strings.
4. **Execution Fencing:** Leases prevent split-brain scenarios where two machines place contradictory orders for the same trading account.
5. **Least-Privilege Cloud Control:** The Cloud API only distributes single-use pairing tokens; agent tokens cannot modify user credentials or tamper with other tenants.

---

## 2. Windows DPAPI (Data Protection API)

On Windows, the agent utilizes native Windows DPAPI via `ctypes.windll.crypt32.CryptProtectData` and `CryptUnprotectData`:

```
  +-----------------------------------------------------------+
  |                   CREDENTIAL VAULT                        |
  |  DATABASE_URL, FERNET_KEY, AGENT_TOKEN, KITE_API_SECRET   |
  +-----------------------------+-----------------------------+
                                |
                                v
                Windows CryptProtectData() API
              (Bound to Local User SID + Machine GUID)
                                |
                                v
               [ config/credentials.enc (AES-CBC) ]
```

### Key DPAPI Properties:
- **No Hardcoded Keys:** The encryption key is derived directly from the user's Windows login credentials and system secrets managed by LSASS (Local Security Authority Subsystem Service).
- **Cross-Account Protection:** Even if another user on the same machine accesses `credentials.enc`, they cannot decrypt it.
- **Portability Notice:** If moving the folder to a new Windows PC, `credentials.enc` must be re-configured using `.\scripts\configure.ps1` because DPAPI keys do not cross machine boundaries.

---

## 3. Log Scrubbing & Redaction

The agent logger (`agent/logging_config.py`) installs a custom `RedactingFormatter` that applies regex filters before any log line is flushed to disk:

- **Tokens & Keys:** Matches `token=[a-zA-Z0-9_\-]+`, `api_key=...`, `secret=...` and replaces with `[REDACTED_SECRET]`.
- **Database URLs:** Matches `postgresql(\+[a-z]+)?://.*?:(.*?)@` and redacts password fields to `[REDACTED_DB_PASSWORD]`.
- **Authorization Headers:** Replaces `Bearer ...` and `token ...:...` with `[REDACTED_AUTH]`.

Logs rotate automatically at **10 MB** with a maximum retention of **5 backup files**, preventing unbounded disk consumption.

---

## 4. Single-Active Leader Fencing

To ensure that two machines cannot trade concurrently:
1. When Machine A starts, it requests an execution lease: `POST /api/agent/lease/acquire`.
2. The Cloud API issues an incrementing **Fencing Token** valid for **30 seconds**.
3. Machine A renews this lease every **15 seconds**.
4. If Machine B attempts to acquire the lease while Machine A's lease is active, the Cloud API rejects Machine B.
5. If Machine A crashes or loses connectivity for > 30 seconds, the lease expires, allowing Machine B to take over without risk of duplicate order execution.
6. Database-level advisory lock (`72193624`) prevents intra-database transaction collisions.

---

## 5. Network Security & IP Whitelisting

- **TLS 1.3 Encryption:** All outbound traffic (to Railway API, Railway PostgreSQL, and Zerodha Kite Connect) uses HTTPS / TLS with strict certificate verification (`sslmode=require` on PostgreSQL).
- **Dedicated Public IPv4:** Zerodha requires registered IP whitelisting for Kite Connect API calls. The local agent resolves its outbound IPv4 and displays it on the web dashboard to ensure it matches the Zerodha developer portal.
- **No Inbound Open Ports:** The local agent operates strictly via outbound connections; no inbound HTTP ports or firewall holes are opened on your Windows machine.
