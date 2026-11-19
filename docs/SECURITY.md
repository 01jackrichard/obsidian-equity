# Security controls and remaining limits

## Current controls

- Random expiring HTTP-only session cookies; hashed server-side tokens; Argon2id passwords; invite-only registration; per-account lockout; MFA and recovery-code support.
- Authenticated mutations require the exact configured Origin plus the session CSRF token. Roles and tenant ownership are enforced by API dependencies and queries.
- Validation errors do not echo submitted inputs or exception context. Auth and error responses are not cacheable.
- Request bodies are limited to 8 MiB at both the Next.js gateway and API, including requests without Content-Length. Gateway upstream requests have a 30-second timeout and never follow redirects automatically.
- Client-supplied forwarding headers are stripped by the frontend gateway. Uvicorn trusts only explicitly configured proxy addresses; its image no longer uses wildcard proxy trust.
- Authentication rate-limiter storage is bounded at 10,000 source buckets. Unknown accounts incur password verification work instead of a fast nonexistent-user path.
- Browser pages get fresh CSP script nonces, object/base/frame restrictions, same-origin form and media rules, and no production unsafe-eval. Inline CSS remains permitted for existing motion components. A nonce-bearing page is dynamically rendered and not shared-cacheable.
- Remote origins must be HTTPS with secure cookies; malformed origin URLs and encryption keys fail validation. Broker credentials use the existing Fernet encryption implementation; this is not a key rotation.
- Active dependencies are locked/audited. Runtime images use non-root users. Local credentials, database files, backups, audit tools, test files and design history are excluded from build context where appropriate.

- New live exposure requires server live-trading permission, additional derivatives permission outside NSE equities, and external-user permission for non-owners. Both API session creation and worker entry enforce these flags; protective exits remain available.

## Important limits

This is hardening, not a penetration-test certification or a promise of complete security. No production host/network configuration was inspected or changed.

The in-process rate limiter is not distributed. When requests arrive via the frontend, the backend sees the proxy peer and may conservatively rate-limit multiple users together. Configure trusted gateway-level per-client throttling before scaling; do not restore arbitrary client-supplied X-Forwarded-For headers as a shortcut. Keep the API private and expose only the TLS gateway. Limit body-read time, request concurrency and connection duration at that gateway.

MFA is supported but not forced for existing users by this change. Set REQUIRE_MFA according to your onboarding policy. Existing sessions and credentials were preserved. Dependency audits cover known advisories at the audit date, not every possible issue.

Live execution, broker/exchange permissions, financial correctness, worker fencing, database access policies, backup retention, secret rotation, production TLS/HSTS, and incident recovery require deployment-specific review. Older documents that state all live calls are blocked may be stale; inspect current broker configuration and execution code before enabling anything.

## Handling credentials

Never log bodies, cookies, authorization headers, invitation/reset URLs, broker callback queries, or environment dumps. Store deployment keys in a managed secret store. Rotate only through an intentional procedure that revokes affected sessions/connectors and handles already-encrypted data; changing an encryption key alone makes existing ciphertext unreadable.

References: [Next.js CSP](https://nextjs.org/docs/app/guides/content-security-policy), [Uvicorn proxy settings](https://uvicorn.dev/settings/), [FastAPI HTTPS deployment](https://fastapi.tiangolo.com/deployment/https/).
