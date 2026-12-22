from __future__ import annotations

import hmac
import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from auth import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_access_token,
    verify_password,
)
from config import settings
from cron_utils import compute_next_run, parse_cron
from db import close_pool, get_pool
from llm import VALID_ACTIONS, plan_and_reply
from models import (
    AgentCreateRequest,
    AuthTokenResponse,
    AuthUser,
    ChatRequest,
    ChatResponse,
    LoginRequest,
    RadarCreateRequest,
    ReapResponse,
    RefreshRequest,
    RegisterRequest,
    WakeRequest,
    WakeResponse,
)
from security import validate_public_http_url
from tasks import claim_radar_watch, claim_task, execute_radar, execute_task, reap_stuck_tasks

logging.basicConfig(level=settings.log_level)
log = logging.getLogger("digitwin.api")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await get_pool()
    yield
    await close_pool()


app = FastAPI(title="DigiTwin Manus Worker", lifespan=lifespan)

origins = settings.allowed_origins_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials="*" not in origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip()


async def require_internal_token(authorization: str | None = Header(default=None)) -> None:
    if not settings.manus_worker_token:
        raise HTTPException(status_code=503, detail="internal token not configured")
    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    if not hmac.compare_digest(token, settings.manus_worker_token):
        raise HTTPException(status_code=403, detail="invalid internal token")


async def require_current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_bearer(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="missing bearer access token")
    try:
        claims = verify_access_token(token)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=f"invalid access token: {exc}") from exc

    sub = str(claims["sub"])
    pool = await get_pool()
    async with pool.acquire() as conn:
        user_row = None
        try:
            uid = UUID(sub)
            user_row = await conn.fetchrow(
                "SELECT id, email, display_name, locale, timezone, plan FROM users WHERE id=$1",
                uid,
            )
        except ValueError:
            # External OIDC subject mapping
            email = claims.get("email")
            user_row = await conn.fetchrow(
                "SELECT id, email, display_name, locale, timezone, plan FROM users WHERE external_id=$1",
                sub,
            )
            if not user_row and email:
                user_row = await conn.fetchrow(
                    """
                    INSERT INTO users (external_id, email, display_name, auth_provider, email_verified)
                    VALUES ($1, $2, $3, 'oidc', TRUE)
                    ON CONFLICT (email) DO UPDATE
                       SET external_id = COALESCE(users.external_id, EXCLUDED.external_id)
                    RETURNING id, email, display_name, locale, timezone, plan
                    """,
                    sub,
                    str(email).lower(),
                    str(claims.get("name") or email),
                )
    if not user_row:
        raise HTTPException(status_code=401, detail="user not found for token")
    return dict(user_row)


async def _issue_session_tokens(conn: asyncpg.Connection, user_row: dict[str, Any]) -> AuthTokenResponse:
    access_token, ttl = create_access_token(user_row["id"], user_row["email"])
    refresh_token = generate_refresh_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.jwt_refresh_ttl_days)
    await conn.execute(
        """
        INSERT INTO refresh_sessions (user_id, token_hash, expires_at)
        VALUES ($1, $2, $3)
        """,
        user_row["id"],
        hash_refresh_token(refresh_token),
        expires_at,
    )
    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=ttl,
        user=AuthUser(
            id=str(user_row["id"]),
            email=user_row["email"],
            display_name=user_row.get("display_name"),
            locale=user_row.get("locale") or "es-MX",
            timezone=user_row.get("timezone") or "America/Mexico_City",
            plan=user_row.get("plan") or "free",
        ),
    )


async def get_or_create_conversation(conn: asyncpg.Connection, user_id: UUID, channel: str) -> UUID:
    row = await conn.fetchrow(
        """
        SELECT id FROM conversations
         WHERE user_id=$1 AND channel=$2
         ORDER BY created_at DESC LIMIT 1
        """,
        user_id,
        channel,
    )
    if row:
        return row["id"]
    created = await conn.fetchrow(
        "INSERT INTO conversations (user_id, channel) VALUES ($1, $2) RETURNING id",
        user_id,
        channel,
    )
    return created["id"]


def _normalize_task_spec(raw_spec: Any) -> dict[str, Any] | None:
    if not isinstance(raw_spec, dict):
        return None
    raw_steps = raw_spec.get("steps")
    steps: list[dict[str, Any]] = []
    if isinstance(raw_steps, list):
        for step in raw_steps:
            if not isinstance(step, dict):
                continue
            action = str(step.get("action", "echo"))
            if action not in VALID_ACTIONS:
                action = "external_action"
            step_input = step.get("input")
            steps.append({"action": action, "input": step_input if isinstance(step_input, dict) else {}})

    # Enforce consequential-action safeguard server-side regardless of LLM output.
    has_external = any(s["action"] == "external_action" for s in steps)
    requires_approval = bool(raw_spec.get("requires_approval", False)) or has_external
    run_immediately = bool(raw_spec.get("run_immediately", False)) and not requires_approval
    title = str(raw_spec.get("title", "DigiTwin Task")).strip()[:200] or "DigiTwin Task"
    return {
        "title": title,
        "requires_approval": requires_approval,
        "run_immediately": run_immediately,
        "steps": steps,
    }


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/auth/register", response_model=AuthTokenResponse)
async def register(req: RegisterRequest) -> AuthTokenResponse:
    email = req.email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="invalid email address")
    try:
        pw_hash = hash_password(req.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    pool = await get_pool()
    async with pool.acquire() as conn:
        try:
            row = await conn.fetchrow(
                """
                INSERT INTO users (email, display_name, password_hash, auth_provider)
                VALUES ($1, $2, $3, 'local')
                RETURNING id, email, display_name, locale, timezone, plan
                """,
                email,
                req.display_name.strip() or email.split("@", 1)[0],
                pw_hash,
            )
        except asyncpg.UniqueViolationError as exc:
            raise HTTPException(status_code=409, detail="email already registered") from exc
        await conn.execute(
            "INSERT INTO audit_log (user_id, event, detail) VALUES ($1, 'user_registered', $2::jsonb)",
            row["id"],
            {"email": email},
        )
        return await _issue_session_tokens(conn, dict(row))


@app.post("/v1/auth/login", response_model=AuthTokenResponse)
async def login(req: LoginRequest) -> AuthTokenResponse:
    email = req.email.strip().lower()
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, email, display_name, locale, timezone, plan, password_hash
              FROM users
             WHERE email=$1
            """,
            email,
        )
        if not row or not verify_password(req.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="invalid email or password")
        await conn.execute(
            "INSERT INTO audit_log (user_id, event, detail) VALUES ($1, 'user_login', $2::jsonb)",
            row["id"],
            {"method": "password"},
        )
        return await _issue_session_tokens(conn, dict(row))


@app.post("/v1/auth/refresh", response_model=AuthTokenResponse)
async def refresh(req: RefreshRequest) -> AuthTokenResponse:
    token_hash = hash_refresh_token(req.refresh_token)
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            session_row = await conn.fetchrow(
                """
                UPDATE refresh_sessions
                   SET revoked_at=now()
                 WHERE token_hash=$1
                   AND revoked_at IS NULL
                   AND expires_at > now()
                RETURNING user_id
                """,
                token_hash,
            )
            if not session_row:
                raise HTTPException(status_code=401, detail="invalid or expired refresh token")
            user_row = await conn.fetchrow(
                "SELECT id, email, display_name, locale, timezone, plan FROM users WHERE id=$1",
                session_row["user_id"],
            )
            if not user_row:
                raise HTTPException(status_code=401, detail="user not found")
            return await _issue_session_tokens(conn, dict(user_row))


@app.post("/v1/auth/logout")
async def logout(
    req: RefreshRequest,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, bool]:
    token_hash = hash_refresh_token(req.refresh_token)
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE refresh_sessions
               SET revoked_at=now()
             WHERE token_hash=$1 AND user_id=$2 AND revoked_at IS NULL
            """,
            token_hash,
            current_user["id"],
        )
    return {"ok": True}


@app.get("/v1/auth/me", response_model=AuthUser)
async def get_me(current_user: dict[str, Any] = Depends(require_current_user)) -> AuthUser:
    return AuthUser(
        id=str(current_user["id"]),
        email=current_user["email"],
        display_name=current_user.get("display_name"),
        locale=current_user.get("locale") or "es-MX",
        timezone=current_user.get("timezone") or "America/Mexico_City",
        plan=current_user.get("plan") or "free",
    )


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> ChatResponse:
    user_id: UUID = current_user["id"]
    pool = await get_pool()
    async with pool.acquire() as conn:
        conv_id = await get_or_create_conversation(conn, user_id, req.channel)

        await conn.execute(
            """
            INSERT INTO messages (conversation_id, role, content, modality)
            VALUES ($1, 'user', $2, $3)
            """,
            conv_id,
            req.text,
            req.modality,
        )

        history_rows = await conn.fetch(
            """
            SELECT role, content FROM messages
             WHERE conversation_id=$1
             ORDER BY created_at DESC LIMIT 12
            """,
            conv_id,
        )
        history = [{"role": r["role"], "content": r["content"]} for r in reversed(history_rows)]

        plan_result = await plan_and_reply(req.text, history)
        reply_text = str(plan_result.get("reply") or "Task processed.")
        task_spec = _normalize_task_spec(plan_result.get("create_task"))

        created_task_id: str | None = None
        task_status: str | None = None

        if task_spec is not None:
            requires_approval = task_spec["requires_approval"]
            status = "waiting_for_approval" if requires_approval else "pending"
            payload = {"steps": task_spec["steps"]}

            task_row = await conn.fetchrow(
                """
                INSERT INTO tasks (user_id, conversation_id, title, payload, status, requires_approval)
                VALUES ($1, $2, $3, $4::jsonb, $5, $6)
                RETURNING id, status
                """,
                user_id,
                conv_id,
                task_spec["title"],
                payload,
                status,
                requires_approval,
            )
            created_task_id = str(task_row["id"])
            task_status = task_row["status"]

            await conn.execute(
                """
                INSERT INTO audit_log (user_id, event, detail)
                VALUES ($1, 'task_created', $2::jsonb)
                """,
                user_id,
                {"task_id": created_task_id, "requires_approval": requires_approval},
            )

            if not requires_approval and task_spec["run_immediately"]:
                claimed = await claim_task(conn, created_task_id)
                if claimed:
                    await execute_task(conn, claimed)
                    refreshed = await conn.fetchrow(
                        "SELECT status, error FROM tasks WHERE id=$1",
                        task_row["id"],
                    )
                    if refreshed:
                        task_status = refreshed["status"]
                        if task_status == "failed" and refreshed["error"]:
                            reply_text = f"{reply_text} (Task failed: {refreshed['error']})"

        await conn.execute(
            """
            INSERT INTO messages (conversation_id, role, content, modality, metadata)
            VALUES ($1, 'assistant', $2, 'text', $3::jsonb)
            """,
            conv_id,
            reply_text,
            {"task_id": created_task_id, "task_status": task_status},
        )
        await conn.execute(
            "UPDATE conversations SET last_message_at=now() WHERE id=$1",
            conv_id,
        )

    return ChatResponse(
        reply=reply_text,
        conversation_id=str(conv_id),
        task_id=created_task_id,
        task_status=task_status,
    )


@app.get("/v1/tasks")
async def list_tasks(current_user: dict[str, Any] = Depends(require_current_user)) -> JSONResponse:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, title, status, requires_approval, payload, error,
                   attempt_count, max_attempts, created_at, finished_at
              FROM tasks
             WHERE user_id=$1
             ORDER BY created_at DESC LIMIT 50
            """,
            current_user["id"],
        )
    return JSONResponse(content=jsonable_encoder({"tasks": [dict(r) for r in rows]}))


@app.post("/v1/tasks/{task_id}/approve")
async def approve_task(
    task_id: UUID,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> JSONResponse:
    uid: UUID = current_user["id"]
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE tasks
               SET status='pending',
                   requires_approval=FALSE,
                   approved_at=now(),
                   approved_by=$2
             WHERE id=$1 AND user_id=$2 AND status='waiting_for_approval'
            RETURNING id, status
            """,
            task_id,
            uid,
        )
        if not row:
            raise HTTPException(
                status_code=404,
                detail="task not found, not owned by user, or not awaiting approval",
            )

        await conn.execute(
            "INSERT INTO audit_log (user_id, event, detail) VALUES ($1, 'task_approved', $2::jsonb)",
            uid,
            {"task_id": str(task_id)},
        )
    return JSONResponse(content=jsonable_encoder({"task": dict(row)}))


@app.post("/v1/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: UUID,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> JSONResponse:
    uid: UUID = current_user["id"]
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE tasks
               SET status='cancelled', finished_at=now()
             WHERE id=$1
               AND user_id=$2
               AND status IN ('pending', 'waiting_for_approval', 'waiting_for_external')
            RETURNING id, status
            """,
            task_id,
            uid,
        )
        if not row:
            raise HTTPException(
                status_code=404,
                detail="task not found, not owned by user, or cannot be cancelled",
            )

        await conn.execute(
            "INSERT INTO audit_log (user_id, event, detail) VALUES ($1, 'task_cancelled', $2::jsonb)",
            uid,
            {"task_id": str(task_id)},
        )
    return JSONResponse(content=jsonable_encoder({"task": dict(row)}))


@app.get("/v1/agents")
async def list_agents(current_user: dict[str, Any] = Depends(require_current_user)) -> JSONResponse:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, kind, name, instructions, enabled, created_at FROM agents WHERE user_id=$1 ORDER BY created_at DESC",
            current_user["id"],
        )
    return JSONResponse(content=jsonable_encoder({"agents": [dict(r) for r in rows]}))


@app.post("/v1/agents")
async def create_agent(
    req: AgentCreateRequest,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> JSONResponse:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO agents (user_id, kind, name, instructions, permissions)
            VALUES ($1, $2, $3, $4, $5::jsonb)
            RETURNING id, kind, name, instructions, enabled, created_at
            """,
            current_user["id"],
            req.kind,
            req.name,
            req.instructions,
            req.permissions,
        )
    return JSONResponse(content=jsonable_encoder({"agent": dict(row)}))


@app.get("/v1/radar")
async def list_radar(current_user: dict[str, Any] = Depends(require_current_user)) -> JSONResponse:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, kind, target, trigger_rule, cadence_cron, active, next_run_at, last_run_at, last_result
              FROM radar_watches
             WHERE user_id=$1
             ORDER BY created_at DESC
            """,
            current_user["id"],
        )
    return JSONResponse(content=jsonable_encoder({"watches": [dict(r) for r in rows]}))


@app.post("/v1/radar")
async def create_radar(
    req: RadarCreateRequest,
    current_user: dict[str, Any] = Depends(require_current_user),
) -> JSONResponse:
    try:
        parse_cron(req.cadence_cron)
        compute_next_run(req.cadence_cron)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"invalid cadence_cron: {exc}") from exc

    target = dict(req.target)
    if "url" in target and target["url"] is not None:
        try:
            target["url"] = validate_public_http_url(str(target["url"]))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"invalid target url: {exc}") from exc

    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO radar_watches (user_id, kind, target, trigger_rule, cadence_cron, next_run_at)
            VALUES ($1, $2, $3::jsonb, $4::jsonb, $5, now())
            RETURNING id, kind, target, trigger_rule, cadence_cron, active, next_run_at
            """,
            current_user["id"],
            req.kind,
            target,
            req.trigger_rule,
            req.cadence_cron,
        )
    return JSONResponse(content=jsonable_encoder({"watch": dict(row)}))


@app.post("/internal/reap-stuck-tasks", response_model=ReapResponse, dependencies=[Depends(require_internal_token)])
async def reap_stuck() -> ReapResponse:
    pool = await get_pool()
    async with pool.acquire() as conn:
        summary = await reap_stuck_tasks(conn, settings.stale_task_timeout_minutes)
    return ReapResponse(requeued=summary["requeued"], failed=summary["failed"])


@app.post("/internal/wake", response_model=WakeResponse, dependencies=[Depends(require_internal_token)])
async def wake(req: WakeRequest) -> WakeResponse:
    pool = await get_pool()
    accepted = rejected = failed = 0
    for job in req.jobs:
        try:
            async with pool.acquire() as conn:
                if job.kind == "task":
                    task = await claim_task(conn, str(job.id))
                    if task is None:
                        rejected += 1
                        continue
                    ok = await execute_task(conn, task)
                    if ok:
                        accepted += 1
                    else:
                        failed += 1
                elif job.kind == "radar":
                    watch = await claim_radar_watch(conn, str(job.id))
                    if not watch:
                        rejected += 1
                        continue
                    await execute_radar(conn, watch)
                    accepted += 1
        except Exception:
            log.exception("job %s failed", job.id)
            failed += 1
    return WakeResponse(accepted=accepted, rejected=rejected, failed=failed)


@app.get("/internal/find-due-jobs", dependencies=[Depends(require_internal_token)])
async def find_due_jobs() -> JSONResponse:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT kind, id, user_id FROM (
              (SELECT 'task'::text AS kind, id, user_id, created_at AS due_at
                 FROM tasks
                WHERE status='pending' AND requires_approval=FALSE
                ORDER BY created_at LIMIT 20)
              UNION ALL
              (SELECT 'radar'::text AS kind, id, user_id, next_run_at AS due_at
                 FROM radar_watches
                WHERE active=TRUE AND next_run_at IS NOT NULL AND next_run_at<=now()
                ORDER BY next_run_at LIMIT 20)
            ) AS due_jobs
            ORDER BY due_at
            """
        )
    return JSONResponse(content=jsonable_encoder({"jobs": [dict(row) for row in rows]}))
