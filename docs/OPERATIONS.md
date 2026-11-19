# Operations
Check /api/health: database=ok and worker=healthy. A healthy HTTP response alone does not mean worker health. Heartbeat older than 15 seconds is unavailable. Poll from external monitoring; page an operator on sustained failure. A worker transaction failure is logged without secrets and forces recovery before another execution pass.

Emergency stop: mark durable stop flag, verify entry cancellation, inspect residual paper quantity and state. COMPLETED confirms zero simulated residual; MANUAL_INTERVENTION_REQUIRED does not. There is no manual resume endpoint for unresolved states in this release.

Database outage: worker transactions roll back and heartbeat becomes stale. Restore connectivity, inspect logs, confirm recovery reconciliation. Browser closure does not affect worker process. Multiple PostgreSQL workers contend for a transaction advisory lock; SQLite requires exactly one worker.

Backup: install age and run infrastructure/backups/backup.sh with BACKUP_RECIPIENT set to an age public recipient. Schedule externally; copy encrypted output off-host; monitor success. Restore using `age -d` piped to `pg_restore` into an isolated staging DB. Verify ownership, sessions, fills and audit counts before any recovery cutover. Scheduled backup execution and restoration have not been tested here.

An independent encrypted SMTP outbox handles password-reset delivery with bounded retries; SMTP setup has not been verified. External critical alert transport and comprehensive monitoring remain incomplete. In-app notifications are transactional, but an external monitor is needed to detect a dead worker.
