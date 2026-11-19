# Deployment and rollback
The Compose configuration is a local evaluation deployment, not an approved production environment.

Prerequisites: Docker/Compose, private host, persistent disk, DNS and TLS for remote access; outbound broker access only when individually configured. Create `.env` using placeholders, strong DB password, URL-encoded credentials and all three live flags false. Start Compose, verify migration exit success, API/database health and worker heartbeat, then bootstrap the owner privately.

Production preparation still required: attach a Caddy service using infrastructure/deployment/Caddyfile, persistent certificate volume, domain, ports 80/443; change PUBLIC_ORIGIN to HTTPS and SECURE_COOKIES=true; restrict ingress; use managed secrets; validate dependency scan and penetration testing; implement MFA, distributed rate limits and operator retention policy. Never bind PostgreSQL/Redis publicly. The provided web port is loopback only.

Before a change: block new sessions, stop/resolve paper sessions, record image/source version, back up DB, verify restoration in staging, apply migrations with a separate operator identity. Rollback: halt worker, restore prior application image compatible with the schema, or restore the pre-change encrypted database backup into an isolated instance; verify record counts and reconcile all remaining sessions before resuming. Do not casually downgrade a populated financial database.

No deployment or broker credentials were supplied. Docker is not installed on the build host. Compose and PostgreSQL execution require validation on the intended host.


## Security update — 14 November 2026

Use the pinned runtime constraints in `services/api/requirements.lock`. The API image defaults `FORWARDED_ALLOW_IPS` to loopback; configure only the actual trusted gateway IPs/CIDRs when needed. Keep the API unreachable from untrusted networks. The Next gateway drops caller-controlled forwarding headers; configure per-client abuse protection at the trusted public edge.

Remote `PUBLIC_ORIGIN` must be HTTPS and `SECURE_COOKIES=true`; startup rejects insecure remote settings and malformed encryption keys. TLS/HSTS belongs at the production edge. Pages now use dynamic rendering for fresh CSP nonces; do not configure a shared HTML cache that reuses nonce-bearing responses.

This change does not rotate secrets, enable live trading, migrate the database or publish to Railway. MFA is already implemented, despite the older preparation notes above; enforcement is controlled by REQUIRE_MFA.
