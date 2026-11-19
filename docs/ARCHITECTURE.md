# Architecture
Browser -> same-origin Next.js proxy -> FastAPI -> SQLAlchemy/PostgreSQL.
Dedicated paper worker -> PostgreSQL advisory transaction lock -> session evaluation -> atomic simulated ledger / audit records.
Redis is provisioned for future shared rate limiting and transient data; it is NOT authoritative and is not currently used by execution.

Opaque cookie sessions are hashed in storage. Argon2id hashes passwords. Every private resource query checks authenticated user_id. Owner/admin permissions cover membership only. Strategy versions are immutable records; each session embeds its own validated configuration snapshot.

Commands have a per-user unique idempotency key. Worker effects are durable transactions. Start commands are atomically persisted with the session. The worker scans unfinished sessions rather than depending on Redis delivery. Stop requests set a durable flag while holding a row lock. PostgreSQL advisory locking serializes all worker passes; DB disconnect releases the lock and rolls back simulation changes. This simple global lock deliberately trades throughput for correctness.

The live broker adapter never submits, modifies or cancels orders. A future external side-effect worker requires a separately reviewed durable order-intent schema, submission state and broker reconciliation protocol. The atomic simulation ledger must not be mistaken for an exactly-once live execution mechanism.
