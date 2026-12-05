-- ==============================================================================
-- Least-Privilege PostgreSQL Role for Matrix Market Local Execution Agent
-- STRICT AUDIT: Grants ONLY the exact tables and columns required for execution.
-- All authentication tokens, login cookies, MFA secrets, and user passwords are BLOCKED.
-- DO NOT EXECUTE AGAINST PRODUCTION WITHOUT TESTING IN AN ISOLATED TEST INSTANCE.
-- ==============================================================================

-- 1. Create dedicated execution role with a strong unique password
-- IMPORTANT: Replace 'REPLACE_WITH_STRONG_RANDOM_PASSWORD' before executing!
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'execution_agent') THEN
        CREATE ROLE execution_agent WITH LOGIN PASSWORD 'REPLACE_WITH_STRONG_RANDOM_PASSWORD';
    END IF;
END
$$;

-- 2. Basic connection privileges
GRANT CONNECT ON DATABASE railway TO execution_agent;
GRANT USAGE ON SCHEMA public TO execution_agent;

-- 3. Exact table-level & column-level privileges for trading execution:
-- trading_sessions: Agent monitors and updates existing sessions. Cannot create or delete sessions.
GRANT SELECT, UPDATE ON TABLE trading_sessions TO execution_agent;

-- records: Agent checks execution_lease & fundamental_lockout; inserts order/trade logs.
GRANT SELECT, INSERT ON TABLE records TO execution_agent;

-- heartbeats: Agent renews process telemetry heartbeat.
GRANT SELECT, INSERT, UPDATE ON TABLE heartbeats TO execution_agent;

-- commands: Agent checks for emergency cancel/stop signals and marks done.
GRANT SELECT, UPDATE ON TABLE commands TO execution_agent;

-- Apply migration 0003 before granting the independent order journal permissions.
GRANT SELECT, INSERT, UPDATE ON TABLE order_intents TO execution_agent;
GRANT SELECT, INSERT ON TABLE order_intent_events TO execution_agent;

-- users: Agent checks whether an account is disabled and its owner role for live_policy.
-- Password hashes and security fields are NOT granted.
GRANT SELECT (id, disabled, role) ON TABLE users TO execution_agent;

-- broker_connections: Agent reads encrypted broker access token for Kite Connect API.
-- Token is AES-GCM encrypted and cannot be decrypted without local ENCRYPTION_KEY.
GRANT SELECT (user_id, account, encrypted_token, expires) ON TABLE broker_connections TO execution_agent;

-- 4. Sequences (if any)
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO execution_agent;

-- 5. Explicitly REVOKE all DDL & destructive operations
REVOKE CREATE ON SCHEMA public FROM execution_agent;
REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM execution_agent;

-- 6. STRICTLY FORBIDDEN TABLES (No permissions granted):
-- tokens: BLOCKED (Contains pairing tokens, password reset tokens, auth tokens)
-- login_sessions: BLOCKED (Contains user browser session cookies, CSRF tokens)
-- mfa_factors: BLOCKED (Contains TOTP encryption keys and 2FA recovery codes)
-- strategies: BLOCKED (Authoring only; execution runs off immutable session snapshots)
-- audit_logs: BLOCKED (Managed exclusively by Cloud Web API)
