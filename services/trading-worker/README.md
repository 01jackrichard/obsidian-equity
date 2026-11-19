# Dedicated paper worker
Run `python -m app.worker` from services/api, or the independent Compose worker service.
The worker shares versioned domain code with the API, but runs in a separate process.
PostgreSQL transaction advisory locking fences concurrent workers. SQLite is supported only for single-process local tests.
Paper fills and ledger changes are atomic database writes. Broker-side execution is disabled.
