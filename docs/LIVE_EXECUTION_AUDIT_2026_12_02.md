# Live execution audit and repair status

Date: 2 December 2026; runtime follow-up: 3 December 2026 (IST). Repository: `C:\Work\Webtrade`. A local `C:\Webtrade` junction now points to this repository to restore tools using the supplied workspace path.

**Status: partial implementation, not production-ready.** This is an evidence-based interim engineering report, not certification that the requested complete rebuild is finished. No real orders were submitted, no live switch was enabled, and no Railway configuration was changed. The December 3 follow-up inspected production PostgreSQL with read-only transactions and Railway through the user's browser. Existing Git worktree was clean before edits. The existing UI layout and user data were preserved; only direct-order request handling changed in the frontend.

## December 3 runtime findings

**December 5 scope correction from the user:** this computer is the development laptop, not the live execution laptop. Its stopped process, task settings, public IP mismatch, and local logs must not be used to diagnose the actual trading laptop. No inspection of the real execution laptop has been completed. Cloud/database observations below remain timestamped historical observations, not current readiness checks.

- Railway API active deployment: November 30, 13:52 IST; cloud worker: November 30, 08:00 IST. Both show US East and one replica. The December 2 local changes are not deployed.
- Production `order_intents` table is absent. The new durable journal migration and coordinated release remain outstanding.
- No local Python execution-agent process was running when inspected. Windows task `MatrixMarketExecutionAgent` was Ready, with no triggers and no restart attempts configured. Its launcher detaches the process, so a successful task result does not establish agent health.
- Current public IPv4 differed from the configured whitelist. Previous local logs repeatedly report that mismatch, plus database disconnection and DNS failures. No whitelist was altered.
- The stored broker connection expiry was December 3, 06:00 IST, already past at inspection. Broker reauthentication remains required; this is stored expiry evidence, not a new broker login test.
- Four production sessions have `MANUAL_INTERVENTION_REQUIRED`. This is unresolved application state, not proof of current broker exposure; reconcile against broker evidence before resuming.
- `/api/health` reports the `paper-worker` heartbeat. Its green worker status does not prove that a laptop holds a valid lease or can execute live orders. Local diagnostics also overstate HTTP 200 as overall cloud health. Reporting fixes remain outstanding.
- Railway worker logs show repeated quote calls and a 20-day historical candle request for the same instrument roughly every 2–3 seconds in the inspected December 3, 01:35 IST interval. Source inspection confirms historical retrieval inside each market snapshot. Candle-fetch optimization remains outstanding; no live execution latency improvement has been measured.
- Railway displays a trial balance warning: 10 days or $1.78 remaining. Continuous production availability needs an adequately funded hosting plan.
- Railway plugin discovery confirms installed and enabled. Even after the explicit plugin mention, this chat's callable tool inventory contains no Railway operations; no Railway skill file was found in its newly available cache directory. These runtime findings came from browser, HTTPS health, local diagnostics, and read-only database checks, not Railway plugin operations.

Local validation previously completed: 265 Python tests passed; frontend typecheck and production build passed. These results do not validate the deployed Railway-to-laptop-to-broker path. No production deployment, real-money order, or account-wide cancellation was performed.

## December 5 additional code repairs

### Execution latency and stop-loss follow-up

- Immediate/price-only entries without volume/fundamental filters, existing positions, and pending orders use a quote-only Kite snapshot. Historical downloads and public candle fallback no longer sit ahead of those live evaluations. Indicator-dependent entries retain their candle requirements.
- The local loop subtracts processing time from its configured interval instead of adding a full sleep after every cycle.
- Stop-request flags are applied before the strategy cycle; queued direct entries run after existing-position evaluation.
- Real-market stop-loss and protective GTT loss-distance calculations use the tighter of maximum loss and per-trade loss, matching the synthetic execution policy.
- A simulated start -> wait below threshold -> entry fill -> tighter stop-loss -> exit fill regression passes. Separate tests forbid historical/public network calls on the quote-only path for both WebSocket and REST prices.
- Full suite after the initial latency patch: 282 passed (33.76 seconds). This establishes mocked behavior, not measured live broker latency. No zero-delay guarantee is made; database round trips, the configured polling interval, network outages and broker acknowledgement time remain relevant.

- API shutdown checks retain manual-intervention sessions and independently persisted unresolved intents, including intents whose parent session transaction rolled back. Queries remain user-scoped.
- Broker timeout, expired authentication, malformed orders/positions, missing quantities, and nonterminal order statuses prevent a clean shutdown result. Broker evidence is marked checked only after both reads validate. Existing explicit stop-with-exposure confirmation remains available.
- Device status rejects future heartbeat timestamps. Public health explicitly identifies the paper worker and does not claim live readiness; malformed/naive/future worker timestamps report unavailable rather than failing the endpoint or reporting healthy.
- Local connectivity diagnostics distinguish API/database reachability from live execution readiness.
- Explicit unavailable futures/options expiries no longer fall back to a different expiry in Kite instrument resolution. This covers index, commodity, and currency contracts.
- These changes are local only. No trading-machine settings, Railway deployment, live switches, or real orders were changed. Historical-data caching, complete durable GTT/mutation recovery, and PostgreSQL failover validation remain outstanding.
- Validation after these repairs: the complete API and local-agent Python suite passed **279 tests in 39.95 seconds**, with one existing Starlette/httpx deprecation warning. `git diff --check` passed. The 14 additional cases exercise broker-evidence failures, account isolation, unresolved recovery state, malformed/future heartbeats, and exact contract expiry. These are offline/mock regressions, not an actual broker execution certification.

## Original architecture verified from code

```mermaid
flowchart TD
  UI[Next.js dashboard] --> API[FastAPI main.py and agent_api.py]
  API --> DB[(SQLAlchemy database)]
  API -->|direct order when no registered device| Kite[Kite REST API]
  Cloud[app.worker cloud process] -->|run_once and advisory transaction lock| DB
  Laptop[Local ExecutionManager] -->|lease renewal and telemetry| API
  Laptop -->|same app.worker.run_once| DB
  Laptop -->|separate direct-order and kill-switch paths| Kite
  Cloud -->|conditionally permitted strategy orders| Kite
  Laptop --> Feed[KiteWebSocketFeed]
  KiteWS[Kite WebSocket] --> Feed
  Feed --> Cache[In-memory price cache]
  Cache --> Market[market_feed snapshots with REST fallback]
  Market --> Eval[worker strategy and software exit evaluation]
  Eval --> Kite
  Kite -->|polled order history| Eval
  Eval -->|session JSON and records| DB
  DB --> API
  API --> UI
```

The original code review described Railway plus a Windows agent without inspecting runtime infrastructure. The December 3 findings above supersede that limitation where explicitly stated. Docker Compose defines Postgres 17, Redis, migration, API, worker, email-worker, and web services. Some older architecture documents say Postgres 16 and contain stronger safety claims than the implementation supports.

### One trade through the implementation

1. Dashboard creates a strategy and trading session through FastAPI. Session configuration and state are stored in SQLAlchemy tables.
2. Local `ExecutionManager._execute_tick` obtains a cloud lease and calls the shared `worker.run_once`. The separate cloud worker also calls this function. PostgreSQL execution cycles use advisory transaction lock `72193624` and session row locks.
3. `worker._step_real_market` obtains a market snapshot, evaluates configured entry conditions and policy, and calls `_execute_kite_market_order`.
4. The helper searches today's broker orders by tag, checks ownership, submits, then polls order history up to three times with 150 ms sleeps. Broker tags are lookup hints, not an idempotency guarantee.
5. The outer cycle persists entry quantities and session state. The same engine evaluates software exits and optionally creates a GTT through `gtt_helper`.
6. An exit submits or adopts an order, consumes cumulative fill information, and updates session quantities. Before this patch, the final reconciliation compared application quantity with itself. The new gate also requires broker trades and a matching flat net position before completion.

### Failure boundaries

| Boundary | Observed behavior and limitation |
|---|---|
| Browser to API | HTTPS/API and dashboard polling; direct-order request can wait up to 12 seconds for an agent result. A timeout is not proof no order exists. |
| Agent to API | Lease renewals and heartbeats. Loss of ownership suppresses execution ticks, including software position monitoring. |
| Agent to database | Remote database transactions; database outage prevents state persistence. |
| Process to broker REST | Ten-second HTTP timeout. Broker side effects cannot be rolled back with the surrounding database transaction. |
| Broker WebSocket to cache | In-memory cache, reconnect and resubscription. Text order events are not integrated into persistent order state. |
| Laptop shutdown or sleep | Software monitoring stops. GTT is not universal protection or proof of exit execution. |
| Deployment overlap | Shared strategy transactions have PostgreSQL locking; separate direct-order paths are not covered by the same mechanism. SQLite tests do not establish PostgreSQL concurrency safety. |

## Root causes and repairs

| Severity | Finding and evidence | Implemented change |
|---|---|---|
| Critical | `worker._verify_execution_ownership` rejected only a database epoch lower than the process epoch, permitting a stale process epoch. | Require exact equality when an epoch is supplied; regression covers lower, equal, and higher values. Missing epoch handling remains a blocker. |
| Critical | `_execute_kite_market_order` replaced zero reported fills with requested quantity for COMPLETE updates. | Reject inconsistent completion evidence and require a confirmed positive fill price. |
| Critical | Final exit handling applied cumulative exit quantity again after partial fills and set quantity to zero unconditionally. | Account for incremental fills, retain residual quantity, and calculate P&L from changes in cumulative fill notional. Legacy partial-exit records lacking the prior average require manual reconciliation. |
| Critical | Live completion used `reconcile(application_quantity, application_quantity, ...)`. | Require matching exit-trade quantity, deduplicated trade IDs, and a flat matching broker net position. Missing/unavailable/conflicting evidence yields `EXIT_RECONCILIATION_REQUIRED`, not COMPLETED. |
| High | `run_once` marked all command kinds done, including agent direct-order and broker kill-switch commands. | Leave those queues for their owning handlers. This fixes lost commands, not the handlers' crash/concurrency safety. |
| High | `KiteAdapter._request` classified malformed responses, HTTP protocol failures, and server errors on broker mutations as ordinary failures. | Classify these as ambiguous, including GTT mutations; reject missing order acknowledgements; never retry within the adapter. Explicit client errors still retain ordinary error handling. |
| Critical | `KiteWebSocketFeed` divided every segment price by 100. | Use official SDK segment scaling for CDS, BCD and NCO. |
| High | Cached prices were usable after disconnect, negative cache age was accepted, and full-packet exchange timestamps were ignored. | Reject disconnected/future/stale cached prices; parse exchange timestamps; reject older exchange updates; reject unsupported packet sizes and nonpositive prices. |
| High | WebSocket exception and raw text logs could contain connection URLs or account details. | Log exception class and generic text-update notification instead of raw payloads; add bounded reconnect jitter. |

## Architecture after this patch

```mermaid
flowchart TD
  UI[Existing dashboard with stable direct-order request key] --> API[FastAPI control plane]
  API --> DB[(Existing database and command queue)]
  API -. no order submission .-> API
  Owner[Leased local ExecutionManager] -->|account and fencing checks| DB
  Owner --> Strategy[Shared strategy and exit engine]
  Owner --> Direct[Direct-order command consumer]
  Strategy --> Journal[Independent committed order intent]
  Direct --> Journal
  Journal -->|one claimed signal| Broker[Kite REST]
  Broker -->|acknowledgement or unknown outcome| Journal
  WS[Kite WebSocket order events] --> Journal
  Journal -->|monotonic fill evidence| Strategy
  History[Kite order history and recovery reads] --> Journal
  Strategy -->|trades and flat position confirmation| Closed[Completed trade]
  Emergency[Emergency request] -->|strategy-owned exit request only| Strategy
  Journal --> Diagnostics[Owner-scoped execution and event APIs]
```

Strategy and direct-order submissions now share `order_intents.submit_once`. Database uniqueness on `(account, signal_id)` claims a logical submission. The intent commits on an independent connection before the broker call; an outer strategy rollback cannot erase it. A claimed intent is never automatically submitted again. Replay returns the saved order ID or reconciles an exact tag, instrument, side, quantity, product and order-type match. Missing or conflicting evidence remains unresolved. Account-level unresolved submissions block new entries; known protective exits remain eligible for their own unique claim.

The API no longer submits direct orders itself. The local agent consumes persisted commands, validates its account-scoped lease and fencing epoch, and uses the same journal. Stable direct-order idempotency keys have database uniqueness and request-fingerprint validation. The existing dashboard preserves a request key across uncertain retries and prevents simultaneous clicks; backend constraints provide the safety guarantee.

Cloud processes cannot execute live strategy steps without a local device lease. Every strategy-side placement, modification, cancellation and GTT mutation rechecks ownership through `OwnedBroker`. Emergency broker-wide flattening was removed; manual orders and unfamiliar aggregate positions are not touched. Existing strategy exit handling remains responsible for confirmed closing.

WebSocket order events update journal state monotonically, ignoring unrelated accounts and manual orders. Streamed evidence can attach an order ID before the HTTP response arrives. The three-read/150 ms polling burst was removed; one order-history read is used when fresh stream evidence is unavailable. This is a code-level reduction in calls and sleeps, not a measured production latency result.

Startup recovery acquires ownership before work, reconciles saved intents, restores known order references, records unresolved incidents, and withholds the normal execution loop if recovery fails. It does not automatically resubmit uncertain intents or resume manual-intervention sessions. Manual-intervention sessions no longer count as safe-to-stop completed work in the agent loop.

## Production blockers still present

1. **PostgreSQL concurrency remains unverified in this environment.** Mock/SQLite tests cover uniqueness, concurrent claims, independent transaction rollback and crashes. Neither PostgreSQL client/server nor Docker was available for a real PostgreSQL overlap test. Production uses advisory locks and row locks; those guarantees must be exercised on the deployment database version before enabling trading.
2. **Legacy cutover requires explicit reconciliation.** Old orders may predate the journal. `EXECUTION_JOURNAL_READY` defaults to false and blocks new entries until migration 0003, grants, and legacy order/position reconciliation are complete. Do not set it merely because migrations succeeded.
3. **GTT creation and modifications do not yet have a complete durable mutation journal.** GTT cancellation uncertainty now blocks competing exits, including the trigger-during-delete race. GTT creation crash windows, protection resizing, and all segment/product eligibility still require work. Automatic recovery cannot guarantee protection for every partial fill.
4. **Partial-fill handling still needs a full audit.** Incremental exit accounting and pending entry cancellation are corrected and tested. Every cancelled/rejected residual-fill path, long-running partial fills, and broker-side protective quantities still need exhaustive verification.
5. **Risk and rate controls remain incomplete.** Existing policy checks and unresolved-submission blocking do not replace verified aggregate exposure, daily order count, open-position limits, market calendars, and per-account broker rate budgets across all mutations.
6. **Session lifecycle and security review remain incomplete.** The journal and diagnostics are owner-scoped and do not persist credential fields from stream events. Full token-expiry suspension, repository/history secret scanning, deployed database permissions and production session settings still require verification.
7. **Recovery is conservative rather than fully automatic.** Unresolved/manual-intervention executions retain incidents and do not resume automatically. Restoring references is not proof all unknown broker positions have been classified. Legacy `BrokerReconciliationEngine` is not the authoritative recovery implementation; the active manager uses the journal recovery path.
8. **No measured end-to-end production latency baseline.** No live broker telemetry, real-market fault rehearsal or Railway/laptop network comparison was collected.
9. **No production deployment or operational configuration was verified.** Actual Railway replicas, Windows service supervision, authentication, alerts and broker protection remain manual checks.

The broker-flat completion gate is intentionally conservative: overlapping manual positions or multiple exit orders may require operator reconciliation. It never closes unfamiliar exposure. Missing evidence raises manual intervention rather than claiming a closed trade.

## Files and migrations

Production changes:

- `services/api/app/order_intents.py` (new): durable claims, reconciliation, monotonic broker events, startup recovery, account uncertainty gate.
- `services/api/app/db.py`: order-intent and event models.
- `services/api/migrations/versions/0003_order_intents.py` (new): additive journal tables, indexes and account/signal uniqueness. No destructive downgrade is provided for financial audit data.
- `services/api/app/brokers.py`: mutation uncertainty classification, acknowledgement validation and mutation ownership wrapper.
- `services/api/app/worker.py`: lease fencing, journal submission, streamed order evidence, fill accounting, completion gate and cancellation-race handling.
- `services/api/app/main.py`: local-only direct orders, request idempotency, owner-scoped execution/event diagnostics and pending-order-aware emergency handling.
- `services/api/app/config.py`, `live_policy.py`, `.env.example`: default-off `EXECUTION_JOURNAL_READY` cutover gate.
- `services/api/app/gtt_helper.py`: recheck trigger state after cancellation; never report unresolved cancellation as success.
- `services/local-execution-agent/agent/execution_manager.py`: shared direct-order journal, scoped stream account, owned emergency requests, startup barrier and recovery, visible manual-intervention state.
- `services/local-execution-agent/agent/websocket_feed.py`: correct scaling, freshness checks, safe logs, reconnect jitter and asynchronous order-event delivery.
- `services/local-execution-agent/agent/health.py`: journal schema read checks.
- `services/local-execution-agent/scripts/create_least_privilege_agent_role.sql`: journal table grants.
- `apps/web/components/zerodha-page.tsx`: stable direct-order request identity and synchronous click guard; layout preserved.

New test files: `test_execution_audit_regressions.py`, `test_order_intents.py`, and agent `test_feed_safety.py`. Existing order lifecycle, hybrid, broker safety, device onboarding, live policy and end-to-end tests were updated for actual fill evidence and persisted execution leases. The test database fixture provides an independent journal database so strategy rollback tests cannot accidentally share a connection.

No files removed. No production migration or grant was executed. Migration 0003 was applied to a fresh isolated SQLite database and its tables/columns inspected. PostgreSQL execution remains unverified.

## Verification

All backend runs use an isolated SQLite test configuration, fake broker credentials and mocked adapters. Live flags are false in the test process environment; individual tests opt into mocked execution only.

- Final full suite: **265 passed, one warning, 85.42 seconds**. No failing tests remain in this run. The warning concerns Starlette's deprecated httpx TestClient integration.
- Verification command: `python -m pytest services/api/tests services/local-execution-agent/tests -q --import-mode=importlib` using the repository virtual environment and isolated test settings.
- Added fault coverage includes concurrent duplicate intent claims; intent visibility before network submission; parent rollback; crash after claim; lost acknowledgement; acknowledgement-commit failure; conflicting broker candidates; account uncertainty blocking; monotonic/duplicate order events; streamed acknowledgement before HTTP response; recovery without resubmission; manual-order/account isolation; cancellation uncertainty; GTT trigger/delete races; and owner-scoped diagnostics.
- Frontend `pnpm typecheck`: exit 0.
- Frontend `pnpm build`: exit 0; Next.js compiled, typechecked and generated 26 pages.
- `git diff --check`: exit 0; Git emitted only CRLF normalization notices.
- No dedicated lint script is defined in the web package. No new linter was introduced.
- PostgreSQL overlap/rollback fault tests, real broker connectivity, production settings, complete security review and the complete requested 25-scenario fault matrix remain unverified.

### Latency evidence

Remaining code-level latency contributors are the local default one-second loop, cloud paper two-second loop, broker REST recovery calls, independent journal commits, remote database transactions, and direct-order API result polling. The previous three 150 ms polling sleeps were removed. These are configured intervals, **not measured execution latency**. No before/after trade-latency improvement is claimed. End-to-end exchange/receipt/evaluation/intent/request/ack/fill timestamps and percentile reports remain to be implemented.

## External setup and manual verification

These are configuration names and required checks, not actions already performed. Do not enable live execution until the software blockers above are resolved.

| Setting or action | Where | Purpose | Manual action |
|---|---|---|---|
| `LIVE_TRADING_ENABLED=false`, `LIVE_FO_ENABLED=false`, `EXTERNAL_USER_LIVE_TRADING_ENABLED=false` | API and worker environment | Keep new live entries disabled during repair | Verify actual deployed values; not changed here |
| `EXECUTION_JOURNAL_READY=false` | API and agent environment | Prevent entry before legacy exposure reconciliation and migration cutover | Keep false until the remaining production blockers are resolved |
| Migration `0003`: `python -m alembic upgrade head` from `services/api` | Deployment migration job | Create durable order and event journal | Apply only during an authorized deployment with backups and entries disabled |
| Journal grants in `create_least_privilege_agent_role.sql` | PostgreSQL administrator session | Allow independent journal commits by the agent role | Apply after migration; verify grants in staging first |
| `DATABASE_URL` | API/worker service environment | Shared persistent database | Verify actual Postgres service, backups, TLS and role grants |
| `AGENT_DATABASE_URL` | API provisioning configuration | Agent-reachable database endpoint | Verify external TLS route and least privilege |
| `ENCRYPTION_KEY` | Trusted API/worker/agent credential setup | Decrypt stored broker credentials | Verify provisioning and secure backup; never browser storage |
| `PUBLIC_ORIGIN`, `SECURE_COOKIES=true` | API environment | HTTPS session and origin validation | Verify public production origin |
| `KITE_API_KEY`, `KITE_API_SECRET`, `KITE_EXPECTED_USER`, `KITE_OWNER_USER_ID` or existing owner configuration flow | Trusted backend/agent and Kite developer console | Broker application and account binding | Verify callback URL and account identity without exposing values |
| Fresh Kite login | Existing broker connection UI | Obtain valid access token | Reauthenticate when expired/revoked; no indefinite refresh assumption |
| Device pairing and `whitelisted_public_ip` | Local agent configuration and supported broker setup | Bind and monitor intended execution device | Verify network requirements and actual egress |
| Service ownership and replicas | Railway service settings | Avoid unintended overlapping execution processes | Inspect actual services; do not deploy this as a production-ready rebuild |
| Sleep/restart policy and alerts | Windows power settings/service supervision and monitoring | Detect lost software protection | Establish uptime and incident escalation; sleep prevention alone is insufficient |

Repository API Docker command is Uvicorn `app.main:app`; shared worker command is `python -m app.worker`. These describe existing entry points, not authorization or a recommendation to enable a cloud live worker. The cloud worker is for paper execution; live execution requires the leased local agent. Replicas and restart behavior still need deployment inspection.

## Official broker references checked

- [Orders](https://kite.trade/docs/connect/v3/orders/): order acknowledgement is separate from execution; order history and trades are available for reconciliation.
- [User authentication](https://kite.trade/docs/connect/v3/user/): access tokens expire at 6 AM the next day unless invalidated earlier; refresh tokens are limited to approved platforms.
- [WebSocket streaming](https://kite.trade/docs/connect/v3/websocket/) and [postbacks](https://kite.trade/docs/connect/v3/postbacks/): individual developers are advised to use WebSocket order updates.
- [Official Python ticker implementation](https://github.com/zerodha/pykiteconnect/blob/master/kiteconnect/ticker.py): segment divisors and full-packet exchange timestamp offsets used for parser corrections.
- [Errors and limits](https://kite.trade/docs/connect/v3/exceptions/): authentication, margin, input and broker transport failures have distinct semantics. Unified rate limiting remains unfinished.

## Readiness checklist

- [x] Targeted defects repaired with mock regression coverage.
- [x] Frontend source preserved; typecheck and production build passed.
- [x] No live trades, production deployment or live-enable action performed.
- [x] Durable strategy/direct-order journal and unique account/signal claims; mock fault tests passed.
- [x] Leased local ownership enforced for strategy mutations and direct orders; cloud direct submission removed.
- [ ] Validate ownership and failover on real PostgreSQL under overlapping processes.
- [x] Submission crash/rollback recovery exercised with mocks; unresolved outcomes are not resubmitted.
- [x] Persistent monotonic WebSocket order-event handling with duplicate/out-of-order tests.
- [ ] Complete partial-fill, cancellation, GTT and competing-exit safety.
- [ ] Backend risk and rate limits across every path.
- [ ] Account-scoped ownership and PostgreSQL fault/concurrency tests.
- [ ] External production configuration and protection verification.
- [ ] Measured latency baseline and operational alerting.
- [ ] Complete security audit and all requested fault-injection scenarios.

Live trading is **not approved for enablement** by this report. Code defaults remain disabled; the actual deployed flags were not inspected or changed.
