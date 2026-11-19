# Obsidian Equity

Private trading workspace: Next.js/React frontend, FastAPI API, research and paper testing, broker integration, and separate execution/email workers. This repository is an implementation under active development, not a guarantee of secure or profitable trading.

## Project layout

| Location | Purpose |
| --- | --- |
| `apps/web/` | Website, dashboard, API gateway, frontend tests |
| `services/api/` | API, workers, migrations, backend tests |
| `services/trading-worker/` | Worker notes |
| `infrastructure/` | Docker images, reverse-proxy configuration, backup script |
| `docs/` | Architecture, operation and deployment documentation |
| `docs/design/` | Design decisions, original assets and visual audit history |
| `docs/security/` | Current dependency audits, cleanup manifest and hardening report |
| `.venv/` | Active local Python environment; ignored |
| `.tools/` | Local audit utilities; ignored and excluded from Docker |
| `backups/` | Local source rollback snapshots; ignored and excluded from Docker |

Local `.env.local`, `hermes.db` and `migration-check.db` were preserved. They are not source artifacts. Never commit or package them. The superseded `.deps/` environment has been removed.

## Run locally

1. Use `.env.example` as a template; keep actual credentials only in ignored local files or your hosting secret store. Do not enable live execution for routine testing.
2. Frontend: `cd apps/web`, `pnpm install --frozen-lockfile`, then `pnpm dev`. The preview listens on `127.0.0.1:3000`.
3. Backend: use `.venv/Scripts/python.exe` on Windows (or `.venv/bin/python` on Linux). Install `services/api/requirements-dev.txt` with `-c services/api/requirements.lock`. Set `PYTHONPATH=services/api` and `HERMES_ENV_FILE` to the absolute path of your local environment file, then run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log` using that environment.
4. Workers use the same environment and database: `python -m app.worker` and, when SMTP is configured, `python -m app.email_worker`. Never start duplicate SQLite execution workers.
5. Owner invitations use `python -m app.cli invite-owner --email your-address@example.com`. Treat invitation links as credentials.

For Docker, copy `.env.example` to `.env`, set the database credentials, then run `docker compose up --build -d`. Migrations run before the application. Databases and Redis have no public ports in the supplied Compose file.

## Verification

- Backend: `PYTHONPATH=services/api python -m pytest services/api/tests -q` (PowerShell: set `$env:PYTHONPATH='services/api'` first).
- Frontend, from `apps/web`: `pnpm typecheck`, `pnpm test:security`, `pnpm test:scroll`, `pnpm build`.
- Production JavaScript dependencies: `pnpm audit --prod`.
- Python dependencies: run `pip-audit` against the active environment. Current reports are in `docs/security/`.

Python runtime constraints and the pnpm lockfile pin the audited dependency set. Refresh these deliberately and re-run the tests and audits. Local media/font utilities are not application dependencies.

## Security and deployment

See [security controls and limits](docs/SECURITY.md), [current hardening report](docs/security/HARDENING.md), [deployment](docs/DEPLOYMENT.md), and [operations](docs/OPERATIONS.md).

CSP nonces require request-time page rendering; HTML is not shared-cacheable. Animation styles remain inline-compatible, while executable scripts require a fresh nonce. Remote API configuration requires HTTPS and secure cookies. The API must stay private behind the trusted frontend/gateway, with rate limiting at that gateway for a multi-user deployment.

No production deployment, secret rotation, database migration, broker action, or account change is performed by the cleanup/security work.
