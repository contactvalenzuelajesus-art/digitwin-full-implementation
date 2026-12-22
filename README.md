# DigiTwin — Production-Hardened Implementation Bundle

This archive contains the complete DigiTwin stack with production safeguards implemented:
- `01-db-and-scheduler/` — PostgreSQL 15+ schema, versioned SQL migrations, Alembic migrations (`0001` & `0002`), and GitHub Actions / Cloudflare cron runners (including stuck-task reaping).
- `02-manus-worker/` — Stateless FastAPI worker with per-user JWT/OAuth auth, revocable refresh sessions, connect-time IP-pinning egress proxy (`egress_proxy.py`), concrete `external_action` connectors (`connectors.py`), stuck-task reaper, and cron-scheduled radar.
- `03-android-shell/` — Kotlin/Compose mobile app with Login/Register flow, Bearer auth, single-flight token refresh, and debug-only cleartext overlay.
- `04-web-app/` — Next.js 14 App Router dashboard using server-side BFF Route Handlers (`/api/auth/*`, `/api/worker/*`) and `HttpOnly` session cookies (no secrets in `NEXT_PUBLIC_*`).
- `docker-compose.yml` — Reference multi-container topology isolating the worker behind the dedicated egress proxy.
- `FINAL_HANDOFF.md` — architecture overview, deployment checklist, and verification steps.
