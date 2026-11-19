# Security and organization review — 14 November 2026

## Changes completed

- Removed approximately 290 MiB of obsolete dependency trees, scratch utilities, caches and unused UI sources. Removed 21 unused JavaScript dependency packages. See cleanup-manifest.json for recorded deletions.
- Grouped design records in docs/design, audit evidence in docs/security, and isolated audit tooling in .tools/audit. Original branding assets moved out of public delivery into docs/design/source-assets. Source rollback archives are retained in ignored backups/.
- Added per-request script CSP nonces, dynamic non-cacheable HTML, production script restrictions and response headers. Inline styles remain permitted for the existing animation components.
- Added bounded 8 MiB gateway/API request bodies, upstream timeouts, forwarding-header stripping, generic validation errors, and non-cacheable error responses.
- Bounded authentication throttle storage and added password verification work for unknown accounts. Remote deployments now require HTTPS and secure cookies; malformed origins/encryption keys fail validation.
- Removed wildcard proxy trust from the API image; locked Python runtime dependencies; tightened CI permissions and build-context exclusions.
- Enforced existing server live-trading flags at session creation and worker entry. NSE equities require live_trading_enabled; other markets/exchanges additionally require live_fo_enabled. Non-owner accounts additionally require external_user_live_trading_enabled. These checks do not block protective exits for existing positions. No flag or broker setting was enabled by this review.

## Verification

- Backend: 148 tests passed. One existing Starlette/httpx deprecation warning remains.
- Frontend gateway/CSP regression harness: passed.
- Landing scroll regression harness: passed.
- TypeScript and production Next.js build: passed; nonce-bearing pages render dynamically.
- Production HTTP inspection: landing, login, terms and dashboard responses had matching script nonces, fresh nonces between requests, and no production unsafe-eval or X-Powered-By header.
- Python runtime audit and Node production audit: no known vulnerabilities reported at review time. Reports are stored alongside this document. pip check passed.
- Updated obsolete browser-test headings. Browser visual/end-to-end tests were not run because supported browser inspection was unavailable.

## Preserved and remaining work

Local credentials, databases, accounts, broker configuration, dashboard design and Access Terminal animation were preserved. The Railway deployment was not changed. The project is currently located at C:/Work/Webtrade.

This review does not establish complete security. Production proxy isolation, distributed per-client throttling, enforced MFA policy, TLS/HSTS, secret rotation, backups/recovery and live-execution correctness still require deployment-specific validation. Existing settings may intentionally disable live entries; the application now enforces them. See ../SECURITY.md for operational limitations. Dependency audit results cover known advisories, not every vulnerability.
