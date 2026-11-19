# HERMES MARKET — engineering report
Date: 2026-11-10. Release: 0.2.0 paper and research evaluation.

## Outcome
Implemented a functioning Next.js/FastAPI monorepo with durable local paper execution. **The full supplied specification is not complete, and this release is not approved for production or live financial operation.**

## Built and working
- Original restrained graphite/sage design, animated React Three Fiber orbital landing object with reduced-motion/non-WebGL fallback.
- All requested public routes and 26 dashboard navigation destinations. Unsupported data-dependent tools display explicit unavailable states rather than invented values.
- Invite registration, Argon2id login, opaque cookie sessions, CSRF/origin checks, lockout, role/resource authorization, session revocation, one-time password-reset tokens and encrypted SMTP outbox with bounded retries.
- Strategy form and typed backend validation; immutable saved configurations and session snapshots; no default entry signal.
- Independent paper worker with durable sessions, synthetic ticks, partial fills, slippage, estimated fees, target/loss/time/emergency exits, stale-data pause, fault injection and recovery reconciliation. PostgreSQL transaction advisory fencing is implemented; local execution used SQLite with one worker.
- Per-user audit, orders, trades, notifications and journal records. Backend tenant predicates are tested.
- Exact Decimal domain calculations, metadata import validator, distinct exposure primitives, postback checksum primitive, ambiguous-order matching primitive and causal next-bar replay core.
- Restricted Kite REST read adapter and owner-bound callback architecture with encrypted token storage. Live placement/modification/cancellation unconditionally reject. Any live environment flag true fails startup.
- Frozen initial migration, Dockerfiles, Compose, reverse-proxy reference, encrypted-backup script and operating guides.

## Validation
99 backend tests passed. Frontend production Webpack build and TypeScript passed. Fresh SQLite migration/schema comparison passed. Browser login/configuration/start/stop/reconciliation/logout passed; mobile navigation and layout checked. See TESTING.md for evidence and unexecuted checks. A local UI screenshot is in screenshots/dashboard.png. The temporary test account has been disabled and its sessions revoked; its synthetic audit history is retained.

## How to deploy locally
Follow README.md. Copy .env.example, configure a strong DB password and DATABASE_URL, run `docker compose up --build -d`, bootstrap the first owner with the invitation CLI, register privately, then sign in. The default Compose port is loopback-only. No real credentials or default owner password are committed.

## Environment / external requirements
Required for Compose: POSTGRES_PASSWORD, DATABASE_URL, PUBLIC_ORIGIN. Redis URL is reserved for non-authoritative future coordination. SECURE_COOKIES must be true for HTTPS deployments. Keep LIVE_TRADING_ENABLED, LIVE_FO_ENABLED and EXTERNAL_USER_LIVE_TRADING_ENABLED false.
Optional owner-only broker setup: KITE_API_KEY, KITE_API_SECRET, KITE_EXPECTED_USER, KITE_OWNER_USER_ID, ENCRYPTION_KEY. Optional email: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM and ENCRYPTION_KEY. No provider accounts are required for synthetic paper mode.
Future broker data needs an individually authorized Zerodha account/app and appropriate plan; official pricing reviewed lists Connect at ₹500/month for streaming/historical data. Third-party permissions, static egress arrangements, exchange approvals and common-display data licensing remain unconfirmed.

## Material incompleteness / blockers
- Live trading is disabled by design and lacks a production OMS, distributed per-account quotas, live reconciliation, WebSocket/postback ingestion and full operational controls.
- No licensed feed, validated live contract store, exchange calendar or options chain UI; metadata primitives do not constitute a completed live instrument service.
- Research lab now supports saved synthetic/uploaded OHLCV replay, Supertrend, candlestick/equity/drawdown charts and trade history. Licensed historical ingestion and portfolio analytics remain unfinished.
- RLS, shared rate limiting, tamper-evident audit, automated retention/deletion and external critical alerts remain unfinished. Trusted invitation delivery substitutes for separate email verification in the initial account flow.
- No actual Kite/SMTP validation; Docker/PostgreSQL runtime, TLS, backup restore, external onboarding and production security review are unverified.
- Futures, short options, multi-entry strategy logic, trailing stops and shared-account capital allocation are disabled or absent. Paper support is one explicit long synthetic option entry per user session.

See KNOWN_LIMITATIONS.md and COMPLIANCE_CHECKLIST.md. No claim of zero errors, guaranteed returns, guaranteed stop execution or production safety is made.

## Implementation phase status
1. Inspection: complete (workspace initially empty; no existing work overwritten).
2. Architecture: paper architecture implemented and documented; live architecture remains gated.
3–4. Design/public website: implemented and built; full animation/accessibility QA incomplete.
5. Backend: core account and paper data workflows implemented; remaining security controls listed above.
6. Dashboard: routes and core API-backed views implemented; data-provider and advanced tools explicitly unavailable.
7. Engine: restricted deterministic paper workflow implemented/tested; full strategy/risk model set incomplete.
8. Zerodha: adapter/authentication architecture implemented; credential-dependent verification and live infrastructure incomplete.
9. Testing: local backend/build/migration/browser checks completed; full acceptance matrix not satisfied.
10. Deployment: local configuration and documentation prepared; production deployment/approval not performed.


## November 10 additions
Sketch-inspired Markets/News navigation and research lab; immutable configuration and saved replay inputs; causal Wilder ATR/Supertrend; next-open fills and conservative stop-first bars; configurable points/rupees/percent limits; TOTP MFA/recovery and migration 0002. Clean virtual environment audit has no known vulnerabilities after removing Kite SDK/Autobahn. Browser QA found and fixed extra sample metadata leaking into the strict replay request. Owner invitation prepared privately; password setup remains user-controlled.
