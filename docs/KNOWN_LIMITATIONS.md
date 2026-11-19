# Known limitations and release blockers
The full original specification is not complete. This is a local paper and research evaluation, not a production live trading system.

Implemented: authenticated tenant-scoped accounts, invitations/reset flow, TOTP MFA and recovery codes, immutable strategies, independent persistent paper worker, audit/notifications, Decimal calculations, restricted broker REST reads, market directory, configurable research lab, saved OHLCV replays and charts.

Research is long-only, one position at a time, full-notional funded, with next-bar fills. Synthetic candles are fictional and never substitute for exchange prices or contract metadata. Uploaded dataset provenance, exchange calendar and actual timeframe cadence are not verified. Fees are user estimates, no realistic liquidity or futures margin model. Research runs do not activate paper-worker sessions. The paper worker remains one synthetic long-option entry per user session.

Still incomplete: licensed feeds and real contract ingestion; exchange calendars/options chains; broker WebSocket/postbacks; live OMS/reconciliation; futures/short-option risk and margin; trailing exits and shared funds; advanced portfolio analytics; distributed rate limits; RLS; tamper-evident audit; automated retention; external alerts; production TLS, backup scheduling/restore validation; comprehensive accessibility/security/load tests.

Docker/PostgreSQL concurrency and deployment are unverified on this host. Actual SMTP and broker authentication need authorized credentials. Invite delivery is trusted and does not separately prove email possession. Dependencies need reviewed deployment locks.

The vulnerable Kite SDK/Autobahn dependency was removed from the active runtime. The clean .venv audit on 2026-11-10 reported no known vulnerabilities (security/archive/python-dependency-audit-2026-11-10.json). Old .deps and the Nov 9 audit are historical; do not use that environment. The replacement is a narrow HTTP REST adapter, not the official SDK. No live order was placed; live flags and mutations remain blocked.
