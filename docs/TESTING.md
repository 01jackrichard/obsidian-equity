# Verification record — 2026-11-09

## Executed
- Python 3.15.2 local backend suite: **57 passed**, one Starlette/httpx deprecation warning; 4.65 seconds in the final run.
- Tests include exact and gap profit/loss thresholds; decimal validation and property-based P&L symmetry; state transitions; fills, cancellation and late fills; metadata validation/staleness/expiry; risk rejection; ambiguous matching; backtest causality; invitation replay; login lockout; reset replay and revocation; CSRF; cross-tenant identifiers; read-only role; idempotent starts; mismatched idempotency payload; partial-stop exits; disconnection/stale/manual-conflict faults; restart reconciliation; transaction rollback; live startup/adapter gates; encrypted SMTP outbox with mocked transport.
- Next.js 16.4.5 optimized Webpack build passed, including TypeScript and static generation (20 pages, dynamic dashboard routes).
- Fresh SQLite Alembic upgrade reached 0001; 10 tables including alembic_version; schema comparison matched current models.
- Local API health: database ok, worker healthy, paper mode, live false.
- Actual browser flow: local test invitation registration via HTTP; UI login; immutable strategy save; paper start; active session; emergency stop; verified COMPLETED and residual quantity zero; logout.
- Mobile dashboard at 390x844: navigation opened, overview rendered, content width 375 <= viewport 390; no horizontal overflow observed.
- Frontend production dependency audit: no known vulnerabilities reported.

## Not executed / limits
- Docker image/Compose boot and PostgreSQL migration/concurrent-worker validation: Docker/PostgreSQL unavailable on this host.
- Real SMTP, actual Kite login, broker reads, exchange data and any live execution: no credentials supplied; no live orders placed.
- Playwright source tests are supplied but were not run by an independent Playwright runner; UI verification used the available browser-control tool.
- Full accessibility audit, penetration test, load test, backup restore and exhaustive cross-browser regression remain pending.
- A passing suite does not prove production safety or zero defects.

Initial sandboxed test threads stalled; rerunning outside the sandbox passed. Initial Turbopack child-process startup failed; supported Webpack build succeeded and is now the package build script.

## November 10 verification
99 backend tests pass, including Supertrend prefix causality, ATR seeding, next-open fills, gap stops, stop-first OHLC ambiguity, risk-unit conversions, costs/capital rejection, metadata and Decimal validation, research tenant isolation, MFA enrollment/replay/recovery/policy, and HTTP broker error handling/no mutation. TypeScript and production build pass (22 static pages). Existing SQLite migrated to 0002. Clean .venv pip-audit: no known vulnerabilities. Browser replay integration additionally caught unexpected sample metadata in the request; fixed by explicitly selecting request fields.

Browser final check: synthetic replay completed with 4 closed trades, configuration saved, original saved replay reloaded, candlestick chart rendered, no browser console errors. QA member logged out, disabled and sessions revoked. Screenshot: screenshots/strategy-lab-2026-11-10.png.


## 14 November 2026 hardening verification
Backend: 148 passed (one existing Starlette/httpx deprecation warning). Gateway security and landing scroll Node harnesses passed. TypeScript and production build passed. Browser tests updated but not executed. See security/HARDENING.md.
