# Option 2 — Production-Hardened FastAPI Worker & Egress Proxy

## Auth Endpoints
- `POST /v1/auth/register` — Register user (`email`, `password`, `display_name`) -> returns HS256 JWT + revocable refresh token.
- `POST /v1/auth/login` — Authenticate user -> returns JWT + refresh token.
- `POST /v1/auth/refresh` — Rotate refresh token -> returns new JWT + refresh token.
- `POST /v1/auth/logout` — Revoke refresh token session (requires Bearer JWT).
- `GET /v1/auth/me` — Return authenticated user profile.

## Protected User Endpoints (identity strictly from verified JWT `sub`)
- `POST /v1/chat` — Conversational AI orchestrator, message persistence, and task creation.
- `GET /v1/tasks`, `POST /v1/tasks/{task_id}/approve`, `POST /v1/tasks/{task_id}/cancel`
- `GET /v1/agents`, `POST /v1/agents`
- `GET /v1/radar`, `POST /v1/radar`

## Internal Endpoints (Bearer `MANUS_WORKER_TOKEN`)
- `GET /internal/find-due-jobs` — Query due pending tasks and due radar watches.
- `POST /internal/wake` — Execute claimed tasks and atomically claimed radar watches.
- `POST /internal/reap-stuck-tasks` — Requeue or fail tasks stuck in `processing` past `STALE_TASK_TIMEOUT_MINUTES`.

## Dedicated Egress Proxy (`egress_proxy.py`)
Runs separately on port `8088` (`uvicorn egress_proxy:app --host 0.0.0.0 --port 8088`), enforcing DNS resolution once + connect-time IP pinning + TLS SNI verification to defeat DNS rebinding.
