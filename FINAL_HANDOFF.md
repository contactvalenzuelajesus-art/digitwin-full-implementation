# DIGITWIN — PRODUCTION HANDOFF & DEPLOYMENT GUIDE

## Implemented Production Upgrades
1. **Per-User JWT/OAuth Auth (`02-manus-worker/auth.py`, `main.py`, `03-android-shell/`)**
   - Removed shared `CLIENT_API_TOKEN` and caller-supplied `user_id` parameters from all `/v1/*` resource endpoints (`/v1/chat`, `/v1/tasks`, `/v1/agents`, `/v1/radar`).
   - Added `POST /v1/auth/register`, `/v1/auth/login`, `/v1/auth/refresh`, `/v1/auth/logout`, and `GET /v1/auth/me`.
   - Passwords are hashed with `scrypt` + per-user random salt and verified with `hmac.compare_digest`.
   - Access tokens are HS256 JWTs (`sub`, `email`, `iss`, `aud`, `iat`, `exp`, `jti`, `typ=access`). Optional external OIDC/OAuth Bearer verification is supported via `OIDC_JWKS_URL` + `OIDC_ISSUER` + `OIDC_AUDIENCE`.
   - Refresh tokens are cryptographically random opaque values stored strictly as SHA-256 hashes in `refresh_sessions`, rotated on every refresh and revocable on logout.
   - Android app ships with `LoginScreen.kt`, `SessionStore`, and automatic 401 token refresh in `ManusClient.kt`.

2. **Browser Secret Handling — Next.js BFF (`04-web-app/`)**
   - Removed `NEXT_PUBLIC_CLIENT_TOKEN` and `NEXT_PUBLIC_WORKER_URL`. Browser code only calls same-origin `/api/auth/*` and `/api/worker/*`.
   - Server-only `WORKER_INTERNAL_URL` drives BFF Route Handlers (`app/api/auth/*` and `app/api/worker/[...path]/route.ts`).
   - Tokens are stored in `HttpOnly`, `SameSite=Lax`, `Secure` (production) cookies (`dt_access`, `dt_refresh`) with transparent refresh on `401`.
   - Proxy enforces an explicit route allowlist and same-origin `Origin` check on mutating HTTP methods.

3. **DNS Rebinding Defense — Connect-Time Egress Proxy (`02-manus-worker/egress_proxy.py`, `security.py`, `docker-compose.yml`)**
   - Dedicated `egress-proxy` service resolves DNS **once**, validates every resolved IP is globally routable (blocking loopback, RFC1918, link-local/metadata, multicast, reserved, unspecified, and IPv4-mapped IPv6), and **pins that IP directly in `asyncio.open_connection`** while preserving the HTTP `Host` header and TLS SNI/certificate verification (`server_hostname`).
   - Manual redirect loop re-validates and re-pins every hop (max 3). Responses are capped at 1 MB.
   - `docker-compose.yml` places `worker` on an `internal: true` network so outbound HTTP/HTTPS can only exit via `egress-proxy`.
   - When `EGRESS_PROXY_URL` is unset (single-process dev), `security.py` uses the exact same connect-time IP-pinning function in-process.

4. **Real `external_action` Connectors & Stuck-Task Reaper (`02-manus-worker/connectors.py`, `tasks.py`, `01-db-and-scheduler/scheduler/`)**
   - Concrete connectors executed **only after explicit human approval**:
     - `email` — SMTP (`STARTTLS` / `SMTP_SSL`) via stdlib `smtplib`.
     - `webhook` — SSRF-safe `POST` via `egress_proxy` with optional `X-DigiTwin-Signature` HMAC-SHA256 signing.
     - `whatsapp` — Meta WhatsApp Cloud API (`graph.facebook.com`).
     - `calendar_event` — RFC 5545 `.ics` invite generation delivered via SMTP or Google Calendar REST API.
   - Controlled by `DRY_RUN_CONNECTORS` (defaults to `true` in `.env.example` for safe testing; set `false` with credentials in production).
   - Stuck-task reaper (`POST /internal/reap-stuck-tasks` and `reap_stuck_tasks`) requeues `processing` tasks older than `STALE_TASK_TIMEOUT_MINUTES` up to `max_attempts`, then marks them `failed` with full `audit_log` entries. Invoked automatically by GitHub Actions and Cloudflare cron runners.

5. **Database Migrations (`01-db-and-scheduler/alembic/` & `db/migrations/`)**
   - Alembic config (`alembic.ini`, `env.py`, `script.py.mako`) and versioned revisions:
     - `0001_initial_schema.py` (matches `db/migrations/001_initial.sql`)
     - `0002_auth_sessions_and_reaper.py` (matches `db/migrations/002_auth_and_reaper.sql`)
   - Full `upgrade()` and `downgrade()` implementations, plus consolidated `db/schema.sql` for fresh installs.

## Deployment Checklist
1. **Database & Migrations:**
   ```sh
   cd 01-db-and-scheduler
   pip install -r requirements-migrations.txt
   export DATABASE_URL=postgresql://digitwin:change-me@localhost:5432/digitwin
   alembic upgrade head
   ```
2. **Docker Compose (recommended):**
   Set `JWT_SECRET`, `MANUS_WORKER_TOKEN`, `EGRESS_PROXY_TOKEN`, and optional connector/LLM keys in `.env`, then run `docker compose up --build`.
3. **Web App (`04-web-app/`):**
   Copy `.env.local.example` to `.env.local`, set `WORKER_INTERNAL_URL=http://localhost:8080`, then run `npm install && npm run dev`.
4. **Scheduler (`01-db-and-scheduler/`):**
   Set `MANUS_WORKER_URL` and `MANUS_WORKER_TOKEN` secrets in GitHub Actions or Cloudflare Workers.
5. **Android App (`03-android-shell/`):**
   Configure `WORKER_BASE_URL` in `app/build.gradle.kts` (HTTPS for release; `http://10.0.2.2:8080` for local debug emulator). Replace in-memory `SessionStore` with `EncryptedSharedPreferences` backed by Android Keystore before Play Store release.
